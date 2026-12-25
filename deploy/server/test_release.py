"""只在内存中验证发布和清理逻辑，不调用 Docker、网络或真实发布目录。"""
import gzip
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import call, patch

if __package__:
    from . import release
else:
    import release


def image_ids(tags):
    return {tag: "sha256:" + release.sha(tag.encode()) for tag in tags}


def model(name):
    services = {k: {"image": k} for k in release.STORAGE}
    for key in release.APPS:
        services[key] = {"image": f"{release.repo(key)}:{name}"}
    return {"name": release.PROJECT, "services": services}


class ReleaseTests(unittest.TestCase):
    def replace(self, obj, attr, **kwargs):
        mock = patch.object(obj, attr, **kwargs)
        self.addCleanup(mock.stop)
        return mock.start()

    def setUp(self):
        self.command = self.replace(release, "command", side_effect=AssertionError("意外执行命令"))
        self.write = self.replace(release, "atomic")
        self.read = self.replace(release, "regular", return_value=b'{"version": 4}')
        self.lookup = self.replace(release, "image_ids", side_effect=image_ids)
        self.render = self.replace(release, "render", side_effect=lambda m: m)
        self.replace(Path, "exists", return_value=False)
        self.replace(Path, "is_symlink", return_value=False)
        self.replace(Path, "resolve", new=lambda p: p)
        self.replace(Path, "mkdir")
        self.replace(release.time, "sleep")
        self.state = {"versions": [
            release.record(name, model(name), b"{}")
            for name in ("20261216-v3", "20261215-v2", "20261214-v1")
        ]}
        self.args = SimpleNamespace(rid="20261217-v4", base="20261216-v3", services=["web"])
        self.current = model(self.args.base)

    def plan(self):
        return release.prepare(self.args, self.state, self.current)

    def test_keep_current_and_two_rollback_versions(self):
        candidate, _, target, _ = self.plan()
        self.assertEqual([v["rid"] for v in target["versions"]],
                         ["20261217-v4", "20261216-v3", "20261215-v2"])
        self.assertEqual(target["retired"], self.state["versions"][-1])
        self.assertEqual(candidate["services"]["web"]["image"], "haiqu-erp-server-web:20261217-v4")
        for service in self.current["services"].keys() - {"web"}:
            self.assertEqual(candidate["services"][service], self.current["services"][service])
        self.assertEqual(self.current, model(self.args.base))
        self.write.assert_not_called()

    def test_shared_rollback_tag_is_protected(self):
        versions = self.state["versions"]
        old = versions[-1]
        shared = "haiqu-erp-server-backend:20261214-v1"
        previous = release.candidate(model(old["rid"]), versions[1]["rid"], ["web"])
        versions[1] = release.record(versions[1]["rid"], previous, b"{}")
        self.assertEqual(versions[1]["images"][shared], old["images"][shared])
        _, _, target, _ = self.plan()
        self.assertEqual(release.expired_images(target), image_ids(["haiqu-erp-server-web:20261214-v1"]))
        target["retired"] = target["versions"][1]
        with self.assertRaises(RuntimeError):
            release.expired_images(target)

    def test_invalid_services_and_version_names(self):
        for chosen in ([], ["postgres"], ["web", "redis"], ["backend"], ["notification-worker"], ["unknown"]):
            with self.subTest(chosen=chosen), self.assertRaises(RuntimeError):
                release.candidate(self.current, self.args.rid, chosen)
        for name in ("", "../old", "20261217-a/../b", "20261217-.", "20261217-test:1", "20261217-v4\n"):
            with self.subTest(name=name), self.assertRaises(RuntimeError):
                release.candidate(self.current, name, ["web"])
        for existing in self.state["versions"]:
            with self.subTest(existing=existing["rid"]), self.assertRaises(RuntimeError):
                release.rotate(self.state["versions"], existing)
        self.command.assert_not_called()

    def test_assistant_worker_can_be_added_once_and_then_follows_the_backend(self):
        del self.current["services"]["assistant-worker"]
        template = self.current["services"]["outreach-worker"]
        library = {"source": "/srv/haiqu-erp/kb", "target": "/kb", "read_only": True}
        template.update(command=["old"], mem_limit="1", environment={"HTTPS_PROXY": "http://proxy"},
                        volumes=[{"target": "/app/media"}, library])
        # 没加入之前，原来的发布方式不变
        release.candidate(self.current, self.args.rid, ["backend", "notification-worker"])
        together = ["backend", "notification-worker", "assistant-worker"]
        with self.assertRaisesRegex(RuntimeError, "必须同版"):
            release.candidate(self.current, self.args.rid, ["assistant-worker"])
        added = release.candidate(self.current, self.args.rid, together)["services"]["assistant-worker"]
        self.assertEqual(added["image"], f"haiqu-erp-server-backend:{self.args.rid}")
        self.assertEqual(added["command"], ["python", "manage.py", "run_assistant_worker"])
        self.assertEqual((added["mem_limit"], added["environment"], added["volumes"]),
                         ("629145600", {"HTTPS_PROXY": "http://proxy"}, [{"target": "/app/media"}, library]))
        self.assertNotIn("assistant-worker", self.current["services"])
        self.assertEqual(template["command"], ["old"])
        with self.assertRaisesRegex(RuntimeError, "必须同版"):
            release.candidate(model(self.args.base), self.args.rid, ["backend", "notification-worker"])

    def test_assistant_worker_gets_the_library_the_backend_has(self):
        """已经在跑的智能体后台没有挂资料库：和后端一起发布时补上，只补这一样。"""
        together, library = ["backend", "notification-worker", "assistant-worker"], {"source": "/srv/haiqu-erp/kb", "target": "/kb", "read_only": True}
        services = self.current["services"]
        services["assistant-worker"]["volumes"] = [{"target": "/app/media"}]
        plain = release.candidate(self.current, self.args.rid, together)["services"]["assistant-worker"]
        self.assertEqual(plain["volumes"], [{"target": "/app/media"}])  # 后端没有挂，不凭空加
        services["backend"]["volumes"] = [{"target": "/app/media"}, library]
        made = release.candidate(self.current, self.args.rid, together)
        self.assertEqual(made["services"]["assistant-worker"]["volumes"], [{"target": "/app/media"}, library])
        self.assertEqual(services["assistant-worker"]["volumes"], [{"target": "/app/media"}])  # 线上登记的配置不改
        for key, spec in made["services"].items():
            before = {name: value for name, value in services[key].items() if name != "image"}
            after = {name: value for name, value in spec.items() if name != "image" and not (key == "assistant-worker" and name == "volumes")}
            self.assertEqual(after, {name: value for name, value in before.items() if not (key == "assistant-worker" and name == "volumes")}, key)
        self.assertEqual(release.candidate(made, self.args.rid, together), made)  # 再发一次不会挂两份
        self.assertEqual(release.candidate(self.current, self.args.rid, ["web"])["services"]["assistant-worker"], services["assistant-worker"])
        services["backend"]["volumes"][1] = {**library, "read_only": False}
        with self.assertRaisesRegex(RuntimeError, "不是只读"):
            release.candidate(self.current, self.args.rid, together)
        # 第一次加入时照抄获客 worker 的，也一样要查
        services["backend"]["volumes"][1], services["outreach-worker"]["volumes"] = library, [{**library, "read_only": False}]
        del services["assistant-worker"]
        with self.assertRaisesRegex(RuntimeError, "不是只读"):
            release.candidate(self.current, self.args.rid, together)

    def test_stale_base_or_pending_cleanup_blocks_plan(self):
        self.args.base = "20261215-v2"
        with self.assertRaises(RuntimeError):
            self.plan()
        self.args.base = "20261216-v3"
        self.state["retired"] = {"rid": "20261213-v0"}
        with self.assertRaises(RuntimeError):
            self.plan()
        self.read.assert_not_called()

    def test_plan_binds_manifest_image_and_rendered_environment(self):
        original = self.plan()[-1]
        self.assertEqual(original, self.plan()[-1])
        self.read.return_value = b'{"version": 5}'
        self.assertNotEqual(original, self.plan()[-1])
        self.read.return_value = b'{"version": 4}'
        self.lookup.side_effect = lambda tags: {tag: "sha256:" + "a" * 64 for tag in tags}
        self.assertNotEqual(original, self.plan()[-1])
        self.lookup.side_effect = image_ids
        self.render.side_effect = lambda m: {**m, "environment": {"changed": "yes"}}
        self.assertNotEqual(original, self.plan()[-1])

    def test_plan_binds_both_rollback_versions(self):
        digest = self.plan()[-1]
        older = "20261213-v0"
        replacement = release.record(older, model(older), b"{}")
        for index in (1, 2):
            with self.subTest(index=index):
                previous = self.state["versions"][index]
                self.state["versions"][index] = replacement
                self.assertNotEqual(digest, self.plan()[-1])
                self.state["versions"][index] = previous

    def test_rejects_wrong_manifest_and_last_second_history_change(self):
        candidate, manifest, target, self.args.confirm = self.plan()
        self.read.return_value = b'{"rid":"20261217-another"}'
        with self.assertRaisesRegex(RuntimeError, "清单"):
            self.plan()
        self.replace(release, "verify_history", return_value=candidate)
        self.state["versions"][2] = release.record("20261213-v0", model("20261213-v0"), b"{}")
        self.replace(release, "checked_state", return_value=(self.state, self.current, {}))
        with self.assertRaisesRegex(RuntimeError, "历史发生变化"):
            release.publish(self.args, self.current, {}, candidate, manifest, target)
        self.command.assert_not_called()
        self.assertTrue(all(c.args[0] not in (release.STATE, release.LIVE) for c in self.write.call_args_list))

    def test_publish_rejects_changed_plan_before_switch(self):
        digest = self.plan()[-1]
        self.read.return_value = b'{"version": 5}'
        self.replace(sys, "argv", new=["release.py", "publish", self.args.rid, "--base", self.args.base,
                                       "--services", "web", "--confirm", digest])
        self.replace(release.os, "umask")
        self.replace(release.os, "geteuid", return_value=0)
        self.replace(Path, "open")
        self.replace(release.fcntl, "flock")
        self.replace(release, "checked_state", return_value=(self.state, self.current, {}))
        publish = self.replace(release, "publish")
        with self.assertRaisesRegex(RuntimeError, "计划不一致"):
            release.main()
        publish.assert_not_called()
        self.write.assert_not_called()

    def test_switch_starts_only_selected_services_then_waits_without_compose_wait(self):
        services = ["assistant-worker", "backend", "notification-worker", "web"]
        candidate = release.candidate(self.current, self.args.rid, services)
        self.command.side_effect = None
        wait = self.replace(release, "wait_ready")
        release.switch_services(candidate, services)
        self.command.assert_called_once()
        self.assertEqual(self.command.call_args.args[0], release.compose(release.LIVE) + [
            "up", "-d", "--no-deps", "--no-build", "--pull", "never", *services])
        wait.assert_called_once()
        self.assertCountEqual(wait.call_args.args[0], services)

    def test_old_container_logs_are_saved_with_the_release(self):
        with tempfile.TemporaryDirectory() as folder:
            archive = Path(folder)
            fake = "import sys; sys.stdout.write('GET ' + sys.argv[-1] + chr(10)); sys.stdout.flush(); sys.stderr.write('ERROR line\\n')"
            self.replace(release, "DOCKER_LOGS", new=[sys.executable, "-c", fake])
            release.save_logs({"backend": ["abc", "start", 0], "web": ["def", "start", 0]}, ["backend", "outreach-worker"], archive)
            self.assertEqual([path.name for path in archive.iterdir()], ["backend.log.gz"])
            self.assertEqual(gzip.decompress((archive / "backend.log.gz").read_bytes()), b"GET abc\nERROR line\n")
            self.assertEqual((archive / "backend.log.gz").stat().st_mode & 0o777, 0o600)

    def test_unreadable_old_logs_do_not_stop_a_release(self):
        error = self.replace(sys, "stderr", new=io.StringIO())
        with tempfile.TemporaryDirectory() as folder:
            self.replace(release, "DOCKER_LOGS", new=[sys.executable, "-c", "raise SystemExit(1)"])
            release.save_logs({"backend": ["abc", "start", 0]}, ["backend"], Path(folder))
            self.replace(release, "DOCKER_LOGS", new=["/没有这个命令"])
            release.save_logs({"backend": ["abc", "start", 0]}, ["backend"], Path(folder))
            self.assertEqual(list(Path(folder).iterdir()), [])
        self.assertEqual(error.getvalue().count("backend 旧日志没有存下来"), 2)

    def test_wait_ready_accepts_running_worker_and_polls_starting_web(self):
        running = {"Running": True, "Restarting": False, "OOMKilled": False}
        snapshots = [
            {"notification-worker": {"State": running, "Config": {"Healthcheck": {"Test": ["NONE"]}}},
             "web": {"State": {**running, "Health": {"Status": status}}}}
            for status in ("starting", "healthy")
        ]
        inspect = self.replace(release, "containers", side_effect=snapshots)
        release.wait_ready(["notification-worker", "web"])
        self.assertEqual(inspect.call_count, 2)
        self.command.assert_not_called()

    def test_wait_ready_rejects_unhealthy_and_oom_killed_services(self):
        running = {"Running": True, "Restarting": False, "OOMKilled": False}
        inspect = self.replace(release, "containers")
        for error in ({"Health": {"Status": "unhealthy"}}, {"OOMKilled": True}):
            with self.subTest(error=error):
                inspect.side_effect = [{"notification-worker": {"State": {**running, **error}}}]
                with self.assertRaises(RuntimeError):
                    release.wait_ready(["notification-worker"])
        self.command.assert_not_called()

    def resume_fixture(self, legacy=False):
        stable = {"postgres": ["container", "start", 0]}
        protected = {"stable": stable}
        self.read.return_value = release.encode({"protected_digest": release.sha(release.encode(protected))})
        candidate, manifest, target, self.args.confirm = self.plan()
        attempt = {"base": self.args.base, "new": target["versions"][0], "services": self.args.services}
        if not legacy:
            attempt.update(plan=self.args.confirm, unchanged=stable)
        files = {"manifest.json": manifest, "release-attempt.json": release.encode(attempt),
                 "current.json": release.encode({"protected": protected})}
        self.read.side_effect = lambda path: files[path.name]
        self.replace(Path, "is_dir", return_value=True)
        self.replace(release, "registered_state", return_value=(self.state, self.current))
        self.replace(release, "verify_history", return_value=candidate)
        self.replace(release, "wait_ready")
        self.health = self.replace(release, "healthy", return_value={"web": "new", **stable})
        self.finish = self.replace(release, "finish")
        return candidate, manifest, target, files

    def test_resume_verifies_original_plan_without_recreating_services(self):
        candidate, manifest, target, _ = self.resume_fixture()
        self.assertEqual(release.resume(self.args), target)
        self.command.assert_not_called()
        self.assertEqual(self.health.call_count, 2)
        self.write.assert_called_once_with(release.LIVE, release.encode(candidate))
        self.finish.assert_called_once_with(self.args, manifest, target)

    def test_resume_rejects_changed_confirm_or_non_target(self):
        self.resume_fixture()
        original = self.args.confirm
        self.args.confirm = "different"
        with self.assertRaisesRegex(RuntimeError, "计划不一致"):
            release.resume(self.args)
        self.args.confirm = original
        self.health.return_value["postgres"] = ["different", "start", 0]
        with self.assertRaisesRegex(RuntimeError, "非目标服务"):
            release.resume(self.args)
        self.finish.assert_not_called()
        self.write.assert_not_called()

    def test_legacy_resume_requires_manifest_bound_preflight(self):
        _, manifest, target, files = self.resume_fixture(legacy=True)
        original = files["current.json"]
        files["current.json"] = b'{"protected":{"stable":{}}}'
        with self.assertRaisesRegex(RuntimeError, "切换前记录"):
            release.resume(self.args)
        self.write.assert_not_called()
        files["current.json"] = original
        release.resume(self.args)
        self.command.assert_not_called()
        self.finish.assert_called_once_with(self.args, manifest, target)

    def test_failed_switch_preserves_history_and_skips_cleanup(self):
        self.replace(release, "wait_ready")
        self.replace(release, "save_logs")
        candidate, manifest, target, self.args.confirm = self.plan()
        before = {"web": "old", "postgres": "stable"}
        after = {"web": "new", "postgres": "stable"}
        self.replace(release, "verify_history", return_value=candidate)
        self.replace(release, "checked_state", return_value=(self.state, self.current, before))
        self.replace(sys, "stderr", new=io.StringIO())
        clean = self.replace(release, "clean")
        health = self.replace(release, "healthy")
        for reason, responses in (
            ("compose", []),
            ("health", [RuntimeError("health")]),
            ("other service", [{**after, "postgres": "restarted"}]),
            ("restart", [after, {**after, "web": "restarted"}]),
        ):
            with self.subTest(reason=reason):
                self.write.reset_mock()
                self.command.side_effect = RuntimeError(reason) if reason == "compose" else None
                health.side_effect = responses
                with self.assertRaises(RuntimeError):
                    release.publish(self.args, self.current, before, candidate, manifest, target)
                clean.assert_not_called()
                writes = self.write.call_args_list
                self.assertEqual(writes[-2:], [call(release.LIVE, release.encode(candidate)),
                                                call(release.LIVE, release.encode(self.current))])
                self.assertFalse(any(c.args[0] == release.STATE or c.args[0].name == "release-success.json"
                                     for c in writes))

    def test_success_records_receipt_before_cleanup_and_preserves_rollback_files(self):
        self.replace(release, "wait_ready")
        candidate, manifest, target, self.args.confirm = self.plan()
        old = target["retired"]
        saved = self.replace(release, "save_logs", side_effect=lambda current, services, archive: self.assertEqual(
            (files[release.LIVE], archive), (release.encode(self.current), release.LOGS / self.args.rid)))
        old_dir = release.RELEASES / old["rid"]
        receipt = release.LOGS / self.args.rid / "release-success.json"
        incoming = release.ROOT / "incoming" / self.args.rid
        files = {release.STATE: release.encode(self.state), release.LIVE: release.encode(self.current),
                 incoming / "manifest.json": manifest}
        folders = {incoming}
        for entry in self.state["versions"]:
            folder = release.RELEASES / entry["rid"]
            folders.add(folder)
            files[folder / "manifest.json"] = b"{}"
            files[folder / "runtime.json"] = release.encode(model(entry["rid"]))
        self.read.side_effect = files.__getitem__
        self.write.side_effect = files.__setitem__
        self.replace(Path, "exists", new=lambda p: p in files or p in folders)
        self.replace(Path, "mkdir", new=lambda p, **kw: folders.add(p))
        self.replace(Path, "iterdir", new=lambda p: (f for f in files if f.parent == p))
        self.replace(Path, "unlink", new=lambda p, **kw: files.pop(p))
        self.replace(Path, "rmdir", new=lambda p: folders.remove(p))
        self.replace(sys, "stdout", new=io.StringIO())
        before = {"web": "old", "postgres": "stable"}
        after = {"web": "new", "postgres": "stable"}
        health = self.replace(release, "healthy", side_effect=lambda m, e: before if m == self.current else after)
        self.command.side_effect = None

        def remove(expired, retained_ids=()):
            self.assertEqual(expired, old["images"])
            self.assertEqual(set(retained_ids), {i for v in target["versions"] for i in v["images"].values()})
            self.assertEqual(json.loads(files[receipt])["plan"], self.args.confirm)
            self.assertEqual(json.loads(files[release.STATE])["retired"], old)
            self.assertEqual(files[release.LOGS / old["rid"] / "release-manifest.json"], b"{}")
            self.assertGreaterEqual(health.call_args_list.count(call(candidate, target["versions"][0])), 2)

        cleanup = self.replace(release, "remove_images", side_effect=remove)
        release.publish(self.args, self.current, before, candidate, manifest, target)
        cleanup.assert_called_once()
        saved.assert_called_once()
        self.assertEqual(files[release.LIVE], release.encode(candidate))
        self.assertEqual(json.loads(files[release.STATE]), {"versions": target["versions"]})
        self.assertNotIn(old_dir, folders)
        self.assertNotIn(incoming, folders)
        self.assertNotIn(incoming / "manifest.json", files)
        self.assertFalse(any(p.parent == old_dir for p in files))
        for entry in target["versions"]:
            self.assertEqual(release.snapshot(entry)["name"], release.PROJECT)

    def test_cleanup_rejects_wrong_repo_or_referenced_images(self):
        for tag in ("postgres:20261214-v1", "haiqu-erp-server-web:latest"):
            with self.subTest(tag=tag), self.assertRaises(RuntimeError):
                release.remove_images(image_ids([tag]))
        self.command.assert_not_called()
        tag = "haiqu-erp-server-web:20261214-v1"
        expired = image_ids([tag])
        for ref in (tag, expired[tag]):
            with self.subTest(ref=ref), self.assertRaises(RuntimeError):
                self.command.side_effect = [b"container", ref.encode()]
                release.remove_images(expired)

    def test_cleanup_refuses_reused_tag(self):
        tag = "haiqu-erp-server-web:20261214-v1"
        self.command.side_effect = [b"container", b"other", tag.encode()]
        self.lookup.side_effect = lambda tags: {tag: "sha256:" + "b" * 64 for tag in tags}
        with self.assertRaisesRegex(RuntimeError, "复用"):
            release.remove_images(image_ids([tag]))
        self.assertFalse(any("rm" in c.args[0] for c in self.command.call_args_list))

    def test_shared_image_id_allows_only_unused_tag_to_be_removed(self):
        old = "haiqu-erp-server-web:20261214-v1"
        live = "haiqu-erp-server-web:20261216-v3"
        image = image_ids([old])[old]
        self.command.side_effect = [b"container", f"{live} {image}".encode(),
                                    f"{old}\n{live}".encode(), b"", live.encode()]
        release.remove_images({old: image}, retained_ids={image})
        self.assertEqual(self.command.call_args_list[-2].args[0],
                         ["docker", "image", "rm", "--no-prune", old])
        self.command.reset_mock()
        self.command.side_effect = [b"container", f"{old} {image}".encode()]
        with self.assertRaises(RuntimeError):
            release.remove_images({old: image}, retained_ids={image})
        self.assertFalse(any("rm" in c.args[0] for c in self.command.call_args_list))

    def test_cleanup_only_removes_registered_tag_and_checks_result(self):
        tag = "haiqu-erp-server-web:20261214-v1"
        remaining = b"haiqu-erp-server-web:20261215-v2\npostgres:16"
        existing = remaining + b"\n" + tag.encode()
        self.command.side_effect = [b"container", b"other", existing, b"", remaining]
        release.remove_images(image_ids([tag]))
        self.assertEqual(self.command.call_args_list[-2].args[0],
                         ["docker", "image", "rm", "--no-prune", tag])
        self.command.side_effect = [b"container", b"other", existing, b"", existing]
        with self.assertRaisesRegex(RuntimeError, "未清理完成"):
            release.remove_images(image_ids([tag]))

    def test_cleanup_stops_before_deleting_unregistered_files(self):
        _, _, target, _ = self.plan()
        old = target["retired"]
        folder = release.RELEASES / old["rid"]
        self.replace(Path, "exists", return_value=True)
        self.replace(Path, "iterdir", return_value=iter([folder / "unexpected.txt"]))
        unlink = self.replace(Path, "unlink")
        rmdir = self.replace(Path, "rmdir")
        with self.assertRaisesRegex(RuntimeError, "未登记文件"):
            release.clean(target)
        self.assertEqual(target["retired"], old)
        self.command.assert_not_called()
        self.write.assert_not_called()
        unlink.assert_not_called()
        rmdir.assert_not_called()


if __name__ == "__main__":
    unittest.main()

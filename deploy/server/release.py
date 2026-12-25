#!/usr/bin/env python3
"""海趣 ERP 应用镜像发布。只管理已登记的版本，永不操作数据卷或迁移。"""
import argparse
import copy
import fcntl
import gzip
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import threading
import time

ROOT = Path("/opt/haiqu-erp")
RELEASES = ROOT / "releases"
LOGS = ROOT / "deployment-logs"
STATE = ROOT / "release-state.json"
LIVE = ROOT / "runtime.compose.json"
PROJECT = "haiqu-erp-server"
ENV_FILES = [Path("/etc/haiqu-erp/server.env")]
APPS = {"backend", "web", "notification-worker", "outreach-worker", "factory-work-reminders", "assistant-worker"}
ASSISTANT = "assistant-worker"
STORAGE = {"postgres", "redis", "clamav"}
REPOS = {"web": "haiqu-erp-server-web", "backend": "haiqu-erp-server-backend"}
RID = re.compile(r"[0-9]{8}-[A-Za-z0-9_][A-Za-z0-9_.-]{0,108}")
IMAGE_ID = re.compile(r"sha256:[a-f0-9]{64}")
DOCKER_LOGS = ["docker", "logs", "--timestamps"]


def check(ok, message):
    if not ok:
        raise RuntimeError(message)


def rid(value):
    check(isinstance(value, str) and RID.fullmatch(value), "发布编号不合法")
    return value


def sha(data):
    return hashlib.sha256(data).hexdigest()


def encode(value):
    return (json.dumps(value, sort_keys=True, ensure_ascii=False, indent=2) + "\n").encode()


def regular(path):
    check(path.resolve() == path and path.is_file() and path.stat().st_nlink == 1,
          f"文件不是独立普通文件 {path.name}")
    return path.read_bytes()


def atomic(path, data):
    """同目录替换，意外退出时保留旧文件或完整的新文件。"""
    check(path.parent.resolve() == path.parent and not path.is_symlink(), "路径不合法")
    tmp = path.with_name(f".{path.name}.{os.getpid()}.next")
    with tmp.open("xb") as f:
        try:
            os.fchmod(f.fileno(), 0o600)
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
            os.replace(tmp, path)
        finally:
            tmp.unlink(missing_ok=True)
    fd = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def command(argv, data=None, timeout=90):
    # 不将已展开的环境配置或命令输出带到日志。
    p = subprocess.run(argv, input=data, capture_output=True, timeout=timeout,
                       env={"PATH": os.environ["PATH"], "HOME": "/root"})
    check(not p.returncode, f"{argv[0]} {argv[1]} 执行失败，退出码 {p.returncode}")
    return p.stdout


def compose(path):
    return ["docker", "compose", "-p", PROJECT, "--project-directory", str(ROOT),
            *[arg for p in ENV_FILES for arg in ("--env-file", str(p))], "-f", str(path)]


def render(model):
    args = compose("-") + ["--profile", "*", "config", "--format", "json"]
    return json.loads(command(args, encode(model)))


def containers():
    ids = command(["docker", "ps", "-aq", "--filter", f"label=com.docker.compose.project={PROJECT}"]).split()
    check(ids, "未找到 ERP 主站")
    rows = json.loads(command(["docker", "inspect", *ids]))
    services = {c["Config"]["Labels"]["com.docker.compose.service"]: c for c in rows}
    check(len(services) == len(rows) and services.keys() <= APPS | STORAGE, "存在额外容器或同名服务")
    return services


def image_ids(tags):
    names = sorted(set(tags))
    check(names, "镜像列表为空")
    ids = command(["docker", "image", "inspect", "-f", "{{.Id}}", *names]).decode().splitlines()
    check(len(ids) == len(names) and all(IMAGE_ID.fullmatch(i) for i in ids), "镜像校验失败")
    return dict(zip(names, ids))


def repo(service):
    return REPOS["web" if service == "web" else "backend"]


def app_tags(model):
    services = model["services"]
    check(model["name"] == PROJECT and set(services) <= APPS | STORAGE and
          STORAGE | {"backend", "web", "notification-worker", "outreach-worker"} <= set(services),
          "主站服务清单不匹配")
    tags = {}
    for key in APPS & services.keys():
        tag = services[key]["image"]
        check(tag.startswith(repo(key) + ":"), f"{key} 镜像仓库不匹配")
        rid(tag.split(":", 1)[1])
        tags[key] = tag
    return tags


def record(name, model, manifest):
    tags = app_tags(model)
    return {"rid": rid(name), "images": image_ids(tags.values()),
            "config": sha(encode(model)), "manifest": sha(manifest)}


def snapshot(entry):
    base = RELEASES / rid(entry["rid"])
    data = regular(base / "runtime.json")
    check(sha(data) == entry["config"] and sha(regular(base / "manifest.json")) == entry["manifest"],
          "版本配置或清单已变动")
    model = json.loads(data)
    check(set(app_tags(model).values()) == entry["images"].keys() and
          all(IMAGE_ID.fullmatch(i) for i in entry["images"].values()), "版本镜像登记不完整")
    return model


def verify_history(entries):
    check(len(entries) == 3 and len({rid(x["rid"]) for x in entries}) == 3, "应有三个不同的成功版本")
    models = [snapshot(entry) for entry in entries]
    tags = {tag for x in entries for tag in x["images"]}
    actual = image_ids(tags)
    check(all(actual[t] == i for x in entries for t, i in x["images"].items()), "现有版本镜像缺失或被替换")
    return models[0]


def healthy(model, entry):
    resolved = render(model)
    cs = containers()
    check(cs.keys() == resolved["services"].keys(), "线上服务集合有变化")
    for key, spec in resolved["services"].items():
        c = cs[key]
        state = c["State"]
        if key != "clamav" or state["Running"]:
            check(state["Running"] and not state["Restarting"] and not state["OOMKilled"]
                  and state.get("Health", {}).get("Status", "healthy") == "healthy", f"{key} 未就绪")
        check(c["Config"]["Image"] == spec["image"], f"{key} 实际标签与版本不一致")
        if key in APPS:
            check(c["Image"] == entry["images"][spec["image"]], f"{key} 镜像 ID 有变化")
            env = dict(item.split("=", 1) for item in c["Config"]["Env"] if "=" in item)
            check(all(env.get(k) == v for k, v in spec.get("environment", {}).items()),
                  f"{key} 实际环境与配置不一致")
            check(c["HostConfig"]["Memory"] == int(spec["mem_limit"]), f"{key} 内存配置变化")
    check(cs["notification-worker"]["HostConfig"]["Memory"] == 536870912, "通知进程限额变化")
    http = command(["curl", "-fsS", "--max-time", "8", "-o", "/dev/null", "-w", "%{http_code}",
                    "-H", "Host: erp.cnhitree.com", "-H", "X-Forwarded-Proto: https",
                    "http://127.0.0.1:18080/api/health/"])
    check(http == b"200", "主站健康接口未通过")
    return {k: (c["Id"], c["State"]["StartedAt"], c["RestartCount"]) for k, c in cs.items()}


def registered_state():
    state = json.loads(regular(STATE))
    current = verify_history(state["versions"])
    check(regular(LIVE) == encode(current), "当前运行配置与登记版本不一致")
    return state, current


def checked_state():
    state, current = registered_state()
    return state, current, healthy(current, state["versions"][0])


def rotate(entries, candidate):
    names = [rid(e["rid"]) for e in entries]
    check(len(set(names)) == len(names) == 3 and rid(candidate["rid"]) not in names, "版本编号不可重复")
    return {"versions": [candidate, *entries[:2]], "retired": entries[2]}


def expired_images(state):
    old = state["retired"]
    keep = {tag for item in state["versions"] for tag in item["images"]}
    check(old["rid"] not in {x["rid"] for x in state["versions"]}, "不能清理受保护版本")
    return {tag: image for tag, image in old["images"].items() if tag not in keep}


def remove_images(expired, retained_ids=()):
    """仅按经核验的旧标签移除。被其他容器使用或重打标签时停止。"""
    if not expired:
        return
    for tag, image in expired.items():
        repository, _, version = tag.partition(":")
        check(repository in REPOS.values() and IMAGE_ID.fullmatch(image), "禁止清理非 ERP 应用镜像")
        rid(version)
    ids = command(["docker", "ps", "-aq"]).split()
    check(ids, "无法检查容器镜像引用")
    refs = command(["docker", "inspect", "-f", "{{.Config.Image}} {{.Image}}", *ids]).decode().split()
    check(not set(expired).intersection(refs) and not (set(expired.values()) - set(retained_ids)).intersection(refs),
          "旧镜像仍被容器使用")
    existing = set(command(["docker", "image", "ls", "--format", "{{.Repository}}:{{.Tag}}"],
                           timeout=180).decode().split())
    selected = sorted(existing.intersection(expired))
    if selected:
        lookup = image_ids(selected)
        check(all(lookup[t] == expired[t] for t in selected), "旧标签已被复用")
        command(["docker", "image", "rm", "--no-prune", *selected], timeout=300)
        still = command(["docker", "image", "ls", "--format", "{{.Repository}}:{{.Tag}}"],
                        timeout=180).decode().split()
        check(not set(selected).intersection(still), "旧镜像未清理完成")


def clean(state):
    old = state.get("retired")
    if not old:
        return
    folder = RELEASES / rid(old["rid"])
    archive = LOGS / old["rid"]
    check(archive.resolve() == archive and folder.resolve() == folder, "发布目录指向异常")
    archive.mkdir(mode=0o700, exist_ok=True)
    # 只清理由发布器登记的两份文件，归档版本清单和回执，不递归清目录。
    manifest = folder / "manifest.json"
    config = folder / "runtime.json"
    saved = archive / "release-manifest.json"
    if folder.exists():
        check(set(folder.iterdir()) <= {manifest, config}, "旧发布目录包含未登记文件")
    if manifest.exists():
        data = regular(manifest)
        check(sha(data) == old["manifest"], "旧清单已变化")
        if not saved.exists():
            atomic(saved, data)
    check(sha(regular(saved)) == old["manifest"], "归档清单不一致")
    if config.exists():
        check(sha(regular(config)) == old["config"], "旧配置已变化")
    protected = {i for v in state["versions"] for i in v["images"].values()}
    remove_images(expired_images(state), protected)
    config.unlink(missing_ok=True)
    manifest.unlink(missing_ok=True)
    if folder.exists():
        folder.rmdir()
    check(not folder.exists(), "旧发布目录仍在")
    state.pop("retired")
    atomic(STATE, encode(state))


def assistant_service(template):
    """第一次加入智能体后台：运行参数照获客 worker，它的网络和代理已经能访问 OpenAI。"""
    spec = copy.deepcopy(template)
    spec["command"] = ["python", "manage.py", "run_assistant_worker"]
    spec["mem_limit"] = "629145600"
    spec["stop_grace_period"] = "30s"
    return spec


def mount_library(spec, backend):
    """智能体后台要查资料库：照后端的只读挂载补上 /kb。已经有的、后端没挂的，都不动；不管怎么来的，都必须是只读。"""
    volumes = spec.get("volumes", [])
    library = [item for item in backend.get("volumes", []) if item.get("target") == "/kb"]
    if library and not any(item.get("target") == "/kb" for item in volumes):
        spec["volumes"] = [*volumes, *copy.deepcopy(library)]
    check(all(item.get("read_only") is True for item in spec.get("volumes", []) if item.get("target") == "/kb"), "资料库目录不是只读，先核对")


def candidate(model, name, services):
    rid(name)
    chosen = set(services)
    result = copy.deepcopy(model)
    if ASSISTANT in chosen and ASSISTANT not in result["services"]:
        result["services"][ASSISTANT] = assistant_service(result["services"]["outreach-worker"])
    check(chosen and chosen <= APPS and chosen <= result["services"].keys(), "切换范围只能是现有应用服务")
    # 智能体的提问由后端存、后台程序答，两边代码必须一致。
    pair = {"backend", "notification-worker"} | ({ASSISTANT} & result["services"].keys())
    check(not pair.intersection(chosen) or pair <= chosen, "主后端、通知进程和智能体后台必须同版")
    if ASSISTANT in chosen:
        mount_library(result["services"][ASSISTANT], result["services"]["backend"])
    for key in chosen:
        result["services"][key]["image"] = f"{repo(key)}:{name}"
    return result


def prepare(args, state, current, *, resuming=False):
    name = rid(args.rid)
    check(args.base == state["versions"][0]["rid"], "线上基线已变化，请重新核对")
    check(not state.get("retired"), "上次清理未完成，先执行 cleanup")
    dest = RELEASES / name
    check(not dest.is_symlink() and not (LOGS / name / "release-success.json").exists(), "发布编号不可用")
    if resuming:
        check(dest.is_dir() and dest.resolve() == dest, "未找到原发布目录")
    else:
        check(not dest.exists(), "新编号已使用")
    manifest = regular(ROOT / "incoming" / name / "manifest.json")
    info = json.loads(manifest)
    check(isinstance(info, dict) and info and info.get("rid", name) == name, "清单为空、编号或格式不正确")
    model = candidate(current, name, args.services)
    entry = record(name, model, manifest)
    material = {"history": state["versions"], "candidate": entry, "services": sorted(set(args.services)),
                "rendered": sha(encode(render(model)))}
    return model, manifest, rotate(state["versions"], entry), sha(encode(material))


def wait_ready(services):
    """有探针的服务必须健康，禁用探针的进程仍须正常运行。"""
    deadline = time.monotonic() + 120
    while True:
        cs = containers()
        pending = []
        for key in services:
            check(key in cs, f"{key} 容器缺失")
            state = cs[key]["State"]
            check(state.get("Running") and not state.get("Restarting") and not state.get("OOMKilled"),
                  f"{key} 未正常运行")
            probe = (cs[key].get("Config", {}).get("Healthcheck") or {}).get("Test") or []
            health = state.get("Health", {}).get("Status")
            if health is None and (not probe or probe[0] == "NONE"):
                continue
            check(health in ("starting", "healthy"), f"{key} 健康检查异常")
            if health == "starting":
                pending.append(key)
        if not pending:
            return
        check(time.monotonic() < deadline, f"等待服务健康超时：{pending}")
        time.sleep(2)


def save_logs(before, services, archive):
    """换容器会丢掉旧日志，切换前先存进本次回执目录。存不下来只提醒，不耽误发布。"""
    for key in sorted(set(services) & before.keys()):
        path = archive / f"{key}.log.gz"
        try:
            with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as raw, \
                    gzip.GzipFile(fileobj=raw, mode="wb", filename="") as out, \
                    subprocess.Popen([*DOCKER_LOGS, before[key][0]], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                     env={"PATH": os.environ["PATH"], "HOME": "/root"}) as p:
                timer = threading.Timer(90, p.kill)
                timer.start()
                try:
                    shutil.copyfileobj(p.stdout, out)
                finally:
                    timer.cancel()
            check(not p.returncode, "读取失败")
        except (OSError, RuntimeError) as error:
            path.unlink(missing_ok=True)
            print(f"{key} 旧日志没有存下来：{type(error).__name__}", file=sys.stderr)


def switch_services(model, services):
    check(set(services) <= APPS & model["services"].keys() and services, "切换服务不合法")
    command(compose(LIVE) + ["up", "-d", "--no-deps", "--no-build", "--pull", "never",
                             *sorted(set(services))], timeout=180)
    wait_ready(services)


def verify_switch(args, model, state, unchanged):
    entry = state["versions"][0]
    after = healthy(model, entry)
    actual = {k: v for k, v in after.items() if k not in args.services}
    check(encode(actual) == encode(unchanged), "非目标服务发生变化")
    time.sleep(5)
    check(healthy(model, entry) == after, "应用启动后出现异常重启")
    check(verify_history(state["versions"]) == model, "候选版本登记不一致")


def publish(args, previous, before, model, manifest, state):
    entry = state["versions"][0]
    dest = RELEASES / entry["rid"]
    archive = LOGS / entry["rid"]
    check(archive.resolve() == archive, "回执目录异常")
    archive.mkdir(mode=0o700, exist_ok=True)
    dest.mkdir(mode=0o700)
    atomic(dest / "manifest.json", manifest)
    atomic(dest / "runtime.json", encode(model))
    check(verify_history(state["versions"]) == model, "候选版本登记不一致")
    prior, _, identities = checked_state()
    check(identities == before and prior["versions"][:2] == state["versions"][1:] and
          prior["versions"][2] == state["retired"], "切换前服务或历史发生变化")
    unchanged = {k: v for k, v in before.items() if k not in args.services}
    atomic(archive / "release-attempt.json", encode({"base": prior["versions"][0]["rid"], "new": entry,
                                                     "services": sorted(set(args.services)), "plan": args.confirm,
                                                     "unchanged": unchanged}))
    save_logs(before, args.services, archive)
    atomic(LIVE, encode(model))
    try:
        switch_services(model, args.services)
        verify_switch(args, model, state, unchanged)
    except BaseException:
        # 不触发数据库逆迁移或自动重启生产进程。保留所有镜像和现场供复核。
        atomic(LIVE, encode(previous))
        print("切换未验收。已恢复配置文件，容器可能已部分切换，请核实后恢复，未清理。", file=sys.stderr)
        raise
    finish(args, manifest, state)


def resume(args):
    """仅续验已完整切换且原计划可核实的失败批次，不启动或重建容器。"""
    prior, previous = registered_state()
    model, manifest, state, digest = prepare(args, prior, previous, resuming=True)
    check(args.confirm == digest, "与已审核的计划不一致")
    entry = state["versions"][0]
    archive = LOGS / entry["rid"]
    check(archive.resolve() == archive, "回执目录异常")
    attempt = json.loads(regular(archive / "release-attempt.json"))
    check(attempt["base"] == args.base and attempt["new"] == entry and
          attempt["services"] == sorted(set(args.services)), "原发布回执与计划不一致")
    if "plan" in attempt:
        check(attempt["plan"] == digest, "原发布计划已变化")
        unchanged = attempt["unchanged"]
    else:
        # 旧回执未保存容器身份，只接受原计划清单已绑定摘要的切换前记录。
        saved = json.loads(regular(ROOT / "incoming" / entry["rid"] / "current.json"))["protected"]
        check(sha(encode(saved)) == json.loads(manifest).get("protected_digest"), "切换前记录无法核实")
        unchanged = saved["stable"]
    check(verify_history(state["versions"]) == model, "候选版本登记不一致")
    wait_ready(args.services)
    verify_switch(args, model, state, unchanged)
    check(registered_state() == (prior, previous), "续验期间原版本变化")
    atomic(LIVE, encode(model))
    finish(args, manifest, state)
    return state


def finish(args, manifest, state):
    entry = state["versions"][0]
    archive = LOGS / entry["rid"]
    atomic(STATE, encode(state))
    receipt = {"current": entry, "previous": state["versions"][1]["rid"], "plan": args.confirm,
               "services": sorted(set(args.services)), "completed_at": int(time.time())}
    atomic(archive / "release-success.json", encode(receipt))
    print("已切换并通过健康检查", entry["rid"], flush=True)
    clean(state)
    checked_state()
    incoming = ROOT / "incoming" / entry["rid"]
    source = incoming / "manifest.json"
    if source.exists() and regular(source) == manifest:
        source.unlink()
        if not any(incoming.iterdir()):
            incoming.rmdir()


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    commands = cli.add_subparsers(dest="action", required=True)
    commands.add_parser("status")
    commands.add_parser("cleanup")
    for action in ("plan", "publish", "resume"):
        parser = commands.add_parser(action)
        parser.add_argument("rid")
        parser.add_argument("--base", required=True)
        parser.add_argument("--services", nargs="+", choices=sorted(APPS), required=True)
        if action in ("publish", "resume"):
            parser.add_argument("--confirm", required=True)
    args = cli.parse_args()
    os.umask(0o077)
    check(os.geteuid() == 0 and ROOT.resolve() == ROOT, "仅限 ERP 服务器部署用户使用")
    with (ROOT / "deployment.lock").open("rb") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if args.action == "resume":
            state = resume(args)
        else:
            state, current, before = checked_state()
        if args.action == "cleanup":
            clean(state)
        if args.action in ("plan", "publish"):
            new, manifest, target, digest = prepare(args, state, current)
            if args.action == "plan":
                print(json.dumps({"base": args.base, "candidate": target["versions"][0],
                                  "switch": args.services, "add": sorted(new["services"].keys() - current["services"].keys()),
                                  "retire_after_success": target["retired"]["rid"],
                                  "confirm": digest}, indent=2))
                return
            check(args.confirm == digest, "与已审核的计划不一致")
            publish(args, current, before, new, manifest, target)
            state = target
        print(json.dumps({"versions": [v["rid"] for v in state["versions"]],
                          "images": len({k for v in state["versions"] for k in v["images"]}),
                          "pending_cleanup": state.get("retired", {}).get("rid"), "health": "ok"}))


if __name__ == "__main__":
    try:
        main()
    except (RuntimeError, ValueError, KeyError, OSError, subprocess.TimeoutExpired) as exc:
        sys.exit(f"发布操作未完成。{exc}")

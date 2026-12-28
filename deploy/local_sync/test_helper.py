"""python3 -m unittest deploy/local_sync/test_helper.py；全部用假的，不连服务器、不碰 Docker。"""

import io
import json
import subprocess
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).parent))
import helper  # noqa: E402


class HelperTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root, self.media = Path(folder.name) / "sync", Path(folder.name) / "media"
        (self.root / "requests").mkdir(parents=True)
        self.media.mkdir()
        self.note = self.root / "requests" / "request.json"
        self.calls = []
        self.fail = {}
        for target, value in (("docker", lambda: ["docker"]), ("subprocess.run", self.fake_run)):
            patcher = mock.patch(f"helper.{target}", value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def fake_run(self, command, stdout=None, stderr=None, timeout=None, stdin=None, input=None):
        text = " ".join(command)
        name = next(name for name, mark in (
            ("inspect", "inspect"), ("data", "main('\"'\"'data"), ("files", "main('\"'\"'files"),
            ("fetch", "main('\"'\"'fetch"), ("check", "--check"), ("load", "load_production_snapshot")) if mark in text)
        self.calls.append(name)
        if name in self.fail:
            outcome = self.fail[name]
            if isinstance(outcome, Exception):
                raise outcome
            return subprocess.CompletedProcess(command, outcome[0], b"", outcome[1].encode())
        output = {"inspect": b"true\n", "data": b"{}\nrows", "check": b"",
                  "files": json.dumps({"a/new.txt": 3, "have.txt": 2}).encode(),
                  "load": b'{"tasks": 7, "boms": 8, "rows": 9}\n'}.get(name)
        if name == "fetch":
            self.assertEqual(json.loads(input), ["a/new.txt"])
            buffer = io.BytesIO()
            with tarfile.open(fileobj=buffer, mode="w") as archive:
                info = tarfile.TarInfo("a/new.txt")
                info.size = 3
                archive.addfile(info, io.BytesIO(b"new"))
            output = buffer.getvalue()
        if name == "load":
            self.assertEqual(stdin.read(), b"{}\nrows")
        if hasattr(stdout, "write"):
            stdout.write(output)
        return subprocess.CompletedProcess(command, 0, output, b"")

    def request(self):
        (self.media / "have.txt").write_text("ok")
        self.note.write_text('{"id": "n1"}')
        helper.main(self.root, self.media)
        return json.loads((self.root / "status.json").read_text())

    def test_whole_sync(self):
        status = self.request()
        self.assertEqual((status["id"], status["state"]), ("n1", "done"))
        self.assertEqual({**status["result"], "seconds": 0}, {"tasks": 7, "boms": 8, "rows": 9, "files": 1, "seconds": 0})
        self.assertEqual(self.calls, ["inspect", "data", "check", "files", "fetch", "load"])
        self.assertEqual((self.media / "a" / "new.txt").read_text(), "new")
        self.assertFalse(self.note.exists())

    def test_nothing_happens_without_a_request(self):
        helper.main(self.root, self.media)
        self.assertEqual(self.calls, [])

    def test_failures_say_whether_data_changed(self):
        cases = (
            ({"inspect": (1, "no such container")}, "本机 ERP 没有启动。" + helper.UNCHANGED),
            ({"data": (255, "timed out")}, "连不上正式站服务器，请看看网络。" + helper.UNCHANGED),
            ({"check": (2, "warning\n版本不一样。")}, "版本不一样。" + helper.UNCHANGED),
            ({"load": (2, "写不进去。")}, "写不进去。" + helper.UNCHANGED),
            ({"load": (137, "killed")}, "没有收到换数据的结果。" + helper.WHOLE),
            ({"load": subprocess.TimeoutExpired("x", 1)}, "等太久了，没有收到换数据的结果。" + helper.WHOLE),
        )
        for fail, message in cases:
            with self.subTest(message):
                self.calls.clear()
                self.fail = fail
                status = self.request()
                self.assertEqual((status["state"], status["message"]), ("failed", message))
                self.assertEqual(self.calls[-1], next(iter(fail)))

    def test_rejects_paths_outside_media(self):
        for name in ("/etc/passwd", "../x", "a/../../x"):
            with self.subTest(name), self.assertRaises(helper.SyncError):
                helper.missing_files(self.media, {name: 1})


if __name__ == "__main__":
    unittest.main()

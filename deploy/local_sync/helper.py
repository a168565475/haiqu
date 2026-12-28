#!/usr/bin/python3
"""本机小帮手：看到条子才跑一次，把正式站的数据换进本机 ERP。对正式站只读。

由 install.sh 登记给 macOS，平时不运行。只用系统自带的 Python 3.9，不装任何东西。
"""

import base64
import fcntl
import json
import os
import shlex
import shutil
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
import zlib
from pathlib import Path, PurePosixPath

REPO = Path(__file__).resolve().parents[2]
ROOT = REPO / "data" / "local_sync"
MEDIA = REPO / "data" / "media"
EXPORT = REPO / "src" / "backend" / "apps" / "core" / "local_sync" / "export.py"
LOCAL_BACKEND = "haiqu-erp-mac-backend-1"
REMOTE_BACKEND = "haiqu-erp-server-backend-1"
SSH = ["ssh", "-TC", "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=yes", "-o", "ConnectTimeout=15",
       "-o", "ServerAliveInterval=15", "-o", "ServerAliveCountMax=4", "--", "haiqu-erp-deploy"]
UNCHANGED = "本机数据没有改动。"
WHOLE = "本机数据要么是原来的，要么已经整套换好，不会只换一半。"


class SyncError(Exception):
    pass


def docker():
    found = shutil.which("docker", path="/usr/local/bin:/opt/homebrew/bin:" + str(Path.home() / ".docker" / "bin"))
    if not found:
        raise SyncError("没找到 Docker。" + UNCHANGED)
    return [found, "--context", "desktop-linux"]


def write_json(path, value):
    temporary = path.with_name(f"{path.stem}.{os.getpid()}.{threading.get_ident()}.tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")
    os.replace(temporary, path)


class Progress:
    """边跑边报进度；每隔几秒更新一次时间，页面据此知道没有断。"""

    def __init__(self, root, sync_id):
        self.path, self.id, self.step = root / "status.json", sync_id, "正在开始"
        self.lock, self.finished = threading.Lock(), threading.Event()
        self.beat()
        threading.Thread(target=self._keep_beating, daemon=True).start()

    def beat(self):
        with self.lock:
            if not self.finished.is_set():
                write_json(self.path, {"id": self.id, "state": "running", "step": self.step, "updated_at": time.time()})

    def _keep_beating(self):
        while not self.finished.wait(5):
            self.beat()

    def at(self, step):
        self.step = step
        self.beat()

    def finish(self, **outcome):
        with self.lock:
            self.finished.set()
            write_json(self.path, {"id": self.id, "updated_at": time.time(), **outcome})


def log(root, text):
    path = root / "helper.log"
    if path.exists() and path.stat().st_size > 1_000_000:
        path.unlink()
    with path.open("a", encoding="utf-8") as file:
        file.write(f"{time.strftime('%F %T')} {text}\n")
    path.chmod(0o600)


def run(command, *, error, root, stdin=None, stdout=subprocess.PIPE, data=None, timeout=900, plain=False):
    """跑一条命令；plain 表示退出码 2 时的错误输出本来就是写给用户看的话，而且那时数据没有动过。"""
    source = {"input": data} if data is not None else {"stdin": stdin or subprocess.DEVNULL}
    try:
        result = subprocess.run(command, stdout=stdout, stderr=subprocess.PIPE, timeout=timeout, **source)
    except subprocess.TimeoutExpired:
        log(root, f"{error} [超时 {timeout} 秒]")
        raise SyncError("等太久了，" + error) from None
    if result.returncode:
        detail = result.stderr.decode("utf-8", errors="replace").strip()
        log(root, f"{error} [{result.returncode}] {detail[-2000:]}")
        if command[0] == "ssh" and result.returncode == 255:
            raise SyncError("连不上正式站服务器，请看看网络。" + UNCHANGED)
        if plain and result.returncode == 2 and detail:
            raise SyncError(detail.splitlines()[-1] + UNCHANGED)
        raise SyncError(error)
    return result.stdout


def remote(mode):
    code = base64.b64encode(zlib.compress(EXPORT.read_bytes())).decode("ascii")
    script = f"import base64,zlib;exec(zlib.decompress(base64.b64decode('{code}')));main('{mode}')"
    return [*SSH, shlex.join(["docker", "exec", "-i", REMOTE_BACKEND, "python", "-B", "-c", script])]


def local(*arguments):
    return [*docker(), "exec", "-i", LOCAL_BACKEND, "python", "manage.py", "load_production_snapshot", *arguments]


def safe_target(media, name):
    path = PurePosixPath(name)
    if path.is_absolute() or ".." in path.parts or not path.parts:
        raise SyncError("正式站附件的路径不对。" + UNCHANGED)
    return media.joinpath(*path.parts)


def missing_files(media, listing):
    missing = []
    for name, size in listing.items():
        target = safe_target(media, name)
        if not target.is_file() or target.stat().st_size != size:
            missing.append(name)
    return missing


def unpack_files(media, archive):
    """逐个写到临时名再改名，中途断了不会留下半个文件。"""
    count = 0
    with tarfile.open(archive) as tar:
        for item in tar:
            if not item.isfile():
                continue
            target = safe_target(media, item.name)
            target.parent.mkdir(parents=True, exist_ok=True)
            temporary = target.with_name(f".{target.name}.sync")
            try:
                with tar.extractfile(item) as source, temporary.open("wb") as output:
                    shutil.copyfileobj(source, output)
                temporary.chmod(0o644)
                os.replace(temporary, target)
            finally:
                if temporary.exists():
                    temporary.unlink()
            count += 1
    return count


def sync(progress, root, media, workdir):
    started = time.monotonic()
    state = run([*docker(), "inspect", LOCAL_BACKEND, "--format", "{{.State.Running}}"], root=root, timeout=60,
                error="本机 ERP 没有启动。" + UNCHANGED)
    if state.decode().strip() != "true":
        raise SyncError("本机 ERP 没有启动。" + UNCHANGED)

    progress.at("正在读正式站的数据")
    snapshot = workdir / "data"
    with snapshot.open("wb") as output:
        run(remote("data"), root=root, stdout=output, error="正式站数据没有读成功。" + UNCHANGED)

    progress.at("正在核对两边的版本")
    with snapshot.open("rb") as source:
        header = source.readline()
    run(local("--check"), root=root, data=header, plain=True, timeout=120, error="两边的版本没有核对成功。" + UNCHANGED)

    progress.at("正在补本机缺的附件")
    listing = json.loads(run(remote("files"), root=root, error="正式站附件清单没有读成功。" + UNCHANGED))
    wanted, files = missing_files(media, listing), 0
    if wanted:
        archive = workdir / "files.tar"
        with archive.open("wb") as output:
            run(remote("fetch"), root=root, stdout=output, data=json.dumps(wanted).encode(), timeout=7200,
                error="附件没有下载完。" + UNCHANGED)
        files = unpack_files(media, archive)
        archive.unlink()

    progress.at("正在换成正式站的数据")
    with snapshot.open("rb") as source:
        output = run(local(), root=root, stdin=source, plain=True, error="没有收到换数据的结果。" + WHOLE)
    result = json.loads(output.decode("utf-8").strip().splitlines()[-1])
    return {**result, "files": files, "seconds": round(time.monotonic() - started)}


def read_request(note):
    for _ in range(5):
        try:
            return str(json.loads(note.read_text(encoding="utf-8"))["id"])
        except FileNotFoundError:
            return None
        except (ValueError, KeyError, TypeError):
            time.sleep(0.2)  # 可能还没写完
    note.unlink()
    return None


def main(root=ROOT, media=MEDIA):
    os.umask(0o022)
    requests = root / "requests"
    requests.mkdir(parents=True, exist_ok=True)
    with (root / "helper.lock").open("w") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return
        note = requests / "request.json"
        sync_id = read_request(note)
        if not sync_id:
            return
        progress = Progress(root, sync_id)
        try:
            note.unlink()
        except FileNotFoundError:
            progress.finish(state="failed", message="这次同步已经取消。" + UNCHANGED)
            return
        try:
            with tempfile.TemporaryDirectory(prefix="haiqu-local-sync-") as workdir:
                result = sync(progress, root, media, Path(workdir))
            progress.finish(state="done", result=result)
        except SyncError as error:
            progress.finish(state="failed", message=str(error))
        except Exception as error:  # noqa: BLE001 任何意外都要让页面知道
            log(root, repr(error))
            progress.finish(state="failed", message="同步出了意外，没有完成。" + WHOLE)


if __name__ == "__main__":
    sys.exit(main())

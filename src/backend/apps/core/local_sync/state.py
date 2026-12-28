"""和电脑上的小帮手之间的条子：后端放请求，小帮手取走并写回进度。

requests/request.json 由后端放、小帮手取走；status.json 由小帮手写。没有小帮手时后端自己收回条子。
"""

import json
import os
import time
import uuid

from django.conf import settings

UNCLAIMED_SECONDS = 40
SILENT_SECONDS = 120
IDLE = {"state": "idle"}


class AlreadyRunning(Exception):
    pass


def _root():
    return settings.LOCAL_PRODUCTION_SYNC_ROOT


def _request_path():
    return _root() / "requests" / "request.json"


def _read(path):
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return value if isinstance(value, dict) else None


def _write_status(status):
    path = _root() / "status.json"
    temporary = path.with_name(f"status.{uuid.uuid4().hex}.tmp")
    temporary.write_text(json.dumps(status, ensure_ascii=False), encoding="utf-8")
    os.replace(temporary, path)


def _failed(sync_id, message):
    return {"id": sync_id, "state": "failed", "message": message}


def _public(status):
    return {key: status[key] for key in ("id", "state", "step", "message", "result") if key in status}


def current():
    path = _request_path()
    request = _read(path)
    status = _read(_root() / "status.json") or IDLE
    if request is not None and status.get("id") != request.get("id"):
        if time.time() - request.get("requested_at", 0) < UNCLAIMED_SECONDS:
            return {"id": request.get("id"), "state": "running", "step": "正在叫醒电脑上的小帮手"}
        try:
            path.unlink()  # 收回条子，免得小帮手以后装好了突然自己跑一次。
        except FileNotFoundError:
            return {"id": request.get("id"), "state": "running", "step": "正在开始"}
        status = _failed(request.get("id"), "电脑上的小帮手没有反应，可能还没装。本机数据没有改动。")
        _write_status(status)
    elif status.get("state") == "running" and time.time() - status.get("updated_at", 0) > SILENT_SECONDS:
        status = _failed(status.get("id"), "同步中断了，没有收到结果。本机数据要么是原来的，要么已经整套换好，不会只换一半。")
    return _public(status)


def start():
    if current()["state"] == "running":
        raise AlreadyRunning
    path = _request_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    request = {"id": uuid.uuid4().hex, "requested_at": time.time()}
    try:
        # 只能新建、不能覆盖：连点两下只有一张条子。
        with path.open("x", encoding="utf-8") as note:
            note.write(json.dumps(request))
    except FileExistsError:
        raise AlreadyRunning from None
    return {"id": request["id"], "state": "running", "step": "正在叫醒电脑上的小帮手"}

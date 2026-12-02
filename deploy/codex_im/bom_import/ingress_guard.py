"""Accept only the WeCom bridge's main process in its own PID namespace."""
import json
import os
from pathlib import Path

from wire import UnixConnection, listen


def envelope(path, headers, raw):
    if path not in ("/submit", "/clarify"):
        raise ValueError("未知的导入操作。")
    return headers.get("Content-Type", ""), raw


def forward(path, incoming):
    content_type, raw = incoming
    conn = UnixConnection("/run/bom-private/import.sock", 1650)
    try:
        conn.request("POST", path, body=raw, headers={"Content-Type": content_type})
        response = conn.getresponse()
        data = json.loads(response.read(1024 * 1024))
        if response.status == 400:
            raise ValueError(data.get("error", "这份附件未通过导入校验。"))
        if response.status != 200:
            raise RuntimeError(data.get("error", "暂时无法处理导入。"))
        return data
    finally:
        conn.close()


if __name__ == "__main__":
    if Path("/proc/1/comm").read_text().strip() != "cc-connect":
        raise SystemExit("Private ingress requires the WeCom bridge as PID 1.")
    os.umask(0o007)
    listen("/run/haiqu-bom/ingress.sock", forward, expected_uid=10001, expected_pid=1, decode=envelope)

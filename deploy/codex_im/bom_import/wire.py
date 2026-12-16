"""Bounded HTTP on a private Unix socket. The kernel identifies each local caller."""
import http.client
import json
import os
import socket
import socketserver
import struct
from http.server import BaseHTTPRequestHandler
from pathlib import Path


class UnixConnection(http.client.HTTPConnection):
    def __init__(self, path, timeout):
        super().__init__("localhost", timeout=timeout)
        self.path = path

    def connect(self):
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.settimeout(self.timeout)
        self.sock.connect(self.path)


def post(socket_path, path, data, timeout=1250):
    conn = UnixConnection(socket_path, timeout)
    try:
        conn.request("POST", path, body=json.dumps(data).encode(), headers={"Content-Type": "application/json"})
        response = conn.getresponse()
        raw = response.read(8 * 1024 * 1024 + 1)
        if len(raw) > 8 * 1024 * 1024:
            raise ValueError("服务器 Codex 返回的数据超过大小上限。")
        result = json.loads(raw)
        if response.status != 200:
            raise RuntimeError(result.get("error") or "导入服务未完成。")
        return result
    finally:
        conn.close()


def open_socket(socket_path, handle, *, expected_uid, expected_pid=None, decode=None):
    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            pid, uid, _ = struct.unpack("3i", self.connection.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))
            if uid != expected_uid or (expected_pid is not None and pid != expected_pid):
                self.send_error(403)
                return
            try:
                size = int(self.headers.get("Content-Length", "-1"))
                if size < 0 or size > (81 if decode else 1) * 1024 * 1024:
                    raise ValueError("附件或请求超过大小上限。")
                raw = self.rfile.read(size)
                if len(raw) != size:
                    raise ValueError("收到的附件不完整。")
                data = decode(self.path, self.headers, raw) if decode else json.loads(raw)
                result, status = handle(self.path, data), 200
            except (ValueError, TimeoutError) as exc:
                result, status = {"error": str(exc)}, 400
            except RuntimeError as exc:
                result, status = {"error": str(exc)}, 503
            except Exception as exc:
                print("import worker error", type(exc).__name__, flush=True)
                result, status = {"error": "导入处理失败，已记录错误类型，可在私聊重试。"}, 500
            response = json.dumps(result, ensure_ascii=False).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(response)))
            self.end_headers()
            self.wfile.write(response)

        def log_message(self, *args):
            pass

    class Server(socketserver.ThreadingMixIn, socketserver.UnixStreamServer):
        daemon_threads = True
    path = Path(socket_path)
    if path.is_socket():
        path.unlink()
    server = Server(str(path), Handler)
    os.chmod(path, 0o660)
    return server


def listen(socket_path, handle, *, expected_uid, expected_pid=None, decode=None):
    with open_socket(socket_path, handle, expected_uid=expected_uid, expected_pid=expected_pid, decode=decode) as server:
        server.serve_forever()

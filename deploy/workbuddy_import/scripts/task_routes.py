"""WorkBuddy 生产任务的登录、会话与固定请求范围。打包为 scripts/task_session.py。"""
from contextlib import contextmanager
import getpass
from http.client import HTTPException
from http.cookiejar import Cookie, CookieJar
from http.cookies import SimpleCookie
import json
import mimetypes
import os
from pathlib import Path
import re
import secrets
import sys
import tempfile
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode, urlsplit
from urllib.request import build_opener, HTTPCookieProcessor, HTTPRedirectHandler, Request
import warnings


CLIENT_NAME = "WorkBuddy"
ORIGIN = "https://erp.cnhitree.com"
ME = "/api/auth/me/"
LOGIN = "/api/auth/login/"
TASKS = "/api/v1/production-tasks/"


class RefusedRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class ErpError(Exception):
    def __init__(self, message, status=0):
        super().__init__(message)
        self.status = status


def state_dir():
    if sys.platform == "win32":
        return Path(os.environ["LOCALAPPDATA"]) / "HaiquERP" / CLIENT_NAME
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "HaiquERP" / CLIENT_NAME
    return Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state") / "haiqu-erp" / CLIENT_NAME.lower()


@contextmanager
def private_state():
    directory = state_dir()
    directory.mkdir(parents=True, mode=0o700, exist_ok=True)
    if os.name == "posix":
        directory.chmod(0o700)
    # Different chats or a concurrent account binding share one session.
    fd = os.open(directory / "session.lock", os.O_RDWR | os.O_CREAT, 0o600)
    with os.fdopen(fd, "r+b") as lock:
        if os.name == "nt":
            import msvcrt
            if lock.seek(0, os.SEEK_END) == 0:
                lock.write(b"0")
                lock.flush()
            lock.seek(0)
            msvcrt.locking(lock.fileno(), msvcrt.LK_LOCK, 1)
        else:
            import fcntl
            fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
        yield directory / "session.json"


def save(path, user, jar):
    jar.clear_expired_cookies()
    cookies = []
    for cookie in jar:
        if cookie.name in ("csrftoken", "sessionid"):
            fields = vars(cookie).copy()
            fields["rest"] = fields.pop("_rest")
            cookies.append(fields)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".session-")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump({"user": user, "cookies": cookies}, f, ensure_ascii=False)
        os.replace(tmp, path)
    finally:
        Path(tmp).unlink(missing_ok=True)


def load(path, jar):
    if not path.is_file():
        raise ErpError("这台设备尚未绑定 ERP 账号，请先运行 bind。")
    obj = json.loads(path.read_text(encoding="utf-8"))
    for row in obj["cookies"]:
        jar.set_cookie(Cookie(**row))
    return obj["user"]


def request(opener, jar, method, path, body=None, content_type=None, version=None, etag=None):
    require_task_route(method, path)
    req = Request(ORIGIN + path, data=body, method=method, headers={"Accept": "application/json"})
    if method in ("POST", "PATCH"):
        jar.add_cookie_header(req)
        cookies = SimpleCookie()
        cookies.load(req.get_header("Cookie") or "")
        if "csrftoken" not in cookies:
            raise ErpError("未取得 ERP 的 CSRF 校验值。请重新绑定。")
        req.add_header("X-CSRFToken", cookies["csrftoken"].value)
        req.add_header("Origin", ORIGIN)
        req.add_header("Referer", ORIGIN + "/")
    for name, value in (("Content-Type", content_type), ("If-Match", etag), ("X-Identity-Version", version)):
        if value:
            if "\r" in value or "\n" in value:
                raise ErpError("请求头值无效。")
            req.add_header(name, value)
    try:
        response = opener.open(req, timeout=90)
    except HTTPError as err:
        response = err
    with response:
        status = response.getcode()
        if 300 <= status < 400:
            raise ErpError("ERP 返回重定向，已停止请求。", status)
        if response.headers.get_content_subtype() != "json":
            raise ErpError("ERP 未返回 JSON；若为写入请先查回单据。", status)
        try:
            result = json.load(response)
        except (UnicodeError, json.JSONDecodeError):
            raise ErpError("ERP 响应不完整；若为写入请先查回单据。", status) from None
        if not isinstance(result, dict):
            result = {"data": result}
        return {**result, "status": status, "etag": response.headers.get("ETag")}


def identity(reply, expected=None):
    raw = reply.get("user") or {}
    if reply["status"] != 200 or not reply.get("authenticated") or not raw.get("username"):
        raise ErpError("ERP 登录已失效或未获允许，请重新绑定。", reply["status"] if reply["status"] != 200 else 401)
    user = {k: raw[k] for k in ("id", "username", "display_name") if k in raw}
    if "id" not in user or (expected and (user["id"], user["username"]) != (expected["id"], expected["username"])):
        raise ErpError("ERP 当前身份和本机绑定不一致，请重新绑定。", 403)
    return user


def bind(opener, jar, args, state):
    name = args.username or input("ERP 用户名：").strip()
    if args.password_stdin:
        if sys.stdin.isatty():
            raise ErpError("交互登录请省略 --password-stdin，以隐藏密码。")
        password = sys.stdin.readline().rstrip("\r\n")
    else:
        with warnings.catch_warnings():
            warnings.simplefilter("error", getpass.GetPassWarning)
            try:
                password = getpass.getpass("ERP 密码：")
            except getpass.GetPassWarning:
                raise ErpError("当前终端无法隐藏密码，请在本机终端绑定。") from None
    if not name or not password:
        raise ErpError("需要提供 ERP 用户名和密码。")
    opened = request(opener, jar, "GET", ME)
    if opened["status"] != 200:
        raise ErpError("ERP 登录入口不可用。", opened["status"])
    login = request(opener, jar, "POST", LOGIN, json.dumps({"username": name, "password": password}).encode(), "application/json")
    if login["status"] != 200:
        raise ErpError("ERP 登录失败，请核对账号、密码和登录权限。", login["status"])
    user = identity(login)
    if name.casefold() != user["username"].casefold():
        raise ErpError("登录返回的 ERP 账号与所填账号不同。")
    identity(request(opener, jar, "GET", ME), user)
    save(state, user, jar)
    return {"status": 200, "etag": None, "data": user}


def multipart(fields, files):
    boundary = "workbuddy-" + secrets.token_hex(24)
    parts = []
    for key, value in fields.items():
        if not re.fullmatch(r"[a-zA-Z0-9_]+", key) or not isinstance(value, (str, bool)):
            raise ErpError("上传字段须为名称和文本或布尔值。")
        text = str(value).lower() if isinstance(value, bool) else value
        parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{key}"\r\n\r\n{text}\r\n'.encode())
    for field, path in files:
        if re.search(r'[\x00-\x1f"\\]', path.name) or not re.fullmatch(r"[\w.-]+", field):
            raise ErpError("附件文件名或字段名包含不支持的字符。")
        mime = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        parts.extend([f'--{boundary}\r\nContent-Disposition: form-data; name="{field}"; filename="{path.name}"\r\nContent-Type: {mime}\r\n\r\n'.encode(), path.read_bytes(), b"\r\n"])
    parts.append(f"--{boundary}--\r\n".encode())
    return b"".join(parts), "multipart/form-data; boundary=" + boundary


def require_task_route(method, path):
    url = urlsplit(path)
    if url.scheme or url.netloc or url.fragment or any(x in path for x in ("\r", "\n", "\t", "\\")):
        raise ErpError("无效的生产任务操作。")
    if method == "GET":
        if url.path in (ME, TASKS, TASKS + "options/", "/api/v1/products/"):
            return
        if not url.query and re.fullmatch(r"/api/v1/(?:production-tasks|product-catalog)/[0-9a-f-]{36}/", path):
            return
    if method == "POST" and path in (LOGIN, TASKS, TASKS + "reserve-contract-number/"):
        return
    raise ErpError("该操作不属于生产任务录入。")

#!/usr/bin/env python3
"""Direct HTTPS client for the Haiqu ERP production-task and BOM APIs."""
import argparse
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

CLIENT_NAME = "Accio"
ORIGIN = "https://erp.cnhitree.com"
ME = "/api/auth/me/"
LOGIN = "/api/auth/login/"
TASKS = "/api/v1/production-tasks/"
BOMS = "/api/v1/boms/"
UUID = r"[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}"
BOM_DETAIL = rf"{BOMS}{UUID}/"
RAW_DETAIL = rf"/api/v1/raw-materials/{UUID}/"
TASK_DETAIL = rf"{TASKS}{UUID}/"
PRODUCT_DETAIL = rf"/api/v1/product-catalog/{UUID}/"
PRODUCT_ADD_COLOR = rf"{PRODUCT_DETAIL}colors/"
COLOR_LIST = r"/api/v1/reference-data/(?:product|accessory|tube-coating)-colors/"
COLOR_DETAIL = rf"{COLOR_LIST}{UUID}/"
CATALOG_DETAIL = rf"/api/v1/material-catalog/{UUID}/"
CATALOG_ADD = rf"{CATALOG_DETAIL}(?:values|units)/"
PREVIEW = rf"{BOM_DETAIL}material-save-preview/"
CONFIRM_PRODUCT = rf"{BOM_DETAIL}confirm-product/"
READ = (
    r"/api/v1/(?:production-tasks|products|product-catalog|raw-materials|boms)/"
    rf"|/api/v1/(?:production-tasks|products|product-catalog|raw-materials|boms)/{UUID}/"
    r"|/api/v1/product-catalog/selection-options/|/api/v1/(?:products|raw-materials)/options/"
    rf"|{CATALOG_DETAIL}|/api/v1/material-catalog/(?:options/|public-options/)?|{BOMS}pipe-material-matches/"
    rf"|{TASKS}options/|{BOMS}(?:options|(?:pipe|hardware|plastic|fabric|packaging|semi-finished)-materials|editor-reference-options)/"
    rf"|{BOMS}(?:material-selection-options|(?:hardware|plastic|packaging|semi-finished)-material-groups)/"
    rf"|{COLOR_LIST}|{COLOR_DETAIL}"
)
WRITE = (
    rf"{TASKS}(?:reserve-contract-number/)?|{BOMS}(?:preview-import/)?|{PREVIEW}|{CONFIRM_PRODUCT}"
    rf"|{BOMS}(?:tube-calculation-preview|hardware-weight-preview|material-flow-preview)/"
    rf"|{CATALOG_ADD}|{PRODUCT_ADD_COLOR}|{COLOR_LIST}|/api/v1/(?:products|raw-materials|material-catalog)/"
)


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


def endpoint(method, raw):
    if not raw.startswith("/api/v1/") or any(c in raw for c in ("\\", "#", "\r", "\n", "\t")):
        raise ErpError("请使用海趣 ERP 的相对业务接口路径。")
    url = urlsplit(raw)
    valid = {"GET": READ, "PATCH": rf"{BOM_DETAIL}|{RAW_DETAIL}|{TASK_DETAIL}|{PRODUCT_DETAIL}|{COLOR_DETAIL}",
             "OPTIONS": BOM_DETAIL, "POST": WRITE}
    if not re.fullmatch(valid[method], url.path) or (method != "GET" and url.query):
        raise ErpError("该路径或请求方法不在本客户端支持的 ERP 接口范围内。")
    return url.path + ("?" + quote(url.query, safe="=&%+:,;/@") if url.query else "")


def request(opener, jar, method, path, body=None, content_type=None, version=None, etag=None):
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
    boundary = "accio-" + secrets.token_hex(24)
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


def request_body(args, path):
    if args.method not in ("POST", "PATCH"):
        if any((args.json_file, args.workbook, args.image, args.if_match)):
            raise ErpError("读取接口不接收请求数据、附件或版本标识。")
        return None, None
    obj = {}
    if args.json_file:
        raw = sys.stdin.buffer.read() if args.json_file == "-" else Path(args.json_file).read_bytes()
        obj = json.loads(raw.decode("utf-8-sig"))
        if not isinstance(obj, dict):
            raise ErpError("请求数据必须是 JSON 对象。")
    if obj.get("intent", "draft") != "draft" or "production_task_product_update" in obj:
        raise ErpError("导入只接收新任务和 BOM 草稿。")
    if path == BOMS and obj.get("creation_method") not in {"BLANK", "IMPORT"}:
        raise ErpError("创建 BOM 时须说明 BLANK 或 IMPORT。")
    if (args.method == "PATCH" or re.fullmatch(rf"{PREVIEW}|{CATALOG_ADD}|{PRODUCT_ADD_COLOR}", path)) and (not args.if_match or args.if_match.strip() == "*"):
        raise ErpError("请先读取对应档案或单据，使用最新响应的 ETag。")
    if re.fullmatch(CONFIRM_PRODUCT, path) and not re.fullmatch(r'"[!#-~]+"', args.if_match or ""):
        raise ErpError("保存产品核对需要读取本张 BOM 返回的完整 ETag，保留双引号。")
    upload = path == BOMS + "preview-import/" or (path == BOMS and obj.get("creation_method") == "IMPORT")
    if upload != bool(args.workbook) or (args.image and path != TASKS):
        raise ErpError("请在模板预览或导入时传 --workbook，在建生产任务时传 --image。")
    if upload:
        path = Path(args.workbook)
        if path.suffix.lower() not in (".xlsx", ".xls") or "workbook" in obj:
            raise ErpError("请用 --workbook 指定原始 Excel 文件。")
        return multipart(obj, [("workbook", path)])
    if args.image:
        return multipart({"payload": json.dumps(obj, ensure_ascii=False)}, [(field, Path(p)) for field, p in args.image])
    return json.dumps(obj, ensure_ascii=False).encode(), "application/json"


def bom_color(opener, jar, args, identity_version):
    name = args.name.strip()
    if not name:
        raise ErpError("请提供原表上的完整颜色名称。")
    attributes = {"color_name": name}
    for key, value in (("color_card", args.card), ("color_code", args.code)):
        if value is not None:
            if args.kind != "product":
                raise ErpError("喷塑色按名称识别，只有普通色卡使用色卡和色号。")
            attributes[key] = value.strip()
    catalog = "product-colors" if args.kind == "product" else "tube-coating-colors"
    base = f"/api/v1/reference-data/{catalog}/"
    matches = []
    page = 1
    while True:
        query = urlencode({"q": name, "include_archived": "true", "page_size": 100, "page": page})
        result = request(opener, jar, "GET", base + "?" + query)
        if result["status"] != 200:
            return result
        matches.extend(row for row in result["data"] if all(row[k] == v for k, v in attributes.items()))
        if page >= result["meta"]["total_pages"]:
            break
        page += 1
    active = [row for row in matches if row["status"] == "ACTIVE" and not row["archived_at"]]
    if len(active) == 1:
        return {"status": 200, "data": {"outcome": "found", "color": active[0]}}
    if matches:
        return {"status": 200, "data": {"outcome": "ambiguous" if active else "inactive",
                                        "candidates": active or matches}}
    if not args.create:
        return {"status": 200, "data": {"outcome": "missing"}}
    created = request(opener, jar, "POST", base, json.dumps(attributes).encode(), "application/json", identity_version)
    if created["status"] != 201:
        return created
    color_id = created["data"]["id"]
    checked = request(opener, jar, "GET", base + color_id + "/")
    if checked["status"] != 200:
        return {**checked, "created_id": color_id}
    row = checked["data"]
    if row["id"] != color_id or row["status"] != "ACTIVE" or any(row[k] != v for k, v in attributes.items()):
        return {"status": 409, "error": "色卡已新增，回读值与请求不一致；请核对该档案。", "created_id": color_id}
    return {"status": 201, "data": {"outcome": "created", "color": row}}


def execute(args):
    jar = CookieJar()
    opener = build_opener(RefusedRedirect(), HTTPCookieProcessor(jar))
    with private_state() as state:
        if args.command == "bind":
            return bind(opener, jar, args, state)
        expected = load(state, jar)
        me = request(opener, jar, "GET", ME)
        user = identity(me, expected)
        version = (me.get("account_switch") or {}).get("identity_version")
        if args.command == "whoami":
            result = {"status": 200, "etag": None, "data": user}
        elif args.command == "bom-color":
            result = bom_color(opener, jar, args, version)
        else:
            path = endpoint(args.method, args.path)
            body, mime = request_body(args, path)
            result = request(opener, jar, args.method, path, body, mime, version, args.if_match)
            if result["status"] == 200 and re.fullmatch(rf"/api/v1/product-catalog/{UUID}/", urlsplit(path).path):
                # ERP 使用这条目录记录的更新时间作为选品版本，保留接口返回的时间原文。
                detail = result["data"]
                detail.setdefault("catalog_version", detail["updated_at"])
        save(state, user, jar)
        return result


def main(argv=None):
    parser = argparse.ArgumentParser(description="海趣 ERP 接口")
    sub = parser.add_subparsers(dest="command", required=True)
    login = sub.add_parser("bind", help="绑定本机 ERP 登录")
    login.add_argument("--username")
    login.add_argument("--password-stdin", action="store_true")
    sub.add_parser("whoami", help="核实当前 ERP 身份")
    color = sub.add_parser("bom-color", help="按原名查找 BOM 普通色卡或喷塑颜色，需要新增时使用 --create")
    color.add_argument("kind", choices=("product", "spray"))
    color.add_argument("name", help="原表颜色全名")
    color.add_argument("--card", help="普通色卡对应的色卡名称")
    color.add_argument("--code", help="普通色卡对应的色号")
    color.add_argument("--create", action="store_true", help="没有精确匹配时按原名新增并回读")
    call = sub.add_parser("request", help="调用成品、原料档案、生产任务或 BOM 接口")
    call.add_argument("method", choices=("GET", "POST", "PATCH", "OPTIONS"))
    call.add_argument("path")
    call.add_argument("--json-file", help="UTF-8 JSON 文件，- 表示标准输入")
    call.add_argument("--workbook")
    call.add_argument("--image", nargs=2, action="append", metavar=("FIELD", "FILE"))
    call.add_argument("--if-match")
    args = parser.parse_args(argv)
    try:
        result = execute(args)
    except ErpError as exc:
        result = {"status": exc.status, "error": str(exc)}
    except (URLError, HTTPException, TimeoutError, ConnectionError, EOFError):
        result = {"status": 0, "error": "未收到完整 ERP 回执。请先按已知档案 ID、名称和规格或单据号查回，再决定是否继续。"}
    except (OSError, ValueError, KeyError, TypeError) as exc:
        result = {"status": 0, "error": "本地文件、输入或会话不可用：" + type(exc).__name__}
    print(json.dumps(result, ensure_ascii=False))
    return 0 if "error" not in result and 200 <= result.get("status", 0) < 300 else 1


if __name__ == "__main__":
    if not sys.stdout.isatty():
        sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main())

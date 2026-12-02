"""Pair the verified WeCom direct message with explicit consent in the owner's ERP browser."""
import base64
from datetime import datetime, timezone
from functools import cache
import hashlib
import hmac
import http.client
from http.cookies import CookieError, SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
import secrets
import socketserver
import stat
import sys
import tempfile
import threading
import time


ERP_HOST = "erp.cnhitree.com"
ORIGIN = "https://" + ERP_HOST
BASE = "/cc-connect/erp-owner/"
ME = "/api/auth/me/"
OWNER = "MigrAtioNtestidentity8f2194d1"
BINDINGS = "/api/v1/wecom/bindings/?search=" + OWNER
SCOPE = "启用本人私聊的服务器 Codex 工作会话"
STATE = Path("/var/lib/owner-grant/state.json")
SOCKET = Path("/run/grant/owner.sock")
IDENTITY = Path("/run/identity/owner.json")
HERE = Path(__file__).resolve().parent
SOURCE_ACTIONS = ("source_search", "source_read")
CHALLENGE_TTL = 600
IDENTITY_TTL = 120


class Failure(Exception):
    def __init__(self, status, code):
        super().__init__(code)
        self.status, self.code = status, code


def erp_get(path, cookie, version=""):
    if path not in (ME, BINDINGS):
        raise ValueError("Unknown identity endpoint")
    headers = {"Accept": "application/json", "Cookie": cookie}
    if version:
        headers["X-Identity-Version"] = version
    connection = http.client.HTTPSConnection(ERP_HOST, timeout=6)
    try:
        connection.request("GET", path, headers=headers)
        response = connection.getresponse()
        if response.status in (401, 403, 409, 428):
            raise Failure(403, "owner_required")
        if response.status != 200 or response.headers.get_content_type() != "application/json":
            raise Failure(503, "erp_unavailable")
        raw = response.read(2 * 1024 * 1024 + 1)
        if len(raw) > 2 * 1024 * 1024:
            raise Failure(503, "erp_unavailable")
        data = json.loads(raw)
        if not isinstance(data, dict):
            raise Failure(503, "erp_unavailable")
        return data
    except (OSError, http.client.HTTPException, ValueError) as exc:
        raise Failure(503, "erp_unavailable") from exc
    finally:
        connection.close()


def browser_identity(cookie):
    if not cookie:
        return False, None
    me = erp_get(ME, cookie)
    if me.get("authenticated") is not True:
        return False, None
    user = me.get("user")
    if not isinstance(user, dict) or user.get("is_superuser") is not True or user.get("waiting_for_role") is not False:
        return True, None
    employee = user.get("employee")
    if not isinstance(employee, dict) or employee.get("status") != "ACTIVE" or not employee.get("id"):
        return True, None
    switch = me.get("account_switch", {})
    if not isinstance(switch, dict) or ("account_switch" in me and
            (switch.get("active") is not False or switch.get("can_return") is not False)):
        return True, None
    listing = erp_get(BINDINGS, cookie, switch.get("identity_version", ""))
    rows = listing.get("data")
    if not isinstance(rows, list) or listing.get("count") != len(rows):
        # A partial search page cannot establish that the external UserID is unambiguous.
        return True, None
    matches = [row for row in rows if isinstance(row, dict) and row.get("user_id") == OWNER]
    if len(matches) != 1:
        return True, None
    row = matches[0]
    if (row.get("role_status") != "active" or row.get("employee_id") != employee["id"] or
            not user.get("username") or row.get("username") != user["username"] or type(user.get("id")) is not int):
        return True, None
    return True, {"user_id": user["id"], "employee_id": employee["id"], "username": user["username"]}


@cache
def installed_source_tool():
    # Isolated Python (-I) excludes the script directory. Only trust this installed sibling.
    import importlib.util
    spec = importlib.util.spec_from_file_location("owner_source", HERE / "owner_source.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.source_tool


def source_tool(action, args):
    return installed_source_tool()(action, args)


class Grants:
    def __init__(self, path, key, bot_id, clock=time.time, source=source_tool, identity_path=IDENTITY):
        if len(key) != 32 or not bot_id or any(char in bot_id for char in "\r\n"):
            raise ValueError("Invalid private pairing configuration")
        signature = hmac.new(key, f"wecom-owner-dm-v1\n{bot_id}\n{OWNER}".encode(), hashlib.sha256).hexdigest()
        self.session = f"wecom:owner-dm-v1-{signature}:{OWNER}".encode()
        self.peer = hashlib.sha256(self.session).hexdigest()
        self.path, self.clock, self.source = path, clock, source
        self.identity_path = identity_path
        self.lock = threading.Lock()

    def read(self):
        try:
            return json.loads(self.path.read_bytes())
        except FileNotFoundError:
            return {"pending": None, "grant": None}

    def save(self, state):
        tmp = tempfile.NamedTemporaryFile(dir=self.path.parent, delete=False)
        try:
            with tmp:
                tmp.write(json.dumps(state, separators=(",", ":")).encode())
                tmp.flush()
                os.fsync(tmp.fileno())
            os.replace(tmp.name, self.path)
            if os.name == "posix":
                directory = os.open(self.path.parent, os.O_RDONLY)
                try:
                    os.fsync(directory)
                finally:
                    os.close(directory)
        finally:
            Path(tmp.name).unlink(missing_ok=True)

    def current(self, state):
        record = state["grant"]
        return record if record and record["peer"] == self.peer else None

    def identity_check(self, record):
        if not record:
            return "unbound"
        try:
            with self.identity_path.open("rb") as handle:
                raw = handle.read(4097)
            if len(raw) > 4096:
                return "unavailable"
            snapshot = json.loads(raw)
        except (OSError, ValueError):
            return "unavailable"
        if not isinstance(snapshot, dict) or type(snapshot.get("checked_at")) is not int:
            return "unavailable"
        if not 0 <= int(self.clock()) - snapshot["checked_at"] < IDENTITY_TTL:
            return "stale"
        if snapshot.get("active") is not True:
            return "inactive"
        expected = record["identity"]
        if (snapshot.get("wecom_user_id") != OWNER or type(snapshot.get("user_id")) is not int
                or any(snapshot.get(key) != expected[key] for key in ("user_id", "username", "employee_id"))):
            return "mismatch"
        return "verified"

    def status(self, identity=None):
        with self.lock:
            record = self.current(self.read())
            bound = bool(record and (identity is None or record["identity"] == identity))
            check = self.identity_check(record if bound else None)
            active = check == "verified"
            return {"bound": bound, "authorized": active if identity is None else bound,
                    "identity_check": check, "expires_at": None, "scope_label": SCOPE,
                    "capabilities": list(SOURCE_ACTIONS) if active and (HERE / "owner_source.py").is_file() else []}

    def authorize(self, identity, challenge):
        if not isinstance(challenge, str) or not re.fullmatch(r"[A-Za-z0-9_-]{43}", challenge):
            raise Failure(409, "invalid_challenge")
        with self.lock:
            state = self.read()
            pending = state["pending"]
            if (not pending or pending["peer"] != self.peer or pending["until"] <= self.clock() or
                    not hmac.compare_digest(pending["digest"], hashlib.sha256(challenge.encode()).hexdigest())):
                raise Failure(409, "invalid_challenge")
            current = self.current(state)
            if current and current["identity"] != identity:
                raise Failure(403, "owner_required")
            self.save({"pending": None, "grant": {"peer": self.peer, "identity": identity, "at": int(self.clock())}})

    def revoke(self, identity):
        with self.lock:
            current = self.current(self.read())
            if current and current["identity"] != identity:
                raise Failure(403, "owner_required")
            self.save({"pending": None, "grant": None})

    def private(self, payload):
        key = payload.get("session_key")
        if (payload.get("project") != "haiqu-wecom" or not isinstance(key, str) or
                not hmac.compare_digest(key.encode(), self.session)):
            raise Failure(403, "owner_dm_required")
        action = payload.get("action")
        if action == "status":
            return self.status()
        with self.lock:
            state = self.read()
            if action == "begin":
                challenge = secrets.token_urlsafe(32)
                until = int(self.clock()) + CHALLENGE_TTL
                state["pending"] = {"peer": self.peer, "digest": hashlib.sha256(challenge.encode()).hexdigest(), "until": until}
                self.save(state)
                return {"url": ORIGIN + BASE + "#" + challenge,
                        "expires_at": datetime.fromtimestamp(until, timezone.utc).isoformat()}
            if action not in SOURCE_ACTIONS:
                raise Failure(400, "unknown_action")
            current = self.current(state)
            if not current:
                raise Failure(403, "grant_required")
            if self.identity_check(current) != "verified":
                raise Failure(403, "owner_identity_unverified")
            args = payload.get("arguments")
            if not isinstance(args, dict):
                raise Failure(400, "invalid_arguments")
            try:
                return self.source(action, args)
            except ValueError as exc:
                raise Failure(400, "invalid_arguments") from exc
            except (OSError, ImportError) as exc:
                raise Failure(503, "source_unavailable") from exc


def browser_cookies(raw):
    cookies = SimpleCookie()
    try:
        cookies.load(raw)
    except CookieError:
        raise Failure(400, "invalid_cookie") from None
    selected = [cookies[name].OutputString() for name in ("sessionid", "sessionid_admin_return_auth", "csrftoken") if name in cookies]
    return ("; ".join(selected) if "sessionid" in cookies else "",
            cookies["csrftoken"].value if "csrftoken" in cookies else "")


def html_page():
    html = (HERE / "index.html").read_text(encoding="utf-8")
    policy = ["default-src 'none'", "connect-src 'self'", "base-uri 'none'", "frame-ancestors 'none'", "form-action 'none'"]
    for tag in ("script", "style"):
        contents = re.findall(f"<{tag}>(.*?)</{tag}>", html, re.S)
        hashes = ["'sha256-" + base64.b64encode(hashlib.sha256(block.encode()).digest()).decode() + "'" for block in contents]
        policy.append(f"{tag}-src " + (" ".join(hashes) or "'none'"))
    return html, "; ".join(policy)


class RequestHandler(BaseHTTPRequestHandler):
    server_version = "owner-grant"
    sys_version = ""

    def setup(self):
        super().setup()
        self.connection.settimeout(10)

    def log_message(self, *args):
        # Paths and request bodies can contain accidentally pasted challenges or credentials.
        pass

    def reply(self, status, value, policy=None):
        body = value.encode() if policy else json.dumps(value, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", ("text/html" if policy else "application/json") + "; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", policy or "default-src 'none'; frame-ancestors 'none'")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def json_body(self):
        if self.headers.get_content_type() != "application/json":
            raise Failure(415, "json_required")
        size = self.headers.get("Content-Length", "")
        if (self.headers.get("Transfer-Encoding") or not re.fullmatch(r"[0-9]{1,5}", size) or
                int(size) > 8192 or len(self.headers.get_all("Content-Length", [])) != 1):
            raise Failure(400, "invalid_request")
        try:
            data = json.loads(self.rfile.read(int(size)))
        except (ValueError, RecursionError):
            raise Failure(400, "invalid_request") from None
        if not isinstance(data, dict):
            raise Failure(400, "invalid_request")
        return data

    def handle_api(self):
        service = self.server.grants
        if self.server.private:
            if self.path != "/private" or self.command != "POST":
                raise Failure(404, "not_found")
            return service.private(self.json_body())
        routes = {"GET": {BASE + "api/state"}, "POST": {BASE + "api/authorize", BASE + "api/revoke"}}
        if self.path not in routes.get(self.command, set()):
            raise Failure(404, "not_found")
        cookie, csrf = browser_cookies(self.headers.get("Cookie", ""))
        if self.command == "POST":
            if (self.headers.get_all("Origin") != [ORIGIN] or not re.fullmatch("[a-zA-Z0-9]{32}", csrf) or
                    self.headers.get_all("X-CSRFToken") != [csrf]):
                raise Failure(403, "csrf_failed")
            payload = self.json_body()
        authenticated, identity = browser_identity(cookie)
        if self.command == "POST":
            if not authenticated:
                raise Failure(401, "login_required")
            if not identity:
                raise Failure(403, "owner_required")
            if self.path.endswith("/authorize") and set(payload) == {"challenge"}:
                service.authorize(identity, payload["challenge"])
            elif self.path.endswith("/revoke") and not payload:
                service.revoke(identity)
            else:
                raise Failure(400, "invalid_request")
        status = (service.status(identity) if identity else
                  {"bound": False, "authorized": False, "identity_check": "unbound",
                   "expires_at": None, "scope_label": SCOPE, "capabilities": []})
        return {**status, "authenticated": authenticated, "is_owner": bool(identity), "login_url": "/login"}

    def dispatch(self):
        try:
            if not self.server.private and self.command == "GET" and self.path == BASE:
                html, policy = html_page()
                return self.reply(200, html, policy)
            data = self.handle_api()
        except Failure as exc:
            return self.reply(exc.status, {"error": exc.code})
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
            print("Owner grant request failed:", type(exc).__name__, file=sys.stderr, flush=True)
            return self.reply(503, {"error": "service_unavailable"})
        self.reply(200, data)

    do_GET = do_POST = dispatch


def serve():
    import fcntl

    os.umask(0o077)
    STATE.parent.mkdir(parents=True, exist_ok=True)
    SOCKET.parent.mkdir(parents=True, exist_ok=True)
    grants = Grants(STATE, Path("/run/keys/owner.key").read_bytes(),
                    Path("/run/keys/bot.id").read_text(encoding="utf-8").strip())
    with (STATE.parent / "service.lock").open("a") as lock:
        # Keep the process lock on a stable inode across atomic state-file replacements.
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        if SOCKET.is_socket():
            SOCKET.unlink()
        bind = os.environ.get("OWNER_HTTP_BIND", "127.0.0.1")
        with ThreadingHTTPServer((bind, 9180), RequestHandler) as public, socketserver.ThreadingUnixStreamServer(
            str(SOCKET), RequestHandler
        ) as private:
            public.grants = private.grants = grants
            public.private, private.private = False, True
            os.chmod(SOCKET, stat.S_IRUSR | stat.S_IWUSR | stat.S_IRGRP | stat.S_IWGRP)
            thread = threading.Thread(target=private.serve_forever, daemon=True)
            thread.start()
            try:
                public.serve_forever()
            finally:
                private.shutdown()
                thread.join()
                SOCKET.unlink(missing_ok=True)


if __name__ == "__main__":
    serve()

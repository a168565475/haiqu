"""Practice WSGI gateway. Each fork binds the ORM to one learner database."""
import hashlib
import json
import mimetypes
import os
import re
import socket
import sys
from http.cookies import SimpleCookie
from pathlib import Path
from socketserver import ForkingMixIn
from wsgiref.simple_server import WSGIRequestHandler, WSGIServer, make_server

from django.core import signing

PORTS = range(18771,18777)
ROOT = Path("/run/training-campaign")
ASSETS = Path("/opt/training-ui")
ENTRY_HTML = br'''<!doctype html><html lang="zh-CN"><meta charset="utf-8"><p role="status">&#27491;&#22312;&#25171;&#24320; ERP...</p>
<script>(async()=>{const t=new URLSearchParams(location.hash.slice(1)).get('ticket');history.replaceState(null,'',location.pathname);
try{const r=await fetch('/__training__/join',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({ticket:t})});
if(!r.ok)throw Error();const d=await r.json();location.replace(d.path)}catch{document.querySelector('p').textContent='\u672c\u6b21\u5165\u53e3\u5df2\u5931\u6548\uff0c\u8bf7\u8fd4\u56de ERP \u91cd\u65b0\u6253\u5f00\u3002'}})()</script></html>'''


class Server(ForkingMixIn, WSGIServer):
    max_children = 28
    request_queue_size = 60


class Handler(WSGIRequestHandler):
    def log_message(self, fmt, *args):
        pass  # never log access grants or ERP query terms


def serve(environ, start):
    port = int(os.environ["HQ_TRAINING_PORT"])
    path = environ["PATH_INFO"]
    def reply(code, content=b"", kind="text/plain", headers=()):
        start(code, [("Content-Type",kind),("Cache-Control","no-store"),("Referrer-Policy","no-referrer"),*headers])
        return [content]
    host = environ.get("HTTP_HOST","")
    public = os.environ.get("HQ_TRAINING_PUBLIC_ORIGIN")
    if public:
        if host != "training.erp.cnhitree.com" or environ.get("HTTP_X_FORWARDED_PROTO") != "https":
            return reply("400 Bad Request")
        parents = "frame-ancestors https://erp.cnhitree.com"
    else:
        if host not in {f"localhost:{port}", f"127.0.0.1:{port}", f"[::1]:{port}"}:
            return reply("400 Bad Request")
        parents = "frame-ancestors http://localhost:8080 http://127.0.0.1:8080"
    if path == "/__training__/enter" and environ["REQUEST_METHOD"] == "GET":
        return reply("200 OK",ENTRY_HTML,"text/html; charset=utf-8",[("Content-Security-Policy",parents+"; default-src 'none'; script-src 'unsafe-inline'; connect-src 'self'")])
    # Bundled JS/CSS can be served immediately without touching any ORM or session.
    if path in {"/__training__/coach.js", "/__training__/coach.css"}:
        asset = Path(__file__).parent / "native_guide" / path.rsplit("/", 1)[1]
        return reply("200 OK", asset.read_bytes(), "text/css" if asset.suffix == ".css" else "text/javascript")
    if path.startswith(("/assets/","/m/assets/")):
        from wsgiref.util import FileWrapper
        mobile = path.startswith("/m/")
        root = ASSETS / ("mobile" if mobile else "desktop")
        asset = (root / path.removeprefix("/m").lstrip("/")).resolve()
        if not asset.is_relative_to(root) or not asset.is_file():
            return reply("404 Not Found")
        start("200 OK",[("Content-Type",mimetypes.guess_type(asset)[0] or "application/octet-stream"),("Content-Length",str(asset.stat().st_size))])
        return FileWrapper(asset.open("rb"))
    try:
        key = (ROOT/"native-launch.key").read_text().strip()
        cookie_name = "hq_training_seat_" + str(port)
        cookies = SimpleCookie()
        cookies.load(environ.get("HTTP_COOKIE",""))
        joining = path == "/__training__/join" and environ["REQUEST_METHOD"]=="POST"
        if joining:
            if public and environ.get("HTTP_ORIGIN") != public:
                return reply("403 Forbidden")
            if int(environ.get("CONTENT_LENGTH") or 0) not in range(1,10000):
                return reply("400 Bad Request")
            from io import BytesIO
            body = environ["wsgi.input"].read(int(environ["CONTENT_LENGTH"]))
            ticket = json.loads(body)["ticket"]
            environ["wsgi.input"] = BytesIO(body)
            grant = signing.loads(ticket,key=key,salt="workshop-native-entry",fallback_keys=[],max_age=120)
        else:
            grant = signing.loads(cookies[cookie_name].value,key=key,salt="workshop-native-seat",fallback_keys=[],max_age=43200)
        if grant["port"] != port or not re.fullmatch(r"haiqu_training_26170_[a-z0-9_]+",grant["database"]) or grant["database"].endswith("_base"):
            raise ValueError()
        # Revocation on deleting/recreating the private campaign applies even to an open tab.
        member = json.loads((ROOT/"campaign.json").read_text())["members"][grant["member"]]
        if member["training"]["workshop"] != grant["workshop"] or member["training"]["taskNumber"] != grant["taskNumber"]:
            raise ValueError()
    except (KeyError, ValueError, TypeError, signing.BadSignature, FileNotFoundError):
        return reply("403 Forbidden","请从 ERP 重新进入练习。".encode(),"text/plain; charset=utf-8")
    os.environ["POSTGRES_DB"] = grant["database"]
    os.environ["DJANGO_SETTINGS_MODULE"] = "config.workshop_training_settings"
    os.environ["DJANGO_SECRET_KEY"] = hashlib.sha256((key+grant["database"]).encode()).hexdigest()
    from django.db import connections
    connections.databases["default"]["NAME"] = grant["database"]
    connections["default"].settings_dict["NAME"] = grant["database"]
    from django.conf import settings
    settings.SECRET_KEY = os.environ["DJANGO_SECRET_KEY"]
    settings.MEDIA_ROOT = Path("/tmp/native-training") / grant["database"] / "media"
    settings.BOM_NESTING_ROOT = settings.MEDIA_ROOT.parent / "nesting"
    def secured(status, headers, exc_info=None):
        headers = [(k,v) for k,v in headers if k.lower() not in {"x-frame-options","content-security-policy"}]
        headers.extend([("Cache-Control","no-store"),("Referrer-Policy","no-referrer"),("Permissions-Policy","geolocation=(), camera=(), microphone=()"),
                        ("Content-Security-Policy", parents+"; default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; connect-src 'self'; img-src 'self' data: blob:; font-src 'self' data:; form-action 'self'; object-src 'none'; base-uri 'self'")])
        if joining and status.startswith("200"):
            seat = signing.dumps(grant,key=key,salt="workshop-native-seat")
            secure = "; Secure" if public else ""
            headers.append(("Set-Cookie", f"{cookie_name}={seat}; Path=/; HttpOnly; SameSite=Lax; Max-Age=43200{secure}"))
        return start(status,headers,exc_info)
    return application(environ,secured)


if __name__ == "__main__":
    db_host = os.environ["POSTGRES_HOST"]
    if os.getenv("HQ_TRAINING_PUBLIC_ORIGIN") and db_host != "workshop-training-postgres":
        raise RuntimeError("Online training must use the isolated practice PostgreSQL service.")
    db_ips = {row[4][0] for row in socket.getaddrinfo(db_host,5432)}
    def restrict_service_connections(event,args):
        if event == "socket.getaddrinfo" and args[0] not in {db_host, "localhost", *db_ips}:
            raise PermissionError("Training may contact only its database.")
        if event == "socket.connect":
            address = args[1]
            if not isinstance(address,tuple) or address[0] not in {db_host,*db_ips} or address[1] != 5432:
                raise PermissionError("Training may contact only its database.")
    sys.addaudithook(restrict_service_connections)
    # Import URL modules and build the routing tree once. All seats share the same code.
    os.environ["HQ_TRAINING_PORT"] = str(PORTS.start)
    os.environ["POSTGRES_DB"] = "haiqu_training_26170_unbound"
    os.environ["DJANGO_SETTINGS_MODULE"] = "config.workshop_training_settings"
    from django.conf import settings
    from django.core.wsgi import get_wsgi_application
    from django.db import connections
    from django.urls import resolve
    application = get_wsgi_application()
    resolve("/api/auth/me/")
    mimetypes.init()
    connections.close_all()
    children = []
    ports = (PORTS.start,) if os.environ.get("HQ_TRAINING_PUBLIC_ORIGIN") else PORTS
    for port in ports:
        child = os.fork()
        if child:
            children.append(child)
            continue
        os.environ["HQ_TRAINING_PORT"]=str(port)
        settings.SESSION_COOKIE_NAME = f"hq_training_session_{port}"
        settings.CSRF_COOKIE_NAME = f"hq_training_csrf_{port}"
        with make_server("0.0.0.0",port,serve,server_class=Server,handler_class=Handler) as httpd:
            httpd.serve_forever()
        os._exit(0)
    os.wait()

"""WorkBuddy 专属技能：首次在本机配对，只调用固定的 BOM 导入工具。"""
import hashlib
import http.client
import json
import os
from pathlib import Path
import re
import secrets
import stat
import sys
from tempfile import mkstemp

if __package__:
    from . import upload
else:
    import upload


INVITE_FILE = Path(__file__).resolve().parents[1] / "pairing.json"
TOOLS = frozenset({
    "read_workbook", "get_task_context", "search_catalog", "submit_extraction",
    "list_catalog_batch", "apply_catalog_batch", "propose_attribute_alias", "confirm_attribute_alias",
    "create_material_entry", "build_import_plan", "check_import_plan", "save_bom_draft", "readback_diff",
})
TOKEN = re.compile(r"[a-zA-Z0-9_-]{64}")
LOGIN_ERROR = "未能接通个人 BOM 导入，请核对试点权限或联系管理员重发本人专属包。"
BAD_REPLY = "未收到有效的 ERP 回执。如已提交草稿，请用原保存键回读，不要重建。"


class BuddyError(Exception):
    pass


def http_connection():
    return http.client.HTTPSConnection(upload.HOST, timeout=120)


def invitation():
    try:
        data = json.loads(INVITE_FILE.read_text(encoding="utf-8"))
        if (set(data) == {"version", "invitation"} and type(data["version"]) is int and data["version"] == 1
                and TOKEN.fullmatch(data["invitation"])):
            return data["invitation"]
    except (OSError, TypeError, ValueError):
        pass
    raise BuddyError("缺少有效邀请，请用管理员私发给本人的 WorkBuddy 专属包。")


def protect(data, *, decrypt=False):
    """Windows 用当前用户的 DPAPI，其他平台由私有目录和 0600 文件保护。"""
    if os.name != "nt":
        return data
    import ctypes

    class Blob(ctypes.Structure):
        _fields_ = [("size", ctypes.c_ulong), ("data", ctypes.c_void_p)]

    source = ctypes.create_string_buffer(data)
    src = Blob(len(data), ctypes.addressof(source))
    dest = Blob()
    crypt = ctypes.windll.crypt32
    func = crypt.CryptUnprotectData if decrypt else crypt.CryptProtectData
    if not func(ctypes.byref(src), None, None, None, None, 1, ctypes.byref(dest)):
        raise BuddyError("无法使用当前 Windows 用户的本机连接，请联系管理员。")
    try:
        return ctypes.string_at(dest.data, dest.size)
    finally:
        ctypes.windll.kernel32.LocalFree(ctypes.c_void_p(dest.data))


def device_key(code):
    # 按邀请隔离，绝不猜用其他员工的凭据。先持久化再配对，断网后仍能探测已成功的绑定。
    folder = Path.home() / ".workbuddy" / "haiqu-bom"
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    path = folder / (hashlib.sha256(("device:" + code).encode()).hexdigest() + ".key")
    if not path.exists():
        secret = secrets.token_urlsafe(48)
        fd, tmp = mkstemp(dir=folder)
        try:
            with os.fdopen(fd, "wb") as out:
                out.write(protect(secret.encode()))
                out.flush()
                os.fsync(out.fileno())
            # 原子发布，首次并发时只使用获胜一方的完整密钥。
            os.link(tmp, path)
            return secret, True
        except FileExistsError:
            pass
        finally:
            os.unlink(tmp)
    info = path.lstat()
    if (not stat.S_ISREG(info.st_mode) or info.st_size > 8192
            or (os.name != "nt" and (info.st_uid != os.getuid() or info.st_mode & 0o077))):
        raise BuddyError("本机 BOM 连接文件权限异常，请联系管理员。")
    secret = protect(path.read_bytes(), decrypt=True).decode("ascii")
    if not TOKEN.fullmatch(secret):
        raise BuddyError("本机 BOM 连接文件不完整，请联系管理员。")
    return secret, False


def post(body, secret=None):
    headers = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream"}
    path = upload.ENDPOINT
    if secret:
        headers.update({"Authorization": "Bearer " + secret, "MCP-Protocol-Version": "2025-11-25"})
    else:
        path += "/pair"
    client = http_connection()
    try:
        client.request("POST", path, json.dumps(body, ensure_ascii=False, allow_nan=False).encode(), headers)
        response = client.getresponse()
        if response.status != 200:
            # 不跟随重定向，不将代理或错误页中的正文带入对话。
            return response.status, None
        return 200, json.loads(response.read(32 * 1024 * 1024))
    finally:
        client.close()


def rpc(secret, method, **params):
    status, reply = post({"jsonrpc": "2.0", "id": 1, "method": method, "params": params}, secret)
    if status == 401 and method == "ping":
        return None
    if status in (401, 403):
        raise BuddyError(LOGIN_ERROR)
    if (status != 200 or not isinstance(reply, dict) or reply.get("jsonrpc") != "2.0"
            or reply.get("id") != 1 or "error" in reply or not isinstance(reply.get("result"), dict)):
        raise BuddyError(BAD_REPLY)
    return reply["result"]


def paired_key(code):
    secret, fresh = device_key(code)
    if not fresh and rpc(secret, "ping") is not None:
        return secret
    digest = hashlib.sha256(("bom_import:" + secret).encode()).hexdigest()
    status, reply = post({"invitation": code, "device_digest": digest})
    # 并发时另一进程可能已先兑换同一个摘要。只有本机密钥实际可用才算接通。
    if ((status == 200 and reply != {"paired": True}) or status not in (200, 400, 401, 403, 409)
            or rpc(secret, "ping") is None):
        raise BuddyError(LOGIN_ERROR)
    return secret


def run(argv):
    if len(argv) == 2 and argv[0] == "upload":
        def connect():
            key = paired_key(invitation())
            return http_connection(), "Bearer " + key
        return upload.upload(Path(argv[1]), open_connection=connect), False

    if len(argv) == 2 and argv[0] == "call" and argv[1] in TOOLS:
        try:
            raw = sys.stdin.buffer.read(8 * 1024 * 1024 + 1)
            if len(raw) > 8 * 1024 * 1024:
                raise ValueError
            args = json.loads(raw.decode("utf-8-sig"))
            if not isinstance(args, dict):
                raise ValueError
        except ValueError:
            raise BuddyError("请从标准输入传入该工具的 UTF-8 JSON 参数对象。") from None
    elif argv not in (["check"], ["tools"]):
        raise BuddyError("只支持 check、upload 用料表路径、tools 或 call 已开放的 BOM 工具名。")

    code = invitation()
    secret = paired_key(code)
    if argv[0] == "check":
        return {"paired": True}, False
    if argv[0] == "tools":
        specs = rpc(secret, "tools/list").get("tools")
        if not isinstance(specs, list):
            raise BuddyError(BAD_REPLY)
        payload = {"tools": [spec for spec in specs if isinstance(spec, dict) and spec.get("name") in TOOLS]}
        failed = False
    else:
        result = rpc(secret, "tools/call", name=argv[1], arguments=args)
        payload, failed = result.get("structuredContent"), result.get("isError")
        if not isinstance(payload, dict) or type(failed) is not bool:
            raise BuddyError(BAD_REPLY)
    encoded = json.dumps(payload)
    if secret in encoded or code in encoded:
        raise BuddyError(BAD_REPLY)
    return payload, failed


def main():
    try:
        result, failed = run(sys.argv[1:])
        print(json.dumps(result, ensure_ascii=False, allow_nan=False))
        return int(failed)
    except (BuddyError, upload.UploadError) as exc:
        print(str(exc), file=sys.stderr)
    except (OSError, ValueError, TypeError, OverflowError, RecursionError, http.client.HTTPException):
        print(BAD_REPLY, file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    sys.exit(main())

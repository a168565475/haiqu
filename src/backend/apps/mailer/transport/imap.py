"""IMAP 收信（M4）：只读打开收件箱（EXAMINE），用 BODY.PEEK 取信，不删除、不标已读、不改任何标记。"""
import imaplib
import re
import socket
import ssl
from datetime import date, datetime

from .base import FetchError, FetchResult, ImapEndpoint, InboundRaw

TIMEOUT = 30
UID_RE = re.compile(rb"UID (\d+)")
DATE_RE = re.compile(rb'INTERNALDATE "([^"]+)"')


def _connect(endpoint: ImapEndpoint) -> imaplib.IMAP4:
    if endpoint.security == "SSL":
        return imaplib.IMAP4_SSL(endpoint.host, endpoint.port, ssl_context=ssl.create_default_context(), timeout=TIMEOUT)
    conn = imaplib.IMAP4(endpoint.host, endpoint.port, timeout=TIMEOUT)
    if endpoint.security == "STARTTLS":
        conn.starttls(ssl_context=ssl.create_default_context())
    return conn


CLIENT_ID = '("name" "hitree-outreach" "version" "1.0" "vendor" "hitree")'
imaplib.Commands.setdefault("ID", ("NONAUTH", "AUTH", "SELECTED"))


def send_client_id(conn: imaplib.IMAP4) -> None:
    """登录后报客户端标识（RFC 2971）。网易 163 / 126 不报就拒绝打开收件箱（报「Unsafe Login」）；
    服务器不支持或报错都忽略，不影响其他邮箱。"""
    if "ID" not in getattr(conn, "capabilities", ()):
        return
    try:
        conn._simple_command("ID", CLIENT_ID)
    except (imaplib.IMAP4.error, OSError):
        pass


def _check(typ, data, code, message):
    if typ != "OK":
        detail = b" ".join(item for item in data if isinstance(item, bytes)).decode("utf-8", "replace")[:300]
        raise FetchError(code, f"{message}：{detail}")


class ImapMailFetcher:
    def fetch(self, endpoint: ImapEndpoint, *, uidvalidity: str, last_uid: str, since: date, limit: int = 50) -> FetchResult:
        try:
            conn = _connect(endpoint)
        except ssl.SSLError as exc:
            raise FetchError("TLS_FAILED", f"加密连接失败：{exc}") from exc
        except (OSError, socket.timeout, imaplib.IMAP4.error) as exc:
            raise FetchError("CONNECTION_FAILED", f"连不上 {endpoint.host}:{endpoint.port}：{exc}") from exc
        try:
            try:
                conn.login(endpoint.username, endpoint.password)
            except imaplib.IMAP4.error as exc:
                raise FetchError("AUTH_FAILED", "用户名或密码（授权码）不对，或邮箱没开 IMAP。") from exc
            send_client_id(conn)
            typ, data = conn.select("INBOX", readonly=True)
            _check(typ, data, "SELECT_FAILED", "打不开收件箱")
            current_validity = (conn.response("UIDVALIDITY")[1] or [b""])[0]
            current_validity = current_validity.decode() if isinstance(current_validity, bytes) else str(current_validity or "")
            fresh = not last_uid or current_validity != uidvalidity
            if fresh:
                typ, data = conn.uid("SEARCH", "SINCE", since.strftime("%d-%b-%Y"))
            else:
                typ, data = conn.uid("SEARCH", "UID", f"{int(last_uid) + 1}:*")
            _check(typ, data, "SEARCH_FAILED", "查找新邮件失败")
            uids = sorted(int(item) for item in (data[0] or b"").split())
            if not fresh:
                uids = [uid for uid in uids if uid > int(last_uid)]  # 「n:*」至少会返回最后一封，即使它更旧
            batch = uids[:limit]
            messages = []
            for uid in batch:
                typ, data = conn.uid("FETCH", str(uid), "(UID INTERNALDATE BODY.PEEK[])")
                _check(typ, data, "FETCH_FAILED", f"读取第 {uid} 封失败")
                for item in data:
                    if isinstance(item, tuple) and len(item) == 2:
                        received = None
                        match = DATE_RE.search(item[0])
                        if match:
                            try:
                                received = datetime.strptime(match.group(1).decode(), "%d-%b-%Y %H:%M:%S %z")
                            except ValueError:
                                received = None
                        messages.append(InboundRaw(uid=str(uid), raw_bytes=item[1], received_at=received))
            highest = str(batch[-1]) if batch else ("" if fresh and not uids else last_uid)
            if fresh and not batch:
                # 新邮箱、最近几天没信：记下当前最大编号，以后只读更新的
                typ, data = conn.uid("SEARCH", "ALL")
                existing = sorted(int(item) for item in (data[0] or b"").split()) if typ == "OK" else []
                highest = str(existing[-1]) if existing else "0"
            return FetchResult(uidvalidity=current_validity, messages=messages, last_uid=highest,
                               has_more=len(uids) > len(batch))
        except (OSError, socket.timeout) as exc:
            raise FetchError("CONNECTION_FAILED", f"读信时连接中断：{exc}") from exc
        except imaplib.IMAP4.error as exc:
            raise FetchError("IMAP_ERROR", str(exc)[:300]) from exc
        finally:
            try:
                conn.logout()
            except Exception:  # noqa: BLE001 - 退出失败不影响结果
                pass

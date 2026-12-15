"""XFindly 找关键人：ERP 作为 MCP 客户端调用 XFindly（远程 MCP + 标准 OAuth）。

- 授权：管理员在「全球猎手 → 渠道 → XFindly 找关键人」点「连接 XFindly 账号」。ERP 先在 XFindly 动态注册自己
  （一次，client_id 存在渠道上），再跳到 XFindly 登录同意，回调到 ERP 换到 access / refresh token，加密存在账号上。
  之后服务器自己续期。可以连多个账号；指定给业务员的账号他优先用，没指定的公用。
- 查询：按官网域名一次拿联系人、深挖资料（展会记录）、海关进口摘要和主要供应商。同一个域名在 XFindly 只扣 1 家额度。
  账号额度用完或授权失效就换下一个；都不行这次查询失败。
- XFindly 的数据有错配（公司名认错、海关串了同名公司），展会和海关写进客户资料时带上它匹配到的公司名，方便核对。
"""
import base64
import hashlib
import json
import logging
import secrets
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import asdict
from datetime import datetime, timedelta

from django.conf import settings
from django.db import transaction
from django.utils import timezone
from django.utils.crypto import constant_time_compare
from django.views.decorators.debug import sensitive_variables

from apps.mailer.credentials import CredentialError, decrypt_password, encrypt_password

from .emailcheck import GENERIC_LOCAL_PARTS
from .models import EmailStatus, Evidence, EvidenceSource, LeadCompany, SearchChannel, XfindlyAccount
from .net import DIRECT
from .normalization import normalize_email

logger = logging.getLogger(__name__)

CHANNEL_CODE = "xfindly_mcp"
MCP_URL = "https://api.51wheatsearch.com/v3/mcp/xfindly"
METADATA_URL = "https://api.51wheatsearch.com/.well-known/oauth-authorization-server/v3/mcp/xfindly"
CALLBACK_PATH = "/api/v1/outreach/xfindly/callback/"
# 不要 crm:write：ERP 不往 XFindly 的线索池写东西
SCOPES = "companies:read contacts:read company:deepdive trade:read account:read"
PROTOCOL_VERSION = "2025-06-18"
TIMEOUT = 60
CONNECT_TTL = timedelta(minutes=15)
SESSION_KEY = "xfindly_oauth"
MAX_PEOPLE = 30
MAX_EXHIBITIONS = 20
MAX_SUPPLIERS = 10
EMAIL_STATUS = {"green": EmailStatus.VALID, "yellow": EmailStatus.RISKY, "gray": EmailStatus.INVALID}
EVIDENCE_FAIRS = "[XFindly 展会记录]"
EVIDENCE_CUSTOMS = "[XFindly 海关进口]"


class XfindlyError(Exception):
    """code：AUTH（要重新授权）、QUOTA（额度用完）、NOT_FOUND（没这家的数据）、NO_ACCOUNT、DENIED、BAD_STATE、
    UNREACHABLE、RATE_LIMIT、BAD_RESPONSE。"""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


# ── HTTP ──

def http_request(method: str, url: str, *, body: bytes | None = None, headers: dict | None = None) -> tuple[int, dict, bytes]:
    """发一个请求，返回 (状态码, 小写的响应头, 内容)。直连，不走获客代理。网络不通抛 XfindlyError。"""
    request = urllib.request.Request(url, data=body, method=method, headers={"User-Agent": "HitreeOutreach/1.0", **(headers or {})})
    try:
        with DIRECT.open(request, timeout=TIMEOUT) as response:
            return response.status, {k.lower(): v for k, v in response.headers.items()}, response.read(5_000_000)
    except urllib.error.HTTPError as exc:
        return exc.code, {k.lower(): v for k, v in (exc.headers or {}).items()}, exc.read(200_000)
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise XfindlyError("UNREACHABLE", f"连不上 XFindly：{getattr(exc, 'reason', exc)}"[:200]) from None


def _json(raw: bytes) -> dict:
    try:
        data = json.loads(raw.decode("utf-8") or "{}")
    except (UnicodeDecodeError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _post_form(http, url: str, fields: dict) -> tuple[int, dict]:
    status, _, raw = http("POST", url, body=urllib.parse.urlencode(fields).encode(),
                          headers={"Content-Type": "application/x-www-form-urlencoded", "Accept": "application/json"})
    return status, _json(raw)


# ── 渠道上存的 OAuth 客户端（动态注册得到的 client_id 和各个地址） ──

def channel() -> SearchChannel | None:
    return SearchChannel.objects.filter(code=CHANNEL_CODE).first()


def redirect_uri() -> str:
    return settings.OUTREACH_PUBLIC_BASE_URL.rstrip("/") + CALLBACK_PATH


def _client(row: SearchChannel) -> dict:
    if not row.api_credentials:
        return {}
    try:
        return json.loads(decrypt_password(row.api_credentials))
    except (CredentialError, ValueError):
        return {}


def _register(row: SearchChannel, http) -> dict:
    """动态注册 ERP 这个客户端。回调地址变了（换域名）会重新注册。"""
    uri = redirect_uri()
    current = _client(row)
    if current.get("client_id") and current.get("redirect_uri") == uri:
        return current
    status, _, raw = http("GET", METADATA_URL, headers={"Accept": "application/json"})
    meta = _json(raw)
    if status != 200 or not all(meta.get(k) for k in ("authorization_endpoint", "token_endpoint", "registration_endpoint")):
        raise XfindlyError("BAD_RESPONSE", f"读不到 XFindly 的授权配置（HTTP {status}）")
    status, _, raw = http("POST", meta["registration_endpoint"], headers={"Content-Type": "application/json", "Accept": "application/json"},
                          body=json.dumps({"client_name": "HiTree ERP 获客", "redirect_uris": [uri],
                                           "grant_types": ["authorization_code", "refresh_token"], "response_types": ["code"],
                                           "token_endpoint_auth_method": "none", "scope": SCOPES}).encode())
    body = _json(raw)
    if status not in (200, 201) or not body.get("client_id"):
        raise XfindlyError("BAD_RESPONSE", f"在 XFindly 登记 ERP 失败（HTTP {status}）：{body.get('error_description') or body.get('error') or ''}"[:200])
    current = {"client_id": body["client_id"], "redirect_uri": uri, "authorization_endpoint": meta["authorization_endpoint"],
               "token_endpoint": meta["token_endpoint"], "revocation_endpoint": meta.get("revocation_endpoint", "")}
    row.api_credentials = encrypt_password(json.dumps(current))
    row.save(update_fields=["api_credentials", "updated_at"])
    return current


# ── 连接账号 ──

def _pkce() -> tuple[str, str]:
    verifier = secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    return verifier, challenge


def start_connect(session, *, http=None) -> str:
    """返回 XFindly 的授权页地址；PKCE 和 state 存在管理员自己的登录会话里。"""
    http = http or http_request
    row = channel()
    if row is None:
        raise XfindlyError("BAD_RESPONSE", "没有 XFindly 找关键人渠道。")
    client = _register(row, http)
    verifier, challenge = _pkce()
    state = secrets.token_urlsafe(24)
    session[SESSION_KEY] = {"state": state, "verifier": verifier, "redirect_uri": client["redirect_uri"],
                            "at": timezone.now().isoformat()}
    return client["authorization_endpoint"] + "?" + urllib.parse.urlencode({
        "response_type": "code", "client_id": client["client_id"], "redirect_uri": client["redirect_uri"],
        "code_challenge": challenge, "code_challenge_method": "S256", "state": state, "resource": MCP_URL, "scope": SCOPES})


def _token_fields(body: dict, old: dict | None = None) -> dict:
    expires_in = body.get("expires_in")
    try:
        expires_at = time.time() + int(expires_in) if expires_in else time.time() + 3600
    except (TypeError, ValueError):
        expires_at = time.time() + 3600
    return {"access_token": body["access_token"], "refresh_token": body.get("refresh_token") or (old or {}).get("refresh_token", ""),
            "expires_at": expires_at}


@sensitive_variables("pending", "params", "body", "tokens")
def finish_connect(session, params, *, employee, http=None) -> XfindlyAccount:
    """XFindly 授权完跳回来：用 code 换令牌，查账号信息，存下（同一个企业账户再连就更新令牌）。"""
    http = http or http_request
    pending = session.pop(SESSION_KEY, None)
    if params.get("error"):
        raise XfindlyError("DENIED", "在 XFindly 那边没有同意授权。")
    if not pending or not constant_time_compare(str(params.get("state") or ""), pending.get("state", "")):
        raise XfindlyError("BAD_STATE", "授权已失效，请回到渠道页重新点「连接 XFindly 账号」。")
    started = datetime.fromisoformat(pending["at"])
    if timezone.now() - started > CONNECT_TTL:
        raise XfindlyError("BAD_STATE", "授权超时了，请重新连接。")
    row = channel()
    client = _client(row) if row else {}
    if not client.get("client_id"):
        raise XfindlyError("BAD_STATE", "授权已失效，请重新连接。")
    status, body = _post_form(http, client["token_endpoint"], {
        "grant_type": "authorization_code", "code": str(params.get("code") or ""), "redirect_uri": pending["redirect_uri"],
        "client_id": client["client_id"], "code_verifier": pending["verifier"], "resource": MCP_URL})
    if status != 200 or not body.get("access_token"):
        raise XfindlyError("AUTH", f"XFindly 没给授权（HTTP {status}）：{body.get('error_description') or body.get('error') or ''}"[:200])
    tokens = _token_fields(body)
    info = McpSession(tokens["access_token"], http).open().call("get_account_status", {})
    tenant = str((info.get("account") or {}).get("tenant_id") or "").strip()
    if not tenant:
        raise XfindlyError("BAD_RESPONSE", "XFindly 没返回账号编号。")
    account, _ = XfindlyAccount.objects.get_or_create(tenant_id=tenant[:40], defaults={"connected_by_employee": employee})
    account.label = str((info.get("account") or {}).get("display_name") or "")[:100]
    account.scopes = [str(s) for s in info.get("scopes") or []][:20]
    account.token_ciphertext = encrypt_password(json.dumps(tokens))
    account.connected_by_employee = employee or account.connected_by_employee
    account.needs_reauth, account.last_error, account.exhausted_until = False, "", None
    account.save()
    if row and not row.is_enabled:
        row.is_enabled, row.paused_at, row.pause_reason = True, None, ""
        row.save(update_fields=["is_enabled", "paused_at", "pause_reason", "updated_at"])
    try:
        refresh_quota(account, http=http)
    except XfindlyError as exc:
        logger.warning("XFindly 查额度失败：%s", exc)
    return account


def _tokens(account: XfindlyAccount) -> dict:
    if not account.token_ciphertext:
        return {}
    try:
        return json.loads(decrypt_password(account.token_ciphertext))
    except (CredentialError, ValueError):
        return {}


def _mark(account: XfindlyAccount, **fields) -> None:
    XfindlyAccount.objects.filter(pk=account.pk).update(updated_at=timezone.now(), **fields)
    for key, value in fields.items():
        setattr(account, key, value)


@sensitive_variables("tokens", "body")
def access_token(account: XfindlyAccount, *, http=None, force: bool = False) -> str:
    """拿能用的 access token；快过期或 force 时用 refresh token 续期（加行锁，避免两个 worker 同时续）。"""
    http = http or http_request
    failure = None
    with transaction.atomic():
        locked = XfindlyAccount.objects.select_for_update().get(pk=account.pk)
        tokens = _tokens(locked)
        if not force and tokens.get("access_token") and float(tokens.get("expires_at") or 0) > time.time() + 60:
            return tokens["access_token"]
        client = _client(channel()) if channel() else {}
        if not tokens.get("refresh_token") or not client.get("client_id"):
            failure = "XFindly 授权失效了，要重新连接这个账号。"
        else:
            status, body = _post_form(http, client["token_endpoint"], {
                "grant_type": "refresh_token", "refresh_token": tokens["refresh_token"], "client_id": client["client_id"],
                "resource": MCP_URL})
            if status == 200 and body.get("access_token"):
                tokens = _token_fields(body, tokens)
                locked.token_ciphertext = encrypt_password(json.dumps(tokens))
                locked.save(update_fields=["token_ciphertext", "updated_at"])
                return tokens["access_token"]
            if status >= 500:
                raise XfindlyError("UNREACHABLE", f"XFindly 续期失败（HTTP {status}），稍后再试")
            failure = "XFindly 授权失效了，要重新连接这个账号。"
    _mark(account, needs_reauth=True, last_error=failure)
    raise XfindlyError("AUTH", failure)


# ── MCP（Streamable HTTP） ──

class McpSession:
    def __init__(self, token: str, http=None):
        self.token, self.http = token, http or http_request
        self.session_id = ""
        self.next_id = 1

    def _post(self, message: dict) -> dict | None:
        headers = {"Authorization": f"Bearer {self.token}", "Content-Type": "application/json",
                   "Accept": "application/json, text/event-stream", "MCP-Protocol-Version": PROTOCOL_VERSION}
        if self.session_id:
            headers["Mcp-Session-Id"] = self.session_id
        status, response_headers, raw = self.http("POST", MCP_URL, body=json.dumps(message).encode(), headers=headers)
        if status == 401:
            raise XfindlyError("AUTH", "XFindly 授权失效了，要重新连接这个账号。")
        if status == 429:
            raise XfindlyError("RATE_LIMIT", "XFindly 说请求太快，稍后再试")
        if status >= 400:
            raise XfindlyError("BAD_RESPONSE", f"XFindly 返回 HTTP {status}")
        self.session_id = response_headers.get("mcp-session-id") or self.session_id
        if "id" not in message:
            return None
        reply = _read_reply(raw, response_headers.get("content-type", ""), message["id"])
        if reply.get("error"):
            raise XfindlyError("BAD_RESPONSE", f"XFindly 出错：{(reply['error'] or {}).get('message') or reply['error']}"[:200])
        return reply.get("result") or {}

    def _request(self, method: str, params: dict) -> dict:
        message = {"jsonrpc": "2.0", "id": self.next_id, "method": method, "params": params}
        self.next_id += 1
        return self._post(message) or {}

    def open(self) -> "McpSession":
        self._request("initialize", {"protocolVersion": PROTOCOL_VERSION, "capabilities": {},
                                     "clientInfo": {"name": "hitree-erp-outreach", "version": "1.0"}})
        self._post({"jsonrpc": "2.0", "method": "notifications/initialized"})
        return self

    def call(self, name: str, arguments: dict) -> dict:
        """调一个工具，返回它的 data。XFindly 的结果是 {ok, data} 或 {ok: false, error: {code, message}}。"""
        result = self._request("tools/call", {"name": name, "arguments": arguments})
        payload = result.get("structuredContent")
        if payload is None:
            text = next((item.get("text", "") for item in result.get("content") or [] if item.get("type") == "text"), "")
            try:
                payload = json.loads(text) if text else {}
            except ValueError:
                raise XfindlyError("BAD_RESPONSE", f"XFindly 返回的不是 JSON：{text[:100]}") from None
        if not isinstance(payload, dict):
            raise XfindlyError("BAD_RESPONSE", "XFindly 返回的格式不对")
        if payload.get("ok") is False or (result.get("isError") and "data" not in payload):
            error = payload.get("error") or {}
            code = str(error.get("code") or "") if isinstance(error, dict) else ""
            message = (error.get("message") if isinstance(error, dict) else str(error)) or "XFindly 出错"
            if code == "INSUFFICIENT_QUOTA":
                raise XfindlyError("QUOTA", "这个 XFindly 账号今天的额度用完了")
            if code == "NOT_FOUND":
                raise XfindlyError("NOT_FOUND", message)
            if code in ("UNAUTHORIZED", "FORBIDDEN", "AUTH_REQUIRED", "INVALID_TOKEN"):
                raise XfindlyError("AUTH", "XFindly 授权失效了，要重新连接这个账号。")
            raise XfindlyError("BAD_RESPONSE", f"XFindly：{message}"[:200])
        return payload.get("data") if isinstance(payload.get("data"), dict) else payload


def _read_reply(raw: bytes, content_type: str, message_id) -> dict:
    text = raw.decode("utf-8", errors="replace")
    if "text/event-stream" not in content_type:
        reply = _json(raw)
        if not reply:
            raise XfindlyError("BAD_RESPONSE", "XFindly 返回的不是 JSON")
        return reply
    for block in text.replace("\r\n", "\n").split("\n\n"):
        data = "\n".join(line[5:].lstrip() for line in block.split("\n") if line.startswith("data:"))
        if not data:
            continue
        try:
            reply = json.loads(data)
        except ValueError:
            continue
        if isinstance(reply, dict) and reply.get("id") == message_id:
            return reply
    raise XfindlyError("BAD_RESPONSE", "XFindly 没有返回结果")


def _session(account: XfindlyAccount, http, force: bool = False) -> McpSession:
    return McpSession(access_token(account, http=http, force=force), http).open()


def _with_account(account: XfindlyAccount, work, http):
    """用这个账号开会话干活；令牌被拒先强制续期重试一次。"""
    try:
        return work(_session(account, http))
    except XfindlyError as exc:
        if exc.code != "AUTH":
            raise
    try:
        return work(_session(account, http, force=True))
    except XfindlyError as exc:
        if exc.code == "AUTH":
            _mark(account, needs_reauth=True, last_error=str(exc)[:300])
        raise


# ── 额度和账号 ──

def _parse_time(value) -> datetime | None:
    try:
        parsed = datetime.fromisoformat(str(value))
    except (TypeError, ValueError):
        return None
    return parsed if timezone.is_aware(parsed) else timezone.make_aware(parsed)


def _store_quota(account: XfindlyAccount, data: dict) -> None:
    quota = data.get("deep_quota") or {}
    keep = {key: quota.get(key) for key in ("type", "limit", "used", "remaining", "unlimited", "resets_at", "expires_at")}
    fields = {"quota": keep, "quota_checked_at": timezone.now(), "last_ok_at": timezone.now(), "last_error": ""}
    remaining = quota.get("remaining")
    if isinstance(remaining, int) and remaining <= 0 and not quota.get("unlimited"):
        fields["exhausted_until"] = _parse_time(quota.get("resets_at")) or timezone.now() + timedelta(hours=1)
    else:
        fields["exhausted_until"] = None
    _mark(account, **fields)


def refresh_quota(account: XfindlyAccount, *, http=None) -> XfindlyAccount:
    """查这个账号的剩余额度（不扣额度）。"""
    http = http or http_request
    _store_quota(account, _with_account(account, lambda s: s.call("get_quota_status", {}), http))
    return account


def candidates(employee) -> list[XfindlyAccount]:
    """能用的账号：先用指定给这个业务员的，再用公用的（剩余额度多的在前）。"""
    now = timezone.now()
    usable = [a for a in XfindlyAccount.objects.filter(needs_reauth=False).exclude(token_ciphertext="")
              if not a.exhausted_until or a.exhausted_until <= now]
    own = [a for a in usable if employee is not None and a.owner_employee_id == employee.pk]
    shared = sorted((a for a in usable if a.owner_employee_id is None),
                    key=lambda a: -(a.quota.get("remaining") if isinstance(a.quota.get("remaining"), int) else 0))
    return own + shared


def state() -> tuple[bool, str]:
    """渠道是否可用：(能用, 不能用的原因)。"""
    accounts = list(XfindlyAccount.objects.exclude(token_ciphertext=""))
    if not accounts:
        return False, "还没连接 XFindly 账号"
    if all(a.needs_reauth for a in accounts):
        return False, "XFindly 账号都要重新连接"
    now = timezone.now()
    if all(a.needs_reauth or (a.exhausted_until and a.exhausted_until > now) for a in accounts):
        return False, "XFindly 账号今天的额度都用完了"
    return True, ""


@sensitive_variables("tokens")
def disconnect(account: XfindlyAccount, *, http=None) -> None:
    """断开：尽量在 XFindly 那边作废令牌，再删掉账号（查过的记录保留）。"""
    http = http or http_request
    tokens = _tokens(account)
    client = _client(channel()) if channel() else {}
    if client.get("revocation_endpoint") and tokens.get("refresh_token"):
        try:
            _post_form(http, client["revocation_endpoint"], {"token": tokens["refresh_token"], "token_type_hint": "refresh_token",
                                                             "client_id": client["client_id"]})
        except XfindlyError as exc:
            logger.warning("XFindly 作废令牌失败：%s", exc)
    account.delete()


# ── 查一家公司 ──

def _name(value) -> str:
    text = " ".join(str(value or "").split())
    return text.title() if text and text == text.lower() else text


def people_from(items: list) -> list:
    from .finders import Person, is_decision_maker

    people, seen = [], set()
    for item in items:
        if not isinstance(item, dict):
            continue
        name, title = _name(item.get("name"))[:150], " ".join(str(item.get("position") or "").split())[:150]
        phones = [str(p).strip() for p in item.get("phones") or [] if str(p).strip()]
        phone = (phones[0] if phones else "")[:80]
        decision = bool(title) and is_decision_maker(title)
        found = False
        for entry in item.get("emails") or []:
            email = normalize_email(str((entry or {}).get("email") or "")) if isinstance(entry, dict) else ""
            if not email or "*" in email or email in seen:
                continue
            seen.add(email)
            found = True
            people.append(Person(full_name=name, title=title, email=email, phone=phone, decision_maker=decision,
                                 email_status=EMAIL_STATUS.get(str(entry.get("status") or ""), EmailStatus.UNVERIFIED)))
        if not found and (name or title) and phone:
            people.append(Person(full_name=name, title=title, email="", phone=phone, decision_maker=decision,
                                 email_status=EmailStatus.UNVERIFIED))

    def rank(person):
        generic = person.email.split("@")[0].split("+")[0] in GENERIC_LOCAL_PARTS if person.email else True
        return (not person.decision_maker, person.email_status != EmailStatus.VALID, generic, not person.email)

    people.sort(key=rank)
    return people[:MAX_PEOPLE]


def _profile(data: dict) -> dict:
    basic = data.get("basic_info") or {}
    linkedin = next((s.get("url") for s in basic.get("social_media") or [] if isinstance(s, dict) and s.get("type") == "linkedin"), "")
    fairs = []
    for row in data.get("exhibitions") or []:
        if isinstance(row, dict) and row.get("exhibition_name"):
            fairs.append({"fair": str(row["exhibition_name"])[:200], "company": _name(row.get("company"))[:200],
                          "country": str(row.get("country") or "")[:2]})
    return {"matched_name": _name(basic.get("company_name") or (data.get("company") or {}).get("name"))[:200],
            "linkedin_url": str(linkedin or "")[:500], "exhibitions": fairs[:MAX_EXHIBITIONS]}


def _customs(summary: dict, partners: dict) -> dict | None:
    part = summary.get("import") or {}
    if not part:
        return None
    suppliers = []
    for row in ((partners.get("import") or {}).get("items") or [])[:MAX_SUPPLIERS]:
        if isinstance(row, dict) and row.get("company"):
            suppliers.append({"company": _name(row["company"])[:200], "country": str(row.get("country") or "")[:2],
                              "trade_count": row.get("trade_count"), "latest_trade_date": str(row.get("latest_trade_date") or "")[:10]})
    return {
        "matched": [_name(c.get("name")) for c in summary.get("customs_companies") or [] if isinstance(c, dict) and c.get("name")][:10],
        "period": summary.get("period") or {}, "trade_count": part.get("trade_count"), "total_price": part.get("total_price"),
        "peak_month": part.get("peak_month") or "", "main_countries": [str(c) for c in part.get("main_countries") or []][:3],
        "top_products": [{"hs_code": str(p.get("hs_code") or ""), "product": str(p.get("product") or "")[:200]}
                         for p in part.get("top_products") or [] if isinstance(p, dict)][:3],
        "suppliers": suppliers,
    }


def _optional(call):
    """展会、海关这些没有就算了；额度和授权问题照样往外抛。"""
    try:
        return call()
    except XfindlyError as exc:
        if exc.code in ("NOT_FOUND", "BAD_RESPONSE", "RATE_LIMIT"):
            return None
        raise


def lookup_domain(session: McpSession, domain: str) -> tuple[list, dict]:
    company_id = f"domain:{domain}"
    contacts = session.call("get_company_contacts", {"company_id": company_id})  # 扣额度的第一步，额度问题在这里冒出来
    people = people_from(contacts.get("items") or [])
    profile = _optional(lambda: session.call("get_company_deep_profile", {"company_id": company_id}))
    summary = _optional(lambda: session.call("get_company_trade_summary", {"company_id": company_id, "direction": "import"}))
    partners = _optional(lambda: session.call("get_company_trade_top_partners", {"company_id": company_id, "direction": "import"})) if summary else None
    extra = _profile(profile) if profile else {"matched_name": "", "linkedin_url": "", "exhibitions": []}
    extra["customs"] = _customs(summary, partners or {}) if summary else None
    return people, extra


def find(domain: str, employee, *, http=None):
    """按账号顺序查；额度用完或授权失效换下一个。返回 (人, 附加资料, 用的账号)。"""
    http = http or http_request
    accounts = candidates(employee)
    if not accounts:
        raise XfindlyError("NO_ACCOUNT", state()[1] or "没有能用的 XFindly 账号")
    last = None
    for account in accounts:
        try:
            people, extra = _with_account(account, lambda s: lookup_domain(s, domain), http)
        except XfindlyError as exc:
            last = exc
            if exc.code == "QUOTA":
                _mark(account, exhausted_until=timezone.now() + timedelta(hours=1), last_error=str(exc)[:300])
                try:
                    refresh_quota(account, http=http)  # 拿到准确的重置时间
                except XfindlyError:
                    pass
                continue
            if exc.code == "AUTH":
                continue
            _mark(account, last_error=str(exc)[:300])
            raise
        _mark(account, last_ok_at=timezone.now(), last_error="")
        try:
            refresh_quota(account, http=http)
        except XfindlyError as exc:
            logger.warning("XFindly 查额度失败：%s", exc)
        return people, extra, account
    raise last or XfindlyError("NO_ACCOUNT", "没有能用的 XFindly 账号")


def as_people_json(people: list) -> list[dict]:
    return [asdict(p) for p in people]


# ── 写进客户资料（开发信的依据） ──

def store_evidence(company: LeadCompany, extra: dict, now=None) -> None:
    now = now or timezone.now()
    Evidence.objects.filter(company=company, source_type=EvidenceSource.XFINDLY, excerpt__startswith="[XFindly ").delete()
    fairs = extra.get("exhibitions") or []
    if fairs:
        names = sorted({f["company"] for f in fairs if f.get("company")})
        lines = [f"- {f['fair']}" + (f" ({f['country']})" if f.get("country") else "") for f in fairs]
        Evidence.objects.create(
            company=company, source_type=EvidenceSource.XFINDLY, retrieved_at=now,
            excerpt=f"{EVIDENCE_FAIRS} Trade-fair records XFindly links to this company's domain"
                    + (f" (registered as: {', '.join(names)}; check it is the same company)" if names else "") + ":\n" + "\n".join(lines))
    customs = extra.get("customs")
    if customs and customs.get("trade_count"):
        period = customs.get("period") or {}
        parts = [f"{customs['trade_count']} import shipments"
                 + (f" between {period.get('start')} and {period.get('end')}" if period.get("start") else "")]
        if customs.get("main_countries"):
            parts.append("main origin countries: " + ", ".join(customs["main_countries"]))
        if customs.get("top_products"):
            parts.append("top products: " + "; ".join(f"{p['hs_code']} {p['product']}".strip() for p in customs["top_products"]))
        if customs.get("suppliers"):
            parts.append("top suppliers: " + "; ".join(
                f"{s['company']} ({s['country'] or '?'}, {s.get('trade_count') or '?'} shipments)" for s in customs["suppliers"][:5]))
        matched = customs.get("matched") or []
        Evidence.objects.create(
            company=company, source_type=EvidenceSource.XFINDLY, retrieved_at=now,
            excerpt=f"{EVIDENCE_CUSTOMS} Customs import data XFindly matched to this domain"
                    + (f" (customs entities: {', '.join(matched)}; the match may include other companies with similar names)" if matched else "")
                    + ": " + "; ".join(parts) + ".")

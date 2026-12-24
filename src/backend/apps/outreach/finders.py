"""查联系人：用 Hunter.io / Snov.io / XFindly 按公司官网域名查采购负责人等人的姓名、职位、邮箱。

- 密钥由管理员在「全球猎手 → 渠道」里填，加密保存（OUTREACH_MAILBOX_FERNET_KEYS），页面和接口都不回显。
  XFindly 不填密钥，用「连接 XFindly 账号」授权（见 xfindly.py）。
- 查询在后台 worker 里跑（Snov 要分几步、等结果）；同一家公司 30 天内查过就直接用上次结果，不重复扣额度。
- 查到的人先给业务员看，勾选后才加进联系人。
"""
import json
import logging
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import asdict, dataclass
from datetime import datetime, time as day_time, timedelta

from django.db import transaction
from django.db.models import Count, Q, Sum
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.mailer.credentials import CredentialError, decrypt_password, encrypt_password

from . import xfindly
from .emailcheck import GENERIC_LOCAL_PARTS
from .models import (
    ContactLookup, ContactLookupStatus, EmailStatus, LeadCompany, LeadContact, LeadGrade, SearchChannel, XfindlyAccount,
    XfindlyAutoLimit,
)
from .normalization import normalize_email

logger = logging.getLogger(__name__)

HUNTER, SNOV, XFINDLY = "hunter", "snov", xfindly.CHANNEL_CODE
FINDERS = {HUNTER, SNOV, XFINDLY}
AI_PEOPLE = "ai"  # 查联系人时选「AI 找关键人」的代号；查询记录挂在 OpenAI 联网搜索渠道上


def ai_channel_code() -> str:
    from .search import OPENAI_WEB

    return OPENAI_WEB
CREDENTIAL_FIELDS = {HUNTER: ["api_key"], SNOV: ["client_id", "client_secret"]}
REUSE_DAYS = 30
STUCK_AFTER = timedelta(minutes=10)
TIMEOUT = 20
MAX_PEOPLE = 10
# Snov：按这些职位找人（一次最多 10 个），再只给最相关的几个人查邮箱（每查到一个邮箱扣 1 点）
SNOV_POSITIONS = ["Purchasing", "Buyer", "Procurement", "Sourcing", "Category Manager", "Owner", "CEO",
                  "Managing Director", "Founder", "Product Manager"]
SNOV_EMAIL_LOOKUPS = 5
SNOV_WAIT_SECONDS = 60
DECISION_WORDS = ("purchas", "buyer", "buying", "procure", "sourcing", "category", "owner", "founder", "ceo",
                  "chief executive", "managing director", "general manager", "president", "vendor management", "merchandis", "geschäftsführer", "inhaber", "einkauf",
                  "acheteur", "achat", "compras", "acquisti", "product manager", "head of product")


class FinderError(Exception):
    """code：INVALID_KEY（密钥不对，暂停渠道）、QUOTA（额度用完，暂停渠道）、RATE_LIMIT / UNREACHABLE / BAD_RESPONSE（这次失败）。"""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


@dataclass
class Person:
    full_name: str
    title: str
    email: str
    email_status: str  # EmailStatus
    confidence: int | None = None
    linkedin_url: str = ""
    department: str = ""
    seniority: str = ""
    decision_maker: bool = False
    source_url: str = ""
    phone: str = ""


def is_decision_maker(title: str, seniority: str = "", department: str = "") -> bool:
    text = f"{title} {department}".lower()
    return seniority == "executive" or department in ("procurement", "executive") or any(w in text for w in DECISION_WORDS)


# ── HTTP ──

def http_json(method: str, url: str, *, params: dict | None = None, data: dict | None = None,
              headers: dict | None = None) -> tuple[int, dict]:
    """发一个请求，返回 (状态码, JSON)。网络不通抛 FinderError。
    Hunter、Snov 走获客代理（读容器的 HTTP(S)_PROXY），别的请求不要用这个函数（见 net.py）。"""
    if params:
        url = f"{url}?{urllib.parse.urlencode(params, doseq=True)}"
    body = urllib.parse.urlencode(data, doseq=True).encode() if data is not None else None
    request = urllib.request.Request(url, data=body, method=method, headers={
        "Accept": "application/json", "User-Agent": "HitreeOutreach/1.0", **(headers or {})})
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
            raw, code = response.read(2_000_000), response.status
    except urllib.error.HTTPError as exc:
        raw, code = exc.read(200_000), exc.code
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise FinderError("UNREACHABLE", f"连不上：{getattr(exc, 'reason', exc)}"[:200]) from None
    try:
        return code, json.loads(raw.decode("utf-8") or "{}")
    except (UnicodeDecodeError, json.JSONDecodeError):
        return code, {}


def _error_text(body: dict) -> str:
    errors = body.get("errors")
    if isinstance(errors, list) and errors:
        first = errors[0]
        return str(first.get("details") or first.get("id") or first) if isinstance(first, dict) else str(first)
    if isinstance(errors, dict):
        return "; ".join(f"{k}: {v}" for k, v in errors.items())
    return str(body.get("message") or body.get("error") or "")[:200]


# ── Hunter.io ──

class HunterFinder:
    BASE = "https://api.hunter.io/v2"
    STATUS = {"valid": EmailStatus.VALID, "accept_all": EmailStatus.RISKY}

    def __init__(self, credentials: dict, http=http_json, sleep=time.sleep):
        self.key = credentials.get("api_key", "")
        self.http = http

    def _get(self, path: str, params: dict) -> dict:
        code, body = self.http("GET", f"{self.BASE}/{path}", params=params, headers={"X-API-KEY": self.key})
        if code == 401:
            raise FinderError("INVALID_KEY", "Hunter.io 的 API Key 不对")
        if code == 429:
            raise FinderError("QUOTA", "Hunter.io 本月额度用完了")
        if code == 403:
            raise FinderError("RATE_LIMIT", "Hunter.io 说请求太快，稍后再试")
        if code >= 400:
            raise FinderError("BAD_RESPONSE", f"Hunter.io 返回 {code}：{_error_text(body)}"[:200])
        return body.get("data") or {}

    def test(self) -> str:
        data = self._get("account", {})
        searches = (data.get("requests") or {}).get("searches") or (data.get("requests") or {}).get("credits") or {}
        left = searches.get("available", 0) - searches.get("used", 0) if "remaining" not in searches else searches["remaining"]
        return f"连接正常（{data.get('plan_name') or '账号'}），本月还能查 {left} 次。"

    def find(self, domain: str) -> tuple[list[Person], int]:
        data = self._get("domain-search", {"domain": domain, "type": "personal", "limit": MAX_PEOPLE})
        people = []
        for item in data.get("emails") or []:
            email = normalize_email(item.get("value") or "")
            if not email:
                continue
            title, seniority, department = (item.get("position") or "").strip(), item.get("seniority") or "", item.get("department") or ""
            name = " ".join(part for part in [(item.get("first_name") or "").strip(), (item.get("last_name") or "").strip()] if part)
            status = self.STATUS.get(((item.get("verification") or {}).get("status") or ""), EmailStatus.UNVERIFIED)
            sources = item.get("sources") or []
            people.append(Person(
                full_name=name[:150], title=title[:150], email=email, email_status=status,
                confidence=item.get("confidence") if isinstance(item.get("confidence"), int) else None,
                linkedin_url=(item.get("linkedin") or "")[:500], department=department[:50], seniority=seniority[:30],
                decision_maker=is_decision_maker(title, seniority, department),
                source_url=((sources[0] or {}).get("uri") or "")[:500] if sources else "",
            ))
        people.sort(key=lambda p: (not p.decision_maker, -(p.confidence or 0)))
        return people, 1 if people else 0

    def find_email(self, domain: str, full_name: str) -> tuple[str, str, int | None, int]:
        """按名字查一个人的邮箱：返回 (邮箱, 状态, 可信度, 用了几点)。查到才扣 1 点。"""
        parts = full_name.split()
        params = {"domain": domain, "first_name": parts[0], "last_name": parts[-1]} if len(parts) >= 2 \
            else {"domain": domain, "full_name": full_name}
        data = self._get("email-finder", params)
        email = normalize_email(data.get("email") or "")
        if not email:
            return "", "", None, 0
        status = self.STATUS.get(((data.get("verification") or {}).get("status") or ""), EmailStatus.UNVERIFIED)
        score = data.get("score") if isinstance(data.get("score"), int) else None
        return email, status, score, 1


# ── Snov.io ──

class SnovFinder:
    BASE = "https://api.snov.io"

    def __init__(self, credentials: dict, http=http_json, sleep=time.sleep):
        self.credentials, self.http, self.sleep = credentials, http, sleep
        self.token = ""

    def _auth(self) -> None:
        code, body = self.http("POST", f"{self.BASE}/v1/oauth/access_token", data={
            "grant_type": "client_credentials", "client_id": self.credentials.get("client_id", ""),
            "client_secret": self.credentials.get("client_secret", "")})
        if code in (400, 401, 403) or not body.get("access_token"):
            raise FinderError("INVALID_KEY", "Snov.io 的 Client ID / Secret 不对")
        self.token = body["access_token"]

    def _call(self, method: str, url: str, **kwargs) -> dict:
        if not self.token:
            self._auth()
        code, body = self.http(method, url if url.startswith("http") else f"{self.BASE}{url}",
                               headers={"Authorization": f"Bearer {self.token}"}, **kwargs)
        if code == 401:
            raise FinderError("INVALID_KEY", "Snov.io 的 Client ID / Secret 不对")
        if code == 402 or "credit" in _error_text(body).lower() or "balance" in _error_text(body).lower():
            raise FinderError("QUOTA", "Snov.io 额度用完了")
        if code == 429:
            raise FinderError("RATE_LIMIT", "Snov.io 说请求太快，稍后再试")
        if code >= 400:
            raise FinderError("BAD_RESPONSE", f"Snov.io 返回 {code}：{_error_text(body)}"[:200])
        return body

    def _wait(self, url: str) -> dict:
        waited = 0
        while True:
            body = self._call("GET", url)
            if str(body.get("status", "completed")).lower() == "completed":
                return body
            if waited >= SNOV_WAIT_SECONDS:
                raise FinderError("BAD_RESPONSE", "Snov.io 一分钟内没返回结果，稍后再查")
            self.sleep(2)
            waited += 2

    def _start_and_wait(self, url: str, data: dict | None = None) -> dict:
        started = self._call("POST", url, data=data or {})
        result = (started.get("links") or {}).get("result")
        if not result:
            raise FinderError("BAD_RESPONSE", "Snov.io 没给结果地址")
        return self._wait(result)

    def test(self) -> str:
        self._auth()
        return "连接正常（Client ID / Secret 可用）。"

    def find(self, domain: str) -> tuple[list[Person], int]:
        prospects = self._start_and_wait("/v2/domain-search/prospects/start",
                                         {"domain": domain, "positions[]": SNOV_POSITIONS, "page": 1})
        credits = 1 if prospects.get("data") else 0
        candidates = []
        for item in prospects.get("data") or []:
            title = (item.get("position") or "").strip()
            name = " ".join(p for p in [(item.get("first_name") or "").strip(), (item.get("last_name") or "").strip()] if p)
            candidates.append((is_decision_maker(title), name, title, item))
        candidates.sort(key=lambda c: not c[0])
        people = []
        for decision, name, title, item in candidates[:SNOV_EMAIL_LOOKUPS]:
            start = item.get("search_emails_start")
            if not start:
                continue
            found = self._start_and_wait(start)
            emails = (found.get("data") or {}).get("emails") or []
            if emails:
                credits += 1
            for entry in emails[:1]:
                email = normalize_email(entry.get("email") or "")
                if email:
                    status = EmailStatus.VALID if entry.get("smtp_status") == "valid" else EmailStatus.UNVERIFIED
                    people.append(Person(full_name=name[:150], title=title[:150], email=email, email_status=status,
                                         decision_maker=decision, source_url=(item.get("source_page") or "")[:500]))
        return people, credits


FINDER_CLASSES = {HUNTER: HunterFinder, SNOV: SnovFinder}


# ── 密钥 ──

def credentials(channel: SearchChannel) -> dict:
    if not channel.api_credentials:
        return {}
    try:
        return json.loads(decrypt_password(channel.api_credentials))
    except (CredentialError, json.JSONDecodeError):
        return {}


def has_credentials(channel: SearchChannel) -> bool:
    if channel.code == XFINDLY:
        return XfindlyAccount.objects.exclude(token_ciphertext="").exists()
    values = credentials(channel)
    return all(values.get(field) for field in CREDENTIAL_FIELDS.get(channel.code, []))


def set_credentials(channel: SearchChannel, values: dict) -> None:
    if channel.code not in CREDENTIAL_FIELDS:
        raise ValidationError({"credentials": ["XFindly 用「连接 XFindly 账号」授权，不用填密钥。"]})
    fields = CREDENTIAL_FIELDS[channel.code]
    current = credentials(channel)
    for field in fields:
        value = (values.get(field) or "").strip()
        if value:
            current[field] = value
    missing = [f for f in fields if not current.get(f)]
    if missing:
        raise ValidationError({"credentials": ["请填写 " + " 和 ".join(missing)]})
    channel.api_credentials = encrypt_password(json.dumps(current))
    channel.paused_at, channel.pause_reason = None, ""


def finder_for(channel: SearchChannel, http=http_json, sleep=time.sleep):
    return FINDER_CLASSES[channel.code](credentials(channel), http=http, sleep=sleep)


# ── 状态和用量 ──

def usage(channel: SearchChannel, now=None) -> dict:
    now = now or timezone.now()
    today = timezone.localtime(now).replace(hour=0, minute=0, second=0, microsecond=0)
    month = today.replace(day=1)
    lookups = ContactLookup.objects.filter(channel=channel, status=ContactLookupStatus.DONE)
    return {
        "today": lookups.filter(created_at__gte=today).count(),
        "month": lookups.filter(created_at__gte=month).count(),
        "month_credits": lookups.filter(created_at__gte=month).aggregate(n=Sum("credits_used"))["n"] or 0,
    }


def finder_state(channel: SearchChannel, used: dict | None = None) -> tuple[str, str]:
    if not channel.is_enabled:
        return "DISABLED", ""
    if channel.paused_at:
        return "PAUSED", channel.pause_reason
    if channel.code == XFINDLY:
        ok, reason = xfindly.state()
        if not ok:
            return "NOT_READY", reason
    elif not has_credentials(channel):
        return "NOT_READY", "还没填 API 密钥"
    used = used or usage(channel)
    if channel.daily_limit and used["today"] >= channel.daily_limit:
        return "LIMIT", "今天的查询次数已用完"
    if channel.monthly_limit and used["month"] >= channel.monthly_limit:
        return "LIMIT", "本月的查询次数已用完"
    return "READY", ""


def ready_finders() -> list[SearchChannel]:
    return [c for c in SearchChannel.objects.filter(code__in=FINDERS, is_enabled=True).order_by("sort_order")
            if finder_state(c)[0] == "READY"]


def email_finder() -> SearchChannel | None:
    """按名字查邮箱：目前只接 Hunter.io（email-finder）。"""
    return next((c for c in ready_finders() if c.code == HUNTER), None)


def ai_people_channel() -> SearchChannel | None:
    from . import search

    channel = SearchChannel.objects.filter(code=search.OPENAI_WEB).first()
    return channel if channel and search.channel_state(channel)[0] == "READY" else None


def available() -> list[dict]:
    """查联系人能选的方式：AI 找关键人（用 OpenAI 联网搜索，不扣 Hunter / Snov 额度）在前，再是 Hunter / Snov。"""
    options = [{"code": AI_PEOPLE, "name": "AI 找关键人"}] if ai_people_channel() else []
    return options + [{"code": c.code, "name": c.name} for c in ready_finders()]


def test_finder(channel: SearchChannel, http=http_json) -> tuple[bool, str]:
    if channel.code == XFINDLY:
        return _test_xfindly(channel)
    if not has_credentials(channel):
        return False, "还没填 API 密钥"
    try:
        message = finder_for(channel, http=http).test()
    except FinderError as exc:
        _note_error(channel, exc)
        return False, str(exc)
    channel.last_ok_at, channel.last_error, channel.paused_at, channel.pause_reason = timezone.now(), "", None, ""
    channel.save(update_fields=["last_ok_at", "last_error", "paused_at", "pause_reason", "updated_at"])
    return True, message


def _test_xfindly(channel: SearchChannel, http=None) -> tuple[bool, str]:
    """「测试」：逐个账号查一次额度（不扣额度）。"""
    accounts = list(XfindlyAccount.objects.exclude(token_ciphertext=""))
    if not accounts:
        return False, "还没连接 XFindly 账号"
    ok, problems, remaining = 0, [], 0
    for account in accounts:
        try:
            xfindly.refresh_quota(account, **({"http": http} if http else {}))
        except xfindly.XfindlyError as exc:
            problems.append(f"{account.label or account.tenant_id}：{exc}")
            continue
        ok += 1
        left = account.quota.get("remaining")
        remaining += left if isinstance(left, int) else 0
    if ok:
        channel.last_ok_at, channel.last_error = timezone.now(), ""
        channel.save(update_fields=["last_ok_at", "last_error", "updated_at"])
    message = f"{ok} 个账号连接正常，今天还能查 {remaining} 家。" if ok else "账号都连不上。"
    return bool(ok), message + ("　" + "；".join(problems) if problems else "")


def _note_error(channel: SearchChannel, exc: FinderError) -> None:
    now = timezone.now()
    channel.last_error_at, channel.last_error = now, str(exc)[:300]
    fields = ["last_error_at", "last_error", "updated_at"]
    if exc.code in ("INVALID_KEY", "QUOTA"):
        channel.paused_at, channel.pause_reason = now, str(exc)[:300]
        fields += ["paused_at", "pause_reason"]
    channel.save(update_fields=fields)


# ── 查询 ──

def request_lookup(*, company: LeadCompany, employee, channel_code: str = "", force: bool = False) -> ContactLookup:
    domain = company.website_domain
    if not domain:
        raise ValidationError({"detail": ["这家公司还没有官网域名，查不了。"]})
    open_lookup = company.contact_lookups.filter(status__in=[ContactLookupStatus.QUEUED, ContactLookupStatus.RUNNING]).first()
    if open_lookup:
        return open_lookup
    ai_channel = ai_people_channel()
    channels = ([ai_channel] if ai_channel else []) + ready_finders()
    if channel_code:
        channels = [c for c in channels if (AI_PEOPLE if c.code == ai_channel_code() else c.code) == channel_code]
    if not channels:
        raise ValidationError({"detail": ["没有能用的查联系人渠道（Hunter.io / Snov.io 要管理员在「全球猎手 → 渠道」里填密钥并启用）。"]})
    channel = channels[0]
    if not force:
        recent = company.contact_lookups.filter(channel=channel, domain=domain, status=ContactLookupStatus.DONE, by_name=False,
                                                created_at__gte=timezone.now() - timedelta(days=REUSE_DAYS)).first()
        if recent:
            return recent
    return ContactLookup.objects.create(company=company, channel=channel, domain=domain, requested_by_employee=employee)


def _claim(now) -> ContactLookup | None:
    ContactLookup.objects.filter(status=ContactLookupStatus.RUNNING, started_at__lt=now - STUCK_AFTER) \
        .update(status=ContactLookupStatus.QUEUED)
    queued = ContactLookup.objects.filter(Q(retry_at__isnull=True) | Q(retry_at__lte=now), status=ContactLookupStatus.QUEUED)
    waiting = auto_waiting_owners(now)
    if waiting == ALL:
        queued = queued.exclude(auto=True)
    elif waiting:
        queued = queued.exclude(Q(auto=True) & (Q(requested_by_employee_id__in=waiting - {None})
                                                 | Q(requested_by_employee__isnull=True)))
    for lookup in queued.order_by("created_at")[:5]:
        if ContactLookup.objects.filter(pk=lookup.pk, status=ContactLookupStatus.QUEUED).update(
                status=ContactLookupStatus.RUNNING, started_at=now):
            return ContactLookup.objects.select_related("channel", "company").get(pk=lookup.pk)
    return None


def run_lookup(lookup: ContactLookup, http=http_json, sleep=time.sleep, llm=None) -> ContactLookup:
    channel = lookup.channel
    if channel.code == ai_channel_code():
        from .people_ai import find_people

        try:
            people = find_people(lookup.company, llm=llm)
        except FinderError as exc:
            ContactLookup.objects.filter(pk=lookup.pk).update(
                status=ContactLookupStatus.FAILED, finished_at=timezone.now(), error=str(exc)[:300])
            return ContactLookup.objects.get(pk=lookup.pk)
        ContactLookup.objects.filter(pk=lookup.pk).update(
            status=ContactLookupStatus.DONE, finished_at=timezone.now(), credits_used=0, error="",
            people=[asdict(p) for p in people[:MAX_PEOPLE]])
        return ContactLookup.objects.get(pk=lookup.pk)
    if channel.code == XFINDLY:
        return _run_xfindly(lookup)
    try:
        people, credits = finder_for(channel, http=http, sleep=sleep).find(lookup.domain)
    except FinderError as exc:
        _note_error(channel, exc)
        ContactLookup.objects.filter(pk=lookup.pk).update(
            status=ContactLookupStatus.FAILED, finished_at=timezone.now(), error=str(exc)[:300])
        return ContactLookup.objects.get(pk=lookup.pk)
    SearchChannel.objects.filter(pk=channel.pk).update(last_ok_at=timezone.now(), last_error="")
    ContactLookup.objects.filter(pk=lookup.pk).update(
        status=ContactLookupStatus.DONE, finished_at=timezone.now(), credits_used=credits, error="",
        people=[asdict(p) for p in people[:MAX_PEOPLE]])
    return ContactLookup.objects.get(pk=lookup.pk)


def _run_xfindly(lookup: ContactLookup, http=None) -> ContactLookup:
    """XFindly：联系人 + 展会记录 + 海关进口摘要，同一个域名扣 1 家额度。展会和海关写进客户资料。"""
    try:
        people, extra, account = xfindly.find(lookup.domain, lookup.requested_by_employee, **({"http": http} if http else {}))
    except xfindly.XfindlyError as exc:
        now = timezone.now()
        SearchChannel.objects.filter(pk=lookup.channel_id).update(last_error_at=now, last_error=str(exc)[:300])
        if lookup.auto and exc.code in AUTO_RETRY_CODES:
            # 额度用完或账号要重连：放回去排着，账号能用了再查（认领时会先看有没有能用的账号）
            ContactLookup.objects.filter(pk=lookup.pk).update(status=ContactLookupStatus.QUEUED, started_at=None,
                                                              error=str(exc)[:300])
            return ContactLookup.objects.get(pk=lookup.pk)
        if lookup.auto and exc.code in AUTO_LATER_CODES and lookup.retries < len(AUTO_LATER_DELAYS):
            # 限流、连不上：过一会儿再查，几次都不行才算失败
            delay = AUTO_LATER_DELAYS[lookup.retries]
            ContactLookup.objects.filter(pk=lookup.pk).update(
                status=ContactLookupStatus.QUEUED, started_at=None, retry_at=now + delay, retries=lookup.retries + 1,
                error=f"{exc}，{int(delay.total_seconds() // 60)} 分钟后再查"[:300])
            return ContactLookup.objects.get(pk=lookup.pk)
        ContactLookup.objects.filter(pk=lookup.pk).update(status=ContactLookupStatus.FAILED, finished_at=now, error=str(exc)[:300])
        return ContactLookup.objects.get(pk=lookup.pk)
    now = timezone.now()
    with transaction.atomic():
        xfindly.store_evidence(lookup.company, extra, now)
        SearchChannel.objects.filter(pk=lookup.channel_id).update(last_ok_at=now, last_error="")
        ContactLookup.objects.filter(pk=lookup.pk).update(
            status=ContactLookupStatus.DONE, finished_at=now, credits_used=1, error="", xfindly_account=account,
            people=xfindly.as_people_json(people), extra=extra)
    lookup = ContactLookup.objects.select_related("channel", "company").get(pk=lookup.pk)
    apply_results(lookup)
    if lookup.auto:
        add_all_people(lookup=lookup)
    return lookup


def process_next(owner_id, now=None, http=http_json, sleep=time.sleep) -> bool:
    lookup = _claim(now or timezone.now())
    if lookup is None:
        return False
    try:
        run_lookup(lookup, http=http, sleep=sleep)
    except Exception as exc:  # noqa: BLE001 - 一个失败不影响其他
        logger.exception("查联系人失败：%s", lookup.pk)
        ContactLookup.objects.filter(pk=lookup.pk).update(
            status=ContactLookupStatus.FAILED, finished_at=timezone.now(), error=f"出错了：{exc}"[:300])
    return True


def find_email(*, lookup: ContactLookup, index: int, http=None) -> ContactLookup:
    """AI 找到的人没有邮箱：用 Hunter 按名字查一个，查到扣 1 点，记在这次查询上。"""
    if lookup.status != ContactLookupStatus.DONE or not 0 <= index < len(lookup.people):
        raise ValidationError({"detail": ["找不到这个人。"]})
    person = dict(lookup.people[index])
    if person.get("email"):
        raise ValidationError({"detail": ["这个人已经有邮箱了。"]})
    if not person.get("full_name"):
        raise ValidationError({"detail": ["没有名字，查不了。"]})
    channel = email_finder()
    if channel is None:
        raise ValidationError({"detail": ["按名字查邮箱要先在「全球猎手 → 渠道」里启用 Hunter.io。"]})
    try:
        email, status, score, credits = finder_for(channel, http=http or http_json).find_email(lookup.domain, person["full_name"])
    except FinderError as exc:
        _note_error(channel, exc)
        raise ValidationError({"detail": [str(exc)]}) from exc
    person["email_lookup"] = channel.name
    if email:
        person.update(email=email, email_status=status, confidence=score)
    else:
        person["email_missing"] = True
    people = list(lookup.people)
    people[index] = person
    # 扣的点记到 Hunter 自己的一条查询记录上，渠道用量才对得上
    if credits:
        ContactLookup.objects.create(company=lookup.company, channel=channel, domain=lookup.domain,
                                     requested_by_employee=lookup.requested_by_employee, status=ContactLookupStatus.DONE,
                                     started_at=timezone.now(), finished_at=timezone.now(), credits_used=credits,
                                     people=[person], by_name=True)
    ContactLookup.objects.filter(pk=lookup.pk).update(people=people)
    lookup.refresh_from_db()
    return lookup


def existing_emails(company: LeadCompany) -> set[str]:
    return set(company.contacts.filter(archived_at__isnull=True).exclude(email_normalized="")
               .values_list("email_normalized", flat=True))


def _contact_detail(person: dict, channel_name: str) -> str:
    confidence = person.get("confidence")
    return (f"{person.get('email_lookup') or channel_name}：" + {
        "VALID": "已验证能收信", "RISKY": "对方服务器全收，没法确认", "INVALID": "可能收不到信"}.get(
        person.get("email_status"), "没验证") + (f"，可信度 {confidence}" if confidence else ""))[:200]


def _verified(person: dict) -> bool:
    return (person.get("email_status") or EmailStatus.UNVERIFIED) != EmailStatus.UNVERIFIED


def apply_results(lookup: ContactLookup) -> int:
    """查到的邮箱已经是联系人：把验证结果记到联系人上（原来可能只查过域名）。"""
    count = 0
    for person in lookup.people:
        email = normalize_email(person.get("email") or "")
        if email and _verified(person):
            count += lookup.company.contacts.filter(archived_at__isnull=True, email_normalized=email).update(
                email_status=person["email_status"], email_verified_by=lookup.channel.code,
                email_check_detail=_contact_detail(person, _channel_name(lookup)), email_checked_at=lookup.finished_at or timezone.now())
    return count


def _create_contact(lookup: ContactLookup, person: dict, channel_name: str, now) -> LeadContact:
    email, phone = person.get("email", ""), (person.get("phone") or "")[:80]
    return LeadContact.objects.create(
        company=lookup.company, full_name=person.get("full_name", ""), title=person.get("title", ""), email=email,
        email_status=person.get("email_status") or EmailStatus.UNVERIFIED, email_checked_at=now if email else None,
        email_check_detail=_contact_detail(person, channel_name) if email else "",
        email_verified_by=lookup.channel.code if email and _verified(person) else "",
        is_generic_email=bool(email) and email.split("@")[0].split("+")[0] in GENERIC_LOCAL_PARTS,
        linkedin_url=person.get("linkedin_url", ""), is_decision_maker=bool(person.get("decision_maker")), phone=phone,
        source_system=lookup.channel.code, external_id=f"{lookup.pk.hex[:12]}:{email or phone}"[:150],
    )


def _channel_name(lookup: ContactLookup) -> str:
    return "AI 找关键人" if lookup.channel.code == ai_channel_code() else lookup.channel.name


@transaction.atomic
def add_people(*, lookup: ContactLookup, emails: list[str]) -> int:
    """把勾选的人加进这家公司的联系人。已有的邮箱跳过。"""
    if lookup.status != ContactLookupStatus.DONE:
        raise ValidationError({"detail": ["还没查完。"]})
    wanted = {normalize_email(e) for e in emails} - {""}
    have = existing_emails(lookup.company)
    channel_name, now, added = _channel_name(lookup), timezone.now(), 0
    for person in lookup.people:
        email = person.get("email", "")
        if email not in wanted or email in have:
            continue
        _create_contact(lookup, person, channel_name, now)
        have.add(email)
        added += 1
    return added


def phone_digits(phone) -> str:
    return "".join(ch for ch in str(phone or "") if ch.isdigit())


def existing_phones(company: LeadCompany) -> set[str]:
    return {phone_digits(p) for p in company.contacts.filter(archived_at__isnull=True).exclude(phone="")
            .values_list("phone", flat=True)} - {""}


@transaction.atomic
def add_all_people(*, lookup: ContactLookup) -> int:
    """核验后自动查的：查到的人全加进联系人。有邮箱的按邮箱去重，只有电话的按电话去重；在禁止发送名单里的邮箱不加。"""
    from apps.mailer import queue as send_queue

    have, phones = existing_emails(lookup.company), existing_phones(lookup.company)
    channel_name, now, added = _channel_name(lookup), timezone.now(), 0
    for person in lookup.people:
        email, phone = person.get("email", ""), phone_digits(person.get("phone"))
        if email:
            if email in have or send_queue.is_suppressed(email):
                continue
            have.add(email)
        elif not phone or phone in phones:
            continue
        if phone:
            phones.add(phone)
        _create_contact(lookup, person, channel_name, now)
        added += 1
    return added


# ── 核验后自动查 XFindly ──

AUTO_GRADES = (LeadGrade.A, LeadGrade.B)
# 这些错误是账号或额度的事，自动查的放回去排着，账号能用了再查
AUTO_RETRY_CODES = {"QUOTA", "AUTH", "NO_ACCOUNT"}
AUTO_LATER_CODES = {"RATE_LIMIT", "UNREACHABLE"}
AUTO_LATER_DELAYS = (timedelta(minutes=5), timedelta(minutes=30), timedelta(hours=2))
ALL = "ALL"


def queue_auto_lookup(company: LeadCompany) -> ContactLookup | None:
    """核验完：A、B 级、有负责人、负责人设了每天自动查的数量、有官网域名、还没用 XFindly 查过（失败的不算）
    → 排一次 XFindly 查询，算在负责人头上。当天数量用完的先排着，第二天接着查。"""
    if company.grade not in AUTO_GRADES or not company.owner_employee_id or not company.website_domain or company.archived_at:
        return None
    channel = xfindly.channel()
    if channel is None or not channel.is_enabled:
        return None
    if not XfindlyAutoLimit.objects.filter(employee_id=company.owner_employee_id, daily_limit__gt=0).exists():
        return None
    if company.contact_lookups.filter(channel=channel, by_name=False).exclude(status=ContactLookupStatus.FAILED).exists():
        return None
    return ContactLookup.objects.create(company=company, channel=channel, domain=company.website_domain,
                                        requested_by_employee_id=company.owner_employee_id, auto=True)


def check_before_writing(company: LeadCompany, employee) -> None:
    """写开发信之前：这家还没用 XFindly 查过就先查一次（一家扣 1 次，约 3 秒），查到的人全加进联系人。
    没有官网、渠道没开、额度用完、连不上，都不挡写信。核验后排着的自动查询直接拿来查，不查两遍。"""
    channel = xfindly.channel()
    if not company.website_domain or channel is None or finder_state(channel)[0] != "READY":
        return
    lookups = company.contact_lookups.filter(channel=channel, by_name=False)
    if lookups.filter(status__in=[ContactLookupStatus.DONE, ContactLookupStatus.RUNNING]).exists():
        return
    now = timezone.now()
    lookup = lookups.filter(status=ContactLookupStatus.QUEUED).first()
    if lookup is None:
        lookup = ContactLookup.objects.create(company=company, channel=channel, domain=company.website_domain, started_at=now,
                                              requested_by_employee=employee, status=ContactLookupStatus.RUNNING)
    elif not ContactLookup.objects.filter(pk=lookup.pk, status=ContactLookupStatus.QUEUED).update(
            status=ContactLookupStatus.RUNNING, started_at=now, retry_at=None):
        return  # 后台刚好拿去查了
    try:
        done = run_lookup(ContactLookup.objects.select_related("channel", "company").get(pk=lookup.pk))
        if done.status == ContactLookupStatus.DONE and not done.auto:
            add_all_people(lookup=done)
    except Exception as exc:  # noqa: BLE001 - 查不了照样写信
        logger.exception("写信前查 XFindly 失败：%s", company.pk)
        ContactLookup.objects.filter(pk=lookup.pk, status=ContactLookupStatus.RUNNING).update(
            status=ContactLookupStatus.FAILED, finished_at=timezone.now(), error=f"出错了：{exc}"[:300])


def _day_start(now):
    return timezone.make_aware(datetime.combine(timezone.localtime(now).date(), day_time.min))


def auto_used_today(now=None) -> dict:
    """今天每个业务员已经自动查了几家（开始查了就算，放回去排着的不算）。"""
    rows = ContactLookup.objects.filter(auto=True, started_at__gte=_day_start(now or timezone.now()),
                                        status__in=[ContactLookupStatus.RUNNING, ContactLookupStatus.DONE]) \
        .values("requested_by_employee_id").annotate(n=Count("pk"))
    return {row["requested_by_employee_id"]: row["n"] for row in rows}


def auto_waiting_owners(now):
    """这会儿不能自动查的业务员（今天的数量用完、数量改成 0、没有能用的 XFindly 账号）；XFindly 整个不能用时返回 ALL。"""
    from apps.organizations.models import Employee

    pending = set(ContactLookup.objects.filter(status=ContactLookupStatus.QUEUED, auto=True)
                  .values_list("requested_by_employee_id", flat=True).distinct())
    if not pending:
        return set()
    channel = xfindly.channel()
    if channel is None or finder_state(channel)[0] != "READY":
        return ALL
    limits = dict(XfindlyAutoLimit.objects.filter(employee_id__in=pending - {None}).values_list("employee_id", "daily_limit"))
    used = auto_used_today(now)
    employees = Employee.objects.in_bulk(pending - {None})
    return {owner for owner in pending
            if owner is None or used.get(owner, 0) >= limits.get(owner, 0) or not xfindly.candidates(employees.get(owner))}

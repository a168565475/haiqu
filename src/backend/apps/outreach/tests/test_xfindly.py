import json
import time
from datetime import timedelta
import urllib.parse
from unittest.mock import patch

from cryptography.fernet import Fernet
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.contrib.sessions.backends.db import SessionStore
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from apps.mailer.credentials import encrypt_password
from apps.organizations.models import Employee
from apps.outreach import finders, xfindly
from apps.mailer.models import Suppression
from apps.outreach.models import (ContactLookup, ContactLookupStatus, EmailStatus, Evidence, EvidenceSource, LeadCompany,
                                  LeadContact, SearchChannel, XfindlyAccount, XfindlyAutoLimit)

BASE = "/api/v1/outreach"
FERNET = [Fernet.generate_key().decode()]
META = {"authorization_endpoint": "https://api.51wheatsearch.com/v3/connector/oauth/xfindly/authorize",
        "token_endpoint": "https://api.51wheatsearch.com/v3/connector/oauth/xfindly/token",
        "registration_endpoint": "https://api.51wheatsearch.com/v3/connector/oauth/xfindly/register",
        "revocation_endpoint": "https://api.51wheatsearch.com/v3/connector/oauth/xfindly/revoke"}

CONTACTS = {"company": {"company_id": "domain:acme.de", "domain": "acme.de"}, "items": [
    {"name": "info desk", "position": None, "kp_matched": False, "emails": [{"email": "info@acme.de", "status": "green"}], "phones": ["4930123456"]},
    {"name": "maria schulz", "position": "Head of Purchasing", "kp_matched": True,
     "emails": [{"email": "maria.schulz@acme.de", "status": "green"}], "phones": []},
    {"name": "tom becker", "position": "Product Owner App", "kp_matched": True,
     "emails": [{"email": "tom.becker@acme.de", "status": "yellow"}, {"email": "t*****r@acme.de", "status": None}], "phones": []},
    {"name": "jan vogel", "position": "Lagerist", "kp_matched": False, "emails": [{"email": "jan.vogel@acme.de", "status": "gray"}], "phones": []},
]}
DEEP = {"company": {"company_id": "domain:acme.de", "domain": "acme.de", "name": "acme asia trading ltd"},
        "basic_info": {"company_name": "acme asia trading ltd", "website": "acme.de",
                       "social_media": [{"type": "linkedin", "name": None, "url": "https://www.linkedin.com/company/acme"}]},
        "business_registration": None,
        "exhibitions": [{"company": "acme asia trading ltd", "exhibition_name": "第 137 届广交会 (2025 年春季中国进出口商品交易会)",
                         "country": "HK", "address": "tsim sha tsui", "emails": [], "phones": []}]}
SUMMARY = {"company": {"company_id": "domain:acme.de"}, "direction": "import", "period": {"start": "2025-01-01", "end": "2026-12-31"},
           "customs_companies": [{"name": "acme gmbh", "country": None}],
           "import": {"trade_count": 12, "total_price": 0, "peak_month": "2025-04", "main_countries": ["CN", "VN"], "partner_count": 3,
                      "top_products": [{"hs_code": "940171", "product": "folding chairs"}]}, "export": None}
PARTNERS = {"direction": "import", "customs_companies": [{"name": "acme gmbh", "country": None}],
            "import": {"items": [{"company": "ningbo outdoor co ltd", "country": "CN", "trade_count": 8, "trade_count_percent": "66.67",
                                  "total_price": 0, "total_quantity": 1, "total_weight": 2, "latest_trade_date": "2025-11-02"}]}, "export": None}
QUOTA = {"deep_quota": {"type": "daily", "limit": 500, "used": 4, "remaining": 496, "unlimited": False,
                        "resets_at": "2026-12-16T00:00:00+08:00", "expires_at": "2027-10-09", "status_reason": None}, "summary": "…"}
ACCOUNT = {"account": {"tenant_id": "261252", "display_name": "企业账户"},
           "scopes": ["companies:read", "contacts:read", "company:deepdive", "trade:read", "account:read"]}


class FakeXfindly:
    """假的 XFindly：OAuth 地址 + MCP。tools 里放工具名 → 返回的 data（或 {"error": code}）。"""

    def __init__(self, tools=None, sse=False):
        self.tools = {"get_company_contacts": CONTACTS, "get_company_deep_profile": DEEP, "get_company_trade_summary": SUMMARY,
                      "get_company_trade_top_partners": PARTNERS, "get_quota_status": QUOTA, "get_account_status": ACCOUNT,
                      **(tools or {})}
        self.sse = sse
        self.calls = []  # (url 结尾, 内容)
        self.tokens = {"access-1"}
        self.refresh_ok = True
        self.registrations = 0
        self.per_token = {}  # access token → 覆盖的工具结果（模拟不同账号）

    def __call__(self, method, url, *, body=None, headers=None):
        headers = headers or {}
        if url == xfindly.METADATA_URL:
            return 200, {}, json.dumps(META).encode()
        if url == META["registration_endpoint"]:
            self.registrations += 1
            self.calls.append(("register", json.loads(body)))
            return 201, {}, json.dumps({"client_id": "client-xyz"}).encode()
        if url in (META["token_endpoint"], META["revocation_endpoint"]):
            form = dict(urllib.parse.parse_qsl(body.decode()))
            self.calls.append((url.rsplit("/", 1)[-1], form))
            if url == META["revocation_endpoint"]:
                return 200, {}, b"{}"
            if form["grant_type"] == "refresh_token" and not self.refresh_ok:
                return 400, {}, json.dumps({"error": "invalid_grant"}).encode()
            token = f"access-{len(self.tokens) + 1}"
            self.tokens.add(token)
            return 200, {}, json.dumps({"access_token": token, "refresh_token": "refresh-new", "expires_in": 3600}).encode()
        assert url == xfindly.MCP_URL, url
        token = headers.get("Authorization", "").removeprefix("Bearer ")
        if token not in self.tokens:
            return 401, {}, b""
        message = json.loads(body)
        self.calls.append(("mcp", message.get("method"), (message.get("params") or {}).get("name"), token))
        if "id" not in message:
            return 202, {}, b""
        if message["method"] == "initialize":
            result = {"protocolVersion": xfindly.PROTOCOL_VERSION, "capabilities": {}}
        else:
            name = message["params"]["name"]
            data = self.per_token.get(token, {}).get(name, self.tools.get(name))
            payload = {"ok": False, "error": {"code": data["error"], "message": "未匹配到企业海关数据"}} \
                if isinstance(data, dict) and "error" in data else {"ok": True, "data": data}
            result = {"content": [{"type": "text", "text": json.dumps(payload, ensure_ascii=False)}]}
        reply = {"jsonrpc": "2.0", "id": message["id"], "result": result}
        if self.sse:
            return 200, {"content-type": "text/event-stream", "mcp-session-id": "s1"}, \
                f"event: message\ndata: {json.dumps(reply)}\n\n".encode()
        return 200, {"content-type": "application/json", "mcp-session-id": "s1"}, json.dumps(reply).encode()

    def tool_calls(self):
        return [c[2] for c in self.calls if c[0] == "mcp" and c[1] == "tools/call"]


def grant(user, *codes):
    for code in codes:
        app_label, codename = code.split(".")
        user.user_permissions.add(Permission.objects.get(content_type__app_label=app_label, codename=codename))


def make_account(tenant="261252", token="access-1", owner=None, remaining=496, expires_in=3600):
    return XfindlyAccount.objects.create(
        tenant_id=tenant, label="企业账户", owner_employee=owner, quota={"remaining": remaining},
        token_ciphertext=encrypt_password(json.dumps({"access_token": token, "refresh_token": f"refresh-{tenant}",
                                                      "expires_at": time.time() + expires_in})))


@override_settings(OUTREACH_MAILBOX_FERNET_KEYS=FERNET, OUTREACH_PUBLIC_BASE_URL="https://erp.example.com")
class XfindlyConnectTests(TestCase):
    def setUp(self):
        self.fake = FakeXfindly()
        self.employee = Employee.objects.create(user=get_user_model().objects.create_user(username="xf_admin"),
                                                employee_code="XF_ADMIN", display_name="管理员")

    def test_connect_registers_once_and_saves_account(self):
        session = SessionStore()
        url = xfindly.start_connect(session, http=self.fake)
        params = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(url).query))
        self.assertTrue(url.startswith(META["authorization_endpoint"]))
        self.assertEqual((params["client_id"], params["redirect_uri"], params["code_challenge_method"], params["resource"]),
                         ("client-xyz", "https://erp.example.com/api/v1/outreach/xfindly/callback/", "S256", xfindly.MCP_URL))
        self.assertNotIn("crm:write", params["scope"])
        registration = self.fake.calls[0][1]
        self.assertEqual((registration["token_endpoint_auth_method"], registration["redirect_uris"]),
                         ("none", ["https://erp.example.com/api/v1/outreach/xfindly/callback/"]))
        xfindly.start_connect(SessionStore(), http=self.fake)
        self.assertEqual(self.fake.registrations, 1)  # 第二个账号不再注册

        account = xfindly.finish_connect(session, {"code": "c1", "state": params["state"]}, employee=self.employee, http=self.fake)
        token_call = next(form for name, form in self.fake.calls if name == "token")
        self.assertEqual((token_call["grant_type"], token_call["code"], token_call["client_id"]), ("authorization_code", "c1", "client-xyz"))
        self.assertTrue(token_call["code_verifier"])
        self.assertEqual((account.tenant_id, account.label, account.connected_by_employee, account.quota["remaining"]),
                         ("261252", "企业账户", self.employee, 496))
        self.assertNotIn("access-2", account.token_ciphertext)
        self.assertTrue(SearchChannel.objects.get(code=xfindly.CHANNEL_CODE).is_enabled)
        self.assertNotIn(xfindly.SESSION_KEY, session)

    def test_bad_state_and_denied(self):
        session = SessionStore()
        xfindly.start_connect(session, http=self.fake)
        with self.assertRaises(xfindly.XfindlyError) as caught:
            xfindly.finish_connect(session, {"code": "c1", "state": "wrong"}, employee=None, http=self.fake)
        self.assertEqual(caught.exception.code, "BAD_STATE")
        with self.assertRaises(xfindly.XfindlyError) as caught:
            xfindly.finish_connect(SessionStore(), {"error": "access_denied"}, employee=None, http=self.fake)
        self.assertEqual(caught.exception.code, "DENIED")
        self.assertFalse(XfindlyAccount.objects.exists())

    def test_expired_token_is_refreshed_and_failed_refresh_needs_reauth(self):
        xfindly._register(SearchChannel.objects.get(code=xfindly.CHANNEL_CODE), self.fake)
        account = make_account(expires_in=-10)
        xfindly.refresh_quota(account, http=self.fake)
        refresh = next(form for name, form in self.fake.calls if name == "token")
        self.assertEqual((refresh["grant_type"], refresh["refresh_token"]), ("refresh_token", "refresh-261252"))
        self.assertEqual(xfindly._tokens(XfindlyAccount.objects.get(pk=account.pk))["refresh_token"], "refresh-new")

        other = make_account(tenant="999", token="revoked", expires_in=3600)
        self.fake.refresh_ok = False
        with self.assertRaises(xfindly.XfindlyError) as caught:
            xfindly.refresh_quota(other, http=self.fake)  # 401 → 强制续期 → 续期也失败
        self.assertEqual(caught.exception.code, "AUTH")
        self.assertTrue(XfindlyAccount.objects.get(pk=other.pk).needs_reauth)
        self.assertEqual(xfindly.state(), (True, ""))

    def test_sse_replies_are_read(self):
        fake = FakeXfindly(sse=True)
        data = xfindly.McpSession("access-1", fake).open().call("get_quota_status", {})
        self.assertEqual(data["deep_quota"]["remaining"], 496)


@override_settings(OUTREACH_MAILBOX_FERNET_KEYS=FERNET, OUTREACH_PUBLIC_BASE_URL="https://erp.example.com")
class XfindlyLookupTests(TestCase):
    def setUp(self):
        self.fake = FakeXfindly()
        self.channel = SearchChannel.objects.get(code=xfindly.CHANNEL_CODE)
        xfindly._register(self.channel, self.fake)
        self.channel.refresh_from_db()
        self.channel.is_enabled = True
        self.channel.save()
        self.seller = Employee.objects.create(user=get_user_model().objects.create_user(username="xf_seller"),
                                              employee_code="XF_SELLER", display_name="业务员")
        self.company = LeadCompany.objects.create(name="Acme", website_url="https://acme.de")

    def run_lookup(self):
        lookup = finders.request_lookup(company=self.company, employee=self.seller, channel_code=xfindly.CHANNEL_CODE)
        with patch.object(xfindly, "http_request", self.fake):
            finders.process_next(None)
        return ContactLookup.objects.get(pk=lookup.pk)

    def test_lookup_people_extra_and_evidence(self):
        account = make_account()
        self.assertIn(xfindly.CHANNEL_CODE, [f["code"] for f in finders.available()])
        lookup = self.run_lookup()
        self.assertEqual((lookup.status, lookup.credits_used, lookup.xfindly_account_id), (ContactLookupStatus.DONE, 1, account.pk))
        people = lookup.people
        self.assertEqual([p["email"] for p in people],
                         ["maria.schulz@acme.de", "tom.becker@acme.de", "info@acme.de", "jan.vogel@acme.de"])
        first = people[0]
        self.assertEqual((first["full_name"], first["title"], first["email_status"], first["decision_maker"]),
                         ("Maria Schulz", "Head of Purchasing", EmailStatus.VALID, True))
        self.assertEqual((people[1]["email_status"], people[3]["email_status"]), (EmailStatus.RISKY, EmailStatus.INVALID))
        self.assertEqual(people[2]["phone"], "4930123456")
        self.assertEqual(self.fake.tool_calls()[:4], ["get_company_contacts", "get_company_deep_profile",
                                                      "get_company_trade_summary", "get_company_trade_top_partners"])
        extra = lookup.extra
        self.assertEqual(extra["exhibitions"][0]["company"], "Acme Asia Trading Ltd")
        self.assertEqual(extra["customs"]["suppliers"][0], {"company": "Ningbo Outdoor Co Ltd", "country": "CN", "trade_count": 8,
                                                           "latest_trade_date": "2025-11-02"})
        evidence = list(Evidence.objects.filter(company=self.company, source_type=EvidenceSource.XFINDLY).values_list("excerpt", flat=True))
        self.assertEqual(len(evidence), 2)
        self.assertTrue(any("广交会" in e and "Acme Asia Trading Ltd" in e for e in evidence))
        self.assertTrue(any("12 import shipments" in e and "Ningbo Outdoor" in e and "Acme Gmbh" in e for e in evidence))

        # 30 天内再查直接用上次结果，不再调 XFindly
        calls = len(self.fake.calls)
        again = finders.request_lookup(company=self.company, employee=self.seller, channel_code=xfindly.CHANNEL_CODE)
        self.assertEqual((again.pk, len(self.fake.calls)), (lookup.pk, calls))

        added = finders.add_people(lookup=lookup, emails=["info@acme.de", "maria.schulz@acme.de"])
        self.assertEqual(added, 2)
        info = LeadContact.objects.get(email_normalized="info@acme.de")
        self.assertEqual((info.phone, info.is_generic_email, info.source_system), ("4930123456", True, xfindly.CHANNEL_CODE))

    def test_no_customs_data_is_fine(self):
        self.fake.tools["get_company_trade_summary"] = {"error": "NOT_FOUND"}
        self.fake.tools["get_company_deep_profile"] = {"error": "NOT_FOUND"}
        make_account()
        lookup = self.run_lookup()
        self.assertEqual(lookup.status, ContactLookupStatus.DONE)
        self.assertIsNone(lookup.extra["customs"])
        self.assertNotIn("get_company_trade_top_partners", self.fake.tool_calls())
        self.assertFalse(Evidence.objects.filter(company=self.company).exists())

    def test_own_account_first_then_shared_when_quota_runs_out(self):
        shared = make_account(tenant="shared", token="access-1", remaining=100)
        own = make_account(tenant="own", token="access-own", owner=self.seller, remaining=5)
        self.fake.tokens.add("access-own")
        self.assertEqual(xfindly.candidates(self.seller), [own, shared])
        self.assertEqual(xfindly.candidates(None), [shared])  # 别人用不到指定给业务员的账号
        self.fake.per_token["access-own"] = {"get_company_contacts": {"error": "INSUFFICIENT_QUOTA"},
                                             "get_quota_status": {**QUOTA, "deep_quota": {**QUOTA["deep_quota"], "remaining": 0,
                                                                                          "resets_at": "2099-01-01T00:00:00+08:00"}}}
        lookup = self.run_lookup()
        self.assertEqual((lookup.status, lookup.xfindly_account_id), (ContactLookupStatus.DONE, shared.pk))
        own.refresh_from_db()
        self.assertIsNotNone(own.exhausted_until)
        self.assertEqual(xfindly.candidates(self.seller), [shared])  # 自己的账号今天用完了

    def test_state_without_usable_account(self):
        make_account().delete()
        self.assertEqual(finders.finder_state(self.channel)[0], "NOT_READY")
        account = make_account()
        XfindlyAccount.objects.filter(pk=account.pk).update(needs_reauth=True)
        self.assertEqual(finders.finder_state(self.channel), ("NOT_READY", "XFindly 账号都要重新连接"))


PHONE_ONLY = {"name": "li lei", "position": "Buyer", "kp_matched": True, "emails": [], "phones": ["+86 138 0000 0000"]}


@override_settings(OUTREACH_MAILBOX_FERNET_KEYS=FERNET, OUTREACH_PUBLIC_BASE_URL="https://erp.example.com")
class XfindlyAutoTests(TestCase):
    """核验后自动查：A、B 级、按负责人每天的数量、查完全加进联系人。"""

    def setUp(self):
        self.fake = FakeXfindly({"get_company_contacts": {**CONTACTS, "items": CONTACTS["items"] + [PHONE_ONLY]}})
        self.channel = SearchChannel.objects.get(code=xfindly.CHANNEL_CODE)
        xfindly._register(self.channel, self.fake)
        SearchChannel.objects.filter(pk=self.channel.pk).update(is_enabled=True)
        self.seller = Employee.objects.create(user=get_user_model().objects.create_user(username="xf_auto"),
                                              employee_code="XF_AUTO", display_name="业务员")
        self.company = LeadCompany.objects.create(name="Acme", website_url="https://acme.de", grade="A", owner_employee=self.seller)

    def make_company(self, name, domain, grade="B", owner=True):
        return LeadCompany.objects.create(name=name, website_url=f"https://{domain}", grade=grade,
                                          owner_employee=self.seller if owner else None)

    def work(self, now=None):
        with patch.object(xfindly, "http_request", self.fake):
            return finders.process_next(None, now=now)

    def test_who_gets_queued(self):
        self.assertIsNone(finders.queue_auto_lookup(self.company))  # 负责人没设每天数量
        XfindlyAutoLimit.objects.create(employee=self.seller, daily_limit=2)
        lookup = finders.queue_auto_lookup(self.company)
        self.assertEqual((lookup.auto, lookup.domain, lookup.requested_by_employee), (True, "acme.de", self.seller))
        self.assertIsNone(finders.queue_auto_lookup(self.company))  # 已经排着
        self.assertIsNone(finders.queue_auto_lookup(self.make_company("C Shop", "c.test", grade="C")))
        self.assertIsNone(finders.queue_auto_lookup(self.make_company("Nobody", "nobody.test", owner=False)))
        self.assertIsNotNone(finders.queue_auto_lookup(self.make_company("B Shop", "b.test")))
        ContactLookup.objects.filter(pk=lookup.pk).update(status=ContactLookupStatus.FAILED)
        self.assertIsNotNone(finders.queue_auto_lookup(self.company))  # 上次失败可以再排
        XfindlyAutoLimit.objects.filter(employee=self.seller).update(daily_limit=0)
        self.assertIsNone(finders.queue_auto_lookup(self.make_company("B2", "b2.test")))

    def test_adds_everyone_and_keeps_to_the_daily_number(self):
        make_account()
        XfindlyAutoLimit.objects.create(employee=self.seller, daily_limit=1)
        LeadContact.objects.create(company=self.company, full_name="Maria", email="maria.schulz@acme.de")
        Suppression.objects.create(email="tom.becker@acme.de", reason="UNSUBSCRIBE")
        first = finders.queue_auto_lookup(self.company)
        second = finders.queue_auto_lookup(self.make_company("Other", "other.de"))
        manual = finders.request_lookup(company=self.make_company("Manual", "manual.de"), employee=self.seller,
                                        channel_code=xfindly.CHANNEL_CODE)

        self.assertTrue(self.work())
        self.assertEqual(ContactLookup.objects.get(pk=first.pk).status, ContactLookupStatus.DONE)
        contacts = {(c.email, c.phone) for c in self.company.contacts.all()}
        self.assertEqual(contacts, {("maria.schulz@acme.de", ""), ("info@acme.de", "4930123456"), ("jan.vogel@acme.de", ""),
                                    ("", "+86 138 0000 0000")})  # 已有的不重复、退订的不加、只有电话的也加
        phone_only = self.company.contacts.get(email="")
        self.assertEqual((phone_only.full_name, phone_only.title, phone_only.is_decision_maker), ("Li Lei", "Buyer", True))

        self.assertTrue(self.work())  # 今天的 1 家用完了：自动查的排着，手动查的照常
        self.assertEqual(ContactLookup.objects.get(pk=manual.pk).status, ContactLookupStatus.DONE)
        self.assertFalse(self.work())
        self.assertEqual(ContactLookup.objects.get(pk=second.pk).status, ContactLookupStatus.QUEUED)
        self.assertEqual(finders.auto_used_today(), {self.seller.pk: 1})

        self.assertTrue(self.work(now=timezone.now() + timedelta(days=1)))  # 第二天接着查
        self.assertEqual(ContactLookup.objects.get(pk=second.pk).status, ContactLookupStatus.DONE)
        payload = self.client_payload(self.company)
        self.assertTrue(all(p["added"] for p in payload["people"] if p["email"] != "tom.becker@acme.de"))

    def client_payload(self, company):
        grant(self.seller.user, "outreach.view_leadcompany", "outreach.change_leadcompany")
        client = APIClient()
        client.force_login(self.seller.user)
        return client.get(f"{BASE}/companies/{company.pk}/contact-lookup/").data["data"]["lookup"]

    def test_waits_while_xfindly_cannot_be_used(self):
        XfindlyAutoLimit.objects.create(employee=self.seller, daily_limit=5)
        lookup = finders.queue_auto_lookup(self.company)
        self.assertFalse(self.work())  # 还没连账号：排着，不算失败
        self.assertEqual(ContactLookup.objects.get(pk=lookup.pk).status, ContactLookupStatus.QUEUED)
        account = make_account()
        self.fake.tools["get_company_contacts"] = {"error": "INSUFFICIENT_QUOTA"}
        self.fake.tools["get_quota_status"] = {**QUOTA, "deep_quota": {**QUOTA["deep_quota"], "remaining": 0,
                                                                        "resets_at": "2099-01-01T00:00:00+08:00"}}
        self.assertTrue(self.work())  # 额度用完：放回去排着
        lookup.refresh_from_db()
        self.assertEqual((lookup.status, lookup.started_at), (ContactLookupStatus.QUEUED, None))
        account.refresh_from_db()
        self.assertIsNotNone(account.exhausted_until)
        self.assertFalse(self.work())
        self.assertEqual(finders.auto_used_today(), {})

    def test_rate_limit_and_outage_try_again_later(self):
        make_account()
        XfindlyAutoLimit.objects.create(employee=self.seller, daily_limit=5)
        lookup = finders.queue_auto_lookup(self.company)
        failures = [("RATE_LIMIT", 429), ("UNREACHABLE", None)]

        def flaky(method, url, **kwargs):
            if url == xfindly.MCP_URL and failures:
                code, status = failures[0]
                if status:
                    return status, {}, b""
                raise xfindly.XfindlyError(code, "连不上 XFindly：timed out")
            return self.fake(method, url, **kwargs)

        now = timezone.now()
        with patch.object(xfindly, "http_request", flaky):
            self.assertTrue(finders.process_next(None, now=now))  # 限流：5 分钟后再查，不算失败、不占今天的数量
            lookup.refresh_from_db()
            self.assertEqual((lookup.status, lookup.started_at, lookup.retries), (ContactLookupStatus.QUEUED, None, 1))
            self.assertIn("5 分钟后再查", lookup.error)
            self.assertEqual(finders.auto_used_today(), {})
            self.assertFalse(finders.process_next(None, now=now + timedelta(minutes=1)))  # 没到时间
            failures.pop(0)
            self.assertTrue(finders.process_next(None, now=now + timedelta(minutes=6)))  # 连不上：30 分钟后再查
            lookup.refresh_from_db()
            self.assertEqual((lookup.status, lookup.retries), (ContactLookupStatus.QUEUED, 2))
            self.assertIn("30 分钟后再查", lookup.error)
            failures.pop(0)
            self.assertTrue(finders.process_next(None, now=now + timedelta(minutes=40)))
        lookup.refresh_from_db()
        self.assertEqual(lookup.status, ContactLookupStatus.DONE)
        self.assertTrue(self.company.contacts.exists())

    def test_gives_up_after_three_tries_and_manual_fails_at_once(self):
        make_account()
        XfindlyAutoLimit.objects.create(employee=self.seller, daily_limit=5)
        auto = finders.queue_auto_lookup(self.company)
        ContactLookup.objects.filter(pk=auto.pk).update(retries=len(finders.AUTO_LATER_DELAYS))
        manual = finders.request_lookup(company=self.make_company("Manual", "manual.de"), employee=self.seller,
                                        channel_code=xfindly.CHANNEL_CODE)
        limited = lambda method, url, **kw: (429, {}, b"") if url == xfindly.MCP_URL else self.fake(method, url, **kw)  # noqa: E731
        with patch.object(xfindly, "http_request", limited):
            self.assertTrue(finders.process_next(None))
            self.assertTrue(finders.process_next(None))
        self.assertEqual(ContactLookup.objects.get(pk=auto.pk).status, ContactLookupStatus.FAILED)
        self.assertEqual(ContactLookup.objects.get(pk=manual.pk).status, ContactLookupStatus.FAILED)


@override_settings(OUTREACH_MAILBOX_FERNET_KEYS=FERNET, OUTREACH_PUBLIC_BASE_URL="https://erp.example.com")
class XfindlyApiTests(TestCase):
    def setUp(self):
        self.fake = FakeXfindly()
        self.user = get_user_model().objects.create_user(username="xf_api")
        self.employee = Employee.objects.create(user=self.user, employee_code="XF_API", display_name="管理员")
        grant(self.user, "outreach.view_searchsettings", "outreach.change_searchsettings")
        self.client = APIClient()
        self.client.force_login(self.user)

    def channel_row(self, response):
        return next(c for c in response.data["data"]["channels"] if c["code"] == xfindly.CHANNEL_CODE)

    def test_connect_callback_and_manage_accounts(self):
        with patch.object(xfindly, "http_request", self.fake):
            started = self.client.post(f"{BASE}/search/xfindly/connect/")
            self.assertEqual(started.status_code, 200, started.data)
            state = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(started.data["url"]).query))["state"]
            back = self.client.get(f"{BASE}/xfindly/callback/", {"code": "c1", "state": state})
        self.assertEqual(back.status_code, 302)
        self.assertTrue(back["Location"].startswith("https://erp.example.com/outreach/search?xfindly=ok"))
        account = XfindlyAccount.objects.get()

        row = self.channel_row(self.client.get(f"{BASE}/search/"))
        self.assertTrue(row["oauth"])
        self.assertEqual([(a["label"], a["quota"]["remaining"], a["owner_id"]) for a in row["accounts"]], [("企业账户", 496, None)])
        self.assertNotIn("access", json.dumps(row, default=str))

        changed = self.client.patch(f"{BASE}/search/xfindly/accounts/{account.pk}/", {"owner_id": str(self.employee.pk)}, format="json")
        self.assertEqual(changed.status_code, 200, changed.data)
        self.assertEqual(self.channel_row(changed)["accounts"][0]["owner_name"], "管理员")
        with patch.object(xfindly, "http_request", self.fake):
            self.assertEqual(self.client.post(f"{BASE}/search/xfindly/accounts/{account.pk}/refresh/").status_code, 200)
            removed = self.client.delete(f"{BASE}/search/xfindly/accounts/{account.pk}/")
        self.assertEqual(removed.status_code, 200)
        self.assertEqual(self.channel_row(removed)["accounts"], [])
        self.assertIn("revoke", [c[0] for c in self.fake.calls])

    def test_auto_daily_numbers(self):
        grant(self.user, "outreach.view_leadcompany")
        row = self.channel_row(self.client.get(f"{BASE}/search/"))
        mine = next(r for r in row["auto_limits"] if r["employee_id"] == str(self.employee.pk))
        self.assertEqual((mine["name"], mine["daily_limit"], mine["used_today"], mine["queued"]), ("管理员", 0, 0, 0))
        url = f"{BASE}/search/xfindly/auto-limits/"
        changed = self.client.patch(url, {"employee_id": str(self.employee.pk), "daily_limit": 20}, format="json")
        self.assertEqual(changed.status_code, 200, changed.data)
        mine = next(r for r in self.channel_row(changed)["auto_limits"] if r["employee_id"] == str(self.employee.pk))
        self.assertEqual(mine["daily_limit"], 20)
        self.assertEqual(XfindlyAutoLimit.objects.get(employee=self.employee).daily_limit, 20)
        self.assertEqual(self.client.patch(url, {"employee_id": str(self.employee.pk), "daily_limit": -1}, format="json").status_code, 400)

        viewer = get_user_model().objects.create_user(username="xf_auto_ro")
        Employee.objects.create(user=viewer, employee_code="XF_AUTO_RO", display_name="只读")
        grant(viewer, "outreach.view_searchsettings")
        client = APIClient()
        client.force_login(viewer)
        self.assertEqual(client.patch(url, {"employee_id": str(self.employee.pk), "daily_limit": 1}, format="json").status_code, 403)

    def test_callback_with_stale_state_goes_back_with_reason(self):
        back = self.client.get(f"{BASE}/xfindly/callback/", {"code": "c1", "state": "x"})
        self.assertEqual(back.status_code, 302)
        self.assertIn("xfindly=error", back["Location"])

    def test_viewer_cannot_connect_or_manage(self):
        viewer = get_user_model().objects.create_user(username="xf_viewer")
        Employee.objects.create(user=viewer, employee_code="XF_VIEWER", display_name="只读")
        grant(viewer, "outreach.view_searchsettings")
        client = APIClient()
        client.force_login(viewer)
        self.assertEqual(client.post(f"{BASE}/search/xfindly/connect/").status_code, 403)
        account = make_account()
        self.assertEqual(client.patch(f"{BASE}/search/xfindly/accounts/{account.pk}/", {"owner_id": None}, format="json").status_code, 403)
        back = client.get(f"{BASE}/xfindly/callback/", {"code": "c1", "state": "x"})
        self.assertIn("xfindly=error", back["Location"])

    def test_credentials_cannot_be_typed_for_xfindly(self):
        channel = SearchChannel.objects.get(code=xfindly.CHANNEL_CODE)
        page = self.client.get(f"{BASE}/search/")
        version = self.channel_row(page)["version"]
        bad = self.client.patch(f"{BASE}/search/channels/{channel.pk}/", {"credentials": {"api_key": "x"}}, format="json",
                                HTTP_IF_MATCH=version)
        self.assertEqual(bad.status_code, 400)
        enable = self.client.patch(f"{BASE}/search/channels/{channel.pk}/", {"is_enabled": True}, format="json", HTTP_IF_MATCH=version)
        self.assertEqual(enable.status_code, 400)  # 还没连账号

from decimal import Decimal
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APIClient, APITestCase

from apps.mailer.models import Mailbox, OutboundMessage, Suppression
from apps.organizations.models import Employee
from apps.outreach.models import LeadCompany, LeadContact

BASE = "/api/v1/outreach"


def grant(user, *codes):
    for code in codes:
        app_label, codename = code.split(".")
        user.user_permissions.add(Permission.objects.get(content_type__app_label=app_label, codename=codename))


class OutreachApiTests(APITestCase):
    def setUp(self):
        users = get_user_model()
        self.user = users.objects.create_user(username="outreach_api_user")
        self.employee = Employee.objects.create(user=self.user, employee_code="OUTREACH_API", display_name="获客测试员工")
        grant(self.user, "outreach.view_leadcompany", "outreach.add_leadcompany", "mailer.view_suppression",
              "mailer.add_suppression", "mailer.view_outboundmessage")
        self.client = APIClient(enforce_csrf_checks=True)
        self.client.force_login(self.user)
        self.client.get("/api/auth/me/")
        self.csrf = self.client.cookies.get("csrftoken")

    def post(self, path, data):
        headers = {"HTTP_X_CSRFTOKEN": self.csrf.value} if self.csrf else {}
        return self.client.post(path, data, format="json", **headers)

    def test_create_company_with_contact_and_list(self):
        response = self.post(f"{BASE}/companies/", {
            "name": "Acme Outdoor", "website_url": "https://www.acme.com/about", "country_code": "de",
            "company_type": "IMPORTER", "contact": {"full_name": "Anna", "email": " Anna@Acme.com ", "title": "Buyer"},
        })
        self.assertEqual(response.status_code, 201, response.data)
        data = response.data["data"]
        self.assertEqual((data["website_domain"], data["country_code"], data["owner"]["display_name"]), ("acme.com", "DE", "获客测试员工"))
        self.assertEqual(data["contacts"][0]["email"], "anna@acme.com")

        listing = self.client.get(f"{BASE}/companies/", {"q": "acme"})
        self.assertEqual(listing.status_code, 200)
        self.assertEqual(listing.data["meta"]["total"], 1)
        self.assertEqual(listing.data["data"][0]["contact_count"], 1)
        detail = self.client.get(f"{BASE}/companies/{data['id']}/")
        self.assertEqual(detail.data["data"]["contacts"][0]["title"], "Buyer")

    def test_duplicate_domain_and_bad_email_are_rejected(self):
        LeadCompany.objects.create(name="Acme", website_url="acme.com")
        response = self.post(f"{BASE}/companies/", {"name": "Acme 2", "website_url": "http://www.ACME.com"})
        self.assertEqual(response.status_code, 400)
        self.assertIn("已属于公司", str(response.data))
        response = self.post(f"{BASE}/companies/", {"name": "Beta", "contact": {"email": "not-an-email"}})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(LeadCompany.objects.count(), 1)

    def test_suppressions_add_and_list(self):
        response = self.post(f"{BASE}/suppressions/", {"email": "Bob@Example.com", "detail": "客户要求"})
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(response.data["data"]["reason"], "MANUAL")
        self.assertEqual(self.post(f"{BASE}/suppressions/", {"email": "bob@example.com"}).status_code, 400)
        self.assertEqual(self.post(f"{BASE}/suppressions/", {}).status_code, 400)
        self.assertEqual(self.post(f"{BASE}/suppressions/", {"domain": "@Spam.com"}).status_code, 201)
        listing = self.client.get(f"{BASE}/suppressions/", {"q": "example"})
        self.assertEqual([r["email"] for r in listing.data["data"]], ["bob@example.com"])
        row = Suppression.objects.get(email="bob@example.com")
        self.assertEqual(self.client.delete(f"{BASE}/suppressions/{row.pk}/").status_code, 404)

    def test_outbound_messages_list(self):
        mine = Mailbox.objects.create(email_address="me@hitree.test", display_name="Me", smtp_host="mailpit",
                                      owner_employee=self.employee)
        other = Employee.objects.create(user=get_user_model().objects.create_user(username="other_seller"),
                                        employee_code="OTHER_SELLER", display_name="别的业务员")
        theirs = Mailbox.objects.create(email_address="them@hitree.test", display_name="Them", smtp_host="mailpit",
                                        owner_employee=other)
        OutboundMessage.objects.create(idempotency_key="k1", mailbox=mine, from_address="me@hitree.test",
                                       to_address="b@y.com", subject="Hi", status="SENT", sent_at=timezone.now())
        hidden = OutboundMessage.objects.create(idempotency_key="k2", mailbox=theirs, from_address="them@hitree.test",
                                                to_address="c@y.com", subject="Hello", status="SENT", sent_at=timezone.now())
        listing = self.client.get(f"{BASE}/outbound-messages/")
        self.assertEqual([row["to_address"] for row in listing.data["data"]], ["b@y.com"])  # 别人发的看不到
        self.assertEqual(listing.data["data"][0]["status_label"], "已发送")
        self.assertEqual(self.client.get(f"{BASE}/outbound-messages/{hidden.pk}/").status_code, 404)
        grant(self.user, "outreach.review_all_sequences")
        self.user = get_user_model().objects.get(pk=self.user.pk)  # 清掉权限缓存
        self.client.force_login(self.user)
        self.assertEqual(len(self.client.get(f"{BASE}/outbound-messages/").data["data"]), 2)  # 管理员看全部

    def test_outbound_messages_by_owner(self):
        from apps.outreach.models import Draft, Sequence

        users = get_user_model()
        other = Employee.objects.create(user=users.objects.create_user(username="other_seller2"),
                                        employee_code="OTHER_SELLER2", display_name="别的业务员")
        shared = Mailbox.objects.create(email_address="shared@hitree.test", display_name="Shared", smtp_host="mailpit")
        mine = Mailbox.objects.create(email_address="me@hitree.test", display_name="Me", smtp_host="mailpit",
                                      owner_employee=self.employee)
        plain = OutboundMessage.objects.create(idempotency_key="k1", mailbox=mine, from_address="me@hitree.test",
                                               to_address="b@y.com", subject="Hi", status="SENT", sent_at=timezone.now())
        letter = OutboundMessage.objects.create(idempotency_key="k2", mailbox=shared, from_address="shared@hitree.test",
                                                to_address="c@y.com", subject="Hello", status="SENT", sent_at=timezone.now())
        company = LeadCompany.objects.create(name="Buyer GmbH", country_code="DE", owner_employee=other)
        contact = LeadContact.objects.create(company=company, email="c@y.com")
        sequence = Sequence.objects.create(contact=contact, owner_employee=other, mailbox=shared, to_email="c@y.com")
        Draft.objects.create(sequence=sequence, step_number=1, subject="Hello", body="Hi", outbound_message=letter)
        OutboundMessage.objects.create(idempotency_key="k3", mailbox=shared, from_address="shared@hitree.test",
                                       to_address="d@y.com", subject="Nobody", status="SENT", sent_at=timezone.now())

        # 业务员只看自己的，没有业务员筛选项，带 owner 也不起作用
        self.assertEqual(self.client.get(f"{BASE}/outbound-messages/options/").data["data"]["owners"], [])
        rows = self.client.get(f"{BASE}/outbound-messages/", {"owner": str(other.pk)}).data["data"]
        self.assertEqual([(r["to_address"], r["owner_name"]) for r in rows], [("b@y.com", "获客测试员工")])

        grant(self.user, "outreach.review_all_sequences")
        self.user = users.objects.get(pk=self.user.pk)
        self.client.force_login(self.user)
        owners = self.client.get(f"{BASE}/outbound-messages/options/").data["data"]["owners"]
        self.assertEqual({o["label"] for o in owners}, {"获客测试员工", "别的业务员"})
        rows = self.client.get(f"{BASE}/outbound-messages/").data["data"]
        self.assertEqual({r["to_address"]: r["owner_name"] for r in rows},
                         {"b@y.com": "获客测试员工", "c@y.com": "别的业务员", "d@y.com": ""})
        rows = self.client.get(f"{BASE}/outbound-messages/", {"owner": str(other.pk)}).data["data"]
        self.assertEqual([r["to_address"] for r in rows], ["c@y.com"])  # 开发信按开发信的负责人算，不按公用邮箱
        self.assertEqual(self.client.get(f"{BASE}/outbound-messages/", {"owner": "bad"}).data["data"], [])
        self.assertEqual(self.client.get(f"{BASE}/outbound-messages/{letter.pk}/").data["data"]["owner_name"], "别的业务员")
        self.assertEqual(self.client.get(f"{BASE}/outbound-messages/{plain.pk}/").data["data"]["owner_name"], "获客测试员工")

    def test_outbound_reason_is_chinese(self):
        mine = Mailbox.objects.create(email_address="me@hitree.test", display_name="Me", smtp_host="mailpit",
                                      owner_employee=self.employee)
        OutboundMessage.objects.create(idempotency_key="k1", mailbox=mine, from_address="me@hitree.test", to_address="b@y.com",
                                       subject="Hi", status="QUEUED", error_code="OUTSIDE_WINDOW",
                                       error_detail="对方当地时间不在工作时间，顺延到对方下一个工作时间。")
        OutboundMessage.objects.create(idempotency_key="k2", mailbox=mine, from_address="me@hitree.test", to_address="c@y.com",
                                       subject="Hi", status="CANCELLED", error_code="SEQUENCE_STOPPED")
        rows = {row["to_address"]: row["error_text"] for row in self.client.get(f"{BASE}/outbound-messages/").data["data"]}
        self.assertEqual(rows, {"b@y.com": "对方当地时间不在工作时间，顺延到对方下一个工作时间。",
                                "c@y.com": "开发信已停止，后面的信不再发送。"})

    def test_permissions_and_csrf(self):
        other = get_user_model().objects.create_user(username="outreach_viewer")
        Employee.objects.create(user=other, employee_code="OUTREACH_VIEWER", display_name="只读员工")
        grant(other, "outreach.view_leadcompany")
        client = APIClient(enforce_csrf_checks=True)
        client.force_login(other)
        self.assertEqual(client.get(f"{BASE}/companies/").status_code, 200)
        self.assertEqual(client.get(f"{BASE}/suppressions/").status_code, 403)
        client.get("/api/auth/me/")
        token = client.cookies.get("csrftoken")
        headers = {"HTTP_X_CSRFTOKEN": token.value} if token else {}
        self.assertEqual(client.post(f"{BASE}/companies/", {"name": "X"}, format="json", **headers).status_code, 403)
        # 已登录但不带 CSRF 的写请求被拒
        no_csrf = APIClient(enforce_csrf_checks=True)
        no_csrf.force_login(self.user)
        self.assertEqual(no_csrf.post(f"{BASE}/companies/", {"name": "X"}, format="json").status_code, 403)
        self.client.logout()
        self.assertEqual(self.client.get(f"{BASE}/companies/").status_code, 401)
        self.assertEqual(LeadContact.objects.count(), 0)


class SendPagesApiTests(APITestCase):
    def setUp(self):
        from apps.mailer.models import Mailbox, SecurityMode
        self.user = get_user_model().objects.create_user(username="send_api_user")
        Employee.objects.create(user=self.user, employee_code="SEND_API", display_name="发信测试员工")
        grant(self.user, "mailer.view_outboundmessage", "mailer.change_outboundmessage", "mailer.view_sendsettings",
              "mailer.change_sendsettings", "mailer.change_mailbox")
        self.client = APIClient(enforce_csrf_checks=True)
        self.client.force_login(self.user)
        self.client.get("/api/auth/me/")
        token = self.client.cookies.get("csrftoken")
        self.headers = {"HTTP_X_CSRFTOKEN": token.value} if token else {}
        self.mailbox = Mailbox.objects.create(email_address="anna@hitree.test", display_name="Anna", username="",
                                              smtp_host="mailpit", smtp_security=SecurityMode.NONE, is_active=True)

    def queue(self, key="k1"):
        from apps.mailer.queue import enqueue_message
        return enqueue_message(mailbox=self.mailbox, to_address="b@example.com", subject="Hi", text_body="Hello",
                               idempotency_key=key)

    def test_detail_and_cancel_with_etag(self):
        message = self.queue()
        url = f"{BASE}/outbound-messages/{message.pk}/"
        detail = self.client.get(url)
        self.assertEqual(detail.status_code, 200)
        self.assertEqual(detail.data["data"]["text_body"], "Hello")
        etag = detail["ETag"]
        self.assertEqual(self.client.post(f"{url}cancel/", **self.headers).status_code, 428)
        self.assertEqual(self.client.post(f"{url}cancel/", HTTP_IF_MATCH='"stale"', **self.headers).status_code, 412)
        response = self.client.post(f"{url}cancel/", HTTP_IF_MATCH=etag, **self.headers)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["data"]["status"], "CANCELLED")
        again = self.client.post(f"{url}cancel/", HTTP_IF_MATCH=response["ETag"], **self.headers)
        self.assertEqual(again.status_code, 400)

    def test_send_settings_read_and_update(self):
        self.queue()
        response = self.client.get(f"{BASE}/send-settings/")
        self.assertEqual(response.status_code, 200)
        data = response.data["data"]
        self.assertEqual((data["settings"]["daily_limit"], data["today"]["remaining"], data["queued"]), (200, 200, 1))
        self.assertEqual(data["mailboxes"][0]["sent_today"], 0)
        etag = response["ETag"]
        url = f"{BASE}/send-settings/settings/"
        bad = self.client.patch(url, {"window_start_hour": 18}, format="json", HTTP_IF_MATCH=etag, **self.headers)
        self.assertEqual(bad.status_code, 400)
        self.assertEqual(self.client.patch(url, {"daily_limit": 0}, format="json", HTTP_IF_MATCH=etag, **self.headers).status_code, 400)
        # 上限不封顶：管理员可以设得比原来的 5000 / 500 更高
        ok = self.client.patch(url, {"daily_limit": 20000, "mailbox_daily_cap": 3000}, format="json", HTTP_IF_MATCH=etag,
                               **self.headers)
        self.assertEqual(ok.status_code, 200, ok.data)
        self.assertEqual((ok.data["data"]["today"]["limit"], ok.data["data"]["settings"]["mailbox_daily_cap"]), (20000, 3000))
        stale = self.client.patch(url, {"daily_limit": 100}, format="json", HTTP_IF_MATCH=etag, **self.headers)
        self.assertEqual(stale.status_code, 412)

        mailbox = ok.data["data"]["mailboxes"][0]
        murl = f"{BASE}/send-settings/mailboxes/{mailbox['id']}/"
        response = self.client.patch(murl, {"is_active": False, "daily_limit": 2000}, format="json",
                                     HTTP_IF_MATCH=mailbox["version"], **self.headers)
        self.assertEqual(response.status_code, 200, response.data)
        self.mailbox.refresh_from_db()
        self.assertEqual((self.mailbox.is_active, self.mailbox.daily_limit), (False, 2000))
        self.assertEqual(self.client.patch(murl, {"is_active": True}, format="json", HTTP_IF_MATCH=mailbox["version"],
                                           **self.headers).status_code, 412)

    @override_settings(OUTREACH_MAILBOX_FERNET_KEYS=["x8hS3vYc7Kq0d2eWm4pT9bN1uZ6aL5rJ0oQyE3iVfGk="])
    def test_add_mailbox_and_change_password(self):
        from apps.mailer.credentials import decrypt_password
        from apps.mailer.models import Mailbox

        url = f"{BASE}/send-settings/mailboxes/"
        payload = {"email_address": " Lily@163.com ", "display_name": "Lily", "password": "auth-code-1",
                   "smtp_host": "SMTP.163.com", "smtp_port": 465, "smtp_security": "SSL",
                   "imap_host": "imap.163.com", "imap_port": 993, "imap_security": "SSL"}
        self.assertEqual(self.client.post(url, payload, format="json", **self.headers).status_code, 403)
        grant(self.user, "mailer.add_mailbox")
        response = self.client.post(url, payload, format="json", **self.headers)
        self.assertEqual(response.status_code, 201, response.data)
        self.assertNotIn("auth-code-1", str(response.data))
        box = Mailbox.objects.get(email_address="lily@163.com")
        self.assertEqual((box.username, box.smtp_host, box.is_active, box.imap_enabled, box.owner_employee.employee_code),
                         ("lily@163.com", "smtp.163.com", False, True, "SEND_API"))
        self.assertEqual(decrypt_password(box.password_ciphertext), "auth-code-1")
        again = self.client.post(url, payload, format="json", **self.headers)
        self.assertEqual(again.status_code, 400)
        self.assertIn("已经加过", str(again.data))

        summary = next(item for item in response.data["data"]["mailboxes"] if item["id"] == str(box.pk))
        murl = f"{url}{box.pk}/"
        changed = self.client.patch(murl, {"password": "auth-code-2", "smtp_port": 994}, format="json",
                                    HTTP_IF_MATCH=summary["version"], **self.headers)
        self.assertEqual(changed.status_code, 200, changed.data)
        box.refresh_from_db()
        self.assertEqual((decrypt_password(box.password_ciphertext), box.smtp_port), ("auth-code-2", 994))
        version = next(item for item in changed.data["data"]["mailboxes"] if item["id"] == str(box.pk))["version"]
        self.assertEqual(self.client.patch(murl, {"password": "  "}, format="json", HTTP_IF_MATCH=version,
                                           **self.headers).status_code, 400)

    @override_settings(OUTREACH_MAILBOX_FERNET_KEYS=["x8hS3vYc7Kq0d2eWm4pT9bN1uZ6aL5rJ0oQyE3iVfGk="],
                       OUTREACH_MAIL_TRANSPORT="fake", OUTREACH_PUBLIC_BASE_URL="https://erp.example.com")
    def test_changyou_settings_and_mailbox_channel(self):
        url = f"{BASE}/send-settings/"
        data = self.client.get(url).data["data"]
        block = data["changyou"]
        self.assertFalse(block["configured"])
        self.assertEqual([row["label"] for row in block["callback_urls"]],
                         ["追踪回调地址", "邮件状态回调地址", "任务状态回调地址", "收信转发回调地址", "验证回调地址"])
        self.assertTrue(block["callback_urls"][1]["url"].startswith("https://erp.example.com/api/v1/outreach/changyou/"))
        self.assertEqual(data["mailboxes"][0]["send_channel"], "SMTP")

        murl = f"{url}mailboxes/{self.mailbox.pk}/"
        version = data["mailboxes"][0]["version"]
        early = self.client.patch(murl, {"send_channel": "CHANGYOU"}, format="json", HTTP_IF_MATCH=version, **self.headers)
        self.assertEqual(early.status_code, 400)
        self.assertIn("Token", str(early.data))

        saved = self.client.patch(f"{url}changyou/", {"user_id": " ec_abc ", "key": "token-key-9876"}, format="json", **self.headers)
        self.assertEqual(saved.status_code, 200, saved.data)
        self.assertNotIn("token-key-9876", str(saved.data))
        block = saved.data["data"]["changyou"]
        self.assertEqual((block["user_id"], block["key_hint"], block["configured"]), ("ec_abc", "9876", True))
        tested = self.client.post(f"{url}changyou/test/", **self.headers)
        self.assertEqual(tested.status_code, 200, tested.data)
        self.assertEqual(tested.data["data"]["changyou"]["summary"]["balance_count"], 1000)

        ok = self.client.patch(murl, {"send_channel": "CHANGYOU"}, format="json", HTTP_IF_MATCH=version, **self.headers)
        self.assertEqual(ok.status_code, 200, ok.data)
        self.mailbox.refresh_from_db()
        self.assertEqual(self.mailbox.send_channel, "CHANGYOU")

        # 业务员看不到畅邮设置，也不能改发信方式
        seller = get_user_model().objects.create_user(username="seller_cy")
        employee = Employee.objects.create(user=seller, employee_code="SELLER_CY", display_name="业务员")
        grant(seller, "mailer.view_sendsettings", "mailer.change_mailbox")
        own = Mailbox.objects.create(email_address="seller@hitree.test", display_name="Seller", smtp_host="mailpit",
                                     owner_employee=employee)
        client = APIClient()
        client.force_login(seller)
        data = client.get(url).data["data"]
        self.assertIsNone(data["changyou"])
        self.assertEqual(client.patch(f"{url}mailboxes/{own.pk}/", {"send_channel": "CHANGYOU"}, format="json",
                                      HTTP_IF_MATCH=data["mailboxes"][0]["version"]).status_code, 403)
        self.assertEqual(client.patch(f"{url}changyou/", {"user_id": "x"}, format="json").status_code, 403)

    def test_mailbox_test_send(self):
        url = f"{BASE}/send-settings/mailboxes/{self.mailbox.pk}/test-send/"
        with patch("apps.mailer.queue.send_test", return_value=(True, "已用邮箱直发发出，请到 me@example.com 查收。")) as sent:
            response = self.client.post(url, {"to": "me@example.com"}, format="json", **self.headers)
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data, {"ok": True, "message": "已用邮箱直发发出，请到 me@example.com 查收。"})
        self.assertEqual((sent.call_args[0][0], sent.call_args[0][1]), (self.mailbox, "me@example.com"))
        self.assertEqual(self.client.post(url, {"to": "not-an-email"}, format="json", **self.headers).status_code, 400)

        other = get_user_model().objects.create_user(username="send_test_viewer")
        Employee.objects.create(user=other, employee_code="SEND_TEST_VIEWER", display_name="只读")
        grant(other, "mailer.view_sendsettings")
        client = APIClient()
        client.force_login(other)
        self.assertEqual(client.post(url, {"to": "me@example.com"}, format="json").status_code, 403)

    def test_view_only_user_cannot_change(self):
        other = get_user_model().objects.create_user(username="send_viewer")
        Employee.objects.create(user=other, employee_code="SEND_VIEWER", display_name="只读")
        grant(other, "mailer.view_sendsettings", "mailer.view_outboundmessage")
        client = APIClient()
        client.force_login(other)
        response = client.get(f"{BASE}/send-settings/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(client.patch(f"{BASE}/send-settings/settings/", {"daily_limit": 1}, format="json",
                                      HTTP_IF_MATCH=response["ETag"]).status_code, 403)
        message = self.queue()
        self.assertEqual(client.post(f"{BASE}/outbound-messages/{message.pk}/cancel/").status_code, 403)


    def test_admin_caps_and_salesperson_sees_own_mailboxes(self):
        from apps.mailer.models import Mailbox, SendSettings

        url = f"{BASE}/send-settings/"
        etag = self.client.get(url)["ETag"]
        ok = self.client.patch(f"{url}settings/", {"mailbox_daily_cap": 30, "imap_interval_minutes": 5, "track_opens": True},
                               format="json", HTTP_IF_MATCH=etag, **self.headers)
        self.assertEqual(ok.status_code, 200, ok.data)
        config = SendSettings.load()
        self.assertEqual((config.mailbox_daily_cap, config.imap_interval_minutes, config.track_opens), (30, 5, True))
        self.assertEqual(self.client.patch(f"{url}settings/", {"imap_interval_minutes": 0}, format="json",
                                           HTTP_IF_MATCH=ok["ETag"], **self.headers).status_code, 400)

        seller = get_user_model().objects.create_user(username="seller")
        employee = Employee.objects.create(user=seller, employee_code="SELLER", display_name="业务员")
        grant(seller, "mailer.view_sendsettings", "mailer.change_mailbox")
        own = Mailbox.objects.create(email_address="seller@hitree.test", display_name="Seller", smtp_host="mailpit",
                                     owner_employee=employee, daily_limit=20)
        client = APIClient()
        client.force_login(seller)
        data = client.get(url).data["data"]
        self.assertFalse(data["is_admin"])
        self.assertEqual([row["email_address"] for row in data["mailboxes"]], ["seller@hitree.test"])
        self.assertTrue(data["mailboxes"][0]["is_mine"])
        version = data["mailboxes"][0]["version"]
        too_many = client.patch(f"{url}mailboxes/{own.pk}/", {"daily_limit": 31}, format="json", HTTP_IF_MATCH=version)
        self.assertEqual(too_many.status_code, 400)
        self.assertIn("30", str(too_many.data))
        self.assertEqual(client.patch(f"{url}mailboxes/{own.pk}/", {"daily_limit": 30}, format="json",
                                      HTTP_IF_MATCH=version).status_code, 200)
        # 别人的邮箱看不到也改不了
        self.assertEqual(client.patch(f"{url}mailboxes/{self.mailbox.pk}/", {"daily_limit": 5}, format="json",
                                      HTTP_IF_MATCH='"x"').status_code, 404)
        # 管理员看得到全部
        self.assertEqual(len(self.client.get(url).data["data"]["mailboxes"]), 2)


TEST_FERNET = "x8hS3vYc7Kq0d2eWm4pT9bN1uZ6aL5rJ0oQyE3iVfGk="


class AISettingsApiTests(APITestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(username="ai_api_user")
        self.employee = Employee.objects.create(user=self.user, employee_code="AI_API", display_name="模型设置员工")
        grant(self.user, "ai_gateway.view_aisettings", "ai_gateway.change_aisettings")
        self.client = APIClient(enforce_csrf_checks=True)
        self.client.force_login(self.user)
        self.client.get("/api/auth/me/")
        token = self.client.cookies.get("csrftoken")
        self.headers = {"HTTP_X_CSRFTOKEN": token.value} if token else {}
        self.url = "/api/v1/outreach/ai-settings/"

    def page(self):
        return self.client.get(self.url).json()["data"]

    def patch_settings(self, data):
        etag = self.client.get(self.url)["ETag"]
        return self.client.patch(f"{self.url}settings/", data, format="json", HTTP_IF_MATCH=etag, **self.headers)

    def add_key(self, name, key):
        return self.client.post(f"{self.url}keys/", {"name": name, "api_key": key}, format="json", **self.headers)

    def key_row(self, name):
        return next(row for row in self.page()["keys"] if row["name"] == name)

    def patch_key(self, name, data):
        row = self.key_row(name)
        return self.client.patch(f"{self.url}keys/{row['id']}/", data, format="json", HTTP_IF_MATCH=row["version"], **self.headers)

    def test_keys_are_write_only_encrypted_and_ordered(self):
        from apps.ai_gateway.models import AIKey
        from apps.ai_gateway.services import current_config
        first, second = "sk-proj-aaaaaaaaaaaaaaaaaaaaaaaa1111", "sk-proj-bbbbbbbbbbbbbbbbbbbbbbbb2222"
        with self.settings(OUTREACH_MAILBOX_FERNET_KEYS=[TEST_FERNET]):
            response = self.add_key("主账号", first)
            self.assertEqual(response.status_code, 201, response.content)
            self.add_key("备用", second)
            body = self.client.get(self.url).content.decode()
            self.assertNotIn(first, body)
            self.assertNotIn(second, body)
            self.assertFalse(AIKey.objects.filter(api_key_encrypted__contains="aaaaaaaa").exists())
            self.assertEqual([row["hint"] for row in self.page()["keys"]], ["sk-…1111", "sk-…2222"])
            self.assertEqual([c.secret for c in current_config().keys], [first, second])
            # 设为首选、停用、替换、删除
            self.patch_key("备用", {"make_primary": True})
            self.assertEqual([row["name"] for row in self.page()["keys"]], ["备用", "主账号"])
            self.patch_key("备用", {"is_active": False})
            self.assertEqual([c.secret for c in current_config().keys], [first])
            self.patch_key("主账号", {"api_key": "sk-proj-cccccccccccccccccccccccc3333"})
            self.assertEqual(current_config().keys[0].secret, "sk-proj-cccccccccccccccccccccccc3333")
            row = self.key_row("备用")
            response = self.client.delete(f"{self.url}keys/{row['id']}/", HTTP_IF_MATCH=row["version"], **self.headers)
            self.assertEqual([r["name"] for r in response.json()["data"]["keys"]], ["主账号"])

    def test_settings_reasoning_and_prices(self):
        response = self.patch_settings({"provider": "openai", "openai_model": "gpt-6.2-astra", "reasoning_effort": "max"})
        self.assertEqual(response.status_code, 200, response.content)
        page = response.json()["data"]
        data = page["settings"]
        # 单价按型号表自动带出，不能手填
        self.assertEqual((data["reasoning_effort"], data["input_price_per_m"], data["cached_price_per_m"], data["output_price_per_m"],
                          data["updated_by_name"]), ("max", 8.0, 0.4, 40.0, "模型设置员工"))
        self.assertEqual([row["id"] for row in page["models"]], ["gpt-6.3-astra", "gpt-6.2-astra", "gpt-6.2-sol", "gpt-6.0-astra"])
        self.assertEqual(page["reasoning_choices"], ["low", "medium", "high", "xhigh", "max"])
        self.assertEqual(self.patch_settings({"openai_model": "gpt-test"}).status_code, 400)
        self.assertEqual(self.patch_settings({"reasoning_effort": "turbo"}).status_code, 400)
        self.assertEqual(self.patch_settings({"reasoning_effort": "none"}).status_code, 400)
        self.assertEqual(self.patch_settings({"openai_base_url": "http://insecure.example.com/v1"}).status_code, 400)

    def test_balance_estimate(self):
        from decimal import Decimal
        from apps.ai_gateway.models import AIKey, LLMCallLog
        with self.settings(OUTREACH_MAILBOX_FERNET_KEYS=[TEST_FERNET]):
            self.add_key("主账号", "sk-proj-aaaaaaaaaaaaaaaaaaaaaaaa1111")
            key = AIKey.objects.get()
            LLMCallLog.objects.create(provider="openai", task="t", succeeded=True, api_key=key, cost_usd=Decimal("0.5"))
            self.patch_key("主账号", {"balance_usd": "20.00"})
            LLMCallLog.objects.create(provider="openai", task="t", succeeded=True, api_key=key, cost_usd=Decimal("1.25"),
                                      input_tokens=100, output_tokens=10)
            row = self.key_row("主账号")
            self.assertEqual((row["balance_usd"], row["spent_since_balance"], row["remaining_usd"], row["cost_usd"]),
                             (20.0, 1.25, 18.75, 1.75))

    def test_validation_and_permissions(self):
        self.assertEqual(self.add_key("x", "short").status_code, 400)
        with self.settings(OUTREACH_MAILBOX_FERNET_KEYS=[]):
            response = self.add_key("x", "sk-proj-abcdefghijklmnopqrstuvwxyz1234")
            self.assertEqual(response.status_code, 400)
            self.assertIn("加密密钥", response.content.decode())
        other = get_user_model().objects.create_user(username="ai_viewer")
        Employee.objects.create(user=other, employee_code="AI_VIEW", display_name="只读")
        grant(other, "ai_gateway.view_aisettings")
        self.client.force_login(other)
        self.assertEqual(self.client.get(self.url).status_code, 200)
        self.assertEqual(self.client.post(f"{self.url}test/", **self.headers).status_code, 403)
        self.assertEqual(self.add_key("x", "sk-proj-abcdefghijklmnopqrstuvwxyz1234").status_code, 403)

    def test_connection_reports_reason_without_network(self):
        with self.settings(OUTREACH_LLM_PROVIDER="fake"):
            data = self.client.post(f"{self.url}test/", {}, format="json", **self.headers).json()["data"]
        self.assertEqual((data["ok"], data["error_code"]), (False, "NOT_OPENAI"))
        self.patch_settings({"provider": "openai"})
        with self.settings(OUTREACH_OPENAI_API_KEY=""):
            data = self.client.post(f"{self.url}test/", {}, format="json", **self.headers).json()["data"]
        self.assertEqual(data["error_code"], "NOT_CONFIGURED")

    def test_failover_switches_key_on_quota_and_logs_cost(self):
        from unittest.mock import patch
        from apps.ai_gateway.llm.base import LLMError, LLMRequest, LLMResponse
        from apps.ai_gateway.models import AIKey, LLMCallLog
        from apps.ai_gateway.registry import FailoverOpenAIClient, get_llm_client
        with self.settings(OUTREACH_MAILBOX_FERNET_KEYS=[TEST_FERNET], OUTREACH_LLM_PROVIDER="fake"):
            self.patch_settings({"provider": "openai", "openai_model": "gpt-6.2-sol", "reasoning_effort": "high"})
            self.add_key("A", "sk-proj-aaaaaaaaaaaaaaaaaaaaaaaa1111")
            self.add_key("B", "sk-proj-bbbbbbbbbbbbbbbbbbbbbbbb2222")
            seen = []

            def fake_complete(client, request):
                seen.append((client.api_key[-4:], client.reasoning_effort))
                if client.api_key.endswith("1111"):
                    raise LLMError("QUOTA_EXCEEDED", "额度用完")
                return LLMResponse(data={"ok": True}, model="gpt-6.2-sol", input_tokens=1_000_000, output_tokens=500_000,
                                   cached_tokens=400_000)

            llm = get_llm_client()
            self.assertIsInstance(llm, FailoverOpenAIClient)
            with patch("apps.ai_gateway.llm.openai.OpenAIClient.complete_json", fake_complete):
                llm.complete_json(LLMRequest(task="t", system="s", user="u", schema={}, prompt_version="v"))
            self.assertEqual(seen, [("1111", "high"), ("2222", "high")])
            self.assertEqual(llm.used_key.name, "B")
            self.assertEqual(AIKey.objects.get(name="A").last_error_code, "QUOTA_EXCEEDED")
            ok = LLMCallLog.objects.get(succeeded=True)
            # 未命中缓存 0.6M×$2 + 命中缓存 0.4M×$0.10 + 输出 0.5M×$10 = 1.2 + 0.04 + 5 = 6.24 美元
            self.assertEqual((ok.api_key.name, ok.cost_usd, ok.cached_tokens), ("B", Decimal("6.24"), 400_000))
            # 两个都不能用时报错
            with patch("apps.ai_gateway.llm.openai.OpenAIClient.complete_json", side_effect=LLMError("AUTH_FAILED")), \
                 self.assertRaises(LLMError) as ctx:
                get_llm_client().complete_json(LLMRequest(task="t", system="s", user="u", schema={}, prompt_version="v"))
            self.assertIn("所有 Key", str(ctx.exception))
            # 网络错误不换 Key
            with patch("apps.ai_gateway.llm.openai.OpenAIClient.complete_json", side_effect=LLMError("CONNECTION_FAILED")) as call, \
                 self.assertRaises(LLMError):
                get_llm_client().complete_json(LLMRequest(task="t", system="s", user="u", schema={}, prompt_version="v"))
            self.assertEqual(call.call_count, 1)

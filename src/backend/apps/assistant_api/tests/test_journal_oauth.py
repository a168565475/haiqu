import base64
import hashlib
import json
import logging
import secrets
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from io import StringIO
from threading import Barrier
from unittest.mock import patch
from urllib.parse import parse_qs, urlencode, urlsplit
from uuid import uuid4

from cryptography.fernet import Fernet
from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.cache import caches
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import IntegrityError, connections, transaction
from django.test import TransactionTestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient, APITestCase

from apps.access_control.tests.test_resource_scopes import ScopedActorMixin
from apps.assistant_api.journal_binding import invite_digest
from apps.assistant_api.models import (
    AssistantToken, MuseJournalBinding, MuseJournalCallback, MuseJournalClient, MuseJournalGrant,
)
from apps.assistant_api.oauth_serializers import ISSUER, MUSE_CALLBACK, RESOURCE, SCOPE
from apps.audit.models import AuditLog
from apps.core.logging import WeComAccessLogFilter
from apps.organizations.models import Employee, EmployeeRoleAssignment, RoleProfile
from apps.wecom.models import WeComConfig, WeComJournalDay, WeComJournalPolicy

from .test_manager_journals import CACHES, PARAMS, PATH, READ, template


REGISTER = "/oauth/register"
AUTHORIZE = "/oauth/authorize"
TOKEN = "/oauth/token"
URI = MUSE_CALLBACK
STATE = "request+A/%=3&x"
ADMIN = "/admin/assistant_api/musejournalbinding/"


@override_settings(MODULE_ACCESS_ENABLED=True, ACCESS_MANAGEMENT_ENABLED=True, CONFIRMED_ROLE_POLICY_ENABLED=False,
                   CACHES=CACHES, WECOM_FERNET_KEYS=[Fernet.generate_key()], ASSISTANT_RATE="500/min")
class JournalOAuthTests(ScopedActorMixin, APITestCase):
    def setUp(self):
        caches["configuration"].clear()
        self.scoped_actor()
        self.role, _ = RoleProfile.objects.get_or_create(role_code="GENERAL_MANAGER", defaults={
            "display_name": "总经理", "auth_group": Group.objects.create(name=f"manager-{uuid4()}")})
        self.assignment = EmployeeRoleAssignment.objects.create(employee=self.scope_employee, role_profile=self.role,
                                                                 effective_from=timezone.now() - timedelta(days=1))
        self.permission = self.grant(READ)
        self.callback = MuseJournalCallback.objects.create(uri=URI)
        self.client = APIClient(enforce_csrf_checks=True)
        self.browser = APIClient(enforce_csrf_checks=True)
        self.admin_user = get_user_model().objects.create_superuser("journal-link-admin")
        self.operator = Employee.objects.create(user=self.admin_user, employee_code="DEMO-ADMIN", display_name="测试管理员")
        self.admin_role = RoleProfile.objects.create(role_code="DEMO_ADMIN", display_name="管理员",
                                                      auth_group=Group.objects.create(name="demo-admin"))
        EmployeeRoleAssignment.objects.create(employee=self.operator, role_profile=self.admin_role,
                                              effective_from=timezone.now())
        self.admin = APIClient(enforce_csrf_checks=True)
        self.admin.force_login(self.admin_user)
        self.invite = secrets.token_urlsafe(32)
        now = timezone.now()
        self.binding = MuseJournalBinding.objects.create(
            manager_employee=self.scope_employee, manager_user=self.scope_user, test_employee=self.operator,
            test_user=self.admin_user, invite_digest=invite_digest(self.invite), generated_at=now,
            expires_at=now + timedelta(hours=24),
        )
        self.test_binding = MuseJournalBinding.objects.create(
            manager_employee=self.scope_employee, manager_user=self.scope_user, test_employee=self.operator,
            test_user=self.admin_user, testing=True,
        )
        self.client_id = self.register()
        self.verifier = secrets.token_urlsafe(36)
        challenge = base64.urlsafe_b64encode(hashlib.sha256(self.verifier.encode()).digest()).decode().rstrip("=")
        self.query = {"t": self.invite, "client_id": self.client_id, "response_type": "code", "redirect_uri": URI, "scope": SCOPE,
                      "state": STATE, "code_challenge": challenge, "code_challenge_method": "S256"}

    def manage(self, data, *, version=None, status=200):
        page = self.admin.get(ADMIN)
        self.assertEqual(page.status_code, 200)
        if version is None:
            target = "test" if data.get("target") == "test" else "manager"
            version = next(item["version"] for item in page.context["entries"] if item["target"] == target)
        response = self.admin.post(ADMIN, data, HTTP_IF_MATCH=version,
                                   HTTP_X_CSRFTOKEN=self.admin.cookies[settings.CSRF_COOKIE_NAME].value)
        self.assertEqual(response.status_code, status)
        self.assertIn("no-store", response["Cache-Control"])
        return response.json()

    def generate(self, target="manager"):
        payload = self.manage({"action": "generate", "target": target})
        self.assertTrue(payload["url"].startswith(ISSUER + AUTHORIZE + "?t="))
        self.assertIn(payload["url"], payload["setup"])
        self.assertIn(MUSE_CALLBACK, payload["setup"])
        self.invite = self.query["t"] = parse_qs(urlsplit(payload["url"]).query)["t"][0]
        self.binding = MuseJournalBinding.objects.get(testing=target == "test")
        self.assertEqual(self.binding.testing, target == "test")
        self.assertEqual(self.binding.expires_at - self.binding.generated_at, timedelta(hours=24))
        self.assertEqual(self.binding.invite_digest, hashlib.sha256(self.invite.encode()).hexdigest())
        self.assertNotIn(self.invite, str(self.binding.__dict__))
        self.assertNotIn(self.invite, self.admin.get(ADMIN).content.decode())
        return payload

    def register(self):
        response = self.client.post(REGISTER, {"redirect_uris": [URI], "client_name": "Muse",
                                               "token_endpoint_auth_method": "none"}, format="json")
        self.assertEqual(response.status_code, 201)
        payload = response.json()
        self.assertNotIn("client_secret", payload)
        self.assertEqual(payload["scope"], SCOPE)
        self.assertEqual(payload["token_endpoint_auth_method"], "none")
        self.assertEqual(payload["grant_types"], ["authorization_code"])
        return payload["client_id"]

    def preauthorize(self):
        payload = self.manage({"action": "preauthorize", "target": "manager"})
        self.assertFalse(payload["testing"])
        self.assertIn("管理员已预授权", payload["setup"])
        self.assertIn("连接后立即", payload["setup"])
        self.invite = self.query["t"] = parse_qs(urlsplit(payload["url"]).query)["t"][0]
        self.binding = MuseJournalBinding.objects.get(testing=False)
        self.assertEqual(self.binding.expires_at - self.binding.generated_at, timedelta(hours=24))
        self.assertNotIn(self.invite, self.binding.invite_digest)
        self.assertNotEqual(self.binding.invite_digest, invite_digest(self.invite))
        self.assertContains(self.admin.get(ADMIN), "已预授权")
        self.assertNotContains(self.admin.get(ADMIN), self.invite)

    def direct_code(self):
        with self.assertLogs("assistant_api.access", level="INFO") as logs:
            response = self.browser.get(AUTHORIZE, HTTP_X_HAIQU_MUSE_SECRET_QUERY=urlencode(self.query))
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response["Referrer-Policy"], "no-referrer")
        self.assertIn("no-store", response["Cache-Control"])
        self.assertNotIn(settings.SESSION_COOKIE_NAME, response.cookies)
        self.assertNotIn(settings.CSRF_COOKIE_NAME, response.cookies)
        self.assertNotIn(b"<form", response.content)
        url = urlsplit(response["Location"])
        self.assertEqual(url._replace(query="").geturl(), URI)
        result = parse_qs(url.query)
        self.assertEqual(set(result), {"state", "code"})
        self.assertEqual(result["state"], [STATE])
        self.assertNotIn(self.invite, response["Location"])
        self.assertNotIn(self.invite, str(response.wsgi_request.META))
        for value in (self.invite, result["code"][0], STATE, self.client_id):
            self.assertNotIn(value, str(logs.output))
        return result["code"][0]

    def test_preapproved_manager_direct_exchange_preserves_test_and_records_real_approver(self):
        self.configure()
        self.generate("test")
        test_token = self.connect()
        self.test_binding.refresh_from_db()
        test_version = self.test_binding.updated_at
        self.browser = APIClient(enforce_csrf_checks=True)
        self.preauthorize()
        code = self.direct_code()
        self.binding.refresh_from_db()
        self.assertEqual(self.binding.grant.employee, self.scope_employee)
        self.assertTrue(self.binding.invite_digest)
        self.assertIsNone(self.binding.grant.token_digest)
        result = self.exchange(code)
        self.assertEqual(result.status_code, 200)
        self.assertEqual(result.json()["scope"], SCOPE)
        token = result.json()["access_token"]
        self.read(token)
        self.assertEqual(self.exchange(code).status_code, 400)
        self.assertEqual(self.browser.get(AUTHORIZE, self.query).status_code, 400)
        self.binding.refresh_from_db()
        self.assertIsNone(self.binding.invite_digest)
        self.assertEqual(self.client.post("/mcp/factory", {}, format="json", HTTP_AUTHORIZATION="Bearer " + token).status_code, 401)
        self.assertTrue(AuditLog.objects.filter(object_type="MUSE_JOURNAL_BINDING", object_id=self.binding.pk,
                                               actor_employee=self.operator, action="PREAUTHORIZED").exists())
        logs = AuditLog.objects.filter(object_type="MUSE_JOURNAL_OAUTH", object_id=self.binding.grant_id)
        self.assertTrue(logs.filter(actor_employee=self.operator, action="PREAUTHORIZED_CODE",
                                    context_id=self.scope_employee.pk).exists())
        self.assertFalse(logs.filter(action="AUTHORIZED", actor_employee=self.scope_employee).exists())
        for secret in (self.invite, code, token, self.verifier, "测试日报正文"):
            self.assertNotIn(secret, str(list(logs.values())))
        self.manage({"action": "revoke", "target": "manager"})
        self.read(token, 401)
        self.read(test_token)
        self.test_binding.refresh_from_db()
        self.assertEqual(self.test_binding.updated_at, test_version)

    def test_preauthorization_cannot_be_selected_by_request_or_test_target(self):
        self.manage({"action": "preauthorize", "target": "test"}, status=400)
        self.manage({"action": "preauthorize", "target": "manager"}, version="", status=428)
        self.assertEqual(self.admin.post(ADMIN, {"action": "preauthorize", "target": "manager"}).status_code, 403)
        for target in ("manager", "test"):
            self.generate(target)
            self.assertEqual(self.browser.get(AUTHORIZE, {**self.query, "auto": "1"}).status_code, 400)
            self.assertContains(self.browser.get(AUTHORIZE, self.query), 'value="allow"')
        self.assertFalse(MuseJournalGrant.objects.exists())

    def test_preapproved_link_rejects_previews_partial_requests_and_bad_oauth(self):
        self.preauthorize()
        for query in ({"t": self.invite}, {}, {**self.query, "t": [self.invite, self.invite]},
                      {**self.query, "redirect_uri": URI + "/"}, {**self.query, "scope": SCOPE + " write"},
                      {**self.query, "code_challenge_method": "plain"}, {**self.query, "client_id": str(uuid4())},
                      {**self.query, "employee_id": str(self.operator.pk)}):
            denied = self.browser.get(AUTHORIZE, query)
            self.assertEqual(denied.status_code, 400)
            self.assertNotIn("Location", denied)
            self.assertNotContains(denied, self.scope_employee.display_name, status_code=400)
        for headers in ({"HTTP_SEC_PURPOSE": "prefetch;prerender"}, {"HTTP_PURPOSE": "prefetch"}):
            self.assertEqual(self.browser.get(AUTHORIZE, self.query, **headers).status_code, 400)
        self.assertFalse(MuseJournalGrant.objects.exists())
        self.assertEqual(self.exchange(self.direct_code()).status_code, 200)

    def test_preapproved_retry_timeout_replacement_and_bad_verifier(self):
        self.preauthorize()
        expires = self.binding.expires_at
        first = self.direct_code()
        self.assertEqual(self.exchange(first, code_verifier=secrets.token_urlsafe(36)).status_code, 400)
        self.query["client_id"] = self.client_id = self.register()
        next_code = self.direct_code()
        self.assertNotEqual(first, next_code)
        self.assertFalse(MuseJournalGrant.objects.filter(code_digest=hashlib.sha256(first.encode()).hexdigest()).exists())
        self.binding.refresh_from_db()
        self.assertEqual(self.binding.expires_at, expires)
        old = dict(self.query)
        self.preauthorize()
        self.assertEqual(self.browser.get(AUTHORIZE, old).status_code, 400)
        self.assertEqual(self.exchange(next_code).status_code, 400)
        pending = self.direct_code()
        MuseJournalBinding.objects.filter(pk=self.binding.pk).update(expires_at=timezone.now())
        self.assertEqual(self.browser.get(AUTHORIZE, self.query).status_code, 400)
        self.assertEqual(self.exchange(pending).status_code, 400)

    def test_preauthorization_requires_active_approver_until_exchange(self):
        self.preauthorize()
        code = self.direct_code()
        self.admin_user.is_superuser = False
        self.admin_user.save(update_fields=["is_superuser"])
        self.assertEqual(self.browser.get(AUTHORIZE, self.query).status_code, 403)
        self.assertEqual(self.exchange(code).status_code, 400)
        self.assertFalse(MuseJournalGrant.objects.exclude(token_digest=None).exists())

    def test_preapproved_grant_checks_permissions_and_cannot_move_to_a_replacement_account(self):
        self.preauthorize()
        code = self.direct_code()
        self.assignment.delete()
        self.assertEqual(self.browser.get(AUTHORIZE, self.query).status_code, 403)
        self.assertEqual(self.exchange(code).status_code, 400)
        self.manage({"action": "preauthorize", "target": "manager"}, status=403)
        MuseJournalBinding.objects.filter(pk=self.binding.pk).update(manager_user=self.admin_user, manager_employee=self.operator)
        self.assertEqual(self.browser.get(AUTHORIZE, self.query).status_code, 400)
        self.assertFalse(MuseJournalGrant.objects.exclude(token_digest=None).exists())

    def form(self, decision="allow"):
        page = self.browser.get(AUTHORIZE, self.query)
        self.assertContains(page, self.binding.employee.display_name)
        self.assertNotContains(page, self.invite)
        self.assertContains(page, "仅限读取工作日报")
        self.assertNotContains(page, "access_token")
        self.assertNotContains(page, "code_challenge")
        self.assertNotContains(page, "领取")
        self.assertIn("no-store", page["Cache-Control"])
        self.assertEqual(page["Referrer-Policy"], "strict-origin")
        self.assertEqual(page["X-Frame-Options"], "DENY")
        return {"decision": decision, "flow": page.context["flow_id"],
                "csrfmiddlewaretoken": self.browser.cookies[settings.CSRF_COOKIE_NAME].value}

    def allow(self):
        result = self.browser.post(AUTHORIZE, self.form())
        self.assertEqual(result.status_code, 302)
        self.assertEqual(result["Referrer-Policy"], "no-referrer")
        target = urlsplit(result["Location"])
        self.assertEqual(target._replace(query="").geturl(), URI)
        payload = parse_qs(target.query)
        self.assertEqual(set(payload), {"code", "state"})
        self.assertEqual(payload["state"], [STATE])
        return payload["code"][0]

    def exchange(self, code, **changes):
        body = {"code": code, "client_id": self.client_id, "redirect_uri": URI, "grant_type": "authorization_code",
                "code_verifier": self.verifier, **changes}
        return self.client.post(TOKEN, urlencode(body), content_type="application/x-www-form-urlencoded")

    def connect(self):
        result = self.exchange(self.allow())
        self.assertEqual(result.status_code, 200)
        self.assertEqual(result["Cache-Control"], "no-store")
        self.assertEqual(result["Pragma"], "no-cache")
        self.assertNotIn("Location", result)
        self.assertEqual(set(result.json()), {"access_token", "token_type", "scope"})
        self.assertEqual(result.json()["token_type"], "Bearer")
        self.assertEqual(result.json()["scope"], SCOPE)
        return result.json()["access_token"]

    def read(self, secret, status=200):
        response = self.client.get(PATH, PARAMS, HTTP_AUTHORIZATION="Bearer " + secret)
        self.assertEqual(response.status_code, status)
        return response

    def configure(self):
        config = WeComConfig.objects.create(enabled=True, corp_id="demo", secret_ciphertext="encrypted")
        WeComJournalPolicy.objects.create(corp_id=config.corp_id, agent_id=config.agent_id, templates=[template("A")])
        return self.enterContext(patch("apps.assistant_api.manager_services.read_report_day",
                                       return_value=([{"fields": ["测试日报正文"]}], {"summary": {}, "warnings": []})))

    def test_registration_is_closed_until_exact_address_independently_verified(self):
        self.callback.delete()
        result = self.client.post(REGISTER, {"redirect_uris": [URI]}, format="json")
        self.assertEqual(result.status_code, 400)
        self.assertEqual(result.json()["error"], "invalid_redirect_uri")
        self.assertNotIn(URI, result.content.decode())
        self.assertFalse(MuseJournalCallback.objects.exists())
        with self.assertRaises(CommandError):
            call_command("muse_journal_oauth", "verify", "--uri", URI + "/")
        call_command("muse_journal_oauth", "verify", "--uri", URI, stdout=StringIO())
        self.register()
        self.assertEqual(MuseJournalClient.objects.count(), 2)

    def test_only_fixed_https_verified_redirects_and_public_client_metadata(self):
        for uri in [URI.replace("https:", "http:"), URI.replace("meta.ai/", "meta.ai.example.invalid/"),
                    "https://127.0.0.1/return", URI.replace("agent.", "AGENT."),
                    "https://connector.example.invalid@other.invalid", URI + "/", URI + "#x",
                    URI + "?next=https://other.invalid", URI + " ", URI + "/../other", URI + "\\@other.invalid"]:
            response = self.client.post(REGISTER, {"redirect_uris": [uri]}, format="json")
            self.assertEqual(response.status_code, 400)
            self.assertNotIn("Location", response)
        for changes in [{"scope": "write"}, {"token_endpoint_auth_method": "client_secret_basic"},
                        {"client_secret": "not-valid"}, {"grant_types": ["implicit"]}, {"response_types": ["token"]}]:
            response = self.client.post(REGISTER, {"redirect_uris": [URI], **changes}, format="json")
            self.assertEqual(response.status_code, 400)
        self.assertEqual(MuseJournalClient.objects.count(), 1)

    def test_dcr_negotiates_only_supported_metadata_before_real_consent_and_exchange(self):
        request = {
            "client_name": "Muse", "redirect_uris": [URI], "token_endpoint_auth_method": "none",
            "grant_types": ["refresh_token", "authorization_code"],
            "response_types": ["token", "code"], "scope": f"openid {SCOPE} offline_access",
            "extra_metadata": {"private": "not-for-storage"}, "logo_uri": "https://unused.invalid/logo",
        }
        result = self.client.post(REGISTER, request, format="json")
        self.assertEqual(result.status_code, 201)
        payload = result.json()
        self.assertEqual(set(payload), {"client_id", "client_id_issued_at", "redirect_uris", "grant_types",
                                        "response_types", "scope", "token_endpoint_auth_method"})
        self.assertEqual(payload["grant_types"], ["authorization_code"])
        self.assertEqual(payload["response_types"], ["code"])
        self.assertEqual(payload["scope"], SCOPE)
        self.assertEqual(payload["token_endpoint_auth_method"], "none")
        self.assertEqual(payload["redirect_uris"], [URI])
        client = MuseJournalClient.objects.get(pk=payload["client_id"])
        self.assertEqual(client.redirect_uris, [URI])
        self.assertNotIn("not-for-storage", str(client.__dict__))
        self.assertFalse(MuseJournalGrant.objects.exists())
        self.client_id = self.query["client_id"] = payload["client_id"]
        code = self.allow()
        self.assertEqual(self.exchange(code, grant_type="refresh_token").json(), {"error": "unsupported_grant_type"})
        token = self.exchange(code)
        self.assertEqual(token.status_code, 200)
        self.assertEqual(token.json()["scope"], SCOPE)
        self.assertNotIn("refresh_token", token.json())

    def test_dcr_does_not_accept_partial_matches_and_logs_only_fixed_reasons(self):
        request = {"redirect_uris": [URI], "grant_types": ["refresh_token", "authorization_code_other"],
                   "response_types": ["code token"], "scope": f"{SCOPE}.other",
                   "token_endpoint_auth_method": "private-method-value",
                   "unknown-sensitive-field": "private-metadata-value"}
        with self.assertLogs("assistant_api.access", level="WARNING") as log:
            result = self.client.post(REGISTER, request, format="json")
        self.assertEqual(result.status_code, 400)
        self.assertEqual(result.json(), {"error": "invalid_client_metadata"})
        self.assertEqual(len(log.output), 1)
        for allowed in ("status=400", "error=invalid_client_metadata", "grant_types:missing_authorization_code", "response_types:missing_code",
                        "scope:missing_work_journals_read", "token_endpoint_auth_method:invalid_choice"):
            self.assertIn(allowed, log.output[0])
        for private in (URI, "private-method-value", "private-metadata-value", "unknown-sensitive-field",
                        "authorization_code_other", "refresh_token", "code token", SCOPE):
            self.assertNotIn(private, log.output[0])
        self.assertEqual(MuseJournalClient.objects.count(), 1)

    def test_dcr_logs_callback_mismatch_disabled_and_multiple_uris_without_values(self):
        with self.assertLogs("assistant_api.access", level="WARNING") as log:
            for uris in [[URI + "?code=private-value"], [URI, URI + "/extra"], [{"uri": URI}]]:
                response = self.client.post(REGISTER, {"redirect_uris": uris}, format="json")
                self.assertEqual(response.json(), {"error": "invalid_redirect_uri"})
            self.callback.enabled = False
            self.callback.save(update_fields=["enabled"])
            response = self.client.post(REGISTER, {"redirect_uris": [URI]}, format="json")
            self.assertEqual(response.json(), {"error": "invalid_redirect_uri"})
        self.assertEqual(len(log.output), 4)
        for line, reason in zip(log.output, ["callback_mismatch", "max_length", "invalid_item", "callback_not_enabled"]):
            self.assertIn("redirect_uris:" + reason, line)
            self.assertNotIn(URI, line)
            self.assertNotIn("private-value", line)
        self.assertEqual(MuseJournalClient.objects.count(), 1)

    def test_dcr_errors_for_malformed_and_credential_bearing_requests_are_redacted(self):
        private = "never-log-this-value"
        with self.assertLogs("assistant_api.access", level="WARNING") as log:
            for field in ["client_secret", "client_assertion", "access_token", "refresh_token"]:
                response = self.client.post(REGISTER, {"redirect_uris": [URI], field: private}, format="json")
                self.assertEqual(response.json(), {"error": "invalid_request"})
                self.assertIn(field + ":forbidden", log.output[-1])
            self.client.post(REGISTER, '{"code":"' + private, content_type="application/json")
            self.client.post(REGISTER, {"redirect_uris": [URI]}, format="json", HTTP_AUTHORIZATION="Bearer " + private)
            self.client.post(REGISTER + "?code=" + private, {}, format="json")
        self.assertIn("body:invalid_json", log.output[-3])
        self.assertIn("authorization:forbidden", log.output[-2])
        self.assertIn("query:forbidden", log.output[-1])
        self.assertNotIn(private, str(log.output))
        self.assertEqual(MuseJournalClient.objects.count(), 1)

    @override_settings(ASSISTANT_RATE="1/min")
    def test_dcr_rate_limit_has_separate_reason(self):
        # setUp 已用同一路径和地址完成一次注册。
        with self.assertLogs("assistant_api.access", level="WARNING") as log:
            result = self.client.post(REGISTER, {"redirect_uris": [URI]}, format="json")
        self.assertEqual(result.status_code, 429)
        self.assertEqual(result.json(), {"error": "temporarily_unavailable"})
        self.assertIn("status=429", log.output[0])
        self.assertIn("request:rate_limited", log.output[0])
        self.assertNotIn(URI, log.output[0])

    def test_invalid_authorization_never_redirects_even_for_anonymous(self):
        other = URI + "/also-verified"
        MuseJournalCallback.objects.create(uri=other)
        for change in [{"redirect_uri": other}, {"redirect_uri": URI + "/"}, {"client_id": str(uuid4())},
                       {"code_challenge_method": "plain"}, {"code_challenge": ""}, {"scope": SCOPE + " write"},
                       {"response_type": "token"}, {"redirect_uri": [URI, URI]}]:
            response = self.client.get(AUTHORIZE, {**self.query, **change})
            self.assertEqual(response.status_code, 400)
            self.assertNotIn("Location", response)
        self.assertFalse(MuseJournalGrant.objects.exists())

    def test_only_link_selects_account_no_login_no_secret_in_page_session_or_request(self):
        for browser in (self.client, self.admin):
            page = browser.get(AUTHORIZE, self.query)
            self.assertContains(page, self.scope_employee.display_name)
            for value in (self.invite, self.operator.display_name, "/login", "密码", "access_token"):
                self.assertNotContains(page, value)
            self.assertNotIn(self.invite, str(dict(browser.session.items())))
            self.assertNotIn(self.invite, page.wsgi_request.get_full_path())
            self.assertNotIn("t", page.wsgi_request.GET)
            self.assertNotIn(self.invite, str(page.wsgi_request.META))
            self.assertNotIn("Location", page)
        self.assertFalse(self.client.session.get("_auth_user_id"))

    def test_denies_non_manager_and_rechecks_reassigned_role_before_approval(self):
        form = self.form()
        self.assignment.delete()
        self.assertContains(self.browser.post(AUTHORIZE, form), "权限已变化", status_code=403)
        self.assertContains(self.browser.get(AUTHORIZE, self.query), "权限已变化", status_code=403)
        self.assertFalse(MuseJournalGrant.objects.exists())

    def test_wecom_browser_displays_consent_without_wecom_login(self):
        result = self.client.get(AUTHORIZE, self.query, HTTP_USER_AGENT="MicroMessenger/8.0 wxwork/5.0")
        self.assertContains(result, "允许")
        self.assertContains(result, "取消")
        self.assertNotIn("Location", result)
        self.assertNotContains(result, "登录")

    def test_discovery_and_explicit_resource_match_only_the_journal_api(self):
        meta = self.client.get("/.well-known/oauth-authorization-server").json()
        self.assertEqual(meta["scopes_supported"], [SCOPE])
        self.assertEqual(meta["token_endpoint_auth_methods_supported"], ["none"])
        self.assertEqual(meta["code_challenge_methods_supported"], ["S256"])
        self.query["resource"] = RESOURCE
        code = self.allow()
        self.assertEqual(self.exchange(code, resource=RESOURCE + "/token").status_code, 400)
        self.assertEqual(self.exchange(code, resource=RESOURCE).status_code, 200)

    def test_inactive_account_and_change_during_consent_are_denied(self):
        form = self.form()
        self.scope_user.is_active = False
        self.scope_user.save(update_fields=["is_active"])
        self.assertIn(self.browser.post(AUTHORIZE, form).status_code, (400, 403))
        self.assertFalse(MuseJournalGrant.objects.exists())

    def test_account_disable_blocks_existing_connection(self):
        secret = self.connect()
        self.scope_user.is_active = False
        self.scope_user.save(update_fields=["is_active"])
        self.read(secret, 401)

    def test_permission_required_for_consent_and_exchange(self):
        code = self.allow()
        self.permission.role.employee_assignments.all().delete()
        # 尚未换证，链接仍在有效期内。此时应因权限被收回拒绝，并且不能泄露姓名。
        denied = self.browser.get(AUTHORIZE, self.query)
        self.assertContains(denied, "权限已变化", status_code=403)
        self.assertNotContains(denied, self.scope_employee.display_name, status_code=403)
        self.assertNotContains(denied, "<form", status_code=403)
        self.assertEqual(self.exchange(code).status_code, 400)
        self.assertFalse(MuseJournalGrant.objects.exclude(token_digest=None).exists())
        self.manage({"action": "generate", "target": "manager"}, status=403)
        self.binding.refresh_from_db()
        self.assertEqual(self.binding.invite_digest, invite_digest(self.invite))
        self.grant(READ)
        self.connect()
        self.assertContains(self.browser.get(AUTHORIZE, self.query), "已失效", status_code=400)

    def test_csrf_and_other_session_replay_rejected(self):
        form = self.form()
        self.assertEqual(self.browser.post(AUTHORIZE, {"decision": "allow", "flow": form["flow"]}).status_code, 403)
        self.assertEqual(self.browser.post(AUTHORIZE, form, secure=True, HTTP_ORIGIN="null").status_code, 403)
        self.assertEqual(self.browser.post(AUTHORIZE, form, HTTP_SEC_FETCH_SITE="cross-site").status_code, 400)
        self.assertEqual(self.browser.post(AUTHORIZE + "?t=" + self.invite, form).status_code, 400)
        self.client.get(AUTHORIZE, self.query)
        form["csrfmiddlewaretoken"] = self.client.cookies[settings.CSRF_COOKIE_NAME].value
        self.assertEqual(self.client.post(AUTHORIZE, form).status_code, 400)
        self.assertFalse(MuseJournalGrant.objects.exists())

    def test_cancel_preserves_state_and_replay_creates_nothing(self):
        form = self.form("cancel")
        response = self.browser.post(AUTHORIZE, form)
        self.assertEqual(response.status_code, 302)
        self.assertEqual(parse_qs(urlsplit(response["Location"]).query), {"state": [STATE], "error": ["access_denied"]})
        self.assertEqual(self.browser.post(AUTHORIZE, {**form, "decision": "allow"}).status_code, 400)
        self.assertFalse(MuseJournalGrant.objects.exists())
        self.connect()

    def test_pkce_client_redirect_and_one_use_code_bound_only_hashes_persist(self):
        code = self.allow()
        grant = MuseJournalGrant.objects.get()
        self.assertEqual(grant.code_digest, hashlib.sha256(code.encode()).hexdigest())
        self.assertEqual(grant.expires_at - grant.authorized_at, timedelta(minutes=5))
        for change in [{"code_verifier": "X" * 48}, {"code_verifier": "short"}, {"client_id": self.register()},
                       {"redirect_uri": URI + "/"}, {"client_secret": "forbidden"}]:
            result = self.exchange(code, **change)
            self.assertEqual(result.status_code, 400)
            self.assertNotIn("access_token", result.json())
        result = self.exchange(code)
        self.assertEqual(result.status_code, 200)
        secret = result.json()["access_token"]
        self.assertEqual(self.exchange(code).json(), {"error": "invalid_grant"})
        grant.refresh_from_db()
        self.assertIsNone(grant.code_digest)
        self.assertEqual(grant.token_digest, grant.hash_secret(secret))
        self.assertNotIn(secret, str(grant.__dict__))
        self.assertNotIn(code, str(grant.__dict__))

    def test_expired_code_and_deleted_client(self):
        code = self.allow()
        MuseJournalGrant.objects.update(expires_at=timezone.now())
        self.assertEqual(self.exchange(code).status_code, 400)
        self.generate()
        code = self.allow()
        MuseJournalClient.objects.update(revoked_at=timezone.now())
        self.assertEqual(self.exchange(code).status_code, 400)

    def test_only_day_endpoint_independent_revocation_and_audit_redaction(self):
        upstream = self.configure()
        old_secret = AssistantToken.issue(self.scope_employee, self.role, purpose=AssistantToken.JOURNAL)
        secret = self.connect()
        grant = MuseJournalGrant.objects.get()
        self.assertContains(self.browser.get(AUTHORIZE, self.query), "已失效", status_code=400)
        response = self.read(secret)
        self.assertIn("测试日报正文", json.dumps(response.json(), ensure_ascii=False))
        headers = {"HTTP_AUTHORIZATION": "Bearer " + secret}
        for name in ["factory_me", "factory_daily_brief"]:
            message = {"jsonrpc": "2.0", "method": "tools/call", "id": 1, "params": {"name": name}}
            self.assertEqual(self.client.post("/mcp/factory", message, format="json", **headers).status_code, 401)
        self.assertIn(self.client.post(PATH, {}, **headers).status_code, (401, 405))
        output = StringIO()
        call_command("muse_journal_oauth", "list", "--employee-code", self.scope_employee.employee_code, stdout=output)
        self.assertIn(str(grant.pk), output.getvalue())
        self.assertNotIn(secret, output.getvalue())
        call_command("muse_journal_oauth", "revoke", "--grant-id", str(grant.pk), stdout=StringIO())
        self.read(secret, 401)
        self.read(old_secret)
        upstream.assert_called_once()
        logs = AuditLog.objects.filter(object_type__in=["MUSE_JOURNAL_OAUTH", "MUSE_WORK_JOURNALS"])
        self.assertTrue({"AUTHORIZED", "CONNECTED", "REVOKED", "READ"} <= set(logs.values_list("action", flat=True)))
        self.assertFalse(logs.exclude(actor_employee=self.scope_employee).exists())
        records = str(list(logs.values()))
        for item in (secret, self.invite, old_secret, self.verifier, "测试日报正文"):
            self.assertNotIn(item, records)

    def test_fresh_snapshot_cannot_bypass_permission_role_or_callback_checks(self):
        self.configure()
        secret = self.connect()
        self.read(secret)
        self.callback.enabled = False
        self.callback.save()
        self.read(secret, 401)
        self.callback.enabled = True
        self.callback.save()
        self.permission.role.employee_assignments.all().delete()
        self.read(secret, 403)
        self.assignment.delete()
        self.read(secret, 401)

    def test_revocation_during_refresh_never_returns_or_saves_reports(self):
        upstream = self.configure()
        secret = self.connect()

        def revoke(*args):
            MuseJournalGrant.objects.update(revoked_at=timezone.now())
            return [], {"warnings": [], "summary": {}}

        upstream.side_effect = revoke
        self.read(secret, 401)
        self.assertFalse(WeComJournalDay.objects.exists())

    def test_missing_invalid_or_duplicate_link_never_discloses_identity_even_when_logged_in(self):
        plain = {key: value for key, value in self.query.items() if key != "t"}
        for params in (plain, {"resume": uuid4().hex}, {**plain, "t": "bad"},
                       {**plain, "t": secrets.token_urlsafe(32)}, {**plain, "t": [self.invite, self.invite]}):
            response = self.admin.get(AUTHORIZE, params)
            self.assertContains(response, "已失效", status_code=400)
            for private in (self.scope_employee.display_name, self.operator.display_name, "允许", "登录", self.invite):
                self.assertNotContains(response, private, status_code=400)
            self.assertNotIn("Location", response)
        self.assertNotIn(self.invite, str(self.client.get("/.well-known/oauth-authorization-server").json()))
        self.assertFalse(MuseJournalGrant.objects.exists())

    @override_settings(DEBUG=True)
    def test_failure_before_view_and_access_log_never_include_raw_link(self):
        path = AUTHORIZE + "?t=" + self.invite
        self.client.raise_request_exception = False
        with patch("django.contrib.auth.middleware.get_user", side_effect=RuntimeError("session failure")):
            response = self.client.get(path, RAW_URI=path, REQUEST_URI=path)
        self.assertEqual(response.status_code, 500)
        self.assertNotIn(self.invite, response.content.decode())
        record = logging.LogRecord("django.server", logging.INFO, __file__, 1, "%s %s",
                                   ("GET " + path + " HTTP/1.1", 400), None)
        WeComAccessLogFilter().filter(record)
        self.assertNotIn(self.invite, record.getMessage())
        self.assertIn(AUTHORIZE, record.getMessage())

    def test_proxy_forwards_exact_untrusted_query_and_logs_presence_only(self):
        forwarded = {"HTTP_X_HAIQU_MUSE_SECRET_QUERY": urlencode(self.query)}
        with self.assertLogs("assistant_api.access", level="INFO") as log:
            page = self.browser.get(AUTHORIZE, **forwarded)
            self.assertContains(page, self.scope_employee.display_name)
            self.assertNotIn(self.invite, str(page.wsgi_request.META))
            self.assertNotIn(self.invite, str(dict(self.browser.session.items())))
            self.assertEqual(self.client.get(AUTHORIZE, self.query, **forwarded).status_code, 400)
            self.assertEqual(self.client.get(AUTHORIZE, HTTP_X_HAIQU_MUSE_SECRET_QUERY=
                             urlencode({**self.query, "redirect_uri": URI + "/"})).status_code, 400)
            self.assertEqual(self.client.get(AUTHORIZE).status_code, 400)
        self.assertIn("status=200 invite_supplied=True", log.output[0])
        self.assertIn("status=400 invite_supplied=False", log.output[-1])
        for private in (self.invite, self.scope_employee.display_name, self.client_id, STATE, self.query["code_challenge"]):
            self.assertNotIn(private, str(log.output))
        csrf = self.browser.cookies[settings.CSRF_COOKIE_NAME].value
        response = self.browser.post(AUTHORIZE, {"decision": "allow", "flow": page.context["flow_id"],
                                                 "csrfmiddlewaretoken": csrf})
        code = parse_qs(urlsplit(response["Location"]).query)["code"][0]
        self.assertEqual(self.exchange(code).status_code, 200)

    def test_preopened_form_cannot_survive_employee_reassignment(self):
        form = self.form()
        self.scope_employee.user = get_user_model().objects.create_superuser("replacement")
        self.scope_employee.save(update_fields=["user"])
        self.assertEqual(self.browser.post(AUTHORIZE, form).status_code, 403)
        self.assertFalse(MuseJournalGrant.objects.exists())

    def test_expired_at_confirmation_or_before_first_open_never_grants(self):
        form = self.form()
        MuseJournalBinding.objects.filter(pk=self.binding.pk).update(expires_at=timezone.now())
        for response in (self.browser.get(AUTHORIZE, self.query), self.browser.post(AUTHORIZE, form)):
            self.assertContains(response, "已失效", status_code=400)
            self.assertNotContains(response, self.scope_employee.display_name, status_code=400)
            self.assertNotIn("Location", response)
        self.assertFalse(MuseJournalGrant.objects.exists())

    def test_stale_confirmation_cannot_replace_current_code_but_link_can_reopen(self):
        first_form = self.form()
        self.browser, self.client = self.client, self.browser
        code = self.allow()
        self.binding.refresh_from_db()
        self.assertEqual(self.binding.invite_digest, invite_digest(self.invite))
        self.assertContains(self.client.post(AUTHORIZE, first_form), "原链接", status_code=400)
        self.assertContains(self.client.get(AUTHORIZE, self.query), "允许")
        self.assertEqual(MuseJournalGrant.objects.count(), 1)
        self.assertEqual(self.exchange(code).status_code, 200)
        self.assertContains(self.client.get(AUTHORIZE, self.query), "已失效", status_code=400)

    def test_interrupted_callback_can_restart_from_new_client_with_original_link(self):
        self.configure()
        self.generate("test")
        test_token = self.connect()
        test_before = MuseJournalBinding.objects.values().get(testing=True)
        self.generate()
        before = self.binding.generated_at, self.binding.expires_at
        first = self.allow()
        previous = MuseJournalGrant.objects.get(employee=self.scope_employee)
        self.assertContains(self.admin.get(ADMIN), "等待连接")
        self.assertContains(self.admin.get(ADMIN), "用原链接")
        # 模拟 Muse 未调用换证端点，重新注册一个客户端并使用新的 PKCE。
        old_client, old_verifier = self.client_id, self.verifier
        self.client_id = self.query["client_id"] = self.register()
        self.verifier = secrets.token_urlsafe(36)
        self.query["code_challenge"] = base64.urlsafe_b64encode(
            hashlib.sha256(self.verifier.encode()).digest()).decode().rstrip("=")
        second = self.allow()
        self.assertNotEqual(second, first)
        previous.refresh_from_db()
        self.assertIsNotNone(previous.revoked_at)
        self.assertIsNone(previous.code_digest)
        self.assertIsNone(previous.token_digest)
        self.assertEqual(self.exchange(first, client_id=old_client, code_verifier=old_verifier).status_code, 400)
        self.assertEqual(self.exchange(second, code_verifier=old_verifier).status_code, 400)
        self.binding.refresh_from_db()
        self.assertEqual((self.binding.generated_at, self.binding.expires_at), before)
        self.assertEqual(self.binding.invite_digest, invite_digest(self.invite))
        pending_form = self.form()
        response = self.exchange(second)
        self.assertEqual(response.status_code, 200)
        self.binding.refresh_from_db()
        self.assertIsNone(self.binding.invite_digest)
        self.assertContains(self.browser.get(AUTHORIZE, self.query), "已失效", status_code=400)
        self.assertContains(self.browser.post(AUTHORIZE, pending_form), "已失效", status_code=400)
        self.assertEqual(self.exchange(second).status_code, 400)
        self.read(response.json()["access_token"])
        self.read(test_token)
        self.assertEqual(MuseJournalBinding.objects.values().get(testing=True), test_before)
        self.assertEqual(AuditLog.objects.filter(action="CONNECTED", actor_employee=self.scope_employee).count(), 1)

    def test_invalid_verifier_and_expired_code_do_not_consume_or_extend_invitation(self):
        expires = self.binding.expires_at
        code = self.allow()
        self.assertEqual(self.exchange(code, code_verifier="X" * 48).status_code, 400)
        self.assertContains(self.browser.get(AUTHORIZE, self.query), "允许")
        MuseJournalGrant.objects.update(expires_at=timezone.now() - timedelta(seconds=1))
        self.assertEqual(self.exchange(code).status_code, 400)
        self.assertContains(self.admin.get(ADMIN), "可重试")
        self.connect()
        self.binding.refresh_from_db()
        self.assertEqual(self.binding.expires_at, expires)
        self.assertIsNone(self.binding.invite_digest)
        self.assertContains(self.admin.get(ADMIN), "已连接")

    def test_cancel_retry_keeps_earlier_code_and_retry_window_until_success(self):
        code = self.allow()
        result = self.browser.post(AUTHORIZE, self.form("cancel"))
        self.assertEqual(parse_qs(urlsplit(result["Location"]).query)["error"], ["access_denied"])
        self.assertContains(self.browser.get(AUTHORIZE, self.query), "允许")
        self.assertEqual(self.exchange(code).status_code, 200)
        self.assertContains(self.browser.get(AUTHORIZE, self.query), "已失效", status_code=400)

    def test_pending_exchange_cannot_outlive_invitation_and_revocation_closes_both(self):
        limit = timezone.now() + timedelta(minutes=2)
        MuseJournalBinding.objects.filter(pk=self.binding.pk).update(expires_at=limit)
        code = self.allow()
        self.assertEqual(MuseJournalGrant.objects.get().expires_at, limit)
        MuseJournalBinding.objects.filter(pk=self.binding.pk).update(expires_at=timezone.now())
        self.assertEqual(self.exchange(code).status_code, 400)
        self.assertContains(self.browser.get(AUTHORIZE, self.query), "已失效", status_code=400)
        self.assertContains(self.admin.get(ADMIN), "链接已过期")
        self.generate()
        code = self.allow()
        self.manage({"action": "revoke", "target": "manager"})
        self.assertEqual(self.exchange(code).status_code, 400)
        self.assertContains(self.browser.get(AUTHORIZE, self.query), "已失效", status_code=400)

    def test_retry_rollback_on_audit_failure_preserves_link_and_pending_code(self):
        code = self.allow()
        with patch("apps.assistant_api.oauth_services.grant_audit", side_effect=RuntimeError("audit failed")):
            with self.assertRaises(RuntimeError):
                self.exchange(code)
        self.binding.refresh_from_db()
        self.assertIsNone(self.binding.grant.token_digest)
        self.assertIsNone(self.binding.grant.consumed_at)
        self.assertEqual(self.binding.invite_digest, invite_digest(self.invite))
        self.assertEqual(self.exchange(code).status_code, 200)

    def test_generation_invalidates_both_open_forms_and_unexchanged_codes(self):
        old = self.query.copy()
        form = self.form()
        self.generate()
        self.assertContains(self.browser.get(AUTHORIZE, old), "已失效", status_code=400)
        self.assertContains(self.browser.post(AUTHORIZE, form), "已失效", status_code=400)
        code = self.allow()
        self.generate()
        self.assertEqual(self.exchange(code).json(), {"error": "invalid_grant"})
        self.assertIsNone(MuseJournalGrant.objects.get().code_digest)
        self.assertEqual(self.browser.get(AUTHORIZE, self.query).status_code, 200)

    def test_admin_generation_requires_csrf_etag_and_fixed_target(self):
        page = self.admin.get(ADMIN)
        self.assertContains(page, "生成一次性授权链接")
        self.assertContains(self.admin.get("/admin/"), ADMIN)
        self.assertContains(page, self.operator.display_name)
        self.assertContains(page, self.scope_employee.display_name)
        self.assertNotContains(page, self.invite)
        data = {"action": "generate", "target": "manager"}
        version = page.context["entries"][0]["version"]
        self.assertEqual(self.admin.post(ADMIN, data, HTTP_IF_MATCH=version).status_code, 403)
        self.manage(data, version="", status=428)
        for changes in ({"target": "unknown"}, {"target": ["manager", "test"]},
                        {"employee_id": str(uuid4())}, {"testing": True}, {"action": "unknown"}):
            self.manage({**data, **changes}, status=400)
        self.manage({"action": "revoke"}, status=400)
        self.manage({"action": "revoke", "target": ["manager", "test"]}, status=400)
        self.generate()
        self.manage(data, version=version, status=412)
        self.assertEqual(self.browser.get(AUTHORIZE, self.query).status_code, 200)
        self.assertEqual(self.admin.get(ADMIN + str(self.binding.pk) + "/change/").status_code, 404)

    def test_other_admin_or_staff_cannot_manage_or_bind_themselves(self):
        self.assertEqual(self.browser.get(ADMIN).status_code, 302)
        self.scope_user.is_staff = True
        self.scope_user.save(update_fields=["is_staff"])
        self.client.force_login(self.scope_user)
        self.assertEqual(self.client.get(ADMIN).status_code, 403)
        self.scope_user.is_superuser = True
        self.scope_user.save(update_fields=["is_superuser"])
        self.assertEqual(self.client.get(ADMIN).status_code, 403)
        self.assertNotContains(self.client.get("/admin/"), ADMIN)
        self.binding.refresh_from_db()
        self.assertEqual(self.binding.invite_digest, invite_digest(self.invite))

    def test_manager_connection_and_revocation_preserve_test_credentials_and_audit_redaction(self):
        upstream = self.configure()
        data = self.generate("test")
        self.assertContains(self.browser.get(AUTHORIZE, self.query), ">测试<")
        test_secret = self.connect()
        self.read(test_secret)
        self.assertContains(self.admin.get(ADMIN), "已连接")
        self.assertEqual(self.client.post("/mcp/factory", {}, format="json",
                         HTTP_AUTHORIZATION="Bearer " + test_secret).status_code, 401)
        self.assertEqual(self.client.post(PATH, {}, HTTP_AUTHORIZATION="Bearer " + test_secret).status_code, 401)
        self.binding.refresh_from_db()
        test_grant = self.binding.grant
        self.assertEqual(test_grant.employee, self.operator)
        self.assertEqual(test_grant.role, self.admin_role)
        original_digest = test_grant.token_digest
        original_version = self.binding.updated_at
        self.generate("manager")
        test_grant.refresh_from_db()
        self.assertIsNone(test_grant.revoked_at)
        self.assertEqual(test_grant.token_digest, original_digest)
        self.read(test_secret)
        self.assertNotContains(self.browser.get(AUTHORIZE, self.query), ">测试<")
        manager_secret = self.connect()
        self.read(manager_secret)
        self.read(test_secret)
        self.assertContains(self.admin.get(ADMIN), "已连接", count=2)
        self.manage({"action": "revoke", "target": "manager"})
        self.read(manager_secret, 401)
        self.read(test_secret)
        self.test_binding.refresh_from_db()
        self.assertEqual(self.test_binding.updated_at, original_version)
        self.assertEqual(self.test_binding.grant_id, test_grant.pk)
        self.assertFalse(AuditLog.objects.filter(action="REVOKED", object_id=test_grant.pk).exists())
        self.assertContains(self.admin.get(ADMIN), "已吊销")
        self.assertEqual(MuseJournalGrant.objects.get(revoked_at=None).pk, test_grant.pk)
        self.assertEqual(upstream.call_count, 1)
        logs = AuditLog.objects.filter(object_type__startswith="MUSE_")
        self.assertEqual(logs.filter(action="GENERATED", actor_employee=self.operator).count(), 2)
        self.assertTrue(logs.filter(action="AUTHORIZED", actor_employee=self.scope_employee).exists())
        self.assertTrue(logs.filter(action="AUTHORIZED", actor_employee=self.operator).exists())
        self.assertTrue(logs.filter(action="REVOKED", actor_employee=self.operator).exists())
        for value in (data["url"].split("t=")[1], self.invite, test_secret, manager_secret, "测试日报正文"):
            self.assertNotIn(value, str(list(logs.values())))

    def test_resending_each_link_and_revoking_test_leave_other_account_usable(self):
        self.configure()
        self.generate("test")
        first_test = self.connect()
        self.generate()
        first_manager = self.connect()
        self.generate()
        self.read(first_manager, 401)
        self.read(first_test)
        second_manager = self.connect()
        self.generate("test")
        self.read(first_test, 401)
        self.read(second_manager)
        second_test = self.connect()
        self.read(second_test)
        self.manage({"action": "revoke", "target": "test"})
        self.read(second_test, 401)
        self.read(second_manager)

    def test_two_open_forms_and_two_pending_codes_in_one_browser_do_not_collide(self):
        self.configure()
        manager_form = self.form()
        self.generate("test")
        test_form = self.form()
        manager = self.browser.post(AUTHORIZE, manager_form)
        test = self.browser.post(AUTHORIZE, test_form)
        for response in (manager, test):
            self.assertEqual(response.status_code, 302)
        manager_code = parse_qs(urlsplit(manager["Location"]).query)["code"][0]
        test_code = parse_qs(urlsplit(test["Location"]).query)["code"][0]
        self.assertNotEqual(manager_code, test_code)
        self.manage({"action": "revoke", "target": "test"})
        self.assertEqual(self.exchange(test_code).json(), {"error": "invalid_grant"})
        manager_token = self.exchange(manager_code).json()["access_token"]
        self.read(manager_token)
        self.assertEqual(MuseJournalGrant.objects.get(revoked_at=None).employee, self.scope_employee)

    def test_per_target_version_cannot_authorize_other_binding(self):
        versions = {row["target"]: row["version"] for row in self.admin.get(ADMIN).context["entries"]}
        self.assertNotEqual(versions["test"], versions["manager"])
        for action in ("generate", "revoke"):
            self.manage({"action": action, "target": "test"}, version=versions["manager"], status=412)
            self.manage({"action": action, "target": "manager"}, version=versions["test"], status=412)
        self.generate("test")
        self.manage({"action": "revoke", "target": "manager"}, version=versions["manager"])
        self.connect()

    def test_unique_binding_and_one_time_hash_per_target(self):
        for testing in (True, False):
            with self.assertRaises(IntegrityError), transaction.atomic():
                MuseJournalBinding.objects.create(testing=testing)
        with self.assertRaises(IntegrityError), transaction.atomic():
            MuseJournalBinding.objects.filter(pk=self.test_binding.pk).update(
                generated_at=self.binding.generated_at, expires_at=self.binding.expires_at,
                invite_digest=self.binding.invite_digest,
            )

    def test_coexisting_test_link_cannot_confer_manager_permission(self):
        self.configure()
        self.generate("test")
        test_secret = self.connect()
        self.generate("manager")
        manager_secret = self.connect()
        self.read(manager_secret)
        self.permission.role.employee_assignments.all().delete()
        self.read(manager_secret, 403)
        self.read(test_secret)
        self.assignment.delete()
        self.read(manager_secret, 401)
        self.read(test_secret)

    def test_admin_revokes_before_and_after_approval(self):
        form = self.form()
        self.manage({"action": "revoke", "target": "manager"})
        self.assertContains(self.browser.post(AUTHORIZE, form), "已失效", status_code=400)
        self.assertContains(self.browser.get(AUTHORIZE, self.query), "已失效", status_code=400)
        self.generate("test")
        code = self.allow()
        self.manage({"action": "revoke", "target": "test"})
        self.assertEqual(self.exchange(code).json(), {"error": "invalid_grant"})

    def test_losing_test_admin_or_reassigning_employee_does_not_transfer_access(self):
        self.generate("test")
        secret = self.connect()
        self.admin_user.is_superuser = False
        self.admin_user.save(update_fields=["is_superuser"])
        self.read(secret, 401)
        replacement = get_user_model().objects.create_superuser("new-journal-admin")
        self.operator.user = replacement
        self.operator.save(update_fields=["user"])
        self.read(secret, 401)
        self.admin.force_login(replacement)
        self.assertEqual(self.admin.get(ADMIN).status_code, 403)

    def test_lost_manager_role_rejects_generation_without_destroying_current_connection(self):
        self.configure()
        self.generate("test")
        secret = self.connect()
        self.assignment.delete()
        self.manage({"action": "generate", "target": "manager"}, status=403)
        self.read(secret)
        self.binding.refresh_from_db()
        self.assertTrue(self.binding.testing)
        self.assertIsNone(self.binding.revoked_at)


@override_settings(**JournalOAuthTests._overridden_settings)
class JournalLinkConcurrencyTests(TransactionTestCase):
    def test_parallel_preapproved_requests_yield_only_one_exchangeable_code(self):
        from apps.assistant_api.oauth_services import issue_code

        fixture = JournalOAuthTests("test_cancel_preserves_state_and_replay_creates_nothing")
        fixture.client = APIClient()
        fixture.setUp()
        fixture.preauthorize()
        ready = Barrier(2, timeout=10)

        def race(flow):
            ready.wait()
            return issue_code(flow)

        def request(_):
            try:
                return APIClient(enforce_csrf_checks=True).get(AUTHORIZE, fixture.query)
            finally:
                connections.close_all()

        with patch("apps.assistant_api.oauth_views.issue_code", side_effect=race), ThreadPoolExecutor(2) as pool:
            results = list(pool.map(request, range(2)))
        self.assertEqual(sorted(r.status_code for r in results), [302, 400])
        accepted = next(r for r in results if r.status_code == 302)
        code = parse_qs(urlsplit(accepted["Location"]).query)["code"][0]
        self.assertEqual(fixture.exchange(code).status_code, 200)
        self.assertEqual(fixture.exchange(code).status_code, 400)
        self.assertEqual(MuseJournalGrant.objects.count(), 1)

    def test_concurrent_confirmations_issue_one_pending_code(self):
        from apps.assistant_api.oauth_services import issue_code

        fixture = JournalOAuthTests("test_cancel_preserves_state_and_replay_creates_nothing")
        fixture.client = APIClient()
        fixture.setUp()
        clients = []
        for _ in range(2):
            fixture.browser = APIClient(enforce_csrf_checks=True)
            clients.append((fixture.browser, fixture.form()))
        ready = Barrier(2, timeout=10)

        def race(flow):
            ready.wait()
            return issue_code(flow)

        def approve(pair):
            try:
                return pair[0].post(AUTHORIZE, pair[1]).status_code
            finally:
                connections.close_all()

        with patch("apps.assistant_api.oauth_views.issue_code", side_effect=race), ThreadPoolExecutor(2) as pool:
            self.assertEqual(sorted(pool.map(approve, clients)), [302, 400])
        self.assertEqual(MuseJournalGrant.objects.count(), 1)
        self.assertEqual(MuseJournalBinding.objects.get(testing=False).invite_digest, invite_digest(fixture.invite))
        self.assertEqual(AuditLog.objects.filter(object_type="MUSE_JOURNAL_OAUTH", action="AUTHORIZED").count(), 1)

    def test_exchange_and_retry_cannot_create_two_connections(self):
        fixture = JournalOAuthTests("test_cancel_preserves_state_and_replay_creates_nothing")
        fixture.client = APIClient()
        fixture.setUp()
        first = fixture.allow()
        retry_form = fixture.form()
        ready = Barrier(2, timeout=10)

        def race(fn):
            try:
                ready.wait()
                return fn()
            finally:
                connections.close_all()

        with ThreadPoolExecutor(2) as pool:
            exchange, retry = pool.map(race, [lambda: fixture.exchange(first),
                                             lambda: fixture.browser.post(AUTHORIZE, retry_form)])
        self.assertIn((exchange.status_code, retry.status_code), [(200, 400), (400, 302)])
        if retry.status_code == 302:
            second = parse_qs(urlsplit(retry["Location"]).query)["code"][0]
            self.assertEqual(fixture.exchange(second).status_code, 200)
        self.assertEqual(fixture.exchange(first).status_code, 400)
        self.assertIsNone(MuseJournalBinding.objects.get(testing=False).invite_digest)
        self.assertEqual(MuseJournalGrant.objects.filter(token_digest__isnull=False).count(), 1)
        self.assertEqual(AuditLog.objects.filter(object_type="MUSE_JOURNAL_OAUTH", action="CONNECTED").count(), 1)
        self.assertContains(fixture.browser.get(AUTHORIZE, fixture.query), "已失效", status_code=400)

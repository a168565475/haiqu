import base64
import hashlib
import json
import secrets
from datetime import timedelta
from io import StringIO
from unittest.mock import patch
from urllib.parse import parse_qs, urlencode, urlsplit
from uuid import uuid4

from cryptography.fernet import Fernet
from django.conf import settings
from django.contrib.auth.models import Group
from django.core.cache import caches
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APIClient, APITestCase

from apps.access_control.tests.test_resource_scopes import ScopedActorMixin
from apps.assistant_api.models import AssistantToken, MuseJournalCallback, MuseJournalClient, MuseJournalGrant
from apps.assistant_api.oauth_serializers import MUSE_CALLBACK, RESOURCE, SCOPE
from apps.audit.models import AuditLog
from apps.organizations.models import EmployeeRoleAssignment, RoleProfile
from apps.wecom.models import WeComConfig, WeComJournalDay, WeComJournalPolicy
from apps.wecom.serializers import QRStartSerializer

from .test_manager_journals import CACHES, PARAMS, PATH, READ, template


REGISTER = "/oauth/register"
AUTHORIZE = "/oauth/authorize"
TOKEN = "/oauth/token"
URI = MUSE_CALLBACK
STATE = "request+A/%=3&x"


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
        self.browser.force_login(self.scope_user)
        self.client_id = self.register()
        self.verifier = secrets.token_urlsafe(36)
        challenge = base64.urlsafe_b64encode(hashlib.sha256(self.verifier.encode()).digest()).decode().rstrip("=")
        self.query = {"client_id": self.client_id, "response_type": "code", "redirect_uri": URI, "scope": SCOPE,
                      "state": STATE, "code_challenge": challenge, "code_challenge_method": "S256"}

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

    def form(self, decision="allow"):
        page = self.browser.get(AUTHORIZE, self.query)
        self.assertContains(page, self.scope_employee.display_name)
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

    def test_resume_after_real_password_login_is_local_session_bound_and_accepted_by_wecom_qr(self):
        self.scope_user.set_password("local-qa-only")
        self.scope_user.save(update_fields=["password"])
        result = self.client.get(AUTHORIZE, self.query)
        self.assertEqual(result.status_code, 302)
        login = urlsplit(result["Location"])
        self.assertEqual(login.path, "/login")
        resume = parse_qs(login.query)["redirect"][0]
        self.assertRegex(resume, r"^/oauth/authorize\?resume=[a-f0-9]{32}$")
        self.assertTrue(QRStartSerializer(data={"next": resume}).is_valid())
        self.assertEqual(self.browser.get(resume).status_code, 400)
        self.client.get("/api/auth/me/")
        response = self.client.post("/api/auth/login/", {"username": self.scope_user.username,
                                    "password": "local-qa-only"}, format="json",
                                    HTTP_X_CSRFTOKEN=self.client.cookies[settings.CSRF_COOKIE_NAME].value)
        self.assertEqual(response.status_code, 200)
        self.assertContains(self.client.get(resume), self.scope_employee.display_name)

    def test_denies_non_manager_and_rechecks_reassigned_role_before_approval(self):
        form = self.form()
        self.assignment.delete()
        self.assertContains(self.browser.post(AUTHORIZE, form), "总经理本人", status_code=403)
        self.assertContains(self.browser.get(AUTHORIZE, self.query), "总经理本人", status_code=403)
        self.assertFalse(MuseJournalGrant.objects.exists())

    def test_wecom_login_returns_to_fixed_resume_path(self):
        result = self.client.get(AUTHORIZE, self.query, HTTP_USER_AGENT="MicroMessenger/8.0 wxwork/5.0")
        login = urlsplit(result["Location"])
        self.assertEqual(login.path, "/api/auth/wecom/start/")
        resume = parse_qs(login.query)["next"][0]
        self.assertRegex(resume, r"^/oauth/authorize\?resume=[a-f0-9]{32}$")
        self.assertTrue(QRStartSerializer(data={"next": resume}).is_valid())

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
        self.assertEqual(self.browser.get(AUTHORIZE, self.query).status_code, 403)
        self.assertEqual(self.exchange(code).status_code, 400)
        self.assertFalse(MuseJournalGrant.objects.exclude(token_digest=None).exists())

    def test_csrf_switched_session_and_replay_rejected(self):
        form = self.form()
        self.assertEqual(self.browser.post(AUTHORIZE, {"decision": "allow", "flow": form["flow"]}).status_code, 403)
        self.assertEqual(self.browser.post(AUTHORIZE, form, secure=True, HTTP_ORIGIN="null").status_code, 403)
        self.assertEqual(self.browser.post(AUTHORIZE, form, HTTP_SEC_FETCH_SITE="cross-site").status_code, 400)
        session = self.browser.session
        session["_account_switch"] = {"active": True}
        session.save()
        self.assertEqual(self.browser.post(AUTHORIZE, form).status_code, 403)
        self.assertFalse(MuseJournalGrant.objects.exists())

    def test_cancel_preserves_state_and_replay_creates_nothing(self):
        form = self.form("cancel")
        response = self.browser.post(AUTHORIZE, form)
        self.assertEqual(response.status_code, 302)
        self.assertEqual(parse_qs(urlsplit(response["Location"]).query), {"state": [STATE], "error": ["access_denied"]})
        self.assertEqual(self.browser.post(AUTHORIZE, {**form, "decision": "allow"}).status_code, 400)
        self.assertFalse(MuseJournalGrant.objects.exists())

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
        code = self.allow()
        MuseJournalClient.objects.update(revoked_at=timezone.now())
        self.assertEqual(self.exchange(code).status_code, 400)

    def test_only_day_endpoint_independent_revocation_and_audit_redaction(self):
        upstream = self.configure()
        old_secret = AssistantToken.issue(self.scope_employee, self.role, purpose=AssistantToken.JOURNAL)
        secret = self.connect()
        grant = MuseJournalGrant.objects.get()
        second = self.connect()
        response = self.read(secret)
        self.assertIn("测试日报正文", json.dumps(response.json(), ensure_ascii=False))
        headers = {"HTTP_AUTHORIZATION": "Bearer " + secret}
        for path in ["/api/assistant/v1/me", "/api/assistant/v1/factory/daily-brief"]:
            self.assertEqual(self.client.get(path, **headers).status_code, 401)
        self.assertIn(self.client.post(PATH, {}, **headers).status_code, (401, 405))
        output = StringIO()
        call_command("muse_journal_oauth", "list", "--employee-code", self.scope_employee.employee_code, stdout=output)
        self.assertIn(str(grant.pk), output.getvalue())
        self.assertNotIn(secret, output.getvalue())
        call_command("muse_journal_oauth", "revoke", "--grant-id", str(grant.pk), stdout=StringIO())
        self.read(secret, 401)
        self.read(second)
        self.read(old_secret)
        upstream.assert_called_once()
        logs = AuditLog.objects.filter(object_type__in=["MUSE_JOURNAL_OAUTH", "MUSE_WORK_JOURNALS"])
        self.assertTrue({"AUTHORIZED", "CONNECTED", "REVOKED", "READ"} <= set(logs.values_list("action", flat=True)))
        self.assertFalse(logs.exclude(actor_employee=self.scope_employee).exists())
        records = str(list(logs.values()))
        for item in (secret, second, old_secret, self.verifier, "测试日报正文"):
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

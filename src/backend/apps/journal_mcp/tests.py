import json
import secrets
import time
from datetime import timedelta
from io import StringIO
from unittest.mock import patch

from cryptography.fernet import Fernet
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.cache import caches
from django.core.management import call_command
from django.test import override_settings
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied
from rest_framework.test import APITestCase

from apps.assistant_api.models import MuseJournalBinding, MuseJournalCallback, MuseJournalClient, MuseJournalGrant
from apps.assistant_api.oauth_serializers import JOURNAL_PATH, MUSE_CALLBACK
from apps.audit.models import AuditLog
from apps.organizations.models import Employee, EmployeeRoleAssignment, RoleProfile
from apps.wecom.client import WeComError
from apps.wecom.models import WeComConfig, WeComJournalDay, WeComJournalPolicy

from .models import JournalDevice
from .services import issue_invite, revoke_device


PATH = JOURNAL_PATH + "/mcp"
DAY = "2025-06-16"
OTHER_DAY = "2025-06-17"
CHALLENGE = "hitree_challenge"
PAIR = "hitree_pair"
READ = "hitree_work_journals"
BODY = "模拟日报正文，不可进入审计"
TEST_CACHES = {
    key: {"BACKEND": "django.core.cache.backends.locmem.LocMemCache", "LOCATION": "journal-mcp-" + key}
    for key in ("default", "configuration", "wecom")
}


@override_settings(CACHES=TEST_CACHES, ASSISTANT_RATE="500/min", WECOM_FERNET_KEYS=[Fernet.generate_key()],
                   CONFIRMED_ROLE_POLICY_ENABLED=False)
class JournalMcpTests(APITestCase):
    def setUp(self):
        caches["configuration"].clear()
        now = timezone.now()
        self.user = get_user_model().objects.create_superuser("mcp-journal-admin")
        self.employee = Employee.objects.create(user=self.user, employee_code="MCP-DEMO", display_name="测试管理员")
        self.role = RoleProfile.objects.create(role_code="MCP_ADMIN", display_name="管理员",
                                               auth_group=Group.objects.create(name="mcp-admin"))
        self.assignment = EmployeeRoleAssignment.objects.create(
            employee=self.employee, role_profile=self.role, effective_from=now - timedelta(days=1))
        self.callback = MuseJournalCallback.objects.create(uri=MUSE_CALLBACK)
        self.oauth = MuseJournalClient.objects.create(redirect_uris=[MUSE_CALLBACK])
        self.token = secrets.token_hex(32)
        self.grant = MuseJournalGrant.objects.create(
            client=self.oauth, employee=self.employee, role=self.role, user=self.user, redirect_uri=MUSE_CALLBACK,
            challenge=secrets.token_urlsafe(32), authorized_at=now - timedelta(days=1),
            expires_at=now - timedelta(days=1) + timedelta(minutes=5), consumed_at=now - timedelta(hours=23, minutes=59),
            token_digest=MuseJournalGrant.hash_secret(self.token))
        self.binding = MuseJournalBinding.objects.create(
            testing=True, test_employee=self.employee, test_user=self.user, grant=self.grant,
            generated_at=now - timedelta(days=1), expires_at=now)
        config = WeComConfig.objects.create(enabled=True, corp_id="mcp-demo", secret_ciphertext="encrypted")
        WeComJournalPolicy.objects.create(
            corp_id=config.corp_id, agent_id=config.agent_id,
            templates=[{"template_id": "A", "name": "日报", "start_hour": 0, "allow_stat_denied": False}])
        self.fetch = self.enterContext(patch(
            "apps.assistant_api.manager_services.read_report_day",
            return_value=([{"records": [{"fields": [{"title": "工作内容", "text": BODY}]}]}],
                          {"summary": {}, "warnings": []})))
        self.key = Ed25519PrivateKey.generate()
        self.public = self.key.public_key().public_bytes_raw().hex()

    def rpc(self, method, params):
        response = self.client.post(PATH, {"jsonrpc": "2.0", "id": 14, "method": method, "params": params},
                                    format="json")
        self.assertIn("no-store", response["Cache-Control"])
        return response

    def call(self, name, arguments):
        return self.rpc("tools/call", {"name": name, "arguments": arguments})

    def result(self, name, arguments):
        response = self.call(name, arguments)
        self.assertEqual(response.status_code, 200, response.content)
        body = response.json()
        self.assertEqual(body["id"], 14)
        self.assertNotIn("error", body)
        return json.loads(body["result"]["content"][0]["text"])

    def denied(self, name, arguments):
        response = self.call(name, arguments)
        self.assertIn(response.status_code, (401, 403), response.content)
        self.assertNotIn(BODY, str(response.json()))

    def signed(self, action, **fields):
        payload = {"public_key": self.public, **fields}
        challenge = self.result(CHALLENGE, {**payload, "action": action})["challenge"]
        return {**payload, "challenge": challenge, "signature": self.key.sign(challenge.encode("utf-8")).hex()}

    def pair(self):
        self.code, _ = issue_invite(self.employee)
        payload = {**self.signed("pair"), "code": self.code}
        self.assertTrue(self.result(PAIR, payload)["paired"])
        return payload

    def test_discovery_and_anonymous_access_are_read_only(self):
        self.assertEqual(self.client.get(PATH).status_code, 405)
        init = self.rpc("initialize", {"protocolVersion": "2025-11-25"})
        self.assertEqual(init.json()["result"]["protocolVersion"], "2025-11-25")
        notice = self.client.post(PATH, {"jsonrpc": "2.0", "method": "notifications/initialized"}, format="json")
        self.assertEqual(notice.status_code, 202)
        tools = self.rpc("tools/list", {}).json()["result"]["tools"]
        self.assertCountEqual([tool["name"] for tool in tools], [PAIR, READ, CHALLENGE])
        for name, arguments in [
            ("factory_me", {}), ("get_report", {}), (READ, {}),
            (CHALLENGE, {"public_key": self.public, "action": "read"}),
            (CHALLENGE, {"public_key": self.public, "action": "read", "date": "2025-02-31"}),
            (CHALLENGE, {"public_key": self.public, "action": "pair", "date": DAY}),
            (CHALLENGE, {"public_key": self.public, "action": "pair", "employee": ""}),
        ]:
            with self.subTest(name=name, arguments=arguments):
                self.assertEqual(self.call(name, arguments).json()["error"]["code"], -32602)
        msg = {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}
        self.assertEqual(self.client.post(PATH, msg, format="json", HTTP_ORIGIN="https://example.invalid").status_code,
                         403)
        self.assertEqual(self.client.post(PATH + "?extra=1", msg, format="json").status_code, 400)
        self.assertFalse(JournalDevice.objects.exists())
        self.fetch.assert_not_called()

    def test_only_active_bound_test_employee_can_receive_invitation(self):
        other = Employee.objects.create(user=get_user_model().objects.create_superuser("other-admin"),
                                        employee_code="OTHER-DEMO", display_name=self.employee.display_name)
        EmployeeRoleAssignment.objects.create(employee=other, role_profile=self.role, effective_from=timezone.now())
        with self.assertRaises(PermissionDenied):
            issue_invite(other)
        self.binding.testing = False
        self.binding.manager_employee = self.employee
        self.binding.manager_user = self.user
        self.binding.save()
        with self.assertRaises(PermissionDenied):
            issue_invite(self.employee)
        self.assertFalse(JournalDevice.objects.exists())

    def test_command_issue_and_independent_revocation(self):
        out = StringIO()
        with patch("sys.stdout.isatty", return_value=False):
            call_command("journal_mcp_device", "issue", str(self.employee.pk), stdout=out)
        invitation = json.loads(out.getvalue())
        self.assertEqual(len(invitation["code"]), 43)
        self.result(PAIR, {**self.signed("pair"), "code": invitation["code"]})
        with self.assertRaises(PermissionDenied):
            issue_invite(self.employee)
        pending = self.signed("read", date=DAY)
        call_command("journal_mcp_device", "revoke", str(self.employee.pk), stdout=StringIO())
        self.denied(READ, pending)
        self.assertFalse(AuditLog.objects.filter(after_data__icontains=invitation["code"]).exists())

    def test_device_proof_expires_in_five_minutes(self):
        self.pair()
        with patch("django.core.signing.time.time", return_value=time.time()-305):
            old = self.signed("read", date=DAY)
        self.denied(READ, old)
        self.fetch.assert_not_called()

    def test_invite_is_hashed_replaced_expires_and_cannot_be_replayed(self):
        old, _ = issue_invite(self.employee)
        self.assertNotIn(old, str(JournalDevice.objects.values().get()))
        current, _ = issue_invite(self.employee)
        self.denied(PAIR, {**self.signed("pair"), "code": old})
        pending = {**self.signed("pair"), "code": current}
        JournalDevice.objects.filter(grant=self.grant).update(expires_at=timezone.now() - timedelta(seconds=1))
        self.denied(PAIR, pending)
        accepted = self.pair()
        self.denied(PAIR, accepted)
        row = JournalDevice.objects.get(grant=self.grant)
        self.assertFalse(row.invite_digest)
        self.assertIsNotNone(row.paired_at)

    def test_invalid_pair_signature_does_not_consume_invite(self):
        code, _ = issue_invite(self.employee)
        payload = {**self.signed("pair"), "code": code}
        self.denied(PAIR, {**payload, "signature": "00" * 64})
        self.assertTrue(self.result(PAIR, {**self.signed("pair"), "code": code})["paired"])

    def test_notification_cannot_pair_even_with_valid_signature_and_code(self):
        code, _ = issue_invite(self.employee)
        args = {**self.signed("pair"), "code": code}
        notice = {"jsonrpc": "2.0", "method": "tools/call", "params": {"name": PAIR, "arguments": args}}
        self.assertEqual(self.client.post(PATH, notice, format="json").status_code, 202)
        self.assertIsNone(JournalDevice.objects.get(grant=self.grant).paired_at)
        self.assertTrue(self.result(PAIR, args)["paired"])

    def test_challenges_bound_to_operation_date_device_and_single_use(self):
        paired = self.pair()
        self.denied(READ, {key: paired[key] for key in ("challenge", "signature", "public_key")} | {"date": DAY})
        self.denied(READ, {**self.signed("read", date=DAY), "date": OTHER_DAY})
        other = Ed25519PrivateKey.generate()
        payload = self.signed("read", date=DAY)
        self.denied(READ, {**payload, "public_key": other.public_key().public_bytes_raw().hex(),
                           "signature": other.sign(payload["challenge"].encode()).hex()})
        self.denied(READ, {**self.signed("read", date=DAY), "signature": "00" * 64})
        self.fetch.assert_not_called()
        accepted = self.signed("read", date=DAY)
        data = self.result(READ, accepted)["data"]
        self.assertEqual(data["date"], DAY)
        self.assertFalse(data["stale"])
        self.assertIn(BODY, str(data["templates"]))
        self.denied(READ, accepted)
        self.fetch.assert_called_once()
        audit = AuditLog.objects.filter(actor_employee=self.employee)
        self.assertTrue(audit.filter(object_type="MUSE_WORK_JOURNALS", action="READ", after_data__channel="mcp",
                                     after_data__status=200, after_data__date=DAY, after_data__stale=False).exists())
        recorded = str(list(audit.values()))
        for value in (self.code, self.token, accepted["signature"], accepted["challenge"], BODY):
            self.assertNotIn(value, recorded)

    def test_mcp_revocation_preserves_legacy_oauth_and_rejects_cached_read(self):
        self.pair()
        self.result(READ, self.signed("read", date=DAY))
        pending = self.signed("read", date=DAY)
        revoke_device(self.employee)
        self.denied(READ, pending)
        self.grant.refresh_from_db()
        self.assertIsNone(self.grant.revoked_at)
        self.assertEqual(self.grant.token_digest, MuseJournalGrant.hash_secret(self.token))
        old = self.client.get(JOURNAL_PATH, {"date": DAY}, HTTP_AUTHORIZATION="Bearer " + self.token)
        self.assertEqual(old.status_code, 200)
        self.fetch.assert_called_once()

    def test_grant_client_binding_employee_and_role_rechecked_after_challenge(self):
        self.pair()
        targets = [
            (self.grant, "revoked_at", timezone.now()), (self.oauth, "revoked_at", timezone.now()),
            (self.binding, "revoked_at", timezone.now()), (self.callback, "enabled", False),
            (self.employee, "status", "LEFT"), (self.user, "is_superuser", False),
            (self.assignment, "effective_to", timezone.now()),
        ]
        for obj, field, bad_value in targets:
            with self.subTest(obj=type(obj).__name__, field=field):
                pending = self.signed("read", date=DAY)
                rows = type(obj).objects.filter(pk=obj.pk)
                rows.update(**{field: bad_value})
                try:
                    self.denied(READ, pending)
                finally:
                    rows.update(**{field: getattr(obj, field)})
        self.fetch.assert_not_called()

    def test_role_removed_during_refresh_never_saves_or_serves_report(self):
        self.pair()

        def remove_assignment(*args):
            self.assignment.delete()
            return self.fetch.return_value

        self.fetch.side_effect = remove_assignment
        self.denied(READ, self.signed("read", date=DAY))
        self.fetch.assert_called_once()
        self.assertFalse(WeComJournalDay.objects.exists())

    def test_upstream_failure_preserves_original_data_time_and_marks_stale(self):
        self.pair()
        self.result(READ, self.signed("read", date=DAY))
        stamp = timezone.now() - timedelta(minutes=11)
        WeComJournalDay.objects.filter(kind=WeComJournalDay.REPORT).update(updated_at=stamp)
        self.fetch.side_effect = WeComError("JOURNAL_INVALID", "private-upstream-error")
        stale = self.result(READ, self.signed("read", date=DAY))["data"]
        self.assertTrue(stale["stale"])
        self.assertIn(BODY, str(stale["templates"]))
        self.assertEqual(WeComJournalDay.objects.get().updated_at, stamp)
        missing = self.call(READ, self.signed("read", date=OTHER_DAY))
        self.assertEqual(missing.status_code, 502)
        self.assertNotIn("private-upstream-error", missing.content.decode())

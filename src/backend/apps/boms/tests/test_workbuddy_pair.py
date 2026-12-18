"""虚构经办人在无登录会话的客户端用一次性邀请绑定自己的 BOM 连接。"""
import secrets
from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone
from rest_framework.exceptions import APIException
from rest_framework.test import APIClient, APITestCase

from apps.assistant_api.models import AssistantToken
from apps.audit.models import AuditLog

from ..mcp.pairing import issue_invitation, revoke_invitation
from ..models import BomImportPolicy, BomPairingInvitation
from . import test_bom_mcp as mcp
from .test_import_plan_drafts import DraftFixtures


PAIR = mcp.ENDPOINT + "/pair"


@override_settings(DEBUG=False, FILE_VIRUS_SCAN_ENABLED=False, CACHES={
    name: {"BACKEND": "django.core.cache.backends.locmem.LocMemCache", "LOCATION": "pair-" + name}
    for name in ("default", "configuration", "wecom", "bom_import")
})
class WorkBuddyPairTests(DraftFixtures, APITestCase):
    rpc = mcp.BomMcpTests.rpc
    tool = mcp.BomMcpTests.tool

    def setUp(self):
        super().setUp()
        self.assignment = mcp.assign(self.employee, "PAIR_OPERATOR")
        self.role = self.assignment.role_profile
        self.client = APIClient(enforce_csrf_checks=True)
        self.secret = secrets.token_urlsafe(48)
        self.digest = AssistantToken.hash_secret(self.secret, mcp.PURPOSE)
        self.tokens = AssistantToken.objects.filter(employee=self.employee, purpose=mcp.PURPOSE)

    def pair(self, invitation, **changes):
        payload = {"invitation": invitation, "device_digest": self.digest, **changes}
        response = self.client.post(PAIR, payload, format="json")
        self.assertIn("no-store", response["Cache-Control"])
        self.assertFalse(any(s.encode() in response.content for s in (invitation, self.secret, self.digest)))
        return response

    def rejected(self, invitation, status=403, **changes):
        before = list(self.tokens.values())
        self.assertEqual(self.pair(invitation, **changes).status_code, status)
        self.assertTrue(list(self.tokens.values()) == before)

    def test_pair_once_upload_read_back_and_remove_access(self):
        invitation = issue_invitation(self.employee, self.role)
        self.assertEqual(len(invitation), 64)
        record = BomPairingInvitation.objects.get(employee=self.employee)
        self.assertFalse(record.digest == invitation)
        self.assertFalse(self.tokens.exists())
        self.assertEqual(self.client.get(PAIR).status_code, 405)
        response = self.pair(invitation)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"paired": True})
        record.refresh_from_db()
        self.assertIsNotNone(record.used_at)
        token = self.tokens.get()
        self.assertEqual((token.role, token.can_act), (self.role, True))
        self.assertTrue(token.digest == self.digest)
        self.rejected(invitation)
        self.rejected(invitation, device_digest=secrets.token_hex(32))
        logs = AuditLog.objects.filter(object_type="BOM_IMPORT_PAIRING")
        self.assertCountEqual(logs.values_list("action", flat=True), ["ISSUE", "PAIR"])
        audit = str(list(logs.values()))
        self.assertFalse(any(s in audit for s in (invitation, record.digest, self.secret, self.digest)))

        self.client.credentials(HTTP_AUTHORIZATION="Bearer " + invitation)
        self.rpc("ping", status=401)
        self.client.credentials(HTTP_AUTHORIZATION="Bearer " + self.secret)
        self.rpc("ping")
        self.assertEqual({t["name"] for t in self.rpc("tools/list")["result"]["tools"]}, mcp.NAMES)
        upload = self.client.post(mcp.ENDPOINT + "/upload", {
            "workbook": SimpleUploadedFile("合成.xlsx", mcp.workbook()),
        }, format="multipart")
        self.assertEqual(upload.status_code, 200)
        book = self.tool("read_workbook", {"workbook_id": upload.json()["workbook_id"]})
        self.assertEqual(book["name"], "合成.xlsx")
        self.change_pilot([])
        self.rpc("ping", status=401)
        self.change_pilot([self.employee])
        self.rpc("ping", status=401)

    def change_pilot(self, employees):
        admin, _ = get_user_model().objects.get_or_create(
            username="pair-admin", defaults={"is_staff": True, "is_superuser": True})
        browser = APIClient()
        browser.force_login(admin)
        response = browser.post(reverse("admin:boms_bomimportpolicy_changelist"), {
            "revision": BomImportPolicy.objects.get().revision,
            "allowed_employees": [str(e.pk) for e in employees], "ai_create_enabled": "on",
        })
        self.assertEqual(response.status_code, 302)

    def test_removed_invite_stays_invalid_after_readding_employee(self):
        invitation = issue_invitation(self.employee, self.role)
        self.change_pilot([])
        with self.assertRaises(APIException):
            issue_invitation(self.employee, self.role)
        self.change_pilot([self.employee])
        self.rejected(invitation)

    def test_replacement_and_expiration(self):
        old = issue_invitation(self.employee, self.role)
        current = issue_invitation(self.employee, self.role)
        self.rejected(old)
        with patch("apps.boms.mcp.pairing.timezone.now", return_value=timezone.now() + timedelta(hours=25)):
            self.rejected(current)

    def test_revoke_only_unused_invitation(self):
        invitation = issue_invitation(self.employee, self.role)
        revoke_invitation(self.employee)
        self.rejected(invitation)
        current = issue_invitation(self.employee, self.role)
        self.assertEqual(self.pair(current).status_code, 200)
        revoke_invitation(self.employee)
        self.client.credentials(HTTP_AUTHORIZATION="Bearer " + self.secret)
        self.rpc("ping")

    def test_invalid_input_does_not_consume_the_invitation(self):
        invitation = issue_invitation(self.employee, self.role)
        self.rejected(secrets.token_urlsafe(48))
        self.rejected(invitation, status=400, device_digest="invalid")
        self.rejected(invitation, status=400, employee_id=str(self.employee.pk))
        self.assertEqual(self.pair(invitation).status_code, 200)

    def test_manual_connection_cannot_be_overwritten(self):
        invitation = issue_invitation(self.employee, self.role)
        manual = AssistantToken.issue(self.employee, self.role, purpose=mcp.PURPOSE, can_act=True)
        self.rejected(invitation)
        with self.assertRaises(APIException):
            issue_invitation(self.employee, self.role)
        self.client.credentials(HTTP_AUTHORIZATION="Bearer " + manual)
        self.rpc("ping")

    def test_manual_revocation_cancels_pending_invitation(self):
        invitation = issue_invitation(self.employee, self.role)
        browser = APIClient()
        browser.force_login(self.user)
        response = browser.post(mcp.SETUP, {"action": "revoke", "revision": "new"})
        self.assertEqual(response.status_code, 200)
        self.rejected(invitation)

    def test_role_ended_before_pairing(self):
        invitation = issue_invitation(self.employee, self.role)
        self.assignment.effective_to = timezone.now()
        self.assignment.save(update_fields=["effective_to"])
        self.rejected(invitation)

    def test_employee_left_before_pairing(self):
        invitation = issue_invitation(self.employee, self.role)
        self.employee.status = "LEFT"
        self.employee.save(update_fields=["status"])
        self.rejected(invitation)

    def test_employee_relinked_to_another_login_cannot_use_old_invitation(self):
        invitation = issue_invitation(self.employee, self.role)
        replacement = get_user_model().objects.create_user(username="replacement")
        replacement.user_permissions.set(self.user.user_permissions.all())
        self.employee.user = replacement
        self.employee.save(update_fields=["user"])
        self.rejected(invitation)

    def test_permission_removed_before_pairing(self):
        invitation = issue_invitation(self.employee, self.role)
        self.user.user_permissions.remove(*self.user.user_permissions.filter(codename="add_bom"))
        self.rejected(invitation)

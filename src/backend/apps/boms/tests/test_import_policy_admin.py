"""走真实后台表单，验证名单、撤销和审计在同一事务生效。"""
from unittest.mock import patch

from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from rest_framework.test import APIClient

from apps.assistant_api.models import AssistantToken
from apps.assistant_api.tests.mcp_client import FactoryMcpClient
from apps.audit.models import AuditLog
from apps.core.identity_switch_services import MARKER
from apps.organizations.models import Employee

from ..models import BomImportPolicy
from . import test_bom_mcp as mcp


class ImportPolicyAdminTests(TestCase):
    def setUp(self):
        users = get_user_model().objects
        self.admin = users.create_user(username="pilot-admin", is_staff=True, is_superuser=True)
        self.worker = Employee.objects.create(user=users.create_user(username="pilot-employee"),
                                              employee_code="PILOT01", display_name="试点经办人")
        self.role = mcp.assign(self.worker, "OPERATOR").role_profile
        self.client = Client(enforce_csrf_checks=True)
        self.client.force_login(self.admin)
        self.url = reverse("admin:boms_bomimportpolicy_changelist")

    def post(self, revision, *employees, **flags):
        return self.client.post(self.url, {
            "revision": revision, "allowed_employees": [str(e.pk) for e in employees], **flags,
        }, HTTP_X_CSRFTOKEN=self.client.cookies[settings.CSRF_COOKIE_NAME].value)

    @override_settings(FACTORY_MCP_ORIGIN="http://127.0.0.1:8080")
    def test_defaults_edit_revoke_only_import_token_and_require_fresh_issuance(self):
        self.assertContains(self.client.get(reverse("admin:index")), self.url)
        page = self.client.get(self.url)
        self.assertContains(page, "PILOT01 - 试点经办人")
        self.assertContains(page, "暂停确认导入单")
        self.assertContains(page, "试点时保持关闭")
        self.assertContains(page, "只有名单内的员工能使用 WorkBuddy 导入 BOM")
        self.assertFalse(page.context["form"]["draft_only"].value())
        self.assertTrue(page.context["form"]["ai_create_enabled"].value())
        self.assertFalse(BomImportPolicy.objects.exists())
        revision = page.context["form"]["revision"].value()
        self.assertEqual(self.post(revision, self.worker, draft_only="on", ai_create_enabled="on").status_code, 302)
        current = self.client.get(self.url).context["form"]
        self.assertIn(self.worker.pk, current.initial["allowed_employees"])
        self.assertEqual(self.post(revision).status_code, 409)
        active = AssistantToken.issue(self.worker, self.role, purpose=mcp.PURPOSE, can_act=True)
        factory = FactoryMcpClient.for_employee(self.worker, self.role, can_act=False)
        self.assertEqual(factory.rpc("ping").status_code, 200)
        self.assertEqual(self.post(current.initial["revision"]).status_code, 302)
        policy = BomImportPolicy.objects.get()
        self.assertFalse(policy.allowed_employees.exists())
        self.assertFalse(policy.draft_only or policy.ai_create_enabled)
        self.assertTrue(AssistantToken.objects.filter(purpose=mcp.PURPOSE, revoked_at__isnull=False).exists())
        self.assertTrue(AssistantToken.objects.filter(purpose=AssistantToken.FACTORY, revoked_at=None).exists())
        self.assertEqual(factory.rpc("ping").status_code, 200)
        logs = AuditLog.objects.filter(object_type="BOM_IMPORT_POLICY").order_by("occurred_at")
        self.assertEqual(logs.count(), 2)
        self.assertFalse(logs.first().before_data["draft_only"])
        self.assertTrue(logs.first().after_data["draft_only"])
        log = logs.last()
        self.assertEqual(log.before_data["allowed_employee_ids"], [str(self.worker.pk)])
        self.assertEqual(log.after_data["allowed_employee_ids"], [])
        self.assertEqual(log.after_data["revoked_token_count"], 1)
        self.assertEqual(log.after_data["operator_user_id"], str(self.admin.pk))
        self.assertNotIn(active, str(log.after_data))
        self.assertTrue(log.before_data["ai_create_enabled"] and log.before_data["draft_only"])
        self.assertFalse(log.after_data["ai_create_enabled"] or log.after_data["draft_only"])
        self.assertEqual(self.post(policy.revision, self.worker, draft_only="on").status_code, 302)
        api = APIClient()
        api.credentials(HTTP_AUTHORIZATION="Bearer " + active)
        result = api.post(mcp.ENDPOINT, {"jsonrpc": "2.0", "id": 1, "method": "ping"}, format="json")
        self.assertEqual(result.status_code, 401)

    def test_non_admin_switched_session_csrf_inactive_and_invalid_flag_rejected(self):
        self.client.get(self.url)
        self.assertEqual(self.client.post(self.url, {"revision": "new"}).status_code, 403)
        self.assertEqual(self.post("new", self.worker, ai_create_enabled="maybe").status_code, 400)
        self.worker.user.is_active = False
        self.worker.user.save(update_fields=["is_active"])
        self.assertEqual(self.post("new", self.worker).status_code, 400)
        session = self.client.session
        session[MARKER] = "switched"
        session.save()
        self.assertIn(self.client.get(self.url).status_code, (302, 403))
        staff = get_user_model().objects.create_user(username="non-admin", is_staff=True)
        profile = Employee.objects.create(user=staff, employee_code="STAFF01", display_name="普通后台员工")
        mcp.assign(profile, "PILOT_STAFF")
        self.client.force_login(staff)
        self.assertEqual(self.client.get(self.url).status_code, 403)
        self.assertFalse(BomImportPolicy.objects.exists())
        self.assertFalse(AuditLog.objects.filter(object_type="BOM_IMPORT_POLICY").exists())

    def test_failed_audit_rolls_back_policy_membership_and_token_revocation(self):
        self.client.get(self.url)
        self.assertEqual(self.post("new", self.worker, draft_only="on", ai_create_enabled="on").status_code, 302)
        policy = BomImportPolicy.objects.get()
        AssistantToken.issue(self.worker, self.role, purpose=mcp.PURPOSE, can_act=True)
        with patch("apps.boms.import_policy.write_audit_log", side_effect=RuntimeError("审计写入失败")):
            with self.assertRaisesMessage(RuntimeError, "审计写入失败"):
                self.post(policy.revision)
        policy.refresh_from_db()
        self.assertTrue(policy.allowed_employees.filter(pk=self.worker.pk).exists())
        self.assertTrue(policy.draft_only and policy.ai_create_enabled)
        self.assertTrue(AssistantToken.objects.filter(purpose=mcp.PURPOSE, revoked_at=None).exists())

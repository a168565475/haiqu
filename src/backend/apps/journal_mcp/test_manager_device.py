"""总经理直接配对和原有管理员设备在同一数据库中使用。"""
from datetime import timedelta

from cryptography.fernet import Fernet
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from django.contrib.auth.models import Group
from django.test import override_settings
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied
from rest_framework.test import APIClient, APITestCase

from apps.access_control.tests.test_resource_scopes import ScopedActorMixin
from apps.assistant_api.models import MuseJournalBinding, MuseJournalGrant
from apps.audit.models import AuditLog
from apps.organizations.models import EmployeeRoleAssignment, RoleProfile
from apps.wecom.models import WeComJournalDay

from . import tests as personal
from .models import JournalDevice
from .services import issue_invite, revoke_device
from .tests import BODY, CHALLENGE, DAY, PAIR, READ


@override_settings(MODULE_ACCESS_ENABLED=True, ACCESS_MANAGEMENT_ENABLED=True, CONFIRMED_ROLE_POLICY_ENABLED=False,
                   CACHES=personal.TEST_CACHES, ASSISTANT_RATE="500/min", WECOM_FERNET_KEYS=[Fernet.generate_key()])
class ManagerDeviceTests(ScopedActorMixin, APITestCase):
    # 只复用原客户端及管理员配置，不继承并重复执行个人设备的用例。
    rpc = personal.JournalMcpTests.rpc
    call = personal.JournalMcpTests.call
    result = personal.JournalMcpTests.result
    denied = personal.JournalMcpTests.denied
    signed = personal.JournalMcpTests.signed
    pair_personal = personal.JournalMcpTests.pair

    def setUp(self):
        self.scoped_actor()
        self.permission = self.grant("wecom.view_workjournal")
        self.client = APIClient()  # 清除 scoped_actor 的登录态，所有调用仅使用设备签名。
        personal.JournalMcpTests.setUp(self)
        self.manager_role, _ = RoleProfile.objects.get_or_create(role_code="GENERAL_MANAGER", defaults={
            "display_name": "总经理", "auth_group": Group.objects.create(name="mcp-manager")})
        self.manager_assignment = EmployeeRoleAssignment.objects.create(
            employee=self.scope_employee, role_profile=self.manager_role, effective_from=timezone.now() - timedelta(days=1))
        self.manager = MuseJournalBinding.objects.create(
            testing=False, manager_employee=self.scope_employee, manager_user=self.scope_user,
            test_employee=self.employee, test_user=self.user)
        self.manager_key = Ed25519PrivateKey.generate()

    def manager_proof(self, *, pairing_id=None):
        public = self.manager_key.public_key().public_bytes_raw().hex()
        params = {"action": "pair", "pairing_id": pairing_id} if pairing_id else {"action": "read", "date": DAY}
        challenge = self.result(CHALLENGE, {"public_key": public, **params})["challenge"]
        proof = {"public_key": public, "challenge": challenge,
                 "signature": self.manager_key.sign(challenge.encode("utf-8")).hex()}
        if not pairing_id:
            proof["date"] = DAY
        return proof

    def manager_invite(self):
        code, _ = issue_invite(self.scope_employee)
        device = JournalDevice.objects.get(manager_binding=self.manager)
        self.assertIsNone(device.grant_id)
        self.assertEqual(device.manager_employee_id, self.scope_employee.pk)
        self.assertEqual(device.manager_user_id, self.scope_user.pk)
        self.assertEqual(device.manager_role_id, self.manager_role.pk)
        return {**self.manager_proof(pairing_id=device.revision.hex), "code": code}

    def pair_manager(self):
        args = self.manager_invite()
        self.assertTrue(self.result(PAIR, args)["paired"])
        return args

    def test_two_invites_cannot_cross_bind_and_both_read_without_login(self):
        code, _ = issue_invite(self.employee)
        manager = self.manager_invite()
        admin = {**self.signed("pair"), "code": code}
        self.denied(PAIR, {**admin, "code": manager["code"]})
        self.denied(PAIR, {**manager, "code": code})
        self.assertTrue(self.result(PAIR, manager)["paired"])
        self.assertTrue(self.result(PAIR, admin)["paired"])
        self.denied(PAIR, manager)
        self.assertEqual(MuseJournalGrant.objects.count(), 1)
        self.manager.refresh_from_db()
        self.assertIsNone(self.manager.grant_id)
        proof = self.manager_proof()
        self.assertIn(BODY, str(self.result(READ, proof)["data"]["templates"]))
        self.assertEqual(self.result(READ, self.signed("read", date=DAY))["data"]["date"], DAY)
        self.fetch.assert_called_once()
        audit = AuditLog.objects.filter(object_type="MUSE_WORK_JOURNALS", action="READ",
                                        after_data__channel="mcp", after_data__status=200, after_data__date=DAY)
        self.assertCountEqual(audit.values_list("actor_employee_id", flat=True), [self.scope_employee.pk, self.employee.pk])
        recorded = str(list(AuditLog.objects.values()))
        for value in (BODY, manager["code"], code, proof["signature"], proof["challenge"]):
            self.assertNotIn(value, recorded)

    def test_manager_reissue_invalidates_only_previous_manager_proof(self):
        self.pair_personal()
        pending = self.signed("read", date=DAY)
        old = self.manager_invite()
        new = self.manager_invite()
        self.denied(PAIR, old)
        self.denied(PAIR, {**old, "code": new["code"]})
        self.denied(PAIR, {**new, "code": old["code"]})
        self.assertTrue(self.result(PAIR, new)["paired"])
        with self.assertRaises(PermissionDenied):
            issue_invite(self.scope_employee)
        self.assertEqual(self.result(READ, pending)["data"]["date"], DAY)

    def test_revoking_manager_keeps_personal_device_and_oauth(self):
        self.pair_personal()
        self.pair_manager()
        pending = self.manager_proof()
        revoke_device(self.scope_employee)
        self.denied(READ, pending)
        self.assertEqual(self.result(READ, self.signed("read", date=DAY))["data"]["date"], DAY)
        self.grant.refresh_from_db()
        self.assertIsNone(self.grant.revoked_at)
        self.assertEqual(self.grant.token_digest, MuseJournalGrant.hash_secret(self.token))

    def test_revoking_personal_keeps_manager_device(self):
        self.pair_personal()
        self.pair_manager()
        pending = self.signed("read", date=DAY)
        revoke_device(self.employee)
        self.denied(READ, pending)
        self.assertEqual(self.result(READ, self.manager_proof())["data"]["date"], DAY)

    def test_manager_loses_role_before_pairing(self):
        pending = self.manager_invite()
        self.manager_assignment.delete()
        self.denied(PAIR, pending)
        self.assertIsNone(JournalDevice.objects.get(manager_binding=self.manager).public_key)
        with self.assertRaises(PermissionDenied):
            issue_invite(self.scope_employee)

    def test_manager_rechecked_for_cached_reports(self):
        self.pair_manager()
        self.result(READ, self.manager_proof())
        for obj, field, value in [
            (self.scope_employee, "status", "LEFT"), (self.scope_user, "is_active", False),
            (self.manager_assignment, "effective_to", timezone.now()), (self.manager, "revoked_at", timezone.now()),
            (self.manager, "generated_at", timezone.now()),
            (self.manager, "manager_employee_id", self.employee.pk), (self.manager, "manager_user_id", self.user.pk),
        ]:
            with self.subTest(field=field):
                pending = self.manager_proof()
                rows = type(obj).objects.filter(pk=obj.pk)
                rows.update(**{field: value})
                try:
                    self.denied(READ, pending)
                finally:
                    rows.update(**{field: getattr(obj, field)})
        pending = self.manager_proof()
        self.permission.role.employee_assignments.all().delete()
        self.denied(READ, pending)
        self.fetch.assert_called_once()

    def test_permission_removed_during_refresh_blocks_response_and_snapshot(self):
        self.pair_manager()

        def remove_access(*args):
            self.permission.role.employee_assignments.all().delete()
            return self.fetch.return_value

        self.fetch.side_effect = remove_access
        self.denied(READ, self.manager_proof())
        self.fetch.assert_called_once()
        self.assertFalse(WeComJournalDay.objects.exists())

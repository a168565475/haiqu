"""企微通讯录回调只为归属明确的新员工安排车间，不替代人工调岗。"""
import base64
import hashlib
import secrets
import struct
from urllib.parse import urlencode
from xml.etree import ElementTree

from cryptography.fernet import Fernet
from cryptography.hazmat.primitives import padding
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from django.contrib.auth import get_user_model
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from apps.attendance.models import AttendanceWorkbenchConfig
from apps.attendance.wecom_contacts_callback import handle_contact_event_xml
from apps.organizations.models import Employee, OrganizationUnit
from apps.wecom.credentials import encrypt_secret
from apps.wecom.models import WeComBinding, WeComConfig, WeComDepartmentMapping
from apps.workshop_config.models import Workshop
from apps.workshop_config.selectors import active_employees


def contact_xml(user_id, departments, *, change="create_user", position=None, name="新员工"):
    root = ElementTree.Element("xml")
    fields = {
        "MsgType": "event", "Event": "change_contact", "ChangeType": change,
        "UserID": user_id, "Name": name, "Department": departments,
    }
    if position is not None:
        fields["Position"] = position
    for tag, text in fields.items():
        ElementTree.SubElement(root, tag).text = text
    return ElementTree.tostring(root, encoding="unicode")


@override_settings(DEV_AUTO_LOGIN_ENABLED=False)
class WeComContactsCallbackTests(TestCase):
    corp_id = "ww-test-contacts"

    @classmethod
    def setUpTestData(cls):
        cls.production, _ = OrganizationUnit.objects.get_or_create(
            unit_code="DEPT_PRODUCTION", defaults={"unit_name": "生产部"},
        )
        other = OrganizationUnit.objects.create(unit_code="TEST_CONTACTS_OTHER", unit_name="业务部")
        for name in ("金工车间", "装配车间", "车缝车间"):
            Workshop.objects.get_or_create(name=name)
        for dept_id, name, unit in (
            (710, "生产部", cls.production),
            (711, "金工车间", cls.production),
            (712, "装配车间", cls.production),
            (713, "缝纫车间", cls.production),
            (714, "金工车间", None),
            (715, "装配车间", other),
            (716, "装配车间办公室", cls.production),
        ):
            WeComDepartmentMapping.objects.create(
                corp_id=cls.corp_id, wecom_department_id=dept_id,
                wecom_department_name=name, organization_unit=unit,
            )

    def create_member(self, user_id, departments, **kwargs):
        result = handle_contact_event_xml(self.corp_id, contact_xml(user_id, departments, **kwargs))
        self.assertEqual(result["handled"], "created")
        return WeComBinding.objects.select_related("employee__workshop").get(
            corp_id=self.corp_id, user_id=user_id,
        )

    def test_create_assigns_mapped_workshops_and_default_positions_without_granting_access(self):
        accounts = get_user_model().objects.count()
        for dept_id, source_name, workshop_name, position in (
            (711, "金工车间", "金工车间", "金工"),
            (712, "装配车间", "装配车间", "装配"),
            (713, "缝纫车间", "车缝车间", "缝纫"),
        ):
            with self.subTest(source=source_name):
                binding = self.create_member(f"member-{dept_id}", str(dept_id))
                self.assertEqual(binding.department_snapshot, [{"id": dept_id, "name": source_name}])
                employee = binding.employee
                assignment = employee.organization_assignments.get()
                self.assertEqual(assignment.organization_unit_id, self.production.pk)
                self.assertTrue(assignment.is_primary)
                self.assertEqual(employee.workshop.name, workshop_name)
                self.assertEqual(employee.workshop_position, position)
                self.assertTrue(active_employees(Employee.objects.filter(pk=employee.pk)).exists())
                self.assertFalse(employee.workshop_is_supervisor)
                self.assertIsNone(employee.user_id)
                self.assertFalse(binding.created_account)
                self.assertFalse(employee.role_assignments.exists())
        self.assertEqual(get_user_model().objects.count(), accounts)

    def test_create_keeps_source_position_and_deduplicates_erp_department(self):
        binding = self.create_member("member-position", "710,711", position="焊接组长")
        employee = binding.employee
        self.assertEqual(binding.department_snapshot, [
            {"id": 710, "name": "生产部"}, {"id": 711, "name": "金工车间"},
        ])
        self.assertEqual(employee.organization_assignments.get().organization_unit_id, self.production.pk)
        self.assertEqual(employee.workshop.name, "金工车间")
        self.assertEqual(employee.workshop_position, "焊接组长")
        self.assertFalse(employee.workshop_is_supervisor)

    def test_redelivery_and_update_preserve_manual_workshop_and_position(self):
        user_id = "member-repeated"
        binding = self.create_member(user_id, "711", position="切割")
        employee = binding.employee
        employee.workshop = Workshop.objects.get(name="装配车间")
        employee.workshop_position = "人工安排岗位"
        employee.save(update_fields=["workshop", "workshop_position"])
        for event in (
            contact_xml(user_id, "711", position="切割"),
            contact_xml(user_id, "713", change="update_user", position="缝纫", name="更新姓名"),
        ):
            handle_contact_event_xml(self.corp_id, event)
            employee.refresh_from_db()
            self.assertEqual(WeComBinding.objects.get(corp_id=self.corp_id, user_id=user_id).employee_id, employee.pk)
            self.assertEqual(employee.organization_assignments.count(), 1)
            self.assertEqual(employee.workshop.name, "装配车间")
            self.assertEqual(employee.workshop_position, "人工安排岗位")
        self.assertEqual(employee.display_name, "更新姓名")

    def test_no_workshop_for_ambiguous_unknown_or_non_production_mapping(self):
        WeComDepartmentMapping.objects.create(
            corp_id="ww-another-corp", wecom_department_id=717,
            wecom_department_name="装配车间", organization_unit=self.production,
        )
        for index, departments in enumerate(("710", "711,712", "714", "715", "716", "717", "")):
            with self.subTest(departments=departments):
                employee = self.create_member(f"unassigned-{index}", departments, position="装配").employee
                self.assertIsNone(employee.workshop_id)
                self.assertEqual(employee.workshop_position, "")
                self.assertFalse(active_employees(Employee.objects.filter(pk=employee.pk)).exists())

    @override_settings(WECOM_FERNET_KEYS=[Fernet.generate_key().decode()])
    def test_encrypted_post_rejects_invalid_signature_then_accepts_signed_event(self):
        token = secrets.token_hex(16)
        key = secrets.token_bytes(32)
        WeComConfig.objects.create(corp_id=self.corp_id, enabled=True)
        AttendanceWorkbenchConfig.objects.create(
            corp_id=self.corp_id,
            contacts_callback_token_ciphertext=encrypt_secret(token),
            contacts_callback_aes_key_ciphertext=encrypt_secret(base64.b64encode(key).decode().rstrip("=")),
        )
        xml = contact_xml("member-signed", "713").encode()
        plain = secrets.token_bytes(16) + struct.pack("!I", len(xml)) + xml + self.corp_id.encode()
        padder = padding.PKCS7(256).padder()
        padded = padder.update(plain) + padder.finalize()
        encryptor = Cipher(algorithms.AES(key), modes.CBC(key[:16])).encryptor()
        encrypted = base64.b64encode(encryptor.update(padded) + encryptor.finalize()).decode()
        timestamp = str(int(timezone.now().timestamp()))
        nonce = secrets.token_hex(8)
        signed = "".join(sorted([token, timestamp, nonce, encrypted]))
        signature = hashlib.sha1(signed.encode()).hexdigest()
        url = reverse("attendance-wecom-contacts-callback")
        client = Client(enforce_csrf_checks=True)

        def post(digest):
            query = urlencode({"timestamp": timestamp, "nonce": nonce, "msg_signature": digest})
            return client.post(f"{url}?{query}", f"<xml><Encrypt>{encrypted}</Encrypt></xml>", content_type="text/xml")

        self.assertEqual(post("invalid").status_code, 403)
        self.assertFalse(WeComBinding.objects.filter(corp_id=self.corp_id, user_id="member-signed").exists())
        self.assertEqual(post(signature).content, b"success")
        employee = WeComBinding.objects.get(corp_id=self.corp_id, user_id="member-signed").employee
        self.assertEqual(employee.workshop.name, "车缝车间")
        self.assertEqual(employee.workshop_position, "缝纫")

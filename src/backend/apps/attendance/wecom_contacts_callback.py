"""企业微信「通讯录变更」接收事件服务器回调（GET 校验 + POST 实时同步入职/改信息/离职）。"""
import base64
import hashlib
import struct
import uuid
import xml.etree.ElementTree as ET

from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from django.db import transaction
from django.http import HttpResponse
from django.utils import timezone
from django.utils.decorators import method_decorator
from django.views import View
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.debug import sensitive_variables

from apps.core.audit import write_audit_log
from apps.organizations.models import Employee, EmployeeStatus, OrganizationUnit
from apps.wecom.credentials import CredentialError, decrypt_secret
from apps.wecom.department_assignment_selectors import department_plan
from apps.wecom.department_mapping_selectors import mapping_snapshot
from apps.wecom.employee_onboarding import assign_initial_workshop, assign_mapped_departments
from apps.wecom.models import WeComBinding
from apps.wecom.selectors import get_config
from .models import AttendanceWorkbenchConfig


def _verify_signature(token, timestamp, nonce, encrypted, msg_signature):
    items = sorted([token, timestamp, nonce, encrypted])
    digest = hashlib.sha1("".join(items).encode("utf-8")).hexdigest()
    return digest == msg_signature


@sensitive_variables()
def _decrypt_wecom_payload(aes_key_b64, encrypted_b64, expected_corp_id):
    aes_key = base64.b64decode(aes_key_b64 + "=")
    if len(aes_key) != 32:
        raise ValueError("EncodingAESKey 长度无效")
    iv = aes_key[:16]
    ciphertext = base64.b64decode(encrypted_b64)
    cipher = Cipher(algorithms.AES(aes_key), modes.CBC(iv))
    decryptor = cipher.decryptor()
    plain = decryptor.update(ciphertext) + decryptor.finalize()
    pad = plain[-1]
    if pad < 1 or pad > 32:
        raise ValueError("PKCS7 填充无效")
    content = plain[:-pad]
    # 前 16 字节随机串，接着 4 字节网络序长度，再接着消息正文，最后为 receiveid (CorpID)
    msg_len = struct.unpack("!I", content[16:20])[0]
    msg_bytes = content[20:20 + msg_len]
    receive_id = content[20 + msg_len:].decode("utf-8")
    if receive_id != expected_corp_id:
        raise ValueError("CorpID 不匹配")
    return msg_bytes.decode("utf-8")


def _xml_text(root, tag, default=""):
    node = root.find(tag)
    return (node.text or "").strip() if node is not None else default


def _parse_dept_ids(dept_str):
    ids = []
    for value in dept_str.split(","):
        value = value.strip()
        if not value.isdecimal() or not 0 < int(value) < 2 ** 32:
            return []  # 不按残缺的来源名单自动安排车间。
        if int(value) not in ids:
            ids.append(int(value))
    return ids


def _sync_mapped_departments(binding, root, dept_ids, *, new_employee=False):
    if not dept_ids:
        return
    mappings = mapping_snapshot(binding.corp_id)
    by_source = {row["wecom_department_id"]: row for row in mappings["mappings"]}
    snapshot = [{"id": pk, "name": by_source.get(pk, {}).get("wecom_department_name")} for pk in dept_ids]
    if binding.department_snapshot != snapshot:
        binding.department_snapshot = snapshot
        binding.save(update_fields=["department_snapshot", "updated_at"])

    employee = binding.employee
    if employee.status != EmployeeStatus.ACTIVE or employee.archived_at or employee.organization_assignments.exists():
        return
    primary = _xml_text(root, "MainDepartment")
    if primary:
        if not primary.isdecimal() or int(primary) not in dept_ids:
            return
        primary_id = int(primary)
    else:
        # 推送可能只有 Department。来源全部合并到同一个 ERP 部门时主归属唯一。
        targets = {by_source.get(pk, {}).get("organization_unit_id") for pk in dept_ids}
        if len(targets) != 1 or None in targets:
            return
        primary_id = dept_ids[0]
    member = {"department": dept_ids, "main_department": primary_id, "position": _xml_text(root, "Position")}
    plan = department_plan(member, mappings)
    assign_mapped_departments(employee, plan)
    if new_employee:
        assign_initial_workshop(employee, member, mappings, plan)


@transaction.atomic
def handle_contact_event_xml(corp_id, xml_text):
    """处理企业微信解密后的 change_contact XML 事件。"""
    root = ET.fromstring(xml_text)
    msg_type = _xml_text(root, "MsgType")
    event = _xml_text(root, "Event")
    change_type = _xml_text(root, "ChangeType")
    if msg_type != "event" or event != "change_contact":
        return {"ignored": True, "event": event}

    user_id = _xml_text(root, "UserID")
    if not user_id:
        return {"ignored": True, "reason": "missing_userid"}

    name = _xml_text(root, "Name") or user_id
    mobile = _xml_text(root, "Mobile")
    email = _xml_text(root, "Email")
    status_str = _xml_text(root, "Status")
    dept_ids = _parse_dept_ids(_xml_text(root, "Department"))

    if change_type == "create_user" and status_str not in ("", "1", "4"):
        return {"ignored": True, "reason": "inactive_member"}
    # 与通讯录同步按相同顺序锁定；重复推送时复用同一员工，不能锁可空的账号外联。
    if change_type == "create_user" or dept_ids:
        OrganizationUnit.objects.select_for_update().filter(unit_code="HAIQU").first()
    binding = (
        WeComBinding.objects.select_for_update(of=("self", "employee"))
        .select_related("employee", "employee__user")
        .filter(corp_id=corp_id, user_id__iexact=user_id)
        .first()
    )

    if change_type == "create_user":
        if binding is not None:
            emp = binding.employee
            emp.display_name = name[:150]
            if mobile:
                emp.phone = mobile[:50]
            if email:
                emp.email = email[:254]
            if emp.status == EmployeeStatus.LEFT:
                emp.status = EmployeeStatus.ACTIVE
                emp.workshop_status = "ACTIVE"
                emp.left_at = None
            emp.save()
            binding.member_name = name[:150]
            binding.save(update_fields=["member_name", "updated_at"])
            _sync_mapped_departments(binding, root, dept_ids)
            return {"handled": "reactivated", "user_id": user_id, "name": emp.display_name}

        emp = Employee.objects.create(
            user=None,
            employee_code="WECOM-" + uuid.uuid4().hex[:12].upper(),
            display_name=name[:150],
            phone=mobile[:50],
            email=email[:254],
            status=EmployeeStatus.ACTIVE,
            hired_at=timezone.localdate(),
        )
        binding = WeComBinding.objects.create(
            corp_id=corp_id,
            user_id=user_id,
            member_name=name[:150],
            employee=emp,
            source="AUTO",
            created_account=False,
        )
        _sync_mapped_departments(binding, root, dept_ids, new_employee=True)
        write_audit_log(
            object_type="WECOM_CONTACTS_EVENT",
            object_id=emp.pk,
            action="CREATE_USER",
            after_data={"user_id": user_id, "display_name": emp.display_name, "departments": dept_ids},
        )
        return {"handled": "created", "user_id": user_id, "name": emp.display_name}

    if change_type == "update_user":
        if binding is None:
            return {"ignored": True, "reason": "unbound_user"}
        emp = binding.employee
        if _xml_text(root, "Name"):
            emp.display_name = name[:150]
            binding.member_name = name[:150]
            binding.save(update_fields=["member_name", "updated_at"])
        if mobile:
            emp.phone = mobile[:50]
        if email:
            emp.email = email[:254]
        # 2=已禁用, 5=退出企业 -> 自动标记离职
        if status_str in ("2", "5"):
            emp.status = EmployeeStatus.LEFT
            emp.workshop_status = "LEFT"
            if not emp.left_at:
                emp.left_at = timezone.localdate()
            if emp.user and emp.user.is_active and not emp.user.is_superuser:
                emp.user.is_active = False
                emp.user.save(update_fields=["is_active"])
        elif status_str == "1" and emp.status == EmployeeStatus.LEFT:
            emp.status = EmployeeStatus.ACTIVE
            emp.workshop_status = "ACTIVE"
            emp.left_at = None
        emp.save()
        _sync_mapped_departments(binding, root, dept_ids)
        write_audit_log(
            object_type="WECOM_CONTACTS_EVENT",
            object_id=emp.pk,
            action="UPDATE_USER",
            after_data={"user_id": user_id, "display_name": emp.display_name, "status": emp.status},
        )
        return {"handled": "updated", "user_id": user_id, "status": emp.status}

    if change_type == "delete_user":
        if binding is None:
            return {"ignored": True, "reason": "unbound_user"}
        emp = binding.employee
        emp.status = EmployeeStatus.LEFT
        emp.workshop_status = "LEFT"
        if not emp.left_at:
            emp.left_at = timezone.localdate()
        emp.save(update_fields=["status", "workshop_status", "left_at", "updated_at"])
        if emp.user and emp.user.is_active and not emp.user.is_superuser:
            emp.user.is_active = False
            emp.user.save(update_fields=["is_active"])
        write_audit_log(
            object_type="WECOM_CONTACTS_EVENT",
            object_id=emp.pk,
            action="DELETE_USER",
            after_data={"user_id": user_id, "display_name": emp.display_name, "left_at": emp.left_at.isoformat()},
        )
        return {"handled": "deleted_marked_left", "user_id": user_id}

    return {"ignored": True, "change_type": change_type}


@method_decorator(csrf_exempt, name="dispatch")
class WeComContactsCallbackView(View):
    """企业微信通讯录变更接收事件服务器入口（GET 校验 URL，POST 接收加密事件）。"""

    @sensitive_variables()
    def _load_credentials(self):
        cfg = get_config()
        wb = AttendanceWorkbenchConfig.objects.filter(corp_id=cfg.corp_id).first()
        if wb is None or not wb.contacts_callback_token_ciphertext or not wb.contacts_callback_aes_key_ciphertext:
            return None, None, None
        try:
            token = decrypt_secret(wb.contacts_callback_token_ciphertext)
            aes_key = decrypt_secret(wb.contacts_callback_aes_key_ciphertext)
        except CredentialError:
            return None, None, None
        return cfg.corp_id, token, aes_key

    def get(self, request):
        corp_id, token, aes_key = self._load_credentials()
        if not corp_id:
            return HttpResponse("callback not configured", status=503)
        msg_signature = request.GET.get("msg_signature", "")
        timestamp = request.GET.get("timestamp", "")
        nonce = request.GET.get("nonce", "")
        echostr = request.GET.get("echostr", "")
        if not (msg_signature and timestamp and nonce and echostr):
            return HttpResponse("missing params", status=400)
        if not _verify_signature(token, timestamp, nonce, echostr, msg_signature):
            return HttpResponse("invalid signature", status=403)
        try:
            plain = _decrypt_wecom_payload(aes_key, echostr, corp_id)
        except Exception:
            return HttpResponse("decrypt failed", status=400)
        return HttpResponse(plain, content_type="text/plain; charset=utf-8")

    def post(self, request):
        corp_id, token, aes_key = self._load_credentials()
        if not corp_id:
            return HttpResponse("callback not configured", status=503)
        msg_signature = request.GET.get("msg_signature", "")
        timestamp = request.GET.get("timestamp", "")
        nonce = request.GET.get("nonce", "")
        try:
            outer = ET.fromstring(request.body.decode("utf-8"))
            encrypted = _xml_text(outer, "Encrypt")
        except Exception:
            return HttpResponse("invalid xml", status=400)
        if not encrypted or not _verify_signature(token, timestamp, nonce, encrypted, msg_signature):
            return HttpResponse("invalid signature", status=403)
        try:
            plain_xml = _decrypt_wecom_payload(aes_key, encrypted, corp_id)
            handle_contact_event_xml(corp_id, plain_xml)
        except Exception:
            return HttpResponse("handle failed", status=500)
        return HttpResponse("success", content_type="text/plain; charset=utf-8")

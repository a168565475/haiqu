"""审批单打印。读过的加密存在 ERP，只向企业微信要新的和还没批完的；操作记录只记单号和谁打的。"""
import json
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, time, timedelta
from decimal import Decimal
from uuid import NAMESPACE_URL, uuid5

from django.core.cache import caches
from django.db import transaction
from django.utils import timezone
from django.views.decorators.debug import sensitive_variables
from rest_framework.exceptions import PermissionDenied, ValidationError

from apps.access_control.module_policy import has_permission
from apps.audit.models import AuditLog
from apps.core.audit import write_audit_log
from .approval_client import PAID, PASSED, PROCESSING, REVOKED, SHANGHAI, SLIP_STATUSES, TYPES, ApprovalClient, moment
from .approval_export import approval_workbook
from .approval_files import fetch
from .approval_pdf import approval_pdf, approval_pdf_with_files
from .client import CACHE_ERRORS, WeComError
from .credentials import CredentialError, decrypt_secret, encrypt_secret
from .journal_selectors import member_directory
from .models import WeComApproval, WeComDepartmentMapping, WeComDirectorySnapshot

PERMISSION = "wecom.print_approval"
AUDIT = {"object_type": "WECOM_APPROVAL", "action": "PRINT"}
PRINTABLE = (PASSED, PAID)
BATCH = 100
# 出纳常在通过以后才补“已付”的备注，实际见过隔将近一天的
REMARKS_WITHIN = timedelta(days=3)
CHECK_EVERY = timedelta(hours=1)
FILE_WORKERS = 4  # 一边下载一边缩图，开多了占内存


def require_approval_access(request):
    if not has_permission(request, PERMISSION):
        raise PermissionDenied("当前账号没有打印审批单的权限。")


def audit_id(corp_id, number):
    return uuid5(NAMESPACE_URL, f"wecom-approval:{corp_id}:{number}")


def _member_name(client, user_id):
    """没绑定 ERP 账号的人去企业微信查名字；已经离职查不到的，写账号。"""
    key = f"approval-member:{client.corp_id}:{user_id.lower()}"
    try:
        name = caches["wecom"].get(key)
        if not name:
            name = client.get_member(user_id)["name"]
            caches["wecom"].set(key, name, timeout=86400)
        return name
    except (WeComError, *CACHE_ERRORS):
        return user_id


def department_paths(corp_id):
    """部门带上级，写成“PMC/计划跟单”，不写公司。上级只有通讯录副本里有，没有副本时只写本部门。"""
    paths = dict(WeComDepartmentMapping.objects.filter(corp_id=corp_id)
                 .values_list("wecom_department_id", "wecom_department_name"))
    snapshot = WeComDirectorySnapshot.objects.filter(corp_id=corp_id).values_list("directory", flat=True).first() or {}
    units = {row["id"]: row for row in snapshot.get("departments") or []}
    for unit_id in units:
        names, current = [], unit_id
        while units.get(current, {}).get("parentid") and len(names) < 20:
            names.insert(0, units[current]["name"])
            current = units[current]["parentid"]
        if names:
            paths[unit_id] = "/".join(names)
    return paths


def fill_names(client, slips):
    """把企业微信账号换成人名、部门名。"""
    people = [row for slip in slips for row in (
        slip, *slip["copied"], *slip["comments"], *(person for step in slip["steps"] for person in step["people"]))]
    ids = {row["user_id"] for row in people if row["user_id"]}
    known = member_directory(client.corp_id, ids)
    names = {uid: known[uid.lower()][0] if uid.lower() in known else _member_name(client, uid) for uid in ids}
    for row in people:
        row["name"] = names.get(row["user_id"], "—")
    units = department_paths(client.corp_id)
    for slip in slips:
        own = known.get(slip["user_id"].lower(), ("", []))[1]
        slip["department"] = units.get(slip["department_id"]) or "/".join(own) or "—"
    return slips


def bounds(start, end):
    return (datetime.combine(start, time.min, SHANGHAI), datetime.combine(end + timedelta(days=1), time.min, SHANGHAI))


@sensitive_variables()
def save(corp_id, slips):
    WeComApproval.objects.bulk_create([WeComApproval(
        corp_id=corp_id, number=slip["number"], type=slip["type"], status=slip.get("status"),
        submitted_at=moment(slip["submitted_at"]) if slip["type"] else None,
        content_ciphertext=encrypt_secret(json.dumps(slip, ensure_ascii=False, default=str)) if slip["type"] else "",
    ) for slip in slips], update_conflicts=True, unique_fields=["corp_id", "number"],
        update_fields=["type", "status", "submitted_at", "content_ciphertext", "updated_at"])


@sensitive_variables()
def opened(row):
    """存着的内容。换过密钥、解不开的当作没存过。"""
    try:
        return json.loads(decrypt_secret(row.content_ciphertext))
    except CredentialError:
        return None


def last_step(slip):
    return max((row["at"] for step in slip["steps"] for row in step["people"]), default=0)


def outdated(row, revoked):
    """存着的这张要不要再向企业微信读一次。"""
    if not row.type:
        return False
    slip = opened(row)
    if slip is None or "files" not in slip or row.status == PROCESSING or revoked and row.status != REVOKED:
        return True
    return (row.updated_at < moment(last_step(slip)) + REMARKS_WITHIN
            and timezone.now() - row.updated_at >= CHECK_EVERY)


@sensitive_variables()
def sync(config, start, end):
    """补上没读过的，更新还没批完的、刚批完可能还会补备注的和通过后又撤销的；其余存着的不再读。"""
    client = ApprovalClient(config)
    first, last = (int(at.timestamp()) for at in bounds(start, end))
    numbers = client.every_number(first, last - 1)
    revoked = set(client.every_number(first, last - 1, REVOKED))
    saved = {row.number: row for row in WeComApproval.objects.filter(corp_id=client.corp_id, number__in=numbers)}
    wanted = [number for number in numbers
              if number not in saved or outdated(saved[number], number in revoked)]
    for at in range(0, len(wanted), BATCH):
        # 读一批存一批，中途断了下次接着来
        slips = client.details(wanted[at:at + BATCH])
        fill_names(client, [slip for slip in slips if slip["type"]])
        save(client.corp_id, slips)


def summary(slip, printed):
    fields = [block for block in slip["blocks"] if block["kind"] == "field"]
    amounts = [row["amount"] for row in sorted(slip["blocks"], key=lambda row: row.get("control") != "Total")
               if row.get("amount") is not None]
    reasons = [row["text"] for row in fields if "事由" in row["title"]] or [
        row["text"] for row in fields if row["control"] in ("Text", "Textarea")]
    done = slip["status"] in PRINTABLE
    return {
        "id": slip["number"], "type": slip["type"], "applicant": slip["name"], "department": slip["department"],
        "reason": reasons[0] if reasons else "", "attachments": len(slip.get("files", [])),
        "amount": Decimal(amounts[0]) if amounts else None, "submitted_at": slip["submitted_at"],
        "status": SLIP_STATUSES.get(slip["status"], "其他"), "printable": done,
        "passed_at": last_step(slip) or None if done else None,
        "printed_at": printed.occurred_at if printed else None,
        "printed_by": printed.actor_name_snapshot if printed else "",
    }


@sensitive_variables()
def saved_approvals(config, start, end):
    first, last = bounds(start, end)
    rows = WeComApproval.objects.filter(corp_id=config.corp_id, type__in=TYPES, submitted_at__gte=first, submitted_at__lt=last)
    slips = [slip for slip in map(opened, rows.order_by("-submitted_at", "-number")) if slip]
    return [row for _, row in with_marks(config, slips)]


def with_marks(config, slips):
    """（存着的内容，列表里的一行），行里带上谁什么时候打印过。"""
    ids = {audit_id(config.corp_id, slip["number"]): slip["number"] for slip in slips}
    logs = AuditLog.objects.filter(**AUDIT, object_id__in=ids).order_by("occurred_at", "id")
    printed = {ids[log.object_id]: log for log in logs}
    return [(slip, summary(slip, printed.get(slip["number"]))) for slip in slips]


@sensitive_variables()
def export_approvals(request, config, start, end, numbers):
    rows = WeComApproval.objects.filter(corp_id=config.corp_id, number__in=numbers, type__in=TYPES)
    slips = {row.number: opened(row) for row in rows}
    if not all(slips.get(number) for number in numbers):
        raise ValidationError({"numbers": "有的审批单已经变了，请重新查询后再导出。"})
    content = approval_workbook(with_marks(config, [slips[number] for number in numbers]), start, end)
    write_audit_log(object_type="WECOM_APPROVAL", action="EXPORT", object_id=audit_id(config.corp_id, "export"),
                    actor_employee=request.employee, request=request,
                    after_data={"start": start, "end": end, "count": len(numbers)})
    return content


@sensitive_variables()
def files_for(config, slips):
    """这些单子的附件，存过的直接用。返回按单子取附件的函数。"""
    client = ApprovalClient(config)
    ids = list(dict.fromkeys(media for slip in slips for media in slip.get("files", [])))
    if not ids:
        return lambda slip: []
    with ThreadPoolExecutor(max_workers=FILE_WORKERS) as pool:
        found = dict(zip(ids, pool.map(lambda media: fetch(client, media), ids), strict=True))
    return lambda slip: [dict(found[media]) for media in slip.get("files", [])]


@sensitive_variables()
def print_approvals(request, config, numbers, attachments=False):
    rows = WeComApproval.objects.filter(corp_id=config.corp_id, number__in=numbers, type__in=TYPES, status__in=PRINTABLE)
    slips = {row.number: opened(row) for row in rows}
    missing = [number for number in numbers if not slips.get(number)]
    if missing:
        raise ValidationError({"numbers": f"审批单 {'、'.join(missing)} 不是已通过的，请重新查询后再选。"})
    chosen = [slips[number] for number in numbers]
    printed = {"printed_by": request.employee.display_name, "printed_at": timezone.now()}
    if attachments:
        content = approval_pdf_with_files(chosen, files_for(config, chosen), **printed)
    else:
        content = approval_pdf(chosen, **printed)
    with transaction.atomic():
        for number in numbers:
            write_audit_log(**AUDIT, object_id=audit_id(config.corp_id, number), actor_employee=request.employee,
                            after_data={"number": number, "type": slips[number]["type"], "attachments": attachments},
                            request=request)
    return content

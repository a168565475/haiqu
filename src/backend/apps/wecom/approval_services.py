"""审批单打印：现读现打，内容不落库；操作记录只记单号和谁打的。"""
from datetime import datetime, time
from uuid import NAMESPACE_URL, uuid5

from django.core.cache import caches
from django.db import transaction
from django.utils import timezone
from django.views.decorators.debug import sensitive_variables
from rest_framework.exceptions import PermissionDenied, ValidationError

from apps.access_control.module_policy import has_permission
from apps.audit.models import AuditLog
from apps.core.audit import write_audit_log
from .approval_client import SHANGHAI, ApprovalClient
from .approval_pdf import approval_pdf
from .client import CACHE_ERRORS, WeComError
from .journal_selectors import member_directory
from .models import WeComDepartmentMapping, WeComDirectorySnapshot

PERMISSION = "wecom.print_approval"
AUDIT = {"object_type": "WECOM_APPROVAL", "action": "PRINT"}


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


def summary(slip, printed):
    fields = [block for block in slip["blocks"] if block["kind"] == "field"]
    amounts = [row["amount"] for row in sorted(fields, key=lambda row: row["control"] != "Total")
               if row.get("amount") is not None]
    return {
        "id": slip["number"], "type": slip["type"], "applicant": slip["name"], "department": slip["department"],
        "reason": next((row["text"] for row in fields if "事由" in row["title"]), ""),
        "amount": amounts[0] if amounts else None, "submitted_at": slip["submitted_at"],
        "passed_at": max((row["at"] for step in slip["steps"] for row in step["people"]), default=0) or None,
        "printed_at": printed.occurred_at if printed else None,
        "printed_by": printed.actor_name_snapshot if printed else "",
    }


@sensitive_variables()
def approval_page(config, start, end, cursor):
    client = ApprovalClient(config)
    first = int(datetime.combine(start, time.min, SHANGHAI).timestamp())
    last = int(datetime.combine(end, time.min, SHANGHAI).timestamp()) + 86400 - 1
    numbers, following = client.numbers(first, last, cursor)
    slips = fill_names(client, [slip for slip in client.details(numbers) if slip and slip["passed"]])
    ids = {audit_id(client.corp_id, slip["number"]): slip["number"] for slip in slips}
    logs = AuditLog.objects.filter(**AUDIT, object_id__in=ids).order_by("occurred_at", "id")
    printed = {ids[log.object_id]: log for log in logs}
    return {"data": [summary(slip, printed.get(slip["number"])) for slip in slips], "next_cursor": following}


@sensitive_variables()
def print_approvals(request, config, numbers):
    client = ApprovalClient(config)
    slips = client.details(numbers)
    changed = [number for number, slip in zip(numbers, slips, strict=True) if not slip or not slip["passed"]]
    if changed:
        raise ValidationError({"numbers": f"审批单 {'、'.join(changed)} 不是已通过的报销或付款，请重新查询后再选。"})
    fill_names(client, slips)
    content = approval_pdf(slips, printed_by=request.employee.display_name, printed_at=timezone.now())
    with transaction.atomic():
        for slip in slips:
            write_audit_log(**AUDIT, object_id=audit_id(client.corp_id, slip["number"]), actor_employee=request.employee,
                            after_data={"number": slip["number"], "type": slip["type"]}, request=request)
    return content

"""考勤月表提交时，和月表一起保存给财务的站内消息。"""
from types import SimpleNamespace

from django.utils import timezone
from rest_framework.exceptions import PermissionDenied

from apps.organizations.models import Employee
from apps.wecom.models import NotificationDelivery, NotificationEvent, NotificationRecipient
from apps.wecom.notification_catalog import ATTENDANCE_MONTH_SUBMITTED, ATTENDANCE_MONTH_SUBMITTED_NAME
from .payroll_services import require_payroll_access


MONTH_RECIPIENT_NAME = "邵晓丽"


def tell_month_submitted(period, actor, submission_id):
    # 先在全体在职员工中确认唯一性，不能用企微绑定排除掉同名的人。
    matches = list(Employee.objects.filter(
        display_name=MONTH_RECIPIENT_NAME, status="ACTIVE", archived_at__isnull=True,
    )[:2])
    if len(matches) != 1:
        return None
    person = matches[0]
    lines = [
        f"{period.month} 考勤月表已由{actor.display_name}核对并提交给财务。",
        "请前往 ERP「行政 → 工资管理」核算该月工资。",
    ]
    if period.submission_remark:
        lines.append(f"行政说明：{period.submission_remark}")

    # 每次提交有独立的审计记录，撤回后重新提交也能收到新消息。
    key = f"attendance-month-submitted:{submission_id}"
    event = NotificationEvent.objects.create(
        event_code=ATTENDANCE_MONTH_SUBMITTED, idempotency_key=key, object_type=period._meta.label,
        object_id=str(period.pk), rule_version=0, template_name=ATTENDANCE_MONTH_SUBMITTED_NAME,
        rendered_title=f"{period.month} 考勤月表已提交", rendered_body="\n".join(lines),
        target={"target_key": "factory-payroll", "route_name": "factory-payroll",
                "object_id": str(period.pk), "params": {"month": period.month}},
    )
    recipient = NotificationRecipient.objects.create(
        event=event, employee=person, employee_name=person.display_name, scope="ATTENDANCE_MONTH",
    )
    NotificationDelivery.objects.create(
        recipient=recipient, channel="IN_APP", idempotency_key=f"{key}:IN_APP",
        status="ACCEPTED", finished_at=timezone.now(),
    )
    return recipient


def accessible(recipient, user, cache=None):
    """按工资管理页的当前权限检查本人，列表请求内只核一次。"""
    if not user or not user.is_authenticated:
        return False
    key = ("attendance.view_payroll", user.pk)
    if cache is not None and key in cache:
        return cache[key] == recipient.employee_id
    try:
        employee_id = require_payroll_access(SimpleNamespace(user=user)).pk
    except PermissionDenied:
        employee_id = None
    if cache is not None:
        cache[key] = employee_id
    return employee_id == recipient.employee_id

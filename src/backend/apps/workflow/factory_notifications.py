"""厂长工作安排的定向站内消息、可选企微投递及截止时间扫描。"""
from datetime import timezone as dt_timezone

from django.conf import settings
from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied

from apps.core.audit import write_audit_log
from apps.core.auth import active_employee_for
from apps.wecom.models import NotificationEvent, NotificationRecipient
from apps.wecom.notification_catalog import FACTORY_WORK, FACTORY_WORK_NAME
from apps.wecom.notification_selectors import delivery_statuses
from apps.wecom.notification_services import create_recipient_deliveries
from .factory_access import can_deliver, is_manager, manager_context, manager_work, personal_work
from .models import FACTORY_WORK_ORIGIN, BusinessTask, FactoryWork, TaskEvent, TaskReminder, TaskReminderStatus, TaskStatus


_TITLES = {
    "create": "厂长安排了新工作，请接单",
    "update": "工作安排已调整，请查看",
    "ask": "厂长有追问，请查看处理记录并反馈",
    "remind": "厂长催办，请反馈进度",
    "due": "工作已到期，尚未提交结果",
    "reassign_needed": "工作已到期，负责人无法接收，请改派",
    "return": "厂长退回了工作，请补充结果",
    "accept": "员工已接单",
    "progress": "员工已反馈进度",
    "blocked": "执行受阻，请协调",
    "submit": "员工已提交结果，请验收",
    "verify": "厂长已确认完成",
}
_TO_MANAGER = {"accept", "progress", "blocked", "submit", "reassign_needed"}
_IN_APP_ONLY = {"ask", "reassign_needed"}


def work_wecom_enabled():
    return settings.FACTORY_WORK_ENABLED and settings.FACTORY_WORK_WECOM_ENABLED


def _key(task, action, version):
    # 进度反馈会更新工作版本，但不能让同一截止时间的自动催办再次发送。
    if action in ("due", "reassign_needed"):
        stamp = task.due_at.astimezone(dt_timezone.utc).isoformat()
        return f"factory-work:{task.pk}:due:{task.assignee_employee_id}:{stamp}"
    return f"factory-work:{task.pk}:{action}:{version}"


def _participants(task, action):
    if action == "due":
        return [task.assignee_employee, task.created_by_employee]
    return [task.created_by_employee if action in _TO_MANAGER else task.assignee_employee]


def _can_request_reassignment(work):
    manager = work.task.created_by_employee
    if not manager or not manager.user_id:
        return False
    context = manager_context(manager)
    return is_manager(context, write=True) and manager_work(context).filter(pk=work.pk).exists()


@transaction.atomic
def notify_work(work, action, *, version, recipient=None):
    """只持久化事件和渠道回执，企微由现有独立投递进程处理。"""
    task = work.task
    if not settings.FACTORY_WORK_ENABLED:
        raise PermissionDenied("工作安排人员或数据权限已变化，请重新核对。")
    if not can_deliver(work):
        # 负责人不能再接收时，只有仍可管理本项工作的厂长可收到改派提示。
        if action != "due" or not _can_request_reassignment(work):
            raise PermissionDenied("工作安排人员或数据权限已变化，请重新核对。")
        action = "reassign_needed"
    recipients = _participants(task, action)
    if recipient is not None and recipient not in recipients:
        raise PermissionDenied("只能通知本项工作的指定人员。")
    number = work.production_task.task_number if work.production_task_id else task.task_number
    title = f"{number} · {_TITLES[action]}"
    due = timezone.localtime(task.due_at).strftime("%Y-%m-%d %H:%M")
    # 详细要求和反馈仅在授权详情显示，通知卡片不携带反馈原文。
    subject = task.title if len(task.title) <= 120 else task.title[:119] + "…"
    body = f"{subject}\n负责人：{task.assignee_employee.display_name}\n截止时间：{due}\n工作编号：{task.task_number}"
    pk = str(task.pk)
    event, created = NotificationEvent.objects.get_or_create(
        idempotency_key=_key(task, action, version),
        defaults={
            "event_code": FACTORY_WORK, "object_type": work._meta.label, "object_id": pk,
            "object_version": str(version), "rule_version": 0, "template_name": FACTORY_WORK_NAME,
            "context": {"action": action, "accounts": {str(e.pk): str(e.user_id) for e in recipients}},
            "rendered_title": title, "rendered_body": body,
            "target": {"target_key": "factory-work-detail", "object_id": pk,
                       "route_name": "factory-work-detail", "params": {"id": pk}},
        },
    )
    if created:
        wecom_skip = "" if work_wecom_enabled() else "FACTORY_WORK_WECOM_DISABLED"
        if action in _IN_APP_ONLY:
            wecom_skip = "FACTORY_WORK_IN_APP_ONLY"
        create_recipient_deliveries(
            event, [{"employee": employee, "roles": []} for employee in recipients],
            scope=FACTORY_WORK, permissions=(), wecom_skip=wecom_skip,
        )
    return event


def work_recipient_accessible(recipient, user, *, for_delivery=False, cache=None):
    """重新核对收件账号、当前责任关系、任职范围；延期、改派后不补投旧企微。"""
    event = recipient.event
    if (not settings.FACTORY_WORK_ENABLED or event.status != "CREATED" or not user.is_active
            or event.context.get("accounts", {}).get(str(recipient.employee_id)) != str(user.pk)):
        return False
    if not for_delivery:
        # 消息列表和未读数以当前详情页的权限为准，按请求复用同一人的范围。
        employee = active_employee_for(user)
        if not employee or employee.pk != recipient.employee_id:
            return False
        if cache is None:
            return personal_work(manager_context(employee)).filter(pk=event.object_id).exists()
        key = (FACTORY_WORK, employee.pk)
        if key not in cache:
            visible = personal_work(manager_context(employee)).values_list("pk", flat=True)
            cache[key] = {str(pk) for pk in visible}
        return event.object_id in cache[key]
    if event.context["action"] in _IN_APP_ONLY:
        return False
    work = FactoryWork.objects.select_related(
        "task__created_by_employee__user", "task__assignee_employee__user", "production_task",
    ).filter(pk=event.object_id, task__archived_at__isnull=True).first()
    if not work or str(work.task.business_version) != event.object_version or not can_deliver(work):
        return False
    return any(e.pk == recipient.employee_id and e.user_id == user.pk
               for e in _participants(work.task, event.context["action"]))


def delivery_summary(work):
    """最近发给当前负责人的通知。已读只说明打开了站内信。"""
    row = (NotificationRecipient.objects.select_related("event").prefetch_related("deliveries")
           .filter(employee_id=work.task.assignee_employee_id, event__event_code=FACTORY_WORK,
                   event__object_id=str(work.pk)).order_by("-created_at", "-id").first())
    if not row:
        return None
    return {"action": row.event.context["action"], "created_at": timezone.localtime(row.created_at).isoformat(),
            "read_at": timezone.localtime(row.read_at).isoformat() if row.read_at else None,
            "channels": delivery_statuses(row)}


@transaction.atomic
def _process_one(task_id, reminder_id, now):
    # 与员工反馈、厂长验收和改期保持相同加锁顺序。占用中的工作留待下次扫描。
    task = (BusinessTask.objects.select_for_update(of=("self",), skip_locked=True)
            .select_related("factory_work__production_task", "created_by_employee__user", "assignee_employee__user")
            .filter(pk=task_id, origin_code=FACTORY_WORK_ORIGIN, factory_work__isnull=False).first())
    if not task:
        return False
    reminder = TaskReminder.objects.select_for_update().filter(
        pk=reminder_id, business_task=task, status=TaskReminderStatus.SCHEDULED, remind_at__lte=now,
    ).first()
    if not reminder:
        return False
    work = task.factory_work
    reason, action = "", "due"
    if task.archived_at or task.status not in (TaskStatus.PENDING, TaskStatus.IN_PROGRESS) or work.submitted_at:
        reason = "工作已提交、结束或归档。"
    elif task.due_at != reminder.remind_at:
        reason = "工作截止时间已变更。"
    elif NotificationEvent.objects.filter(idempotency_key=_key(task, "due", task.business_version)).exists():
        reason = "同一负责人和截止时间已经催办。"
    else:
        try:
            event = notify_work(work, "due", version=task.business_version)
            action = event.context["action"]
        except PermissionDenied:
            reason = "员工、厂长或工作权限已变化，未发送催办。"

    before = {"reminder_id": str(reminder.pk), "status": reminder.status, "remind_at": reminder.remind_at.isoformat()}
    if reason:
        reminder.status, reminder.closed_at, reminder.close_reason = TaskReminderStatus.CLOSED, now, reason
    else:
        reminder.status, reminder.sent_at = TaskReminderStatus.SENT, now
    reminder.save(update_fields=["status", "closed_at", "close_reason", "sent_at", "updated_at"])
    after = {**before, "status": reminder.status, "reason": reason, "source": "factory_work_reminders"}
    if not reason:
        note = ("负责人无法接收工作，已通过站内消息提醒厂长改派。" if action == "reassign_needed"
                else "工作到期未提交，已向负责人和厂长发送站内提醒。")
        TaskEvent.objects.create(business_task=task, event_type=action, occurred_at=now, note=note,
                                 before_data=before, after_data=after)
    write_audit_log(object_type=FACTORY_WORK, object_id=task.pk,
                    action="DUE_SKIPPED" if reason else action.upper(), before_data=before, after_data=after)
    return not reason


def process_due_reminders(*, now=None, limit=100):
    if not settings.FACTORY_WORK_ENABLED:
        return 0
    now = now or timezone.now()
    candidates = TaskReminder.objects.filter(
        status=TaskReminderStatus.SCHEDULED, remind_at__lte=now,
        business_task__origin_code=FACTORY_WORK_ORIGIN, business_task__factory_work__isnull=False,
    ).order_by("remind_at", "id").values_list("business_task_id", "pk")[:limit]
    return sum(_process_one(task_id, reminder_id, now) for task_id, reminder_id in candidates)

"""后台任务做完、盯的事有结果了，发一条站内通知。不发企业微信；点开回到那个对话。"""
from uuid import UUID

from django.utils import timezone

from apps.wecom.models import NotificationDelivery, NotificationEvent, NotificationRecipient
from apps.wecom.notification_catalog import ASSISTANT_TASK, ASSISTANT_TASK_NAME

from .models import BackgroundTask, Schedule, TaskStatus, Watch

PREFIX = "企业智能体："  # 铃铛里分得清是谁说的；智能体自己的消息页不显示
NO_CONVERSATION = UUID(int=0)  # 对话删了的：页面只打开“我的智能体”，不去找对话


def tell_him(task: BackgroundTask) -> None:
    done = task.status == TaskStatus.DONE
    _send(task, f"assistant-task:{task.pk}", f"你交代的事{'做完了' if done else '没有做完'}",
          f"“{task.goal[:60]}”{'做完了，点开看结果。' if done else '没有做完，点开看原因和已经查到的。'}")


def tell_about(about: Watch | Schedule, title: str, body: str, *, key: str, conversation_id=None) -> None:
    """``conversation_id`` 不给就打开他当时交代这件事的那个对话。"""
    _send(about, f"assistant-{about._meta.model_name}:{about.pk}:{key}", title, body, conversation_id)


def _send(about: BackgroundTask | Watch | Schedule, key: str, title: str, body: str, conversation_id=None) -> None:
    conversation = str(conversation_id or (about.turn.conversation_id if about.turn_id else NO_CONVERSATION))
    event, created = NotificationEvent.objects.get_or_create(idempotency_key=key, defaults={
        "event_code": ASSISTANT_TASK, "object_type": about._meta.label, "object_id": str(about.pk), "rule_version": 0, "template_name": ASSISTANT_TASK_NAME,
        "context": {}, "rendered_title": f"{PREFIX}{title}", "rendered_body": body,
        "target": {"target_key": "assistant-conversation", "route_name": "assistant-mine", "object_id": conversation, "params": {}}})
    if created:
        recipient = NotificationRecipient.objects.create(event=event, employee=about.employee, employee_name=about.employee.display_name, scope=ASSISTANT_TASK)
        NotificationDelivery.objects.create(recipient=recipient, channel="IN_APP", idempotency_key=f"{key}:IN_APP", status="ACCEPTED", finished_at=timezone.now())


def accessible(recipient, user) -> bool:
    """只有本人，而且那件事还在。"""
    about = {model._meta.label: model for model in (BackgroundTask, Watch, Schedule)}[recipient.event.object_type]
    return recipient.employee.user_id == user.pk and about.objects.filter(pk=recipient.event.object_id, employee_id=recipient.employee_id).exists()

"""后台任务做完，发一条站内通知。不发企业微信；通知里不写查到的内容，点开回到那个对话。"""
from django.utils import timezone

from apps.wecom.models import NotificationDelivery, NotificationEvent, NotificationRecipient
from apps.wecom.notification_catalog import ASSISTANT_TASK, ASSISTANT_TASK_NAME

from .models import BackgroundTask, TaskStatus


def tell_him(task: BackgroundTask) -> None:
    key = f"assistant-task:{task.pk}"
    conversation = str(task.turn.conversation_id)
    done = task.status == TaskStatus.DONE
    event, created = NotificationEvent.objects.get_or_create(idempotency_key=key, defaults={
        "event_code": ASSISTANT_TASK, "object_type": "assistant.BackgroundTask", "object_id": str(task.pk), "rule_version": 0, "template_name": ASSISTANT_TASK_NAME,
        "context": {}, "rendered_title": f"企业智能体：你交代的事{'做完了' if done else '没有做完'}",
        "rendered_body": f"“{task.goal[:60]}”{'做完了，点开看结果。' if done else '没有做完，点开看原因和已经查到的。'}",
        "target": {"target_key": "assistant-conversation", "route_name": "assistant-mine", "object_id": conversation, "params": {}}})
    if created:
        recipient = NotificationRecipient.objects.create(event=event, employee=task.employee, employee_name=task.employee.display_name, scope=ASSISTANT_TASK)
        NotificationDelivery.objects.create(recipient=recipient, channel="IN_APP", idempotency_key=f"{key}:IN_APP", status="ACCEPTED", finished_at=timezone.now())


def accessible(recipient, user) -> bool:
    """只有本人，而且对话还在。"""
    return recipient.employee.user_id == user.pk and BackgroundTask.objects.filter(pk=recipient.event.object_id, employee_id=recipient.employee_id).exists()

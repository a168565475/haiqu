"""同一轮紧急或升级异常合并为一条厂长站内信，不创建企微投递。"""
from datetime import datetime

from django.utils import timezone

from apps.wecom.models import NotificationDelivery, NotificationEvent, NotificationRecipient
from apps.wecom.notification_catalog import FACTORY_INSPECTION, FACTORY_INSPECTION_NAME
from apps.workflow.factory_access import manager_context


def notify_manager(request, now):
    from .inspection import scope_key, visible_issues
    rows = visible_issues(request).filter(attention_at=now, severity='URGENT')
    count = rows.count()
    if not count:
        return
    employee = request.employee
    key = f'factory-inspection:{employee.pk}:{now.isoformat()}'
    event, created = NotificationEvent.objects.get_or_create(
        idempotency_key=key, defaults={
            'event_code': FACTORY_INSPECTION, 'object_type': 'workflow.FactoryInspection',
            'object_id': str(employee.pk), 'rule_version': 0, 'template_name': FACTORY_INSPECTION_NAME,
            'context': {'scope': scope_key(request), 'at': now.isoformat()},
            'rendered_title': f'厂长巡检 · {count} 项紧急异常需关注',
            'rendered_body': f'{now:%m-%d %H:%M} 有新增或升级的紧急事项。请在 Muse 中查询“厂长巡检需要我处理的异常”。',
        })
    if created:
        recipient = NotificationRecipient.objects.create(
            event=event, employee=employee, employee_name=employee.display_name, scope=FACTORY_INSPECTION)
        NotificationDelivery.objects.create(recipient=recipient, channel='IN_APP', idempotency_key=key + ':IN_APP',
                                            status='ACCEPTED', finished_at=timezone.now())


def accessible(recipient, user, cache):
    from .inspection import enabled, scope_key, visible_issues
    if recipient.employee.user_id != user.pk:
        return False
    key = (FACTORY_INSPECTION, recipient.employee_id)
    if cache is None:
        cache = {}
    if key not in cache:
        request = manager_context(recipient.employee)
        if not enabled(request):
            cache[key] = (None, set())
        else:
            alerts = visible_issues(request).filter(attention_at__isnull=False, severity='URGENT')
            cache[key] = (scope_key(request), set(alerts.values_list('attention_at', flat=True)))
    scope, current = cache[key]
    context = recipient.event.context
    return scope == context['scope'] and datetime.fromisoformat(context['at']) in current

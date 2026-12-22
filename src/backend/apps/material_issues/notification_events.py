"""实际发料成功节点；只保存同事务通知。"""
from apps.wecom.notification_role_policy import enabled


def issue_issued(issue, actor_employee):
    if not enabled():
        return None
    from apps.wecom.notification_services import register_business_event
    return register_business_event(event_code='MATERIAL_ISSUE_ISSUED',
        idempotency_key=f'MATERIAL_ISSUE_ISSUED:{issue.pk}:{issue.version}', object_type=issue._meta.label,
        object_id=issue.pk, object_version=issue.version, actor_employee=actor_employee,
        context={'document_no': issue.issue_number, 'status': '实际发料完成',
                 'operator': actor_employee.display_name, 'occurred_at': issue.issued_at.isoformat()})

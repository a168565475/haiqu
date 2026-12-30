from django.db.models import Exists, OuterRef

from apps.core.api.concurrency import etag_for_instance
from apps.access_control.models import RoleActionGrant
from apps.organizations.models import RoleProfile
from .models import NotificationDelivery, NotificationRecipient, NotificationRule
from .notification_access import EVENT_OBJECT_PERMISSIONS, UNAVAILABLE_EVENT_OBJECTS, event_object_accessible
from .notification_catalog import (
    ATTENDANCE_MONTH_SUBMITTED, ATTENDANCE_MONTH_SUBMITTED_NAME,
    ASSISTANT_TASK, ASSISTANT_TASK_NAME, BIZ_PURCHASING, BIZ_PURCHASING_NAME, FACTORY_INSPECTION, FACTORY_INSPECTION_NAME, FACTORY_WORK, FACTORY_WORK_NAME, RECIPIENT_SCOPES,
    RETIRED_EVENT_NAME, all_events, current_body_template, get_event, registered_event,
)
from .notification_display import saved_notification_body


def rule_etag(rule):
    return etag_for_instance(rule) if rule else '"notification-rule-unsaved"'


def roles_queryset():
    return RoleProfile.objects.filter(archived_at__isnull=True).order_by("role_code")


def rules_queryset():
    return NotificationRule.objects.order_by("event_code").prefetch_related("updated_by_employee")


def _role_payload(role):
    return {"role_code": role.role_code, "display_name": role.display_name, "archived": role.archived_at is not None}


def rule_warnings(event_code, role_codes, *, scope=None):
    if event_code in UNAVAILABLE_EVENT_OBJECTS:
        return [UNAVAILABLE_EVENT_OBJECTS[event_code]]
    required = set(EVENT_OBJECT_PERMISSIONS[event_code])
    warnings = (["旧单BOM事件保留用于兼容；生产确认链请配置“任务BOM全部确认”，不会自动复制旧规则。"]
                if event_code == "BOM_CONFIRMED" and scope != 'ROLE_POLICY' else [])
    for code in role_codes:
        role_required = required
        if scope == 'ROLE_POLICY':
            from .notification_role_policy import ROLE_POLICIES
            role_required = set(ROLE_POLICIES.get(event_code, {}).get(code, {}).get('permissions', ()))
        grants = RoleActionGrant.objects.filter(role__role_code=code).select_related("permission__content_type")
        actual = {f"{row.permission.content_type.app_label}.{row.permission.codename}" for row in grants}
        if not role_required & actual:
            warnings.append(f"角色 {code} 没有该事件所需动作授权，角色配置不会自动授予权限。")
    return warnings


def rule_payload(rule):
    event = get_event(rule.event_code)
    roles = list(roles_queryset().filter(role_code__in=rule.recipient_role_codes))
    return {
        "event_code": rule.event_code,
        "display_name": event["display_name"],
        "name": rule.name,
        "title_template": rule.title_template,
        "body_template": current_body_template(rule.event_code, rule.body_template),
        "default_body_template": event["default_body"],
        "allowed_variables": event["allowed_variables"],
        "required_variables": event["required_variables"],
        "variable_definitions": event["variable_definitions"],
        "supported_scopes": event["supported_scopes"],
        "scope_labels": RECIPIENT_SCOPES,
        "recipient_role_codes": list(rule.recipient_role_codes),
        "recipient_roles": [_role_payload(role) for role in roles],
        "recipient_scope": rule.recipient_scope,
        "enabled": rule.enabled,
        "version": rule.version,
        "updated_at": rule.updated_at,
        "updated_by": rule.updated_by_employee.display_name if rule.updated_by_employee_id else "",
        "etag": rule_etag(rule),
        "target_key": event["target_key"],
        "warnings": rule_warnings(rule.event_code, rule.recipient_role_codes, scope=rule.recipient_scope),
    }


def default_rule_payload(event):
    return {
        "event_code": event["event_code"], "display_name": event["display_name"],
        "name": event["display_name"], "title_template": event["default_title"],
        "body_template": event["default_body"], "default_body_template": event["default_body"],
        "allowed_variables": event["allowed_variables"],
        "required_variables": event["required_variables"], "supported_scopes": event["supported_scopes"],
        "variable_definitions": event["variable_definitions"],
        "scope_labels": RECIPIENT_SCOPES, "recipient_role_codes": event["default_role_codes"],
        "recipient_roles": [], "recipient_scope": event["supported_scopes"][0],
        "enabled": event["enabled_by_default"], "version": 0, "updated_at": None,
        "updated_by": "", "etag": '"notification-rule-unsaved"', "target_key": event["target_key"],
        "warnings": ["尚未保存配置；新事件将记录为配置缺失，保存后才生效。", *rule_warnings(event["event_code"], event["default_role_codes"], scope=event['supported_scopes'][0])],
    }


def all_rule_payloads():
    rules = {rule.event_code: rule for rule in rules_queryset()}
    return [rule_payload(rules[event["event_code"]]) if event["event_code"] in rules else default_rule_payload(event)
            for event in all_events()]


def inbox_queryset(employee_id, *, unread_only=False):
    rows = _unread_queryset(employee_id) if unread_only else _listed_recipients(employee_id)
    return rows.select_related("event").prefetch_related("deliveries").order_by("-created_at", "-id")


def _listed_recipients(employee_id):
    """尚未发出就被后一次取代的通知不再列出，也不计未读；发出过的仍保留为历史。"""
    merged = NotificationDelivery.objects.filter(recipient_id=OuterRef("pk"), channel="WECOM",
                                                 status="SKIPPED", error_code="EVENT_STALE")
    return NotificationRecipient.objects.filter(~Exists(merged), employee_id=employee_id)


def delivery_statuses(recipient):
    return {delivery.channel: {"status": delivery.status, "error_code": delivery.error_code}
            for delivery in recipient.deliveries.all()}


def content_accessible(recipient, user, *, permission_snapshots=None):
    if recipient.event.event_code in {'PURCHASE_TRACKING_RISK', 'PURCHASE_TRACKING_DIGEST'}:
        from apps.procurement.tracking_notifications import tracking_recipient_payload
        return tracking_recipient_payload(recipient, user, qualification_cache=permission_snapshots)['target_accessible']
    if recipient.event.status == "STALE":
        return False
    if recipient.event.event_code == FACTORY_INSPECTION:
        from apps.assistant_api.inspection_notices import accessible
        return accessible(recipient, user, permission_snapshots)
    if recipient.event.event_code == ASSISTANT_TASK:
        from apps.assistant.task_notices import accessible
        return accessible(recipient, user)
    if recipient.event.event_code == BIZ_PURCHASING:
        from apps.business_purchasing.reminders import accessible
        return accessible(recipient, user)
    if recipient.event.event_code == ATTENDANCE_MONTH_SUBMITTED:
        from apps.attendance.notices import accessible
        return accessible(recipient, user, permission_snapshots)
    if recipient.event.event_code == FACTORY_WORK:
        from apps.workflow.factory_notifications import work_recipient_accessible
        return work_recipient_accessible(recipient, user, cache=permission_snapshots)
    if recipient.scope == 'ROLE_POLICY':
        return bool(current_policy_recipient(recipient, user))
    return event_object_accessible(recipient.event.event_code, recipient.event.object_id, user,
                                   role_codes=recipient.role_codes, object_version=recipient.event.object_version,
                                   submitter_id=(recipient.event.context.get("submitter_id")
                                                 if recipient.scope == "SUBMITTER" else None),
                                   permission_snapshots=permission_snapshots)


def current_policy_recipient(recipient, user):
    from types import SimpleNamespace
    from .notification_services import _eligible_employees
    if (recipient.employee.user_id != user.pk or recipient.event.status == 'STALE'
            or not registered_event(recipient.event.event_code)):
        return None
    rule = SimpleNamespace(recipient_scope=recipient.scope, recipient_role_codes=recipient.role_codes)
    eligible = _eligible_employees(get_event(recipient.event.event_code), rule,
        recipient.event.context, recipient.event.object_id, employee_id=recipient.employee_id)
    return eligible[0] if eligible else None


def recipient_target(recipient, user):
    if recipient.event.event_code in {'PURCHASE_TRACKING_RISK', 'PURCHASE_TRACKING_DIGEST'}:
        from apps.procurement.tracking_notifications import tracking_recipient_payload
        return tracking_recipient_payload(recipient, user)['target']
    if recipient.scope == 'ROLE_POLICY':
        current = current_policy_recipient(recipient, user)
        return current['target'] if current else None
    return recipient.event.target if content_accessible(recipient, user) else None


def target_accessible(recipient, user):
    return recipient_target(recipient, user) is not None


def recipient_payload(recipient, user, *, permission_snapshots=None):
    if recipient.event.event_code in {'PURCHASE_TRACKING_RISK', 'PURCHASE_TRACKING_DIGEST'}:
        from apps.procurement.tracking_notifications import tracking_recipient_payload
        return tracking_recipient_payload(recipient, user, qualification_cache=permission_snapshots)
    accessible = content_accessible(recipient, user, permission_snapshots=permission_snapshots)
    special = {FACTORY_WORK: FACTORY_WORK_NAME, FACTORY_INSPECTION: FACTORY_INSPECTION_NAME, ASSISTANT_TASK: ASSISTANT_TASK_NAME,
               BIZ_PURCHASING: BIZ_PURCHASING_NAME, ATTENDANCE_MONTH_SUBMITTED: ATTENDANCE_MONTH_SUBMITTED_NAME}
    event = (get_event(recipient.event.event_code)
             if recipient.event.event_code not in special and registered_event(recipient.event.event_code) else None)
    if accessible:
        title, body, target = recipient.event.rendered_title, recipient.event.rendered_body, recipient.event.target
        if recipient.scope == 'ROLE_POLICY':
            target = recipient_target(recipient, user)
        if event:
            body = saved_notification_body(body, event, recipient.event.context)
    else:
        title, body, target = "通知内容不可访问", "该业务内容当前不可访问。", None
        from apps.inventory.notification_events import INVENTORY_EVENTS, current_inventory_object
        if recipient.event.event_code in INVENTORY_EVENTS and current_inventory_object(
            recipient.event.event_code, recipient.event.object_id, recipient.event.object_version,
        ) is None:
            title, body = "通知已过期", "原入出库记录或成功凭证已变化，请查看当前库存记录。"
        from .workshop_notifications import WORKSHOP_EVENTS, current_workshop_object
        if recipient.event.event_code in WORKSHOP_EVENTS and current_workshop_object(
            recipient.event.event_code, recipient.event.object_id, recipient.event.object_version,
        ) is None:
            title, body = "通知已过期", "该业务状态、版本或记录已变化，请从业务列表查看当前资料。"
        from .workshop_change_notifications import CHANGE_EVENTS, current_change_object
        if recipient.event.event_code in CHANGE_EVENTS and current_change_object(
            recipient.event.event_code, recipient.event.object_id, recipient.event.object_version,
        ) is None:
            title, body = "通知已过期", "原记录或历史凭证已变化，请查看当前业务记录。"
        from apps.boms.notification_events import TASK_BOM_EVENTS, bom_event_is_current
        if recipient.event.event_code in TASK_BOM_EVENTS:
            if not bom_event_is_current(recipient.event):
                title, body = "通知已过期", "任务BOM版本或确认状态已变化，请从BOM列表查看当前资料。"
        from apps.samples.notification_events import SAMPLE_EVENTS, current_sample_object
        if recipient.event.event_code in SAMPLE_EVENTS and current_sample_object(
            recipient.event.event_code, recipient.event.object_id, recipient.event.object_version,
        ) is None:
            title, body = "通知已过期", "打样状态、版本或材料可领条件已变化，请查看当前业务资料。"
        if event is None and recipient.event.event_code not in special:
            title, body = "通知已停用", "该通知所属的业务流程已停用，原记录不再提供查看。"
    return {
        "id": recipient.pk, "event_code": recipient.event.event_code,
        "event_name": event["display_name"] if event else special.get(recipient.event.event_code, RETIRED_EVENT_NAME),
        "title": title, "body": body, "created_at": recipient.created_at, "read_at": recipient.read_at,
        "target": target, "target_accessible": accessible and target is not None, "channel_status": delivery_statuses(recipient),
    }


def _unread_queryset(employee_id):
    from apps.boms.notification_events import TASK_BOM_EVENTS
    tracking_codes = {'PURCHASE_TRACKING_RISK', 'PURCHASE_TRACKING_DIGEST', FACTORY_WORK, FACTORY_INSPECTION,
                      ASSISTANT_TASK, BIZ_PURCHASING, ATTENDANCE_MONTH_SUBMITTED}
    unread = _listed_recipients(employee_id).filter(read_at__isnull=True).exclude(
        event__event_code__in=TASK_BOM_EVENTS, event__status="STALE")  # 已过期的BOM确认没有内容可看，不计未读
    tracking = unread.filter(event__event_code__in=tracking_codes).select_related('event', 'employee__user')
    qualification_cache = {}
    hidden_ids = [r.pk for r in tracking
                  if not content_accessible(r, r.employee.user, permission_snapshots=qualification_cache)]
    return unread.exclude(pk__in=hidden_ids)


def unread_count(employee_id):
    return _unread_queryset(employee_id).count()


def delivery_queryset():
    return NotificationDelivery.objects.select_related("recipient__event", "recipient__employee").order_by("created_at")

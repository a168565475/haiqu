"""车间成功动作的事实快照；收件角色和文案统一由通知规则解析。"""
from django.utils import timezone

from .notification_services import register_business_event


WORKSHOP_EVENTS = {
    "MATERIAL_ISSUE_SUBMITTED", "WAGE_SCHEME_SUBMITTED", "WAGE_SCHEME_FORWARDED", "WAGE_SCHEME_DECIDED",
    "WORK_REPORT_SAVED", "TUBE_OUTSOURCING_ORDER_CREATED",
}


def workshop_object(event_code, object_id):
    if event_code == "MATERIAL_ISSUE_SUBMITTED":
        from apps.material_issues.models import MaterialIssue
        return MaterialIssue.objects.filter(pk=object_id).first()
    if event_code in {"WAGE_SCHEME_SUBMITTED", "WAGE_SCHEME_FORWARDED", "WAGE_SCHEME_DECIDED"}:
        from apps.workshop_reporting.models import WageScheme
        return WageScheme.objects.filter(pk=object_id).first()
    if event_code == "WORK_REPORT_SAVED":
        from apps.workshop_reporting.models import WorkReport
        return WorkReport.objects.filter(pk=object_id).first()
    if event_code == "TUBE_OUTSOURCING_ORDER_CREATED":
        from apps.outsourcing.models import TubeOutsourcingOrder
        return TubeOutsourcingOrder.objects.filter(pk=object_id).first()
    return None


def current_workshop_object(event_code, object_id, object_version=None):
    if event_code == "TUBE_OUTSOURCING_ORDER_CREATED":
        from django.conf import settings
        from apps.inventory.public_stock_mode import public_flow_enabled
        if not getattr(settings, "TUBE_OUTSOURCING_ENABLED", False) or not public_flow_enabled():
            return None
    obj = workshop_object(event_code, object_id)
    if obj is None:
        return None
    version = obj.revision if event_code in {"WAGE_SCHEME_SUBMITTED", "WAGE_SCHEME_FORWARDED", "WAGE_SCHEME_DECIDED", "WORK_REPORT_SAVED"} else obj.version
    if object_version is not None and str(version) != str(object_version):
        return None
    expected = {
        "MATERIAL_ISSUE_SUBMITTED": {"PENDING_REVIEW"},
        "WAGE_SCHEME_SUBMITTED": {"PENDING_APPROVAL"},
        "WAGE_SCHEME_FORWARDED": {"PENDING_FINAL"},
        "WAGE_SCHEME_DECIDED": {"APPROVED", "RETURNED"},
        "TUBE_OUTSOURCING_ORDER_CREATED": {"PENDING_DISPATCH"},
    }
    if event_code in expected and obj.status not in expected[event_code]:
        return None
    if event_code == "MATERIAL_ISSUE_SUBMITTED":
        task = obj.production_task
    else:
        task = obj.product_line.production_task
    return obj if task is not None and task.archived_at is None else None


def _register(code, obj, actor, document_no, version, **facts):
    context = {
        "document_no": document_no, "operator": actor.display_name,
        "occurred_at": timezone.localtime().isoformat(timespec="seconds"), **facts,
    }
    return register_business_event(
        event_code=code, idempotency_key=f"{code}:{obj.pk}:{version}",
        object_type=obj._meta.label, object_id=obj.pk, object_version=version, context=context, actor_employee=actor,
    )


def issue_submitted(issue, actor):
    from apps.material_issues.scopes import TASK_ISSUE_NAMES
    products = issue.assembly_batch.get("products", [])
    product_name = (TASK_ISSUE_NAMES.get(issue.assembly_batch.get("kind")) or (
                    "整单包材" if issue.issue_scope == "TASK_PACKAGING" else
                    f"装配管材领料（{len(products)}款）" if products else issue.product_line.product_name_snapshot))
    return _register("MATERIAL_ISSUE_SUBMITTED", issue, actor, issue.issue_number, issue.version,
        workshop_id=str(issue.workshop_id), workshop_name=issue.workshop.name,
        product_name=product_name, status=issue.get_status_display())


def scheme_changed(scheme, actor, *, submitted=False):
    return _register("WAGE_SCHEME_SUBMITTED" if submitted else "WAGE_SCHEME_DECIDED",
        scheme, actor, scheme.scheme_number, scheme.revision,
        workshop_id=str(scheme.workshop_id), workshop_name=scheme.workshop.name,
        product_name=scheme.product_name_snapshot, status=scheme.get_status_display())


def _wage_totals(scheme):
    """做一件的工价合计和订单数量；整单工价按各款色合起来算，同一道工序只算一次。"""
    from apps.workshop_reporting.task_wages import group_versions
    versions = group_versions(scheme)
    prices = {}
    for version in versions:
        for line in version.lines.filter(status="ACTIVE"):
            prices[line.task_line_number if scheme.task_group_id else line.pk] = line.declared_price
    quantity = sum(version.schedule_product.source_quantity_snapshot if version.schedule_product_id
                   else version.product_line.quantity for version in versions)
    return sum(prices.values()), quantity


def scheme_forwarded(scheme, actor, approver):
    """厂长批准后只通知指定的总经理；收件人不按岗位规则找。"""
    from .models import NotificationEvent
    from .notification_catalog import WAGE_FINAL_SCOPE, WAGE_FORWARDED, get_event, target_for
    from .notification_services import create_recipient_deliveries
    price, quantity = _wage_totals(scheme)
    context = {
        "document_no": scheme.scheme_number, "operator": actor.display_name,
        "occurred_at": timezone.localtime().isoformat(timespec="seconds"), "workshop_name": scheme.workshop.name,
        "product_name": scheme.product_name_snapshot, "status": scheme.get_status_display(),
        "object_version": str(scheme.revision),
    }
    body = (f"{scheme.product_name_snapshot} · {scheme.workshop.name}\n"
            f"做一件 {price.normalize():f} 元，订单 {quantity:,} 件\n{actor.display_name} 已批准，等你最后批准")
    event, created = NotificationEvent.objects.get_or_create(
        idempotency_key=f"{WAGE_FORWARDED}:{scheme.pk}:{scheme.revision}", defaults={
            "event_code": WAGE_FORWARDED, "object_type": scheme._meta.label, "object_id": str(scheme.pk),
            "object_version": str(scheme.revision), "context": context, "rule_version": 0,
            "template_name": get_event(WAGE_FORWARDED)["display_name"], "rendered_title": "工价待你审批",
            "rendered_body": body, "target": target_for(WAGE_FORWARDED, scheme.pk), "status": "CREATED",
        })
    if created:
        create_recipient_deliveries(event, [{"employee": approver, "roles": []}], scope=WAGE_FINAL_SCOPE,
                                    permissions=("workshop_reporting.approve_wagescheme",))
    return event


def report_saved(report, actor):
    return _register("WORK_REPORT_SAVED", report, actor, report.report_number, report.revision,
        workshop_id=str(report.workshop_id), workshop_name=report.workshop.name,
        product_name=report.product_name_snapshot, status="已保存")


def outsourcing_created(order, actor):
    from apps.outsourcing.source_access import DIRECT_WORKSHOPS
    from apps.workshop_config.models import Workshop
    facts = {"status": "待外发", "source_kind": order.source_kind, "source_name": order.get_source_kind_display(),
             "product_name": order.product_line.product_name_snapshot}
    name = DIRECT_WORKSHOPS.get(order.source_kind)
    workshop = Workshop.objects.filter(name=name, status="ACTIVE").first() if name else None
    if workshop:
        facts.update(workshop_id=str(workshop.pk), workshop_name=workshop.name)
    return _register("TUBE_OUTSOURCING_ORDER_CREATED", order, actor, order.public_order_number, order.version, **facts)

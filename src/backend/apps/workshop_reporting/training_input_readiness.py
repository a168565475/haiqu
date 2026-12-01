"""Prepare one set of upstream parts for an isolated sewing or assembly issue lesson."""
from decimal import Decimal
from uuid import uuid4

from django.db import connection, transaction
from django.http import Http404, HttpRequest
from django.shortcuts import get_object_or_404
from django.utils import timezone

from apps.core.api.exceptions import Conflict
from apps.inventory.internal_receipt_services import (
    active_semi_receipt_zones, confirm_receipt, load_receipt_context, submit_receipt,
)
from apps.material_issues.public_semi_requirements import public_semi_requirement_rows
from apps.organizations.models import Employee
from apps.outsourcing.sewing_assignments import sewing_part_scope
from apps.production_scheduling.models import ProductionScheduleProduct

from .training_database import resolve_training_actors

INPUT_STOCK_REMARK = "练习备料：上游车间交仓"


def _practice_request(employee_id, etag=None):
    actor = Employee.objects.select_related("user").get(pk=employee_id)
    request = HttpRequest()
    request.method, request.path = "POST", "/__training__/prepare/"
    request.META["HTTP_USER_AGENT"] = "本机车间练习"
    if etag:
        request.META["HTTP_IF_MATCH"] = etag
    request.user, request.employee = actor.user, actor
    return request


@transaction.atomic
def prepare_training_issue_materials(seat):
    category = seat["workshop"]
    if category not in {"SEWING", "ASSEMBLY"}:
        return False
    if seat["database"] != connection.settings_dict["NAME"]:
        raise Http404
    actors = resolve_training_actors("SEWING")
    plan = get_object_or_404(ProductionScheduleProduct.objects.select_related("schedule").distinct(),
        schedule__production_task__task_number=seat["taskNumber"], schedule__record_status="ACTIVE",
        removed_at__isnull=True, crafts__removed_at__isnull=True, crafts__craft_type_snapshot="INTERNAL",
        crafts__plan_category=category)
    upstream, kind = ("CUTTING", "CUT_PIECE") if category == "SEWING" else ("SEWING", "SEWN_PART")
    rows, _ = public_semi_requirement_rows(plan.schedule.production_task_id, plan.product_line_id, plan_category=category)
    if any(row["component_kind"] == kind and not row["validation_errors"]
           and Decimal(row["max_issue_quantity"]) >= 1 for row in rows):
        return False

    director_id = actors["director"]["employeeId"]
    context = load_receipt_context(_practice_request(director_id), plan.pk, upstream)
    scope = sewing_part_scope(plan.pk) if category == "SEWING" else None
    lines = []
    for key, fact in context["facts"].items():
        part = fact["line"]
        if scope is not None and (not part.parent_part_id or str(part.parent_part.component_identity) not in scope):
            continue
        quantity = min(fact["usage"], context["calculation"].components[key].can_receive)
        if quantity >= 1:
            lines.append({"bom_line_id": part.pk, "quantity": quantity})
    if not lines:
        raise Conflict("练习单的上游车间没有可供领料的半成品，请核对排产和已交仓数量。")
    zone = active_semi_receipt_zones(upstream).order_by("warehouse__warehouse_number", "zone_name", "pk").first()
    if zone is None:
        raise Conflict("练习副本缺少上游半成品的入库库区。")
    receipt, _ = submit_receipt(_practice_request(director_id, f'"{context["revision"]}"'), {
        "request_id": uuid4(), "schedule_product_id": plan.pk, "plan_category": upstream,
        "receipt_date": timezone.localdate(), "remark": INPUT_STOCK_REMARK, "zone_id": zone.pk, "lines": lines,
    })
    confirm_receipt(_practice_request(actors["warehouse"]["employeeId"], f'"{receipt.source_revision_hash}"'),
                    receipt.pk, zone_id=zone.pk)
    return True

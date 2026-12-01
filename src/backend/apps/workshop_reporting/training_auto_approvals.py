"""Only the isolated workshop practice site calls these role handoffs."""
from uuid import NAMESPACE_URL, uuid5

from django.db import connection, transaction
from django.db.models import F, Q, Sum
from django.http import Http404, HttpRequest
from rest_framework.exceptions import PermissionDenied, ValidationError

from apps.access_control.module_policy import has_permission
from apps.core.api.concurrency import etag_for_instance
from apps.core.api.exceptions import Conflict
from apps.core.auth import active_employee_for
from apps.inventory.assembly_receipts import confirm_pending_assembly_receipt
from apps.inventory.internal_receipt_models import InternalSemiFinishedReceipt
from apps.inventory.internal_receipt_quantities import ReceiptQuantityError
from apps.inventory.internal_receipt_services import active_semi_receipt_zones, confirm_receipt
from apps.inventory.models import FinishedGoodsReceipt, WarehouseLocation
from apps.inventory.services import packaging_values
from apps.material_issues.selectors import accessible_material_issues
from apps.material_issues.services import confirm_issue
from apps.organizations.models import Employee
from apps.outsourcing.material_flow import lock_request
from apps.production_scheduling.models import ProductionScheduleProduct

from .selectors import accessible_wage_schemes
from .services import approve_scheme
from .training_database import resolve_training_actors
from .training_input_readiness import INPUT_STOCK_REMARK

RECEIPT_PIPE_REMARK = "练习入库备料"

def _document(queryset, object_id, *, pending, completed):
    if object_id is not None:
        document = queryset.filter(pk=object_id).first()
        if document is None:
            raise Http404("该单据不属于这项练习。")
        if document.status not in {pending, completed}:
            raise Conflict("该练习单据尚不能自动确认，请先检查提交状态。")
        return document
    # 旧引导未保留单据编号，只可接续一张明确的待办或已办单据。
    for status in (pending, completed):
        matches = list(queryset.filter(status=status)[:2])
        if len(matches) == 1:
            return matches[0]
        if matches:
            raise Conflict("这项练习有多张单据，请从对应的提交记录继续。")
    raise Conflict("还没有找到本次练习提交的单据。")


def _finished_location(receipt):
    if receipt.location_id:
        return receipt.location_id
    locations = WarehouseLocation.objects.filter(status="ACTIVE", zone__status="ACTIVE",
        zone__warehouse__status="ACTIVE", zone__warehouse__warehouse_type="FINISHED")
    required = packaging_values(receipt.received_quantity, receipt.quantity_per_box)[2]
    if required:
        locations = locations.annotate(occupied=Sum("finished_goods_receipts__remaining_box_slots",
            filter=Q(finished_goods_receipts__status="CONFIRMED", finished_goods_receipts__remaining_quantity__gt=0),
            default=0)).filter(Q(capacity_box_slots__isnull=True) | Q(capacity_box_slots__gte=F("occupied") + required))
    location_id = locations.values_list("pk", flat=True).first()
    if location_id is None:
        raise Conflict("练习副本没有可存放这批成品的有效库位。")
    return location_id


@transaction.atomic
def complete_approval(seat, course, object_id=None):
    """Confirm only the director's submitted document in the currently bound practice database."""
    if seat["database"] != connection.settings_dict["NAME"]:
        raise Http404
    workshop = seat["workshop"]
    actors = resolve_training_actors(workshop)  # also verifies the database ownership marker
    permissions = {
        "wage": "workshop_reporting.approve_wagescheme", "cutting-wage": "workshop_reporting.approve_wagescheme",
        "issue": "material_issues.review_materialissue", "semi": "inventory.confirm_internalsemifinishedreceipt",
        "cutting-receipt": "inventory.confirm_internalsemifinishedreceipt", "finished": "inventory.confirm_finishedgoodsreceipt",
    }
    if course not in permissions or (course in {"cutting-wage", "cutting-receipt"} and workshop != "SEWING") or (
        course == "finished" and workshop != "ASSEMBLY") or (course == "semi" and workshop == "ASSEMBLY"):
        raise Http404
    director = Employee.objects.get(pk=actors["director"]["employeeId"])
    role = "approver" if course in {"wage", "cutting-wage"} else "warehouse"
    actor = Employee.objects.select_related("user").get(pk=actors[role]["employeeId"])
    request = HttpRequest()
    request.method = "POST"
    request.path = "/__training__/auto/"
    request.META["HTTP_USER_AGENT"] = "本机车间练习"
    request.user, request.employee = actor.user, actor
    permission = permissions[course]
    if not actor.user.is_active or not active_employee_for(actor.user) or not has_permission(request, permission):
        raise PermissionDenied("练习岗位没有确认这类单据的权限。")
    category = "CUTTING" if course.startswith("cutting-") else workshop
    plans = ProductionScheduleProduct.objects.filter(schedule__production_task__task_number=seat["taskNumber"],
        schedule__record_status="ACTIVE", removed_at__isnull=True,
        crafts__plan_category=category, crafts__removed_at__isnull=True, crafts__craft_type_snapshot="INTERNAL")
    lock_request("training_auto_approval", f'{seat["database"]}:{course}')
    if role == "approver":
        queryset = accessible_wage_schemes(request, permission).filter(schedule_product__in=plans,
            workshop_id=director.workshop_id, scope_craft__plan_category=category, created_by_employee=director)
        scheme = _document(queryset, object_id, pending="PENDING_APPROVAL", completed="APPROVED")
        if scheme.status != "APPROVED":
            request.META["HTTP_IF_MATCH"] = etag_for_instance(scheme)
            approve_scheme(scheme_id=scheme.pk, actor=actor, request=request)
        return "练习厂长已批准工价方案。"
    if course == "issue":
        queryset = accessible_material_issues(request, permission).filter(product_line_id__in=plans.values("product_line_id"),
            production_task__task_number=seat["taskNumber"], workshop_id=director.workshop_id, submitted_by_employee=director)
        if object_id is None:
            queryset = queryset.exclude(remark=RECEIPT_PIPE_REMARK)
        issue = _document(queryset, object_id, pending="PENDING_REVIEW", completed="ISSUED")
        if issue.status != "ISSUED":
            request.META["HTTP_IF_MATCH"] = etag_for_instance(issue)
            confirm_issue(issue_id=issue.pk, request_id=uuid5(NAMESPACE_URL, f"training-confirm-issue/{issue.pk}"),
                          actor_employee=actor, request=request)
        return "练习仓管已确认领料并出库。"
    if course == "finished":
        queryset = FinishedGoodsReceipt.objects.filter(assembly_source__schedule_product__in=plans, submitted_by_employee=director)
        receipt = _document(queryset, object_id, pending="PENDING", completed="CONFIRMED")
        if receipt.status != "CONFIRMED":
            request.META["HTTP_IF_MATCH"] = etag_for_instance(receipt)
            confirm_pending_assembly_receipt(request, receipt.pk, {"location_id": _finished_location(receipt)})
        return "练习仓管已确认成品入库。"
    queryset = InternalSemiFinishedReceipt.objects.filter(schedule_product__in=plans,
        plan_category=category, submitted_by_employee=director).exclude(remark=INPUT_STOCK_REMARK)
    receipt = _document(queryset, object_id, pending="PENDING", completed="CONFIRMED")
    if receipt.status != "CONFIRMED":
        zone = active_semi_receipt_zones(category)
        zone_id = receipt.zone_id or zone.order_by("warehouse__warehouse_number", "zone_name", "pk").values_list("pk", flat=True).first()
        if not zone_id:
            raise Conflict("练习副本没有这个车间可用的半成品库区。")
        request.META["HTTP_IF_MATCH"] = f'"{receipt.source_revision_hash}"'
        try:
            confirm_receipt(request, receipt.pk, zone_id=zone_id)
        except ReceiptQuantityError as error:
            raise ValidationError({"detail": str(error), "code": error.code}) from error
    return "练习仓管已确认半成品入库。"

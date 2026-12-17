"""装配按实做款、套数领已喷塑管材，每款沿用原领料单和退料凭证。"""
from collections import defaultdict
from decimal import Decimal
from uuid import UUID, uuid5

from django.db.models import Prefetch
from rest_framework.exceptions import PermissionDenied, ValidationError

from apps.access_control.module_policy import has_permission
from apps.access_control.workshop_scopes import require_task_workshop
from apps.boms.models import Bom
from apps.core.api.concurrency import etag_for_instance
from apps.inventory.public_stock_cutover import stock_write_transaction
from apps.inventory.public_stock_mode import public_issues_enabled
from apps.outsourcing.material_flow import lock_request
from apps.outsourcing.tube_selectors import product_color_display
from apps.production_scheduling.models import ProductionScheduleProduct
from apps.production_tasks.models import ProductionTask
from apps.workshop_config.models import Workshop

from .models import MaterialIssue
from .public_semi_requirements import public_semi_requirement_rows
from .services import MaterialIssueConflict, _payload_hash, confirm_issue, create_issue, preview_issue, submit_issue


def assembly_plans(task_id, workshop_id):
    if not public_issues_enabled():
        raise ValidationError("当前尚未启用公共库存领料。")
    if not Workshop.objects.filter(pk=workshop_id, name="装配车间", status="ACTIVE").exists():
        raise ValidationError("请选择装配车间。")
    latest_bom = Bom.objects.filter(archived_at__isnull=True).only("product_line_id", "status",
        "product_color_name_snapshot", "product_color_code_snapshot").order_by("-version_number", "-pk")[:1]
    return ProductionScheduleProduct.objects.filter(schedule__production_task_id=task_id,
        schedule__record_status="ACTIVE", removed_at__isnull=True, crafts__removed_at__isnull=True,
        crafts__craft_type_snapshot="INTERNAL", crafts__plan_category="ASSEMBLY").select_related("schedule", "product_line").prefetch_related(
            Prefetch("product_line__boms", queryset=latest_bom, to_attr="latest_option_boms")).distinct().order_by("line_number", "id")


def tube_specification(snapshot):
    material = " ".join(filter(None, (snapshot["material"], snapshot["hardness"])))
    return (f"{material} · {snapshot['tube_shape']} {snapshot['tube_diameter']} × "
            f"{snapshot['tube_thickness']} · {snapshot['cutting_length_mm']} mm")


def product_tubes(plan):
    rows, blockers = public_semi_requirement_rows(plan.schedule.production_task_id, plan.product_line_id,
        plan_category="ASSEMBLY", include_unstocked_powder=True)
    tubes = []
    for row in rows:
        identity = row["conversion_snapshot"]["public_identity"]["identity_snapshot"]
        if identity["semi_kind"] == "PIPE" and identity["completed_craft"]["code"] == "POWDER_COATING":
            tube = {key: row[key] for key in ("requirement_id", "stock_item_id", "material_name",
                "color", "quantity_per_set", "max_issue_quantity", "order_remaining")}
            tube["specification"] = tube_specification(identity)
            tubes.append(tube)
    product = plan.product_line
    return {"schedule_product_id": str(plan.pk), "product_line_id": str(product.pk),
            "label": " · ".join(filter(None, [product.product_number_snapshot, product.product_name_snapshot,
                                             product_color_display(product), product.specification_snapshot])),
            "tubes": tubes, "blockers": [b["detail"] for b in blockers],
            "revision": _payload_hash(sorted((r["requirement_id"], r["stock_item_id"], r["quantity_per_set"]) for r in tubes))}


class MemberRequest:
    def __init__(self, request, member):
        self.request = request
        self.headers = {**request.headers, "If-Match": etag_for_instance(member)}

    def __getattr__(self, name):
        return getattr(self.request, name)


def check_root(issue):
    if issue.assembly_root_id:
        raise MaterialIssueConflict("请从合并领料单统一办理。")


def apply_action(issue, action, *, request, **kwargs):
    from . import metal_task
    check_root(issue)
    if metal_task.is_raw_task(issue):
        return metal_task.apply_action(issue, action, request=request, **kwargs)
    if not issue.assembly_batch:
        return action(issue_id=issue.pk, actor_employee=request.employee, request=request, **kwargs)
    return _batch_action(issue.pk, action, request, kwargs)


@stock_write_transaction
def _batch_action(root_id, action, request, kwargs):
    root = MaterialIssue.objects.select_for_update().get(pk=root_id)
    # 首行校验操作者传入的版本。其余款同属一个事务，不能单独更改。
    saved = action(issue_id=root.pk, actor_employee=request.employee, request=request, **kwargs)
    for child in root.assembly_members.select_for_update().order_by("id"):
        payload = kwargs
        if action is confirm_issue:
            payload = {"request_id": uuid5(kwargs["request_id"], str(child.pk))}
        action(issue_id=child.pk, actor_employee=request.employee, request=MemberRequest(request, child), **payload)
    return saved


def batch_preview(issue):
    from . import metal_task
    check_root(issue)
    if metal_task.is_raw_task(issue):
        return metal_task.preview(issue)
    result = preview_issue(issue)
    if issue.assembly_batch:
        for child in issue.assembly_members.all():
            item = preview_issue(child)
            result["can_confirm"] &= item["can_confirm"]
            result["errors"].extend(item["errors"])
            result["lines"].extend(item["lines"])
    return result


@stock_write_transaction
def create_batch(data, request):
    task_id, workshop_id = data["production_task_id"], data["workshop_id"]
    if not has_permission(request, "material_issues.submit_materialissue"):
        raise PermissionDenied("缺少提交领料申请权限。")
    for action in ("add", "submit"):
        require_task_workshop(request, f"material_issues.{action}_materialissue", task_id, workshop_id, owner_id=request.employee.pk)
    request_id = data["client_request_id"]
    lock_request("assembly_tube_issue", request_id)
    fingerprint = _payload_hash(data)
    existing = MaterialIssue.objects.filter(client_request_id=request_id).first()
    if existing:
        if existing.created_by_employee_id == request.employee.pk and existing.assembly_batch.get("request_hash") == fingerprint:
            return existing
        raise MaterialIssueConflict("本次提交标识已用于另一份领料申请。")
    ProductionTask.objects.select_for_update().get(pk=task_id)
    inputs = {p["schedule_product_id"]: p for p in data["products"]}
    plans = list(assembly_plans(task_id, workshop_id).filter(pk__in=inputs))
    if len(plans) != len(inputs):
        raise ValidationError("所选款不属于该任务的有效装配计划。")
    selected = set(data["stock_keys"])
    header = {k: data[k] for k in ("production_task_id", "workshop_id", "recipient_workshop_employee_id", "issue_at", "remark") if k in data}
    products, totals, used = [], defaultdict(int), set()
    root = None
    for plan in plans:
        option = product_tubes(plan)
        sets = inputs[plan.pk]["sets"]
        if inputs[plan.pk]["revision"] != option["revision"]:
            raise MaterialIssueConflict("所选款的 BOM 已变化，请重新读取并核对实际用量。")
        lines = []
        for row in option["tubes"]:
            key = row["stock_item_id"]
            if key not in selected:
                continue
            qty = Decimal(row["quantity_per_set"]) * sets
            if qty <= 0 or qty != qty.to_integral_value():
                raise ValidationError(f"{option['label']} 的 {row['material_name']} 按本次套数不能换算为整支。")
            totals[key] += int(qty)
            if totals[key] > Decimal(row["max_issue_quantity"]):
                raise ValidationError(f"{row['material_name']}（{row['color']}）合计申请 {totals[key]} 支，"
                                      f"库存仅可领 {int(Decimal(row['max_issue_quantity']))} 支。")
            used.add(key)
            lines.append({"requirement_id": UUID(row["requirement_id"]), "requested_quantity": qty})
        if not lines:
            raise ValidationError(f"{option['label']} 没有选中的已喷塑管材。")
        issue = create_issue(validated_data={**header, "client_request_id": uuid5(request_id, str(plan.pk)) if root else request_id,
            "plan_category": "ASSEMBLY", "schedule_product_id": plan.pk, "product_line_id": plan.product_line_id,
            "reference_set_count": sets, "lines": lines}, actor_employee=request.employee, request=request)
        if root:
            issue.assembly_root = root
            issue.save(update_fields=["assembly_root"])
        else:
            root = issue
        products.append({"issue_id": str(issue.pk), "issue_number": issue.issue_number, "product_line_id": str(plan.product_line_id),
                         "schedule_product_id": str(plan.pk), "label": option["label"], "sets": sets})
    if used != selected:
        raise ValidationError("所选管件已不在这些款的装配 BOM 中。")
    root.assembly_batch = {"products": products, "request_hash": fingerprint, "tube_count": len(used)}
    root.save(update_fields=["assembly_batch"])
    return _batch_action(root.pk, submit_issue, MemberRequest(request, root), {})

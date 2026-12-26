"""整单余量：按原管填一个总数，只落在最后一款，其余款清零。"""
import hashlib
from collections import defaultdict

from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError

from apps.core.api.exceptions import Conflict
from apps.core.audit import write_audit_log
from apps.production_tasks.models import ProductionTask

from .models import Bom, BomLine, BomSectionType, BomStatus
from .pipe_allowance_defaults import line_pipe_identity, ordered_task_products, saved_bar_count


def current_task_boms(task):
    """每款取最新一份，按首份 BOM 的建立顺序排列，与自动余量的“末款”一致。"""
    latest = list(task.boms.filter(archived_at__isnull=True).order_by(
        "product_line_id", "-version_number", "-created_at", "-id").distinct("product_line_id"))
    if not latest:
        return []
    position = {pk: index for index, pk in enumerate(ordered_task_products(latest[0]))}
    return sorted(latest, key=lambda bom: position.get(bom.product_line_id, len(position)))


def boms_revision(boms):
    return hashlib.sha256("|".join(f"{bom.pk}:{bom.updated_at.isoformat()}" for bom in boms).encode()).hexdigest()


def is_raw_purchase(line):
    selected = line.material_selection_snapshot or {}
    return (line.purchase_required and selected.get("processing_state") != "PROCESSED"
            and selected.get("scope") != "SPRAY")


def _component(product_line_id, identity):
    return str(product_line_id), str(identity)


def purchased_components(task_id):
    """采购单和采购单按保存时的产品与部位匹配，BOM 换版不会放开。"""
    from apps.procurement.models import PurchaseGroupLine
    from apps.procurement.selectors import active_purchase_orders
    found = set()
    for snapshot in PurchaseGroupLine.objects.filter(
        purchase_group__production_task_id=task_id, purchase_group__archived_at__isnull=True,
    ).values_list("source_snapshot", flat=True):
        for row in snapshot.get("source_contributions") or [snapshot]:
            found.add(_component(row.get("product_line_id") or row.get("product_line_id_snapshot"),
                                 row.get("component_identity")))
    found.update(_component(product, identity) for product, identity in BomLine.objects.filter(
        section__bom__production_task_id=task_id, purchase_order_lines__purchase_order__in=active_purchase_orders(),
    ).values_list("section__bom__product_line_id", "component_identity"))
    return found


def issued_components(task_id):
    from apps.material_issues.models import OrderMaterialRequirement
    return {_component(product, identity) for product, identity, internal, outside in
            OrderMaterialRequirement.objects.filter(production_task_id=task_id, measurement_kind="PIPE").values_list(
                "product_line_id", "component_identity", "internal_issued_quantity", "outsourcing_issued_quantity")
            if internal + outside}


def locked_reason(lines, *, purchased, issued):
    """lines 为同一种原管的全部用料行。返回空文字表示可以填写余量。"""
    components = {_component(line.section.bom.product_line_id, line.component_identity) for line in lines}
    if components & purchased:
        return "已下采购，不能再改余量"
    if components & issued:
        return "已发料，不能再改余量"
    for line in lines:
        pending = (line.raw_values.get("task_pipe_allowance") or {}).get("pending")
        if saved_bar_count(line.raw_values.get("base_purchase_bar_count")) is None or (
                line.suggested_bar_count is None and not pending):
            return "请先在 BOM 里补齐根数"
    return ""


def _set_allowance(line, bars, order_quantity):
    from .material_flow_bom import apply_line_quantities
    for field in ("purchase_allowance_custom_bar_count", "task_pipe_allowance"):
        line.raw_values.pop(field, None)
    line.raw_values.update(purchase_allowance_mode="MANUAL", purchase_allowance_rule="CUSTOM" if bars else "NONE")
    if bars:
        line.raw_values["purchase_allowance_custom_bar_count"] = bars
    apply_line_quantities(line, order_quantity, tolerate_legacy=True)
    line.save()


def _check_pipes(bom):
    """已确认的 BOM 只改了管材余量，因此只检查管材；其他用料没有动，沿用原来的确认。"""
    from .duplicate_lines import validate_duplicate_material_lines
    from .material_flow_bom import apply_line_quantities
    from .material_save_plan import require_active_catalogs
    pipes = [line for line in BomLine.objects.filter(
        section__bom=bom, section__section_type=BomSectionType.PROFILE,
    ).select_related("section").order_by("pk") if is_raw_purchase(line)]
    try:
        require_active_catalogs([line.material_catalog_id for line in pipes], lock=True)
        for line in pipes:
            # 只借用确认时的检查，不保存重算结果。
            apply_line_quantities(line, bom.order_quantity, require_complete=True)
        validate_duplicate_material_lines(pipes)
    except ValidationError as error:
        detail = error.detail
        while isinstance(detail, (dict, list)) and detail:
            detail = next(iter(detail.values())) if isinstance(detail, dict) else detail[0]
        raise ValidationError({"allowances": f"{bom.bom_number} 的管材没有通过检查，本次余量未保存：{detail}"}) from error


def _save_bom(bom, changes, *, actor_employee, request):
    from .confirmations import keep_confirmed_content, record_confirmation
    from .import_policy import require_manual_confirmation
    from .selectors import boms_with_context
    from .services import _edit_snapshot

    def snapshot():
        return _edit_snapshot(boms_with_context(Bom.objects.all(), include_lines=True).get(pk=bom.pk))

    def audit(action, before_data, after_data):
        write_audit_log(object_type="BOM", object_id=bom.pk, context_type="PRODUCTION_TASK",
                        context_id=bom.production_task_id, action=action, actor_employee=actor_employee,
                        before_data=before_data, after_data=after_data, request=request)

    verified = bom.status == BomStatus.VERIFIED
    if verified:
        if not request.user.has_perm("boms.verify_bom"):
            raise PermissionDenied(f"{bom.bom_number} 已确认，修改余量需要确认 BOM 的权限。")
        require_manual_confirmation(bom, request, lock=True)
        keep_confirmed_content(bom)
    before = snapshot()
    for line, bars in changes:
        _set_allowance(line, bars, bom.order_quantity)
    bom.updated_by_employee = actor_employee
    fields = ["updated_by_employee", "updated_at"]
    if verified:
        _check_pipes(bom)
        # 确认时间随之更新，采购才会收到数量已变的通知。
        bom.confirmed_by_employee, bom.confirmed_at = actor_employee, timezone.now()
        fields += ["confirmed_by_employee", "confirmed_at"]
        record_confirmation(bom, reason="调整整单管材余量", actor_employee=actor_employee, confirmed_at=bom.confirmed_at)
    bom.save(update_fields=fields)
    audit("UPDATE", before, snapshot())
    if verified:
        audit("VERIFY", {"status": bom.status}, {
            "status": bom.status, "quantity_confirmation_reason": bom.confirmation_reason, "check_scope": "PIPE"})


@transaction.atomic
def save_task_pipe_allowances(*, task_id, revision, allowances, actor_employee, request):
    from .notification_events import expire_task_bom_events, register_task_boms_confirmed

    task = ProductionTask.objects.select_for_update().filter(pk=task_id).first()
    if task is None:
        raise NotFound("生产任务单不存在。")
    list(Bom.objects.select_for_update().filter(production_task=task, archived_at__isnull=True).order_by("pk"))
    boms = current_task_boms(task)
    if boms_revision(boms) != revision:
        raise Conflict("这一单的 BOM 刚被修改过，请重新加载后再填。")
    position = {bom.pk: index for index, bom in enumerate(boms)}
    lines = sorted((line for line in BomLine.objects.select_for_update(of=("self",)).filter(
        section__bom_id__in=position, section__section_type=BomSectionType.PROFILE).select_related("section__bom")
        if is_raw_purchase(line)),
        key=lambda line: (position[line.section.bom_id], line.section.line_number, line.line_number))
    groups = defaultdict(list)
    for line in lines:
        groups[line_pipe_identity(line) or ("line", line.pk)].append(line)
    by_line = {str(line.pk): members for members in groups.values() for line in members}
    purchased, issued = purchased_components(task.pk), issued_components(task.pk)
    changes, seen = defaultdict(list), set()
    for item in allowances:
        members = by_line.get(str(item["id"]))
        if members is None:
            raise Conflict("这一单的管材已经变化，请重新加载后再填。")
        if members[0].pk in seen:
            raise ValidationError({"allowances": "同一种原管不能重复填写。"})
        seen.add(members[0].pk)
        if reason := locked_reason(members, purchased=purchased, issued=issued):
            raise Conflict(f"{members[0].part_name}：{reason}。")
        last = members[-1].section.bom_id
        target = next(line for line in members if line.section.bom_id == last)
        for line in members:
            bars = item["allowance_bars"] if line is target else 0
            current = saved_bar_count(line.raw_values.get("purchase_allowance_bar_count"), signed=True)
            manual = line.raw_values.get("purchase_allowance_mode") == "MANUAL"
            pending = (line.raw_values.get("task_pipe_allowance") or {}).get("pending")
            # 末款固定为手填，否则填 0 后再保存 BOM 会补回自动余量；其他款已经是 0 的不动。
            if current == bars and not pending and (manual or line.section.bom_id != last):
                continue
            changes[line.section.bom_id].append((line, bars))
    for bom in boms:
        if bom.pk in changes:
            _save_bom(bom, changes[bom.pk], actor_employee=actor_employee, request=request)
    if changes:
        expire_task_bom_events(task.pk)
    confirmed = [bom.confirmed_at for bom in boms if bom.pk in changes and bom.status == BomStatus.VERIFIED]
    if confirmed:
        register_task_boms_confirmed(task_id=task.pk, actor_employee=actor_employee, confirmed_at=max(confirmed))
    return task

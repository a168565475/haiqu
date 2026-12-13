from decimal import Decimal

from django.db.models import F, Q
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError

from apps.core.api.concurrency import PreconditionFailed, PreconditionRequired
from apps.core.api.exceptions import Conflict
from apps.core.numbering import next_business_number
from apps.inventory.hardware_receipts import KG_UNITS
from apps.inventory.models import MaterialStockBalance, MaterialStockMovement
from apps.inventory.pipe_weight_quantities import actual_pipe_weight, returned_pipe_weight
from apps.inventory.public_stock_cutover import stock_write_transaction
from apps.inventory.public_stock_mode import require_document_stock_mode
from apps.inventory.public_stock_services import credit_public_stock, lock_public_stock_locations
from apps.inventory.stock_services import credit_material_stock, credit_semi_finished_stock
from apps.inventory.tube_processing_services import lock_tube_product_scope
from apps.outsourcing.material_flow import lock_request
from apps.production_scheduling.models import ProductionSchedule, ProductionScheduleProduct

from .models import MaterialIssue, MaterialReturn, MaterialReturnLine, MetalProcessingSource
from .return_limits import production_return_limit
from .return_sources import issue_return_sources, source_candidates
from .services import _payload_hash


def return_candidates(*, issues, task_id):
    return source_candidates(issue_return_sources(issues, task_id))


def return_candidates_etag(task_id, rows):
    quantities = sorted((r["source_id"], r["returned_quantity"], r["available_quantity"]) for r in rows)
    return '"' + _payload_hash([str(task_id), quantities]) + '"'


def _lock_return_scope(sources):
    product_ids = {s.line.issue.product_line_id for s in sources if s.line.issue.product_line_id}
    issues = MaterialIssue.objects.filter(Q(product_line_id__in=product_ids) | Q(pk__in=[s.line.issue_id for s in sources]))
    issue_ids = list(issues.select_for_update(of=("self",)).order_by("pk").values_list("pk", flat=True))
    # 跨产品时也要先拿齐领料、加工、排产锁，再进入共用的任务锁。
    list(MetalProcessingSource.objects.filter(issue_line__issue_id__in=issue_ids).order_by("pk")
         .select_for_update(of=("self",)).values_list("pk", flat=True))
    plans = ProductionScheduleProduct.objects.filter(product_line_id__in=product_ids)
    list(ProductionSchedule.objects.filter(pk__in=plans.values("schedule_id")).order_by("pk")
         .select_for_update(of=("self",)).values_list("pk", flat=True))
    for product_id in sorted(product_ids):
        lock_tube_product_scope(product_id)


def _credit_legacy_pipe(original, quantity, weight, data):
    balance = MaterialStockBalance.objects.select_for_update().get(pk=original.balance_id)
    before, meters, before_weight = balance.quantity, quantity * balance.raw_bar_length_m, balance.weight_quantity
    if balance.meter_quantity != before * balance.raw_bar_length_m:
        raise Conflict("原管材批次的根数与米数不一致，请先核对原出库。")
    if (weight is None) != (before_weight is None) and before > 0:
        raise Conflict("本批次现存重量与原出库重量口径不同，请先核对实际重量。")
    balance.quantity += quantity
    balance.meter_quantity += meters
    balance.weight_quantity = (before_weight or Decimal(0)) + weight if weight is not None else None
    balance.version += 1
    balance.save(update_fields=["quantity", "meter_quantity", "weight_quantity", "version", "updated_at"])
    return MaterialStockMovement.objects.create(
        balance=balance, direction="IN", quantity=quantity, before_quantity=before, after_quantity=balance.quantity,
        meter_quantity=meters, before_meter_quantity=balance.meter_quantity - meters, after_meter_quantity=balance.meter_quantity,
        weight_quantity=weight, before_weight_quantity=before_weight, after_weight_quantity=balance.weight_quantity, **data,
    )


def _credit_source(source, record, document):
    original, line = source.movement, source.line
    balance = original.balance
    data = dict(source_type="MATERIAL_RETURN", source_id=document.pk, source_line_id=record.pk,
                actor_employee=document.actor_employee, snapshot={"return_number": document.return_number, **record.snapshot})
    quantity = record.quantity
    if source.kind == "SEMI":
        return credit_semi_finished_stock(production_task=balance.production_task, product_line=balance.product_line,
            bom_line=balance.bom_line, completed_craft=balance.completed_craft, color_snapshot=balance.color_snapshot,
            unit=balance.unit, zone=balance.zone, quality=balance.quality, quantity=quantity, **data)
    weight = None
    if original.weight_quantity is not None:
        if balance.unit.unit_name.upper() in KG_UNITS:
            weight = quantity
        else:
            history = type(original).objects.filter(source_type="MATERIAL_RETURN", direction="IN", balance=balance,
                snapshot__source_id=str(original.pk)).order_by("occurred_at", "pk")
            weight = returned_pipe_weight(original=original, adjustments=history, returned_roots=quantity)
    if source.kind == "PUBLIC":
        identity = original.snapshot.get("public_identity")
        if not identity or identity.get("identity_key") != balance.identity_key:
            raise Conflict("原领料流水的库存身份与库区余额不一致，请核对原出库。")
        if balance.raw_bar_length_m is not None and weight is None:
            data["snapshot"]["receipt_quantity_mode"] = "ROOTS"
        standard = original.snapshot.get("bar_weight_kg")
        return credit_public_stock(identity=identity, zone=balance.zone_id, quantity=quantity, quality=balance.quality,
            production_task=document.production_task_id, product_line=line.issue.product_line_id, bom_line=original.bom_line_id,
            bar_weight_kg=actual_pipe_weight(standard) if standard is not None else None, weight_quantity=weight, **data)
    data["production_task"] = document.production_task
    if balance.measurement_kind == "PIPE":
        return _credit_legacy_pipe(original, quantity, weight, data)
    return credit_material_stock(raw_material=balance.raw_material, unit=balance.unit, zone=balance.zone,
                                 quantity=quantity, weight_quantity=weight, **data)


@stock_write_transaction
def confirm_material_return(*, issues, task_id, lines, request_id, actor_employee, etag=None):
    scope = issues.filter(production_task_id=task_id, status="ISSUED")
    if not scope.exists():
        raise NotFound("没有可操作的生产任务领料记录。")
    digest = _payload_hash([str(task_id), str(actor_employee.pk),
                            sorted((str(row["source_id"]), row["quantity"].normalize()) for row in lines)])
    lock_request("production_material_return", request_id)
    existing = MaterialReturn.objects.filter(client_request_id=request_id).first()
    if existing:
        if existing.request_payload_hash != digest:
            raise Conflict("相同退料请求已用于不同内容。")
        if existing.lines.exclude(issue_line__issue__in=scope).exists():
            raise PermissionDenied()
        return existing
    if not etag:
        raise PreconditionRequired()
    quantities = {str(row["source_id"]): row["quantity"] for row in lines}
    visible_sources = issue_return_sources(scope, task_id)
    selected = [s for s in visible_sources if str(s.movement.pk) in quantities]
    if len(selected) != len(quantities):
        raise ValidationError({"lines": "部分材料缺少属于本任务的原出库凭证。"})
    _lock_return_scope(selected)
    sources = issue_return_sources(scope, task_id)
    candidates = source_candidates(sources)
    if return_candidates_etag(task_id, candidates) != etag:
        raise PreconditionFailed("可退材料已变化，请刷新数量后重新确认。")
    selected = [(s, row) for s, row in zip(sources, candidates) if row["source_id"] in quantities]
    if len(selected) != len(quantities):
        raise PreconditionFailed("领料来源已变化，请刷新后再试。")
    zones = lock_public_stock_locations([s.movement.balance.zone_id for s, row in selected])
    document = MaterialReturn.objects.create(production_task_id=task_id, actor_employee=actor_employee,
        return_number=next_business_number("MATERIAL_RETURN"), client_request_id=request_id, request_payload_hash=digest)
    for source, row in selected:
        line = source.line
        if not source.shared_material_ledger:
            require_document_stock_mode(line.issue, allow_issue_trial=True)
        amount = quantities[row["source_id"]]
        zone = zones[source.movement.balance.zone_id]
        if not source.return_location_available(zone):
            raise Conflict("原出库库区不可用，请核对实际收货地点。")
        issue_amount = amount * source.issue_units_per_stock_unit
        if row["integer_required"] and amount != amount.to_integral_value():
            raise ValidationError({"lines": f'{row["material_name"]}的退料数量必须是整数。'})
        # 同一单据可能从同一领料行的多个库区退回，也可能共用同一部位的加工额度。
        remaining, reason = production_return_limit(line)
        if amount > Decimal(row["available_quantity"]) or issue_amount > remaining:
            raise Conflict(f'{row["material_name"]}超过可退数量。{reason}')
        record = MaterialReturnLine.objects.create(document=document, issue_line=line, source_kind=source.kind,
            source_id=source.movement.pk, quantity=amount, issue_quantity=issue_amount, snapshot=row)
        credited = _credit_source(source, record, document)
        if credited.balance_id != source.movement.balance_id:
            raise Conflict("退料与原出库的库存身份不一致，请核对库区。")
        requirement = line.requirement or line.semi_requirement
        if requirement:
            changed = type(requirement).objects.filter(pk=requirement.pk, internal_issued_quantity__gte=issue_amount).update(
                internal_issued_quantity=F("internal_issued_quantity") - issue_amount)
            if not changed:
                raise Conflict("原领料需求的净领用数量不足，请核对领料记录。")
    return document

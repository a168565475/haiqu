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
from .return_groups import display_candidates, source_groups, split_items
from .return_limits import production_return_limit
from .return_sources import issue_return_sources, source_candidates
from .services import _payload_hash


def return_candidates(*, issues, task_id, grouped=False):
    sources = issue_return_sources(issues, task_id)
    candidates = source_candidates(sources)
    return display_candidates(source_groups(sources, True), candidates) if grouped else candidates


def return_candidates_etag(task_id, rows):
    quantities = []
    for row in rows:
        zones = [(z["id"], z.get("batch_id"), z["requires_weight"]) for z in row.get("receiving_zones", [])]
        entry = (row["source_id"], row["returned_quantity"], row["available_quantity"], zones)
        quantities.append(entry + (row["_limits"],) if "_limits" in row else entry)
    quantities.sort()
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


def _credit_legacy_pipe(balance_id, quantity, weight, data, *, preserve_unknown=False):
    balance = MaterialStockBalance.objects.select_for_update().get(pk=balance_id)
    before, meters, before_weight = balance.quantity, quantity * balance.raw_bar_length_m, balance.weight_quantity
    if balance.meter_quantity != before * balance.raw_bar_length_m:
        raise Conflict("原管材批次的根数与米数不一致，请先核对原出库。")
    if (weight is None) != (before_weight is None) and before > 0 and not preserve_unknown:
        raise Conflict("本批次现存重量与原出库重量口径不同，请先核对实际重量。")
    balance.quantity += quantity
    balance.meter_quantity += meters
    if before > 0 and before_weight is None and preserve_unknown:
        balance.weight_quantity = None
    else:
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
        return _credit_legacy_pipe(original.balance_id, quantity, weight, data)
    return credit_material_stock(raw_material=balance.raw_material, unit=balance.unit, zone=balance.zone,
                                 quantity=quantity, weight_quantity=weight, **data)


def _request_digest(task_id, actor_id, lines):
    entries = []
    for row in lines:
        # 已出库退料沿用历史摘要，部署前成功的请求仍然可以重试。
        entry = [str(row["source_id"]), row["quantity"].normalize()]
        if row.get("zone_id") is not None or row.get("weight_quantity") is not None or row.get("batch_id") is not None:
            weight = row.get("weight_quantity")
            entry.extend([str(row.get("zone_id") or ""), weight.normalize() if weight is not None else None])
            if row.get("batch_id") is not None:
                entry.append(str(row["batch_id"]))
        entries.append(entry)
    return _payload_hash([str(task_id), str(actor_id), sorted(entries)])


def _register(source, row, item, document, zone):
    line = source.line
    if row["available_quantity"] is not None or not source.accepts_zone(zone):
        raise Conflict(row["limit_reason"] or "所选库区不能接收该材料。")
    weight = item.get("weight_quantity")
    snapshot = {**row, "receiving_zones": [], "issue_id": str(line.issue_id),
                "workshop_id": str(line.issue.workshop_id) if line.issue.workshop_id else None,
                "zone_id": str(zone.pk), "zone_name": zone.zone_name, "warehouse_name": zone.warehouse.warehouse_name,
                "weight_quantity": str(weight) if weight is not None else None}
    batch_id = str(item["batch_id"]) if item.get("batch_id") else None
    option = next((z for z in row["receiving_zones"] if z["id"] == str(zone.pk) and z.get("batch_id") == batch_id), None)
    if option is None:
        raise ValidationError({"batch_id": "请在该材料的可选收货库区和批次中选择。"})
    if batch_id:
        snapshot.update(batch_id=batch_id, batch_label=option["batch_label"])
    record = MaterialReturnLine.objects.create(document=document, issue_line=None, source_kind=source.kind,
        source_id=source.source_id, quantity=item["quantity"], issue_quantity=0, snapshot=snapshot)
    source.credit(zone, record, document, weight)


@stock_write_transaction
def confirm_material_return(*, issues, task_id, lines, request_id, actor_employee, etag=None, visible_lines=None, grouped=False):
    scope = issues.filter(production_task_id=task_id)
    digest = _request_digest(task_id, actor_employee.pk, lines)
    lock_request("production_material_return", request_id)
    existing = MaterialReturn.objects.filter(client_request_id=request_id).first()
    if existing:
        if existing.request_payload_hash != digest:
            raise Conflict("相同退料请求已用于不同内容。")
        if visible_lines is not None:
            if existing.lines.exclude(pk__in=visible_lines.order_by().values("pk")).exists():
                raise PermissionDenied()
        else:
            for kind, issue_id, snapshot in existing.lines.values_list("source_kind", "issue_line__issue_id", "snapshot"):
                if not scope.filter(pk=snapshot["issue_id"] if kind == "REGISTER" else issue_id).exists():
                    raise PermissionDenied()
        return existing
    if not scope.exists():
        raise NotFound("没有可操作的生产任务领料记录。")
    if not etag:
        raise PreconditionRequired()
    items = {str(row["source_id"]): row for row in lines}
    visible_sources = issue_return_sources(scope, task_id)
    groups = source_groups(visible_sources, grouped)
    if not items.keys() <= groups.keys():
        visible = source_candidates(visible_sources)
        if return_candidates_etag(task_id, display_candidates(groups, visible) if grouped else visible) != etag:
            raise PreconditionFailed("领料来源已变化，请刷新后再试。")
        raise ValidationError({"lines": "部分材料已变化或不属于本任务可操作的领料记录。"})
    _lock_return_scope([source for key in items for source in groups[key]])
    sources = issue_return_sources(scope, task_id)
    groups = source_groups(sources, grouped)
    candidates = source_candidates(sources)
    visible = display_candidates(groups, candidates) if grouped else candidates
    if not items.keys() <= groups.keys() or return_candidates_etag(task_id, visible) != etag:
        raise PreconditionFailed("可退材料已变化，请刷新数量后重新确认。")
    items = split_items(groups, candidates, items)
    selected = [(s, row) for s, row in zip(sources, candidates) if row["source_id"] in items]
    zone_ids = {}
    for source, row in selected:
        item = items[row["source_id"]]
        if source.kind == "REGISTER":
            if not item.get("zone_id"):
                raise ValidationError({"zone_id": "请为实收材料选择收货库区。"})
            zone_ids[source.source_id] = item["zone_id"]
        else:
            if any(item.get(key) is not None for key in ("zone_id", "weight_quantity", "batch_id")):
                raise ValidationError({"lines": "按原出库退回的材料使用原库区和原出库重量。"})
            zone_ids[source.source_id] = source.movement.balance.zone_id
    zones = {str(pk): zone for pk, zone in lock_public_stock_locations(zone_ids.values()).items()}
    document = MaterialReturn.objects.create(production_task_id=task_id, actor_employee=actor_employee,
        return_number=next_business_number("MATERIAL_RETURN"), client_request_id=request_id, request_payload_hash=digest)
    for source, row in selected:
        line = source.line
        item = items[row["source_id"]]
        amount = item["quantity"]
        zone = zones[str(zone_ids[source.source_id])]
        if row["integer_required"] and amount != amount.to_integral_value():
            raise ValidationError({"lines": f'{row["material_name"]}的退料数量必须是整数。'})
        if source.kind == "REGISTER":
            _register(source, row, item, document, zone)
            continue
        if not source.shared_material_ledger:
            require_document_stock_mode(line.issue, allow_issue_trial=True)
        if not source.return_location_available(zone):
            raise Conflict("原出库库区不可用，请核对实际收货地点。")
        issue_amount = amount * source.issue_units_per_stock_unit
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

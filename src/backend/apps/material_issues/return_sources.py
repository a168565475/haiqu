from collections import defaultdict
from dataclasses import dataclass
from decimal import Decimal, ROUND_FLOOR

from django.db.models import Q, Sum

from apps.inventory.hardware_receipts import KG_UNITS, PIECE_UNITS
from apps.inventory.models import MaterialStockMovement, PublicStockMovement, SemiFinishedStockMovement
from apps.inventory.public_stock_mode import public_flow_enabled, public_issues_enabled
from apps.inventory.public_stock_services import warehouse_accepts_public_stock

from .models import MaterialIssueLine, MaterialReturnLine
from .return_limits import production_return_limit
from .return_registration import UNISSUED_STATUSES, registration_sources


@dataclass
class ReturnSource:
    kind: str
    line: MaterialIssueLine
    movement: object
    issue_units_per_stock_unit: Decimal

    @property
    def source_id(self):
        return self.movement.pk

    @property
    def shared_material_ledger(self):
        # 新旧领料均通过 debit_material_stock 扣同一张普通原料余额表。
        return self.kind == "MATERIAL" and self.movement.balance.measurement_kind == "OTHER"

    def return_location_available(self, zone):
        if zone.status != "ACTIVE" or zone.warehouse.status != "ACTIVE" or self.movement.balance.quality != "AVAILABLE":
            return False
        if self.kind == "MATERIAL":
            return zone.warehouse.warehouse_type == "MATERIAL"
        if self.kind == "SEMI":
            return zone.warehouse.warehouse_type == "SEMI_FINISHED"
        balance = self.movement.balance
        return warehouse_accepts_public_stock(zone.warehouse, {
            "stock_kind": balance.stock_kind, "identity_snapshot": balance.identity_snapshot,
        })

    def candidate(self, returned, issue_limit, reason):
        line, movement = self.line, self.movement
        balance = movement.balance
        zone = balance.zone
        unit = "根" if getattr(balance, "raw_bar_length_m", None) is not None else balance.unit.unit_name
        conversion = line.conversion_snapshot
        whole = (unit.upper() in PIECE_UNITS | {"根", "套"} or conversion.get("integer_required", False)
                 or getattr(movement, "weight_quantity", None) is not None and unit.upper() not in KG_UNITS
                 or self.kind == "PUBLIC" and balance.stock_kind in {"RAW_PIPE", "SEMI"})
        available = min(movement.quantity - returned, issue_limit / self.issue_units_per_stock_unit)
        if whole:
            available = available.to_integral_value(rounding=ROUND_FLOOR)
        if not self.return_location_available(zone):
            available, reason = Decimal(0), "原出库库区不可用。"
        return {**source_description(line), "source_id": str(self.source_id), "source_kind": self.kind, "unit": unit,
            "warehouse_name": zone.warehouse.warehouse_name, "zone_name": zone.zone_name, "receiving_zones": [],
            "issued_quantity": str(movement.quantity), "returned_quantity": str(returned),
            "available_quantity": str(max(Decimal(0), available)), "integer_required": whole, "limit_reason": reason,
        }


def source_description(line):
    conversion = line.conversion_snapshot
    legacy_semi = line.semi_finished_balance if line.semi_finished_balance_id else None
    return {
        "issue_line_id": str(line.pk), "issue_number": line.issue.issue_number,
        "line_type": line.line_type, "section_code": "SEMI" if line.line_type == "SEMI" else line.section_code_snapshot,
        "material_number": line.material_number_snapshot, "material_name": line.material_name_snapshot,
        "specification": line.specification_snapshot, "color": line.color_snapshot,
        "part_name": line.material_name_snapshot if line.line_type == "SEMI" else conversion.get("part_name", ""),
        "processing_status": conversion.get("completed_craft", legacy_semi.completed_craft.name if legacy_semi else ""),
        "workshop_name": line.issue.workshop.name if line.issue.workshop_id else "",
        "product_name": "整单包材" if line.issue.issue_scope == "TASK_PACKAGING" else (line.issue.product_line.product_name_snapshot if line.issue.product_line_id else ""),
        "issue_scope": line.issue.issue_scope,
    }


def issue_return_sources(issues, task_id):
    lines = list(MaterialIssueLine.objects.filter(
        Q(issue__status__in=UNISSUED_STATUSES) |
        (Q(issue__status="ISSUED", issued_quantity__gt=0) & ~Q(conversion_snapshot__contains={"source_kind": "CUTTING_DIRECT"})),
        issue__in=issues.filter(production_task_id=task_id),
    ).select_related(
        "issue__assembly_root", "issue__workshop", "issue__product_line", "requirement", "semi_requirement", "unit", "raw_material__unit", "raw_material__category",
        "semi_finished_balance__completed_craft",
    ).prefetch_related("public_stock_allocations", "batch_allocations").order_by("issue__issue_number", "line_number"))
    sources = registration_sources([line for line in lines if line.issue.status in UNISSUED_STATUSES and line.issue.issue_scope != "TASK_PACKAGING"])
    lines = [line for line in lines if line.issue.status == "ISSUED"]
    if not lines:
        return sources
    line_by_id = {line.pk: line for line in lines}
    public_allocations = {a.pk: a for line in lines for a in line.public_stock_allocations.all()}
    pipe_batches = {a.pk: a for line in lines for a in line.batch_allocations.all()}
    issue_ids = {line.issue_id for line in lines}
    scope = {"source_type": "MATERIAL_ISSUE", "direction": "OUT", "source_id__in": issue_ids}
    joins = ["balance__unit", "balance__zone__warehouse"]
    for movement in PublicStockMovement.objects.filter(**scope, source_line_id__in=public_allocations).select_related(*joins):
        allocation = public_allocations[movement.source_line_id]
        line = line_by_id[allocation.line_id]
        if (allocation.movement_id == movement.pk and allocation.balance_id == movement.balance_id
                and movement.quantity == allocation.stock_quantity and movement.source_id == line.issue_id
                and movement.production_task_id == line.issue.production_task_id):
            sources.append(ReturnSource("PUBLIC", line, movement, allocation.requested_quantity / allocation.stock_quantity))
    material_keys = line_by_id.keys() | pipe_batches.keys()
    for movement in MaterialStockMovement.objects.filter(**scope, source_line_id__in=material_keys).select_related(*joins):
        batch = pipe_batches.get(movement.source_line_id)
        if batch:
            line = line_by_id[batch.line_id]
            if batch.inbound_line_id != movement.balance.inbound_line_id or batch.bar_count != movement.quantity:
                continue
            factor = Decimal(batch.requested_pieces) / batch.bar_count
        else:
            line = line_by_id[movement.source_line_id]
            if movement.balance.measurement_kind != "OTHER" or movement.balance.raw_material_id != line.raw_material_id:
                continue
            factor = Decimal(1)
        if movement.source_id == line.issue_id and movement.production_task_id == line.issue.production_task_id:
            sources.append(ReturnSource("MATERIAL", line, movement, factor))
    for movement in SemiFinishedStockMovement.objects.filter(**scope, source_line_id__in=line_by_id).select_related(*joins):
        line = line_by_id[movement.source_line_id]
        if movement.source_id == line.issue_id and line.semi_finished_balance_id == movement.balance_id:
            sources.append(ReturnSource("SEMI", line, movement, Decimal(1)))
    return sorted(sources, key=lambda s: (s.line.issue.issue_number, s.line.line_number, str(s.source_id)))


def source_candidates(sources):
    physical_returns, issue_returns = {}, defaultdict(Decimal)
    totals = MaterialReturnLine.objects.filter(issue_line_id__in={s.line.pk for s in sources}).values(
        "source_id", "issue_line_id").annotate(physical=Sum("quantity"), issued=Sum("issue_quantity"))
    for r in totals:
        physical_returns[r["source_id"]] = r["physical"]
        issue_returns[r["issue_line_id"]] += r["issued"]
    register_ids = [s.source_id for s in sources if s.kind == "REGISTER"]
    registrations = dict(MaterialReturnLine.objects.filter(source_kind="REGISTER", source_id__in=register_ids)
        .values_list("source_id").order_by().annotate(total=Sum("quantity"))) if register_ids else {}
    public = public_flow_enabled()
    public_issues = public or public_issues_enabled()
    limits = {}
    rows = []
    for source in sources:
        line = source.line
        if source.kind == "REGISTER":
            rows.append(source.candidate(registrations.get(source.source_id, Decimal(0)), source_description(line)))
            continue
        if line.pk not in limits:
            mode = line.issue.stock_mode
            if mode == "LEGACY" and public and not source.shared_material_ledger:
                limits[line.pk] = Decimal(0), "该领料单属于旧库存账，需先核对切换后的库存归属。"
            elif mode == "PUBLIC_V2" and not public_issues and not source.shared_material_ledger:
                limits[line.pk] = Decimal(0), "公共库存入口尚未启用。"
            else:
                limits[line.pk] = production_return_limit(line, returned=issue_returns[line.pk])
        rows.append(source.candidate(physical_returns.get(source.movement.pk, Decimal(0)), *limits[line.pk]))
    return rows

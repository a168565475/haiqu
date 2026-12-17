"""仓库点收未出库领料单上的实物，按领料时冻结的身份独立入账。"""
from dataclasses import dataclass

from django.db.models import Q
from rest_framework.exceptions import ValidationError

from apps.core.api.exceptions import Conflict
from apps.inventory.hardware_receipts import KG_UNITS, PIECE_UNITS
from apps.inventory.hardware_stock_weights import catalog_piece_weight_identity
from apps.inventory.models import MaterialStockBalance, PublicStockBalance, WarehouseZone
from apps.inventory.public_stock_identity import build_pipe_stock_identity
from apps.inventory.public_stock_mode import public_flow_enabled, public_issues_enabled
from apps.inventory.public_stock_services import credit_public_stock, registered_stock_identity, warehouse_accepts_public_stock
from apps.inventory.stock_services import credit_material_stock, credit_semi_finished_stock

from .models import MaterialIssueLine
from .return_registration_batches import legacy_batch_options, matching_pipe_batches, receive_legacy_batch

UNISSUED_STATUSES = ("DRAFT", "PENDING_REVIEW", "RETURNED")
KNOWN_WEIGHT = Q(weight_quantity__isnull=False) & (Q(quantity__gt=0) | Q(weight_quantity__gt=0))


@dataclass
class RegisterSource:
    line: MaterialIssueLine
    identity: dict | None
    zones: list
    weight_zones: set
    blocked_reason: str = ""
    batches: dict | None = None
    kind = "REGISTER"

    @property
    def source_id(self):
        return self.line.pk

    @property
    def unit(self):
        if self.batches is not None:
            return "根"
        if self.identity:
            return self.identity["identity_snapshot"]["unit_name"]
        return self.line.unit_snapshot

    def accepts_zone(self, zone):
        if zone.status != "ACTIVE" or zone.warehouse.status != "ACTIVE":
            return False
        if self.identity:
            return warehouse_accepts_public_stock(zone.warehouse, self.identity)
        expected = "SEMI_FINISHED" if self.line.line_type == "SEMI" else "MATERIAL"
        return zone.warehouse.warehouse_type == expected

    def supports_weight(self):
        if self.unit.upper() in KG_UNITS:
            return False
        if self.identity:
            return bool(self.identity.get("raw_bar_length_m") or catalog_piece_weight_identity(self.identity))
        return self.line.line_type == "RAW" and self.unit.upper() in PIECE_UNITS

    def candidate(self, returned, description):
        options = [{"id": str(z.pk), "warehouse_name": z.warehouse.warehouse_name, "zone_name": z.zone_name,
                    "requires_weight": z.pk in self.weight_zones}
                   for z in self.zones if not self.blocked_reason and self.accepts_zone(z)]
        if self.batches:
            options = legacy_batch_options(options, self.batches)
        return {**description, "source_id": str(self.source_id), "source_kind": self.kind,
                "unit": self.unit, "warehouse_name": "", "zone_name": "", "receiving_zones": options,
                "issued_quantity": "0", "returned_quantity": str(returned), "available_quantity": None if options else "0",
                "integer_required": self.unit.upper() in PIECE_UNITS | {"根", "套"} or self.line.line_type == "SEMI",
                "limit_reason": self.blocked_reason or ("" if options else "没有可用的收货库区。")}

    def weighted_balance(self, zone):
        if self.identity:
            return PublicStockBalance.objects.filter(stock_kind=self.identity["stock_kind"],
                identity_key=self.identity["identity_key"], unit_id=self.identity["unit_id"], zone=zone, quality="AVAILABLE")
        return MaterialStockBalance.objects.filter(measurement_kind="OTHER", raw_material_id=self.line.raw_material_id,
            unit_id=self.line.unit_id, zone=zone, quality="AVAILABLE")

    def credit(self, zone, record, document, weight):
        line = self.line
        if self.blocked_reason or not self.accepts_zone(zone):
            raise Conflict(self.blocked_reason or "所选仓库或库区不能接收该物料。")
        data = dict(source_type="MATERIAL_RETURN", source_id=document.pk, source_line_id=record.pk,
                    actor_employee=document.actor_employee, snapshot={"return_number": document.return_number, **record.snapshot})
        if self.batches:
            return receive_legacy_batch(receipt=self.batches[record.snapshot["batch_id"]], zone=zone, quantity=record.quantity,
                                        weight=weight, data={**data, "production_task": document.production_task})
        if self.supports_weight():
            if weight is None and self.weighted_balance(zone).select_for_update().filter(KNOWN_WEIGHT).exists():
                raise ValidationError({"weight_quantity": "此库区已有称重库存，请填写本次实收重量（公斤）。"})
        elif weight is not None:
            raise ValidationError({"weight_quantity": "该材料按库存单位登记，无需另填重量。"})
        data["quantity"] = record.quantity
        if self.identity:
            if self.identity.get("raw_bar_length_m") and weight is None:
                data["snapshot"]["receipt_quantity_mode"] = "ROOTS"
            bom_id = line.semi_requirement.bom_line_id if line.semi_requirement_id else line.conversion_snapshot.get("bom_line_id")
            return credit_public_stock(identity=self.identity, zone=zone.pk, quality="AVAILABLE",
                production_task=document.production_task_id, product_line=line.issue.product_line_id,
                bom_line=bom_id, weight_quantity=weight, **data)
        if line.line_type == "SEMI":
            balance = line.semi_finished_balance
            return credit_semi_finished_stock(production_task=balance.production_task, product_line=balance.product_line,
                bom_line=balance.bom_line, completed_craft=balance.completed_craft, color_snapshot=balance.color_snapshot,
                unit=balance.unit, zone=zone, quality="AVAILABLE", **data)
        return credit_material_stock(raw_material=line.raw_material, unit=line.unit, zone=zone,
            production_task=document.production_task, weight_quantity=record.quantity if self.unit.upper() in KG_UNITS else weight, **data)


def registration_sources(lines):
    if not lines:
        return []
    zones = list(WarehouseZone.objects.filter(status="ACTIVE", warehouse__status="ACTIVE",
        warehouse__warehouse_type__in=["MATERIAL", "SEMI_FINISHED"]).select_related("warehouse"))
    public = public_flow_enabled()
    public_issues = public or public_issues_enabled()
    results = []
    for line in lines:
        identity = line.conversion_snapshot.get("public_identity")
        reason, batches = "", None
        if identity or line.conversion_snapshot.get("kind") == "PIPE":
            if public or (identity and public_issues):
                try:
                    identity = (registered_stock_identity(identity) if identity else
                                build_pipe_stock_identity(raw_material=line.raw_material,
                                    raw_bar_length_m=line.conversion_snapshot.get("raw_bar_length_m"), unit=line.raw_material.unit))
                except ValidationError:
                    identity, reason = None, "该领料行缺少可核对的库存规格或计量单位。"
            elif identity:
                identity, reason = None, "公共库存入口尚未启用。"
            else:
                batches = matching_pipe_batches(line)
                if not batches:
                    reason = "没有该原料、整根长度和单位下可核对的旧账入库批次。"
        elif not identity and line.semi_finished_balance_id and public:
            reason = "旧半成品缺少已冻结的公共库存身份。"
        elif not identity and not (line.raw_material_id or line.semi_finished_balance_id):
            reason = "该领料行缺少可核对的库存身份。"
        results.append(RegisterSource(line, identity, zones, set(), reason, batches))

    public_keys = [s.identity["identity_key"] for s in results if s.identity and s.supports_weight()]
    raw_ids = [s.line.raw_material_id for s in results if not s.identity and s.supports_weight()]
    weighted = {}
    if public_keys:
        for kind, key, unit, zone in PublicStockBalance.objects.filter(KNOWN_WEIGHT, identity_key__in=public_keys,
                quality="AVAILABLE").values_list("stock_kind", "identity_key", "unit_id", "zone_id"):
            weighted.setdefault((kind, key, str(unit)), set()).add(zone)
    if raw_ids:
        for raw, unit, zone in MaterialStockBalance.objects.filter(KNOWN_WEIGHT, measurement_kind="OTHER",
                raw_material_id__in=raw_ids, quality="AVAILABLE").values_list("raw_material_id", "unit_id", "zone_id"):
            weighted.setdefault(("OTHER", str(raw), str(unit)), set()).add(zone)
    for source in results:
        identity = source.identity
        key = ((identity["stock_kind"], identity["identity_key"], str(identity["unit_id"])) if identity else
               ("OTHER", str(source.line.raw_material_id), str(source.line.unit_id)))
        source.weight_zones = weighted.get(key, set())
    return results

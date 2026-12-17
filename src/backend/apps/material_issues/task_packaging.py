"""按整单实物归集包材领用，库存仍按原流水与库区出入账。"""
from collections import defaultdict
from dataclasses import dataclass
from decimal import Decimal
from hashlib import sha256

from rest_framework.exceptions import ValidationError

from apps.inventory.hardware_receipts import PIECE_UNITS
from apps.procurement.packaging_issue_requirements import task_packaging_requirements
from .catalog_requirements import catalog_issue_line_values
from .models import MaterialIssue, MaterialIssueLine, OrderMaterialRequirement
from .return_limits import with_returned_quantity


WHOLE_UNITS = PIECE_UNITS | {"根", "套", "箱", "张"}


def _requirement(spec, task_id):
    return OrderMaterialRequirement(id=spec["id"], production_task_id=task_id, measurement_kind="PACKAGING",
        section_code="PACKAGING", line_type="RAW", raw_material=spec["raw_material"], unit=spec["unit"],
        material_catalog_id=(spec["selected"] or {}).get("catalog_id"), material_selection_snapshot=spec["selected"] or {},
        conversion_snapshot={**spec["snapshot"], "integer_required": spec["snapshot"]["quantity_unit_name"].upper() in WHOLE_UNITS},
        source_revision_hash=spec["revision"], required_quantity=spec["quantity"])


def _line_values(requirement):
    if requirement.material_catalog_id:
        return catalog_issue_line_values(requirement)
    raw = requirement.raw_material
    return dict(line_type="RAW", requirement=requirement, raw_material=raw, unit=requirement.unit,
        material_number_snapshot="", material_name_snapshot=raw.material_name,
        specification_snapshot=raw.specification, color_snapshot=raw.color_snapshot, unit_snapshot=requirement.unit.unit_name,
        conversion_snapshot={**requirement.conversion_snapshot, "source_revision_hash": requirement.source_revision_hash})


def _revision(specs):
    return sha256("".join(sorted(s["revision"] for s in specs)).encode()).hexdigest()


@dataclass
class PackagingUsage:
    issued: Decimal = Decimal(0)
    pending: Decimal = Decimal(0)
    outsourced: Decimal = Decimal(0)

    @property
    def occupied(self):
        return self.issued + self.pending + self.outsourced


def task_usage(task_id, exclude_issue_id=None):
    from .public_issue_services import _pool
    usage = defaultdict(PackagingUsage)
    lines = MaterialIssueLine.objects.filter(issue__production_task_id=task_id, section_code_snapshot="PACKAGING",
        issue__status__in=["PENDING_REVIEW", "ISSUED"]).select_related("issue")
    for line in with_returned_quantity(lines):
        if line.issue.status == "ISSUED":
            usage[_pool(line)].issued += line.issued_quantity - line.returned_issue_quantity
        elif line.issue_id != exclude_issue_id:
            usage[_pool(line)].pending += line.requested_quantity
    for req in OrderMaterialRequirement.objects.filter(production_task_id=task_id, section_code="PACKAGING",
            outsourcing_issued_quantity__gt=0):
        identity = req.conversion_snapshot.get("public_identity") or {}
        key = (identity["stock_kind"], identity["identity_key"], str(req.unit_id)) if identity else ("OTHER", str(req.raw_material_id), str(req.unit_id))
        usage[key].outsourced += req.outsourcing_issued_quantity
    return usage


def packaging_rows(task, workshop, current_issue=None):
    from .public_issue_services import _pool, public_issue_quantity_context, public_line_quantities
    from apps.inventory.public_stock_mode import public_issues_enabled
    specs, blockers = task_packaging_requirements(task.pk)
    issue = current_issue or MaterialIssue(production_task=task, workshop=workshop, issue_scope="TASK_PACKAGING",
                          stock_mode="PUBLIC_V2" if public_issues_enabled() else "LEGACY")
    visible = specs
    if issue.stock_mode == "LEGACY" and any(s["selected"] for s in specs):
        visible = [s for s in specs if not s["selected"]]
        blockers.append({"code": "PUBLIC_STOCK_FLOW_DISABLED", "section_code": "PACKAGING",
                         "detail": "目录包材须使用已启用的公共库存领料入口。"})
    lines = [MaterialIssueLine(issue=issue, requested_quantity=1, section_code_snapshot="PACKAGING",
                               **_line_values(_requirement(spec, task.pk))) for spec in visible]
    ctx = public_issue_quantity_context(issue, lines=lines, exclude_issue_id=current_issue.pk if current_issue else None)
    zones = defaultdict(list)
    raw_ids = [line.raw_material_id for line in lines if line.raw_material_id]
    if raw_ids:
        from apps.inventory.models import MaterialStockBalance
        balances = MaterialStockBalance.objects.filter(raw_material_id__in=raw_ids, quality="AVAILABLE", measurement_kind="OTHER",
            quantity__gt=0, zone__status="ACTIVE", zone__warehouse__status="ACTIVE", zone__warehouse__warehouse_type="MATERIAL")
        for raw, unit, warehouse, zone in balances.order_by("zone_id").values_list(
                "raw_material_id", "unit_id", "zone__warehouse__warehouse_name", "zone__zone_name"):
            zones[("OTHER", str(raw), str(unit))].append(f"{warehouse} / {zone}")
    for pool, balances in ctx["balances"].items():
        zones[pool] = [f"{b.zone.warehouse.warehouse_name} / {b.zone.zone_name}" for b in balances if b.quantity > 0]
    rows = []
    for line in lines:
        rows.append({"requirement_id": str(line.requirement_id), "line_type": "RAW", "section_code": "PACKAGING",
            "stock_item_id": str(line.requirement_id), "stock_mode": issue.stock_mode,
            "material_catalog_id": str(line.material_catalog_id) if line.material_catalog_id else None,
            "material_selection_snapshot": line.material_selection_snapshot, "material_name": line.material_name_snapshot,
            "material_number": line.material_number_snapshot, "specification": line.specification_snapshot,
            "color": line.color_snapshot, "unit": line.unit_snapshot, "part_names": [line.material_name_snapshot],
            "conversion_snapshot": line.conversion_snapshot, "bom_attributes": line.conversion_snapshot["bom_attributes"],
            "batch_candidates": [], "validation_errors": [],
            "warehouse_zones": zones[_pool(line)],
            **public_line_quantities(line, context=ctx)})
    return {"stock_mode": issue.stock_mode, "items": rows, "source_revision_hash": _revision(specs), "blockers": blockers}


def replace_packaging_lines(issue, inputs):
    from .public_issue_services import validate_public_issue
    specs, blockers = task_packaging_requirements(issue.production_task_id, lock=True)
    requested = {item["requirement_id"] for item in inputs}
    selected = [s for s in specs if s["id"] in requested]
    if len(selected) != len(inputs):
        raise ValidationError({"lines": "包材需求有缺失、重复或来源待确认，请重新读取。", "blockers": blockers})
    if issue.stock_mode == "LEGACY" and any(s["selected"] for s in selected):
        raise ValidationError({"lines": "目录包材须使用已启用的公共库存领料入口。"})
    reqs = {}
    for spec in selected:
        req = _requirement(spec, issue.production_task_id)
        reqs[req.pk], _ = OrderMaterialRequirement.objects.update_or_create(pk=req.pk, defaults={
            field: getattr(req, field) for field in ("production_task_id", "measurement_kind", "line_type", "section_code",
                "raw_material_id", "unit_id", "material_catalog_id", "material_selection_snapshot", "conversion_snapshot",
                "required_quantity", "source_revision_hash")})
    rows = []
    for index, item in enumerate(inputs, 1):
        if item.get("source_kind", "STOCK") != "STOCK" or item.get("batch_allocations"):
            raise ValidationError({"lines": "包材按实物对应的可用库存出库。"})
        req = reqs[item["requirement_id"]]
        qty = item["requested_quantity"]
        if req.conversion_snapshot["integer_required"] and qty != qty.to_integral_value():
            raise ValidationError({"lines": "该包材的领用数量须为整数。"})
        rows.append(MaterialIssueLine(issue=issue, line_number=index, section_code_snapshot="PACKAGING",
                                     requested_quantity=qty, **_line_values(req)))
    MaterialIssueLine.objects.bulk_create(rows)
    issue.source_revision_hash = _revision(selected)
    issue.save(update_fields=["source_revision_hash", "updated_at"])
    validate_public_issue(issue)


def verify_packaging_sources(issue, *, lock):
    from .services import MaterialIssueConflict
    specs, _ = task_packaging_requirements(issue.production_task_id, lock=lock)
    selected = {s["id"]: s for s in specs}
    source = []
    for line in issue.lines.all():
        spec = selected.get(line.requirement_id)
        if not spec or spec["revision"] != line.conversion_snapshot.get("source_revision_hash"):
            raise MaterialIssueConflict("包材需求已调整，请刷新领料明细。", code="SOURCE_CHANGED")
        source.append(spec)
    # 候选页保留其他来源的提示；所选规格只使用已核实的来源数量。
    return [], _revision(source)


def validate_product_packaging_quota(issue, lines):
    """历史产品申请继续消耗整单同规格余额。"""
    from .public_issue_services import _pool
    packaging = [line for line in lines if line.section_code_snapshot == "PACKAGING"]
    if not packaging:
        return
    specs, _ = task_packaging_requirements(issue.production_task_id)
    totals = {}
    for spec in specs:
        req = _requirement(spec, issue.production_task_id)
        totals[_pool(MaterialIssueLine(**_line_values(req)))] = spec["quantity"]
    usage = task_usage(issue.production_task_id, issue.pk)
    requested = defaultdict(Decimal)
    for line in packaging:
        pool = _pool(line)
        requested[pool] += line.requested_quantity
        if requested[pool] + usage[pool].occupied > totals.get(pool, Decimal(0)):
            raise ValidationError({"lines": "该产品的包材申请超过整单剩余额度，已扣除实际净领用及其他待审占用。"})

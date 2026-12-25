"""一行 BOM 用料采购能不能用。确认 BOM 和采购页共用这一个检查，两边不会各说各话。"""
from dataclasses import dataclass

from rest_framework.exceptions import ValidationError

from apps.boms.models import BomSectionType, BomStatus
from apps.core.api.exceptions import Conflict
from apps.products.material_identity import resolve_bom_line_raw_material

from .models import PurchaseQuantityParseStatus
from .multi_bom_sources import purchase_merge_key
from .purchase_scope import is_packaging_bom_line
from .services import _hardware_weight_data, _is_purchasable_bom_section, _source_line


@dataclass
class CheckedLine:
    bom: object
    product: object
    line: object
    snapshot: dict | None = None
    key: tuple | None = None
    problem: str = ""

    @property
    def component(self):
        return str(self.line.component_identity)

    @property
    def name(self):
        selected = self.line.material_selection_snapshot or {}
        return selected.get("name") or self.line.part_name or self.line.raw_material or "未命名物料"

    @property
    def message(self):
        return f"{self.line.section.title}第 {self.line.line_number} 行「{self.name}」：{self.problem}"


def _quantity_problem(section, line, bom, source):
    missing = source["quantity_parse_status"] == PurchaseQuantityParseStatus.MISSING
    field = source["source_quantity_field"]
    if field == "hardware_weight_kg":
        weight = _hardware_weight_data(line, bom)
        if weight.get("weight_source"):
            return "按公斤买，采购重量没填或填得不对"
        if (weight["piece_status"] == PurchaseQuantityParseStatus.READY
                and weight["unit_status"] != PurchaseQuantityParseStatus.READY):
            return "按公斤买，还缺单个材料重量（kg）"
        return "按公斤买，用量没填或填得不对"
    if section.section_type == BomSectionType.PROFILE:
        if (line.raw_values or {}).get("workbook_pipe_allocation_pending"):
            return "管材还没分配根数"
        return "管材数据不全，要有切割长度、支数、整根长度和每根重量"
    if field == "units_per_box":
        return "没填多少成品用一份" if missing else "多少成品用一份填得不对"
    if section.title.strip() == "面料类" and line.unit != "米":
        return "面料要按米填用量"
    return "没填用量" if missing else "用量读不出来，请填数字"


ISSUE_TEXT = {
    "SOURCE_ID_MISSING": "这一行来源不完整，请重新保存 BOM",
    "SUGGESTED_QUANTITY_MISSING": "没填用量",
    "SUGGESTED_QUANTITY_UNRESOLVED": "用量读不出来，请填数字",
    "UNIT_MISSING": "没填单位",
    "UNIT_MISMATCH": "单位和物料档案的单位不一致",
    "MATERIAL_SNAPSHOT_INVALID": "物料信息不完整，请重新选一次物料",
    "MATERIAL_IDENTITY_MISSING": "没有关联到物料，请重新选一次物料",
    "PIPE_PARAMETERS_MISSING": "管材数据不全，要有整根长度",
    "PIPE_WEIGHT_MISSING": "管材缺每根重量",
}


def check_purchase_line(bom, section, line, product, cache):
    from .group_services import bom_group_line_snapshot, source_issues

    checked = CheckedLine(bom, product, line)
    if not line.material_catalog_id and resolve_bom_line_raw_material(line, cache=cache)[0] is None:
        checked.problem = ISSUE_TEXT["MATERIAL_IDENTITY_MISSING"]
        return checked
    try:
        source = _source_line(bom, section, line, product)
        if source["quantity_parse_status"] != PurchaseQuantityParseStatus.READY:
            checked.problem = _quantity_problem(section, line, bom, source)
            return checked
        snapshot = bom_group_line_snapshot(source)
        issues = source_issues(snapshot)
        if issues:
            checked.problem = ISSUE_TEXT.get(issues[0], "这一行资料不完整，请核对后重新保存")
            return checked
        checked.key = purchase_merge_key(snapshot)
        checked.snapshot = snapshot
    except (ValidationError, Conflict):
        checked.problem = (ISSUE_TEXT["PIPE_PARAMETERS_MISSING"] if section.section_type == BomSectionType.PROFILE
                           else ISSUE_TEXT["MATERIAL_SNAPSHOT_INVALID"])
    return checked


def unusable_purchase_lines(boms):
    """已确认、仍在用的 BOM 里采购用不了的行。只读，不改 BOM 状态。"""
    found = {}
    for bom in boms.filter(status=BomStatus.VERIFIED, archived_at__isnull=True).select_related("product_line", "production_task").prefetch_related("sections__lines"):
        problems = [line for line in check_bom_purchase_lines(bom, bom.product_line, packaging=None) if line.problem]
        if problems:
            found[bom] = problems
    return found


def check_bom_purchase_lines(bom, product, *, packaging=False):
    """逐行检查要采购的用料；裁剪明细和标了不采购的行不算。packaging 为 None 时两类都查。"""
    cache = {}
    return [
        check_purchase_line(bom, section, line, product, cache)
        for section in bom.sections.all() if _is_purchasable_bom_section(section)
        for line in section.lines.all()
        if line.purchase_required and (packaging is None or is_packaging_bom_line(line) == packaging)
    ]

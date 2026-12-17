"""将 P1 的制造行和单独的整批采购转换成 ERP 草稿，保留原格及关联。"""
from collections import defaultdict
from dataclasses import dataclass
from decimal import Decimal

from django.db.models import CharField
from rest_framework.exceptions import ValidationError

from apps.core.api.concurrency import etag_for_instance
from apps.core.api.exceptions import Conflict

from ..catalog_selection import SECTION_CATEGORIES, apply_catalog_selection
from ..component_parts import validate_component_parts
from ..import_quantity_policy import unit_evidence, unit_only
from ..material_flow_bom import apply_line_quantities, inherit_cutting_fabric_attributes, validate_fabric_links
from ..models import Bom, BomCreationMethod, BomLine, BomSection, BomSectionType, BomStatus
from .checks import FAIL, PASS, number
from .quantities import text


def invalid(row, message):
    raise ValidationError({"rows": f"{row['sheet']} {row['cell']}，{message}"})


def validate_rows(data, plan, checks, products, catalogs):
    for row in data["rows"]:
        if not row["name"]:
            invalid(row, "请填写候选品名。")
        if row["pending_new"]:
            continue
        key = row.get("material_catalog_id")
        if not key:
            invalid(row, "纯文本品名不能保存，请选中目录 ID 或明确标记待新建。")
        if key not in catalogs or catalogs[key].name != row["name"]:
            invalid(row, "品名与所选的有效目录不一致。")
        if not row.get("material_selection"):
            invalid(row, "请选择该品名的单位和属性。")
    for p in data["products"]:
        live = products[p["id"]]
        if p["quantity"] != live.quantity:
            raise ValidationError({"products": "计划数量和任务产品行不一致。"})
        if (("material" in p and p["material"] != live.material_snapshot.strip())
                or ("product_catalog_id" in p and p["product_catalog_id"] !=
                    (str(live.product_catalog_id) if live.product_catalog_id else None))):
            raise ValidationError({"products": "计划与任务的成品材质或档案不一致，草稿不能修改产品资料。"})
    # 未知单重可随待新建品名一并留给经办人。归属、采购量、余量等未决时不能无声丢行。
    blockers = [q["message"] for q in plan["questions"]
                if not (q["code"] == "WEIGHT_KIND" and data["rows"][q["source_index"]]["pending_new"])]
    if blockers:
        raise ValidationError({"questions": blockers})
    for item in checks["items"]:
        if item["status"] != FAIL or item["source_index"] is None:
            continue
        row = data["rows"][item["source_index"]]
        if item["rule"] == "R20" and row["pending_new"]:
            continue
        invalid(row, f"{item['rule']} {item['reason']}。")


def purchase_allocations(plan):
    """整批数量只入一个采购格。原管按各款基础量计，已给定的剩余根数归最后用管款。"""
    assigned = {}
    for purchase in plan["purchases"]:
        scope = purchase["product_quantities"]
        if "bar_count" not in purchase:
            owner = next(iter(scope))
            for i in purchase["source_indices"]:
                for pid in scope:
                    assigned[i, pid] = {"owner": owner, "purchase": purchase,
                                        "required": i == purchase["source_indices"][0] and pid == owner}
            continue
        bases = purchase["base_bars_by_product"]
        if not bases or set(bases) != set(scope) or len(purchase["source_indices"]) != 1:
            invalid(purchase, "原管采购格缺少逐款基础根数或对应多个切割部位，请核对分配。")
        extra = purchase["bar_count"] - sum(bases.values())
        if extra < 0:
            invalid(purchase, "采购支数少于逐款所需根数，请核对供料方式。")
        for pid in scope:
            assigned[purchase["source_indices"][0], pid] = {
                "purchase": purchase, "required": True, "extra": extra if pid == next(reversed(scope)) else 0,
            }
    return assigned


def section_type(title):
    if title == "管材类":
        return BomSectionType.PROFILE
    if title in ("面料类", "辅料类", "裁剪明细"):
        return BomSectionType.FABRIC
    return BomSectionType.ACCESSORY


def make_line(row, usage, section, ordinal, allocation, product_quantity):
    purchase = allocation.get("purchase", {})
    # 单耗行不分配整批采购格，属于哪款就由哪款自行计算需求。
    single = unit_only(row)
    required = usage["purchase_required"] if single else allocation.get("required", False)
    buy = purchase.get("purchase_total") if required else None
    per = purchase.get("purchase_per_unit") if required else usage.get("purchase_per_unit")
    if not single and not required and row["quantity"]["purchase_total"] == 0:
        buy = "0"
    origin = {"sheet": row["sheet"], "cell": row["cell"], "source_index": usage["source_index"],
              "source_text": row["source_text"], "unit": row["unit"], "supply": row["supply"],
              "item_key": row["item_key"], "links": row.get("links", {}),
              "material": row["material"], "specification": row["specification"],
              "width": row["width"], "color": row["color"], "finish": row["finish"],
              "quantity": {"per_unit": usage["per_unit"]} if single else {k: text(v) for k, v in row["quantity"].items()},
              "conversions": usage["conversions"],
              "purchase_cell": row.get("purchase_cell"), "purchase_owner": allocation.get("owner"),
              "purchase_formula": purchase.get("formula"),
              "batch_usage": usage["batch_usage"], "pending_new": row["pending_new"]}
    raw = {"import_plan": origin, "purchase_required": required, "workbook_source_title": row["category"],
           "fabric_width": row["width"], "fabric_color_name": row["color"], "fabric_finish": row["finish"],
           "tube_coating_color": row.get("tube_coating_color", "")}
    if "source_catalog" in row:
        origin["source_catalog"] = row["source_catalog"]
    if "cut_basis" in usage:
        origin.update({k: usage[k] for k in ("cut_cell", "cut_basis", "parts_per_product", "pieces_per_part")})
    if "bar_comparison" in purchase:
        origin["bar_comparison"] = purchase["bar_comparison"]
    if usage.get("usage_basis"):
        origin["usage_basis"] = usage["usage_basis"]
    if row["pending_new"]:
        raw.update(import_material_matching_deferred=True, workbook_catalog_issue="待核选档，请经办人在草稿选定已有档案。")
        color_field = {"五金件": "hardware_color", "塑料件类": "plastic_color", "包材类": "packaging_color",
                       "辅料类": "accessory_color", "裁剪明细": "cutting_color"}.get(section.title)
        if color_field:
            raw[color_field] = row["color"]
    line = BomLine(section=section, line_number=ordinal, source_row_number=row["source_row"],
                   category=section.title, part_name=row["name"], material=row["material"],
                   specification=row["specification"], notes=row["remark"], raw_values=raw,
                   component_kind="" if row["role"] == "MATERIAL" else row["role"], unit=usage["unit"],
                   unit_consumption=usage["per_unit"] or "", total_consumption=usage["net_total"] or "",
                   source_order_quantity=str(usage["order_quantity"]), purchase_consumption=per or "",
                   total_purchase_quantity=buy or "")
    if section.section_type == BomSectionType.ACCESSORY:
        line.budget_quantity = line.total_purchase_quantity
    if single:
        raw["workbook_quantity"] = unit_evidence(usage["unit"], line.unit_consumption, usage["order_quantity"], product_quantity)
        if usage.get("units_per_box"):
            raw["units_per_box"] = str(usage["units_per_box"])
    elif not line.component_kind and section.section_type != BomSectionType.PROFILE:
        raw["workbook_quantity"] = {k: getattr(line, k) for k in (
            "unit", "unit_consumption", "total_consumption", "purchase_consumption", "total_purchase_quantity",
            "source_order_quantity", "budget_quantity",
        )}
        if usage.get("usage_basis"):
            raw["workbook_quantity"]["usage_basis"] = usage["usage_basis"]
    if usage.get("hardware_weight"):
        weight = usage["hardware_weight"]
        snapshot = weight["calculation_snapshot"]
        line.weight_grams = weight["unit_weight_g"]
        raw.update(hardware_weight_mode="AUTO", hardware_weight_snapshot=snapshot, hardware_weight_input=snapshot["input"],
                   unit_material_weight_kg=weight["unit_material_weight_kg"])
    return line


def prepare_pipe(line, row, usage, allocation, order_quantity, measured):
    pipe = row.get("pipe", {})
    purchase = allocation.get("purchase", {})
    if usage["order_quantity"] != order_quantity:
        invalid(row, "本款只有部分件数用管，请先核对原管采购分配。")
    if not pipe.get("cutting_length_mm") or not pipe.get("pieces_per_bar") or not number(usage["per_unit"]):
        invalid(row, "原管缺少切长、每根切割数或每件用量。")
    line.length_value = str(pipe["cutting_length_mm"])
    line.hardness = pipe.get("hardness", "")
    line.source_formulas = pipe["source_formulas"]
    raw = line.raw_values
    raw.update(tube_cut_piece_count=str(pipe["pieces_per_bar"]), purchase_allowance_mode="MANUAL",
               purchase_allowance_rule="CUSTOM", purchase_allowance_custom_bar_count=allocation.get("extra", 0))
    length = purchase.get("raw_bar_length_m") or text(pipe.get("source_raw_bar_length_m"))
    if length:
        raw["source_raw_bar_length_m"] = length
    apply_line_quantities(line, order_quantity, recalculate_pipe=True, recalculate_tube_metrics=True)
    raw = line.raw_values
    if purchase:
        expected = purchase["base_bars_by_product"][usage["product_id"]] + allocation["extra"]
        if line.suggested_bar_count != expected or number(line.total_purchase_quantity) != expected * Decimal(length):
            invalid(row, "ERP 切割结果与计划的逐款根数或采购米数不一致。")
    else:
        # 外供仍保留成套切割参数供制造使用；采购端按 purchase_required 跳过。
        line.total_purchase_quantity = line.branch_count = ""
    for part, field in (("cut", "purchase_unit_weight_kg"), ("bar", "long_material_unit_weight_kg")):
        evidence = row.get("tube_weights", {}).get(part, {})
        weight = evidence.get("unit_weight_kg")
        if evidence:
            raw["import_plan"][part] = {**evidence, "unit_weight_kg": text(weight)}
        if weight is not None and number(raw.get(field)) != weight:
            if (usage["source_index"], f"tube_weights.{part}.unit_weight_kg") not in measured:
                invalid(row, "管材单重与公式不同，缺少同一对象的有效实测依据。")
            if not raw.get("coating_unit_area_sqm"):
                invalid(row, "该实测重量缺少可同时保存的管材面积，请经办人核对。")
            raw.update(tube_metrics_manual=True, **{field: text(weight)})
    if raw.get("tube_metrics_manual"):
        from ..tube_metrics import apply_tube_metrics
        apply_tube_metrics(line, recalculate_total=True)


def component_links(line, row, usage, index, order_quantity):
    if usage["order_quantity"] != order_quantity:
        invalid(row, "部分订单的部位或裁片用量暂不能按整款保存。")
    links = row.get("links", {})
    for field, name, role in (("fabric_source_row", "fabric_source_line", "MATERIAL"),
                              ("parent_part_row", "parent_part", "SEWN_PART")):
        if links.get(field):
            matches = index[row["sheet"], links[field], role]
            if len(matches) != 1:
                invalid(row, "关联目标须在本款同一工作表中唯一。")
            setattr(line, name, matches[0])
    per = number(usage["per_unit"])
    if per is None or per <= 0 or per != per.to_integral_value():
        invalid(row, "部位或裁片须有明确的每件正整数用量。")
    if line.component_kind == "SEWN_PART":
        line.parts_per_product = int(per)
    else:
        parent = line.parent_part
        if not parent or not parent.parts_per_product or int(per) % parent.parts_per_product:
            invalid(row, "每件裁片数和所属部位数不能确定整数配比。")
        line.pieces_per_part = int(per) // parent.parts_per_product
        inherit_cutting_fabric_attributes(line)
    apply_line_quantities(line, order_quantity)


@dataclass
class PreparedDraft:
    product_id: str
    header: dict
    sections: list
    lines: list
    product: object

    def persist(self, bom):
        for section in self.sections:
            section.bom = bom
        BomSection.objects.bulk_create(self.sections)
        BomLine.objects.bulk_create(self.lines)


def prepare_drafts(request, data, plan, checks, products, catalogs):
    validate_rows(data, plan, checks, products, catalogs)
    allocations = purchase_allocations(plan)
    measured = {(item["source_index"], item["field"]) for item in checks["items"]
                if item["rule"] == "R13" and item["status"] == PASS}
    usages = defaultdict(list)
    for usage in plan["lines"]:
        usages[usage["product_id"]].append(usage)
    drafts, versions = [], {}
    for p in data["products"]:
        pid = p["id"]
        sections, lines, rows = {}, [], []
        index, counts = defaultdict(list), defaultdict(int)
        for usage in usages[pid]:
            i = usage["source_index"]
            row = data["rows"][i]
            title = row["category"] if row["role"] == "MATERIAL" else "裁剪明细"
            if title not in SECTION_CATEGORIES or (title == "裁剪明细" and row["role"] == "MATERIAL"):
                invalid(row, "请指定 ERP 用料分区和部位、裁片角色。")
            if title not in sections:
                sections[title] = BomSection(title=title, section_type=section_type(title), line_number=len(sections) + 1)
            counts[title] += 1
            allocation = allocations.get((i, pid), {})
            line = make_line(row, usage, sections[title], counts[title], allocation, p["quantity"])
            if not row["pending_new"]:
                catalog = catalogs[row["material_catalog_id"]]
                selection = {"catalog_version": catalog.updated_at.isoformat(), **row["material_selection"]}
                apply_catalog_selection(line, {**row, "material_selection": selection}, old=None, request=request,
                                        persist=False, versions=versions, allow_public_creation=False,
                                        require_tube_length=False, require_catalog_options=True, require_fabric_meter=True)
            if title == "管材类":
                prepare_pipe(line, row, usage, allocation, p["quantity"], measured)
            elif not line.component_kind:
                apply_line_quantities(line, p["quantity"])
            index[row["sheet"], row["source_row"], row["role"]].append(line)
            lines.append(line)
            rows.append((line, row, usage))
        for line, row, usage in sorted(rows, key=lambda entry: entry[0].component_kind == "CUT_PIECE"):
            if line.component_kind:
                component_links(line, row, usage, index, p["quantity"])
            if number(line.total_consumption) != number(usage["net_total"]):
                invalid(row, "ERP 计算后的制造总量与计划不一致。")
            for field in BomLine._meta.fields:
                if isinstance(field, CharField) and field.max_length and len(getattr(line, field.attname) or "") > field.max_length:
                    invalid(row, f"{field.name} 超过 ERP 字段长度。")
        validate_component_parts(lines)
        validate_fabric_links(lines)
        sheets = list(dict.fromkeys(row["sheet"] for _, row, _ in rows))
        pending = sum(row["pending_new"] for _, row, _ in rows)
        header = {"source_quantity": p["quantity"], "sheet_name": sheets[0] if len(sheets) == 1 else "",
                  "original_name": "", "section_count": len(sections), "line_count": len(lines),
                  "metadata": {"import_plan_version": 1, "sheets": sheets, "pending_new_count": pending,
                               "check_exit_code": checks["exit_code"]}, "calculation_summary": {}}
        drafts.append(PreparedDraft(pid, header, list(sections.values()), lines, products[pid]))
    return drafts


def readback(task, saved):
    """使用全新的查询结果，按行 UUID 比对，包含空值、零、选料快照和裁片外键。"""
    actual = {b.pk: b for b in Bom.objects.filter(production_task=task, pk__in=saved)
              .prefetch_related("sections__lines")}
    differences, results = [], []
    checked = 0
    for pk, draft in saved.items():
        bom = actual.get(pk)
        point = {"product_id": draft.product_id}
        if bom is None:
            differences.append({**point, "field": "bom"})
            continue
        header = {"product_line_id": draft.product.pk, "order_quantity": draft.header["source_quantity"],
                  "source_quantity": draft.header["source_quantity"], "material_snapshot": draft.product.material_snapshot,
                  "source_sheet_name": draft.header["sheet_name"],
                  "product_catalog_id": draft.product.product_catalog_id, "status": BomStatus.PENDING_CONFIRMATION,
                  "creation_method": BomCreationMethod.IMPORT, "product_information_confirmed_at": None,
                  "product_information_confirmed_by_employee_id": None, "confirmed_at": None,
                  "confirmed_by_employee_id": None, "line_count": len(draft.lines), "section_count": len(draft.sections)}
        for field, expected in header.items():
            if getattr(bom, field) != expected:
                differences.append({**point, "field": field})
        if any(bom.source_metadata.get(k) != v for k, v in draft.header["metadata"].items()):
            differences.append({**point, "field": "source_metadata"})
        stored = {s.pk: s for s in bom.sections.all()}
        for section in draft.sections:
            found = stored.get(section.pk)
            if not found or any(getattr(found, k) != getattr(section, k) for k in ("line_number", "title", "section_type")):
                differences.append({**point, "field": "section", "section": section.title})
        persisted = {line.pk: line for s in stored.values() for line in s.lines.all()}
        if len(stored) != len(draft.sections) or len(persisted) != len(draft.lines):
            differences.append({**point, "field": "actual_counts"})
        for line in draft.lines:
            origin = line.raw_values["import_plan"]
            location = {**point, **{k: origin[k] for k in ("sheet", "cell", "source_index")}}
            found = persisted.get(line.pk)
            if found is None:
                differences.append({**location, "field": "line"})
                continue
            checked += 1
            # Python 字典比较把 0 当成 False，ERP 只有布尔 false 才会关闭采购。
            if line.purchase_required != found.purchase_required:
                differences.append({**location, "field": "purchase_required",
                                    "expected": line.purchase_required, "actual": found.purchase_required})
            for field in BomLine._meta.concrete_fields:
                if field.name in {"created_at", "updated_at"}:
                    continue
                value = field.to_python(getattr(line, field.attname))
                observed = getattr(found, field.attname)
                if value != observed:
                    change = {**location, "field": field.attname}
                    if not isinstance(value, dict):
                        change.update(expected=str(value), actual=str(observed))
                    differences.append(change)
        results.append({"id": str(pk), "product_id": draft.product_id, "bom_number": bom.bom_number,
                        "version_number": bom.version_number, "status": bom.status, "etag": etag_for_instance(bom),
                        "product_confirmed": bom.product_information_confirmed_at is not None,
                        "line_count": len(persisted), "pending_new_count": draft.header["metadata"]["pending_new_count"]})
    diff = {"matched": not differences, "checked_boms": len(actual), "checked_lines": checked,
            "differences": differences}
    if differences:
        error = Conflict("草稿回读与计划不一致，本次所有款色已回滚。")
        error.error_meta = {"readback_diff": diff}
        raise error
    return results, diff

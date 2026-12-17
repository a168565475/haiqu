"""从已核实的色块归属展开款式。制造逐款算，整单采购原格只认一次。"""
from copy import deepcopy
from decimal import Decimal, ROUND_CEILING, localcontext
from types import SimpleNamespace

from .import_quantity_policy import PER_UNIT_SECTIONS, apply_workbook_policy, carton, original_text
from .material_flow_calculations import MaterialFlowValueError, packaging_quantity, pipe_plan
from .purchase_usage import non_purchase


def _text(number):
    return format(Decimal(number).normalize(), "f")


def _issue(line, message):
    line["raw_values"].setdefault("import_review_reasons", []).append(message)


def _purchase_cell(line):
    keys = line["raw_values"].get("workbook_quantity_cells", {})
    return keys.get("total_purchase_quantity") or keys.get("budget_quantity")


def _owners(sections):
    # 同一合并格可能同时生成来源面料、裁片和未定分类行。保留所有明细，采购优先归来源面料。
    owners = {}
    for section in sections:
        for line in section["lines"]:
            ref = _purchase_cell(line)
            if ref and not line.get("component_kind"):
                if ref not in owners or (owners[ref]["category"] == "待核分类" and section["title"] != "待核分类"):
                    owners[ref] = line
    return owners


def _pipes(source, lines, products):
    """各款基础根数向上取整；原表已经包含的余量只能在最后使用款补差。"""
    raw = source["raw_values"]
    cuts = raw.get("tube_cut_piece_count")
    count = source.get("branch_count") or raw.get("workbook_pipe_fixed_quantity", {}).get("source_bar_count")
    rate = source["unit_consumption"]
    inputs = dict(cutting_length_mm=source["length_value"], pieces_per_product=rate, pieces_per_bar=cuts,
                  source_raw_bar_length_m=raw.get("source_raw_bar_length_m"))
    try:
        base = {pid: pipe_plan(**inputs, order_quantity=products[pid].quantity) for pid in lines}
    except MaterialFlowValueError as exc:
        for pid, line in lines.items():
            message = f"管材切割参数待核：{exc}。请核对各款支数及整单分配。"
            line["raw_values"]["workbook_pipe_allocation_pending"] = message
            line["raw_values"]["workbook_pipe_fixed_quantity"] = {
                "source_bar_count": count or "", "demand_pieces": source.get("total_consumption") or "",
                "pieces_per_bar": cuts or "",
            }
            line.update(branch_count="", total_purchase_quantity="",
                        total_consumption=_text(Decimal(rate) * products[pid].quantity) if rate else "")
            _issue(line, message)
        return "待核"
    bars = sum(item["suggested_bar_count"] for item in base.values())
    length = Decimal(next(iter(base.values()))["raw_bar_length_m"])
    expected = int(Decimal(count).to_integral_value(rounding=ROUND_CEILING)) if count else None
    demand = sum(x["demand_pieces"] for x in base.values())
    shortage = expected is None or expected < bars or (
        source["total_consumption"] and Decimal(source["total_consumption"]) != demand)
    if shortage:
        origin = f"原表 {expected} 根 / {_text(length * expected)} 米" if expected is not None else "原表根数不明"
        message = f"{origin}，分款基础 {bars} 根 / {_text(length * bars)} 米，请核对整单用量、切割和采购分配。"
    for pid, line in lines.items():
        values = line["raw_values"]
        line["total_consumption"] = str(base[pid]["demand_pieces"])
        # 原件、原公式和整单支数不变。只给分款计算设置独立的基数、已分余量。
        if shortage:
            line.update(branch_count="", total_purchase_quantity="")
            values["workbook_pipe_fixed_quantity"] = {
                "source_bar_count": count or "", "demand_pieces": str(demand), "pieces_per_bar": cuts}
            values["workbook_pipe_allocation_pending"] = message
            _issue(line, message)
            continue
        extra = expected - bars if pid == next(reversed(lines)) else 0
        quantity = base[pid]["suggested_bar_count"] + extra
        values.update(purchase_allowance_mode="MANUAL", purchase_allowance_rule="CUSTOM",
                      purchase_allowance_custom_bar_count=extra,
                      workbook_pipe_fixed_quantity={"source_bar_count": str(quantity),
                                                    "demand_pieces": line["total_consumption"], "pieces_per_bar": cuts})
        line.update(branch_count=str(quantity), total_purchase_quantity=_text(length * quantity))
    return "待核" if shortage else f"{expected} 根 / {_text(length * expected)} 米"


def _unit_amount(line):
    if line["category"] == "包材类" and carton(line["part_name"], raw_values=line["raw_values"]):
        size = line["raw_values"].get("units_per_box")
        if size and line["source_order_quantity"] and line["unit_consumption"]:
            return str(packaging_quantity(units_per_box=size, order_quantity=line["source_order_quantity"]))
        return ""
    if line["unit_consumption"] and line["source_order_quantity"]:
        return _text(Decimal(line["unit_consumption"]) * Decimal(line["source_order_quantity"]))
    return ""


def _usage(line, count):
    if line.get("component_kind"):
        rate = line.get("parts_per_product") if line["component_kind"] == "SEWN_PART" else (
            line["raw_values"].get("workbook_pieces_per_product"))
        return str(rate or ""), str(int(rate) * count) if rate else ""
    rate = line["unit_consumption"]
    if line["category"] in PER_UNIT_SECTIONS:
        return rate, _unit_amount(line)
    return rate, line["total_consumption"] or _unit_amount(line)


def _preview(source, lines, products, common, purchase):
    first = next(iter(lines.values()))
    rate, _ = _usage(first, products[next(iter(lines))].quantity)
    amounts = {pid: _usage(line, products[pid].quantity)[1] for pid, line in lines.items()}
    unit = source["unit"]
    if source["category"] == "包材类" and carton(source["part_name"], raw_values=first["raw_values"]):
        unit = "箱"
    total = _text(sum(Decimal(v) for v in amounts.values())) if all(amounts.values()) else ""
    if all(r["raw_values"].get("purchase_required") is False for r in lines.values()):
        purchase = "不另采购"
    elif purchase is None:
        if source["category"] in PER_UNIT_SECTIONS:
            purchase = f"{total} {unit}" if total else "待核"
        else:
            buy = first["total_purchase_quantity"] or first["budget_quantity"]
            purchase = f"{buy} {unit}" if buy else "待核"
    reasons = dict.fromkeys(reason for line in lines.values()
                            for reason in line["raw_values"].get("import_review_reasons", []))
    return {"row": source["source_row_number"], "section": source["category"], "name": source["part_name"],
            "specification": source["specification"] or source["raw_material"], "unit": unit, "per_unit": rate,
            "total": total or source["total_consumption"], "purchase": purchase, "review": "；".join(reasons),
            **({"by_product": amounts} if common else {})}


def _split_line(source, section, line, product, owner, common, page_qty, duplicate):
    raw = line["raw_values"]
    pid = str(product.pk)
    order = source["source_order_quantity"]
    evidence = raw["color_allocation"] = {
        "product_id": pid, "purchase_cell": _purchase_cell(source), "shared": common,
        "original": {k: source[k] for k in ("source_order_quantity", "unit_consumption", "total_consumption",
                                               "purchase_consumption", "total_purchase_quantity", "budget_quantity",
                                               "branch_count", "inventory_quantity") if source.get(k)},
    }
    if line.get("component_kind"):
        return
    single = section["title"] in PER_UNIT_SECTIONS
    if not single and non_purchase(original_text(line)):
        raw["purchase_required"] = False
    if section["section_type"] == "PROFILE":
        return
    count = product.quantity
    partial = common and ((order and Decimal(order) != page_qty)
                          or "source_order_quantity" in raw.get("workbook_invalid_amounts", {}))
    if common:
        line["source_order_quantity"] = str(count)
        if pid != owner:
            line["inventory_quantity"] = ""
    # 共用面辅料先按整单核对单采购量和总量，随后再逐款展开制造量。
    policy_product = product
    if common and not single:
        line["source_order_quantity"] = str(page_qty)
        policy_product = SimpleNamespace(quantity=page_qty)
    apply_workbook_policy({"sections": [{**section, "lines": [line]}]}, policy_product)
    if partial:
        _issue(line, f"原表适用数量 {order or '不明'}，整单 {page_qty} 件，请核对具体适用款和件数，暂不分配采购。")
        line.update(source_order_quantity="", unit_consumption="", total_consumption="", budget_quantity="",
                    purchase_consumption="", total_purchase_quantity="")
        raw.pop("units_per_box", None)
        if "workbook_quantity" in raw:
            raw["workbook_quantity"].update(unit_consumption="", source_order_quantity="")
        evidence["scope_pending"] = True
        return
    if (not common and not single and not line["total_consumption"] and line["unit_consumption"]
            and order and "workbook_quantity" in raw and "total_consumption" not in raw["workbook_quantity"]):
        # 原表只有单耗和适用件数的行，也要与保存时的制造用量一致。
        line["total_consumption"] = _unit_amount(line)
    if common and not single:
        line["source_order_quantity"] = str(count)
        snapshot = raw.get("workbook_quantity", {})
        snapshot["source_order_quantity"] = str(count)
        if line["unit_consumption"]:
            line["total_consumption"] = _text(Decimal(line["unit_consumption"]) * count)
        elif source["total_consumption"]:
            # 塑粉等只有整单净量，缺少单耗时不得倒推每款消耗。
            _issue(line, f"原表只列整单总耗 {source['total_consumption']} {source['unit']}，请核对各款用量。")
            line["total_consumption"] = snapshot["total_consumption"] = ""
        evidence["purchase_owner"] = owner
    if duplicate or (common and not single and pid != owner):
        line.update(budget_quantity="", total_purchase_quantity="", purchase_consumption="")
        if "workbook_quantity" in raw:
            raw["workbook_quantity"]["total_purchase_quantity"] = ""
        raw["purchase_required"] = False
        if duplicate:
            _issue(line, f"与另一行共用原表 {_purchase_cell(source)}，本行不另采购，请核对用途。")


def expand_color_plans(plan, products, assignments):
    """按原表区块表头定位，分类后同名、同色、同数量的行不能串款。"""
    products = {str(p.pk): p for p in products}
    page_qty = sum(p.quantity for p in products.values())
    summary = plan["calculation_summary"]
    by_header = {s["source_header_row"]: s for s in summary["source_sections"]}
    titles = {s["source_title_row"] for s in by_header.values() if s["section_type"] == "FABRIC"}
    if set(assignments) != titles or set(assignments.values()) != set(products) or len(products) != len(titles):
        raise ValueError("请逐一核对所有色块和生产任务款色。")
    plans = {pid: {**plan, "sections": [], "source_quantity": product.quantity,
                   "metadata": deepcopy(plan["metadata"]), "calculation_summary": deepcopy(summary)}
             for pid, product in products.items()}
    blocks = {key: [] for key in assignments}
    common = []
    owners = _owners(plan["sections"])
    with localcontext() as ctx:
        ctx.prec = 64
        for section in plan["sections"]:
            sections = {}
            for source in section["lines"]:
                origin = by_header[source["raw_values"]["workbook_source_header_row"]]
                key = origin["source_title_row"] if origin["section_type"] == "FABRIC" else None
                ids = (assignments[key],) if key is not None else products
                lines = {pid: deepcopy(source) for pid in ids}
                duplicate = owners.get(_purchase_cell(source), source) is not source
                for pid, line in lines.items():
                    _split_line(source, section, line, products[pid], next(iter(ids)), key is None, page_qty, duplicate)
                    if pid not in sections:
                        sections[pid] = {**section, "lines": [], "line_count": 0, "headers": deepcopy(origin["headers"]),
                                         "source_title_row": origin["source_title_row"],
                                         "source_header_row": origin["source_header_row"]}
                        plans[pid]["sections"].append(sections[pid])
                    sections[pid]["lines"].append(line)
                    sections[pid]["line_count"] += 1
                purchase = _pipes(source, lines, products) if section["section_type"] == "PROFILE" else None
                target = common if key is None else blocks[key]
                target.append(_preview(source, lines, products, key is None, purchase))
    for draft in plans.values():
        draft["section_count"] = len(draft["sections"])
        draft["line_count"] = sum(s["line_count"] for s in draft["sections"])
        draft["calculation_summary"]["import_review"] = [
            {"row": line["source_row_number"], "name": line["part_name"], "reason": reason}
            for s in draft["sections"] for line in s["lines"]
            for reason in line["raw_values"].get("import_review_reasons", [])]
    for rows in [common, *blocks.values()]:
        rows.sort(key=lambda row: row["row"])
    return plans, blocks, common

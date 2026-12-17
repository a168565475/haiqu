"""同一裁片的每件成品片数与每个部位片数。只换算制造用量，不分摊原料。"""
from collections import defaultdict

from .quantities import applicable_products


def part_index(rows, products):
    """裁片可以先于部位出现，跨表或另一款同号行都不能作为父部位。"""
    parts = defaultdict(list)
    for row in rows:
        if row["role"] != "SEWN_PART":
            continue
        count = row["quantity"]["per_unit"]
        if row.get("target_unit", row["unit"]) != row["unit"]:
            count = None
        for pid in applicable_products(row, products):
            parts[pid, row["sheet"], row["source_row"]].append(count)
    return parts


def cut_usage(row, scope, parts, ask):
    """有原格口径的裁片先折算成每件成品总片数，未核清时保留空行。"""
    rates, totals, details = dict.fromkeys(scope), dict.fromkeys(scope), {}
    if row["unit"].strip().lower() not in {"片", "pcs", "pc"}:
        ask("CUT_BASIS", "请按片提供裁片量，原料米数应单独记在面料行。")
        return rates, totals, details
    parent = row.get("links", {}).get("parent_part_row")
    counts = {}
    for pid in scope:
        matches = parts.get((pid, row["sheet"], parent), []) if type(parent) is int else []
        count = matches[0] if len(matches) == 1 else None
        if not count or count != int(count):
            ask("CUT_BASIS", "请核实本款同表中唯一的所属部位和每件成品的部位个数。")
            return rates, totals, details
        counts[pid] = int(count)

    raw = row["quantity"]["per_unit"]
    if not raw or raw != int(raw):
        ask("CUT_BASIS", "请核实裁片原格的正整数片数和计量口径。")
        return rates, totals, details
    pieces = int(raw)
    basis = row.get("cut_basis", "UNKNOWN")
    uneven = any(pieces % count for count in counts.values())
    if basis == "UNKNOWN":
        if any(count > 1 for count in counts.values()):
            products = sum(scope.values())
            part_count = sum(counts[pid] * qty for pid, qty in scope.items())
            warning = "按每件无法整分到各部位，请明确每片所属部位。" if uneven else ""
            ask("CUT_BASIS", f"裁片量 {pieces} 片，按每件成品算 {products} 件共 {pieces * products} 片，"
                             f"按每个部位算 {part_count} 个部位共 {pieces * part_count} 片。"
                             f"{warning}请确认原格口径，不改原料采购量。")
            return rates, totals, details
        basis = "PER_PRODUCT"
    if basis == "PER_PRODUCT" and uneven:
        ask("CUT_BASIS", "每件裁片数不能整分到所属部位，请核实各部位的片数和归属。")
        return rates, totals, details

    for pid, count in counts.items():
        per = pieces * count if basis == "PER_PART" else pieces
        rates[pid], totals[pid] = per, per * scope[pid]
        part = per // count
        formula = (f"{part} 片/部位 × {count} 个部位/件 = {per} 片/件" if basis == "PER_PART"
                   else f"{per} 片/件 ÷ {count} 个部位/件 = {part} 片/部位")
        details[pid] = {"cut_cell": row.get("cut_cell"), "cut_basis": basis, "parts_per_product": count,
                        "pieces_per_part": part, "conversions": {"per_unit": formula}}
    total = row["quantity"]["net_total"]
    if total is not None and total != sum(totals.values()):
        ask("USAGE_CONFLICT", "原表裁片总耗与所选口径及适用数量不符，请核对原格。")
        totals = dict.fromkeys(scope)
    return rates, totals, details

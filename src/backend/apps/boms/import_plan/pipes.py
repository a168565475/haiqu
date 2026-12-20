"""一个采购范围只换算一次。已定根数优先，自动余量按同种原管的最后使用款列建议。"""
import re
from collections import defaultdict
from decimal import Decimal, ROUND_CEILING

from ..material_flow_calculations import (
    MaterialFlowValueError, decimal_quantity, default_pipe_purchase_allowance_rule,
    pipe_meters_text, pipe_plan, pipe_purchase_allowance_roots,
)
from ..pipe_purchase_identity import pipe_purchase_identity
from ..workbook_pipe_quantity import apply_workbook_pipe_inputs
from .quantities import text


def pipe_inputs(row):
    pipe = row["pipe"]
    cut, cuts = pipe.get("cutting_length_mm"), pipe.get("pieces_per_bar")
    length = pipe.get("source_raw_bar_length_m")
    raw = {**pipe["raw_values"], "tube_cut_piece_count": cuts}
    line = {"raw_values": raw, "length_value": cut, "source_formulas": pipe["source_formulas"],
            "source_row_number": row["source_row"]}
    apply_workbook_pipe_inputs(line, pipe["headers"])
    if raw.get("import_review_reasons"):
        raise ValueError(" ".join(raw["import_review_reasons"]))
    if "source_raw_bar_length_m" in raw:
        observed = Decimal(raw["source_raw_bar_length_m"])
        if length is not None and length != observed:
            raise ValueError("长料长度与原格不一致，请核对。")
        length = observed
    if length is not None:
        length = decimal_quantity(length, "source_raw_bar_length_m", places=3, max_digits=19)
    source_count = raw.get("workbook_pipe_fixed_quantity", {}).get("source_bar_count")
    if row.get("purchase_cell"):
        col, number = re.fullmatch(r"([A-Z]+)(\d+)", row["purchase_cell"]).groups()
        if int(number) == row["source_row"]:
            source_count = raw.get(col, source_count)
    if source_count and re.fullmatch(r"\d+(?:\.\d+)?", source_count):
        if Decimal(source_count) != row["quantity"]["purchase_total"]:
            raise ValueError("原格的采购支数与提交值不符，请核对。")
    return cut, cuts, length, raw


def prepare_pipe(row, order, purchase):
    pipe = row["pipe"]
    cut, cuts, length, raw = pipe_inputs(row)
    per = row["quantity"]["per_unit"]
    count = row["quantity"]["purchase_total"]
    bases = {}
    if cut and cuts and per:
        for key, quantity in order.items():
            plan = pipe_plan(cutting_length_mm=cut, pieces_per_product=per, pieces_per_bar=cuts,
                             order_quantity=quantity, source_raw_bar_length_m=length)
            length = Decimal(plan["raw_bar_length_m"])
            bases[key] = plan["suggested_bar_count"]
    if not length:
        raise ValueError("缺少每支长料米数或可复算的切割参数。")
    key = pipe_purchase_identity({**pipe, "source_raw_bar_length_m": text(length)})
    base = sum(bases.values())
    allowance = pipe.get("purchase_allowance_rule")
    if count is not None:
        # 支数已包含原表余量。小数整支向上取整一次，原始数留在来源和算式中。
        bars = int(count.to_integral_value(rounding=ROUND_CEILING))
        if allowance:
            raise ValueError("已有原表采购支数，请先核对手选余量，不能重复增加。")
        if bars and base and bars < base:
            raise ValueError("原表采购支数少于逐款基础根数合计，请核对库存、供料和切割范围。")
    elif not base:
        raise ValueError("计算采购支数需要核实每根切割支数、切长和单耗。")
    elif allowance:
        bars = base + pipe_purchase_allowance_roots(
            base, allowance, custom_bar_count=pipe.get("purchase_allowance_custom_bar_count"))
    elif "source_purchase_allowance_percent" in raw:
        plan = pipe_plan(cutting_length_mm=cut, pieces_per_product=per, pieces_per_bar=cuts,
                         order_quantity=sum(order.values()), source_raw_bar_length_m=length,
                         source_purchase_allowance_percent=raw["source_purchase_allowance_percent"])
        bars = plan["suggested_bar_count"]
        if bars < base:
            raise ValueError("按原公式合算的长料根数少于分款基础，请核对切割方案。")
    elif raw.get("purchase_allowance_mode") == "MANUAL":
        raise ValueError("原表已指定采购根数或余量，请补录原表支数。")
    elif not key:
        raise ValueError("自动计算余量需要核实原管身份。")
    else:
        bars = None
    purchase.update(unit="米", raw_bar_length_m=pipe_meters_text(length), base_bars_by_product=bases,
                    base_bars=base if bases else None, source_bar_count=text(count),
                    credited_bars=(max(0, bars - base) if bars is not None and bases else 0),
                    suggested_extra_bars=0, bar_count=bars)
    if count is not None and bars and row.get("purchase_cell"):
        if not bases:
            raise ValueError("请补齐切割参数和单耗，核对原表与 ERP 两种支数。")
        # 仅作差异说明：同一采购格、同一切法，若各款拼切只需取整一次。
        # 不改变逐款需用整支的基础量，也不把不同切长的行假定为可拼切。
        pooled = int((sum(order.values()) * per / cuts).to_integral_value(rounding=ROUND_CEILING))
        purchase["bar_comparison"] = {
            "source_bars": bars, "choice": pipe.get("bar_choice"),
            "pooled_base_bars": pooled, "split_rounding_bars": base - pooled,
            "source_extra_bars": bars - pooled,
        }
    return key


def compare_bars(members, rank):
    """同管的 ERP 方案只给末款补差。原表余量和手选余量不再叠加。"""
    candidates = [p for p, _ in members if "bar_comparison" in p]
    if not candidates:
        return
    total = sum(p["base_bars"] for p, _ in members)
    last = max((pid for p, _ in members for pid in p["product_quantities"]), key=rank.get)
    # 没有原表定量的末款仍由原来的自动分配逻辑领取余量。
    automatic_last = any(p["bar_count"] is None and last in p["product_quantities"] for p, _ in members)
    # 同一末款可能有多个部位。优先给明确选 ERP 的行，不能让手选原表的行占用补差位置。
    eligible = [p for p in candidates if last in p["product_quantities"] and not automatic_last]
    priority = {"ERP": 0, None: 1, "SOURCE": 2}
    receiver = min(eligible, key=lambda p: (priority[p["bar_comparison"]["choice"]], p["sheet"], p["cell"]),
                   default=None)
    rule = default_pipe_purchase_allowance_rule(total)
    target = pipe_purchase_allowance_roots(total, rule)
    credited = sum(p["credited_bars"] for p, _ in members
                   if p is not receiver and p.get("bar_comparison", {}).get("choice") != "ERP")
    source_total = (sum(p["bar_comparison"]["source_bars"] for p in candidates)
                    if len(candidates) == len(members) else None)
    for p in candidates:
        c = p["bar_comparison"]
        extra = max(0, target - credited) if p is receiver else 0
        erp = p["base_bars"] + extra
        length = Decimal(p["raw_bar_length_m"])
        c.update(erp_bars=erp, erp_meters=pipe_meters_text(erp * length),
                 source_meters=pipe_meters_text(c["source_bars"] * length),
                 group_base_bars=total, group_allowance_bars=target, rule=rule,
                 group_source_bars=source_total, group_target_bars=total + target,
                 erp_extra_bars=extra, allowance_delta_bars=extra - c["source_extra_bars"],
                 delta_bars=erp - c["source_bars"], last_use_line=rank[last],
                 receives_allowance=p is receiver,
                 allowance_product_id=last, credited_elsewhere=credited if p is receiver else 0,
                 requires_choice=erp != c["source_bars"] and not c["choice"])
        if c["choice"] == "ERP":
            p.update(bar_count=erp, credited_bars=extra)


def bar_choice_question(p):
    c = p["bar_comparison"]
    rule = {"PLUS_5": "不超过 500 支加 5 支", "PLUS_8": "501～1000 支加 8 支",
            "PERCENT_1": "超过 1000 支加 1%，四舍五入"}[c["rule"]]
    allocation = (f"按其他行当前取值已计 {c['credited_elsewhere']} 支，本行补 {c['erp_extra_bars']} 支。"
                  if c["receives_allowance"] else "本行不另加余量。")
    direction = "多" if c["delta_bars"] > 0 else "少"
    split = (f"同一切法合算基础 {c['pooled_base_bars']} 支，逐款取整多 {c['split_rounding_bars']} 支。"
             if c["split_rounding_bars"] else "")
    return {"code": "PIPE_BAR_CHOICE", "sheet": p["sheet"], "cell": p["cell"],
            "source_index": p["source_indices"][0], "bar_comparison": c,
            "message": (f"{p['name']} 基础 {p['base_bars']} 支。原表 {p['source_bar_count']} 支，"
                        f"整支采购 {c['source_bars']} 支（{c['source_meters']} 米），"
                        f"ERP 建议 {c['erp_bars']} 支（{c['erp_meters']} 米）。"
                        f"{split}原表整支数比合算基础多 {c['source_extra_bars']} 支。"
                        f"本行余量差 {c['allowance_delta_bars']:+d} 支，ERP 比原表{direction} {abs(c['delta_bars'])} 支。"
                        f"同管合计基础 {c['group_base_bars']} 支，{rule}，应加 {c['group_allowance_bars']} 支，"
                        f"最后用管的是任务第 {c['last_use_line']} 款。{allocation}"
                        "请选原表或 ERP，只采用一种余量。")}


def set_meters(purchase):
    bars, length = purchase["bar_count"], purchase["raw_bar_length_m"]
    original = purchase["source_bar_count"]
    prefix = f"向上取整({original})" if original is not None and Decimal(original) != bars else str(bars)
    if purchase.get("bar_comparison", {}).get("choice") == "ERP":
        prefix = f"ERP（基础 {purchase['base_bars']} + 余量 {purchase['credited_bars']}）= {bars}"
    meters = decimal_quantity(bars * Decimal(length), "purchase_total", allow_zero=True, places=3, max_digits=23)
    purchase["purchase_total"] = pipe_meters_text(meters)
    purchase["formula"] = f"{prefix} 支 × {length} 米/支 = {purchase['purchase_total']} 米"
    if purchase["purchase_per_unit"] is not None:
        original_per_unit = purchase["purchase_per_unit"]
        purchase["purchase_per_unit"] = text(Decimal(original_per_unit) * Decimal(length))
        purchase["per_unit_formula"] = f"{original_per_unit} 支 × {length} 米/支 = {purchase['purchase_per_unit']} 米"


def finish_pipes(entries, rank, unresolved):
    grouped = defaultdict(list)
    for row, purchase, ask in entries:
        # 同一格采购覆盖多款时，分配支数也必须让实际末款收余量。
        scope = purchase["product_quantities"]
        purchase["product_quantities"] = {key: scope[key] for key in sorted(scope, key=rank.get)}
        try:
            identity = prepare_pipe(row, purchase["product_quantities"], purchase)
            if purchase["bar_count"] == 0:
                set_meters(purchase)
            else:
                grouped[identity].append((purchase, ask))
        except ValueError as exc:
            ask("PIPE_INPUT", str(exc))
            purchase["blocked"] = True
            unresolved.add(pipe_purchase_identity(row["pipe"]))
    by_length = defaultdict(list)
    for identity, members in grouped.items():
        for p, _ in members:
            by_length[p["raw_bar_length_m"]].append(identity)
    for identity, members in grouped.items():
        # 未选档时只能按原长排除其他行。同长度又无可靠身份，不能按行重复给余量。
        if identity is None:
            for p, ask in members:
                if "bar_comparison" in p and len(by_length[p["raw_bar_length_m"]]) == 1:
                    compare_bars([(p, ask)], rank)
        for p, ask in members:
            if "bar_comparison" not in p:
                continue
            keys = by_length[p["raw_bar_length_m"]]
            incomplete = (identity in unresolved or None in unresolved or (None in keys and len(keys) > 1)
                          or any(other["base_bars"] is None for other, _ in members if identity is not None))
            if incomplete:
                ask("PIPE_ALLOWANCE", "请核实同长度原管的身份、用量及末款，不能重复分配余量。")
                p["blocked"] = True
        if identity is not None and not any(p.get("blocked") for p, _ in members):
            compare_bars(members, rank)
        automatic = [p for p, _ in members if p["bar_count"] is None]
        if automatic:
            # 定量行、手填余量都计入同管合计，但不覆盖已定采购数。
            complete = (identity not in unresolved and None not in unresolved
                        and all(p["base_bars"] is not None for p, _ in members))
            receiver = None
            if complete:
                last = max((key for p, _ in members for key in p["product_quantities"]), key=rank.get)
                receiver = next((p for p in automatic if last in p["product_quantities"]), None)
            settled = complete and receiver is None and any(
                p.get("bar_comparison", {}).get("choice") == "ERP" and last in p["product_quantities"]
                for p, _ in members
            )
            if settled:
                # 末款已选 ERP 且已计整单余量，之前的自动行只保留各自基础量。
                for p in automatic:
                    p.update(bar_count=p["base_bars"], requires_confirmation=True)
            elif not complete or receiver is None:
                for p, ask in members:
                    if p["bar_count"] is None:
                        ask("PIPE_ALLOWANCE", "同管基础未齐或末款采购已指定，请核对整单余量。")
                        p["blocked"] = True
            else:
                total = sum(p["base_bars"] for p, _ in members)
                credited = sum(p["credited_bars"] for p, _ in members)
                rule = default_pipe_purchase_allowance_rule(total)
                extra = max(0, pipe_purchase_allowance_roots(total, rule) - credited)
                receiver.update(allowance_product_id=last, suggested_extra_bars=extra,
                                allowance_basis={"base_bars": total, "credited_bars": credited, "rule": rule})
                for p in automatic:
                    p["bar_count"] = p["base_bars"] + p["suggested_extra_bars"]
                    p["requires_confirmation"] = True
        for p, ask in members:
            if not p.get("blocked"):
                try:
                    set_meters(p)
                except MaterialFlowValueError as exc:
                    ask("PIPE_INPUT", str(exc))
                    p["blocked"] = True

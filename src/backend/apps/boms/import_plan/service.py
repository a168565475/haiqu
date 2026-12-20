"""从同一生产任务的结构化用料生成逐款制造明细和去重后的整批采购建议。"""
from collections import defaultdict
from copy import deepcopy
from decimal import Decimal, localcontext

from ..import_quantity_policy import carton, carton_rate, packing_size, unit_only
from ..purchase_usage import USAGE_SECTIONS, non_purchase, usage_from_purchase
from ..pipe_purchase_identity import pipe_purchase_identity
from .cut_basis import cut_usage, part_index
from .pipes import finish_pipes
from .quantities import applicable_products, convert, hardware_weight, product_context, text, usage_totals
from .serializers import ImportPlanSerializer


def question_for(questions, index, row):
    def ask(code, message):
        cell = row.get("cut_cell", row["cell"]) if code == "CUT_BASIS" else row["cell"]
        questions.append({"code": code, "message": message, "source_index": index,
                          "sheet": row["sheet"], "cell": cell})
    return ask


def batch_usage(product, count, per, total):
    parts = product.get("batch_quantity_breakdown")
    if not parts or per is None or total is None or count != product["quantity"]:
        return None
    if Decimal(product["batch_quantity"]) != count:
        return None
    return [{"batch_id": key, "net_total": text(per * Decimal(part))}
            for key, part in zip(product["batch_ids"], parts, strict=True)]


def purchase_key(row):
    # 明确指向同一采购原格的多个部位只能计一次。一个原格含多个独立物件时用 item_key 拆分。
    return row["sheet"], row.get("purchase_cell", row["cell"]), "" if "purchase_cell" in row else row["item_key"]


def add_purchase(groups, row, index, scope, unit, quantities, formulas, ask):
    key = purchase_key(row)
    amount = quantities["purchase_total"]
    identity = (row["category"], row["name"], row["specification"], row["material"], row["color"], row["width"],
                row.get("material_catalog_id"), unit, amount, quantities["purchase_per_unit"], row.get("pipe"))
    if key not in groups:
        purchase = {"sheet": key[0], "cell": key[1], "item_key": key[2], "source_indices": [],
                    "name": row["name"], "product_quantities": {}, "unit": unit, "purchase_total": text(amount),
                    "formula": formulas.get("purchase_total"), "purchase_per_unit": text(quantities["purchase_per_unit"])}
        groups[key] = (row, purchase, ask, identity)
    _, purchase, _, first = groups[key]
    if identity != first or any(purchase["product_quantities"].get(k, n) != n for k, n in scope.items()):
        ask("PURCHASE_CONFLICT", "同一采购格的物料、数量或适用范围有冲突，请核对。")
        purchase["blocked"] = True
    purchase["source_indices"].append(index)
    purchase["product_quantities"].update(scope)


def build_import_plan(extraction):
    """只生成可复核的计划。原始输入按 source_index 保留，采购量仅列于 purchases。"""
    serializer = ImportPlanSerializer(data=extraction)
    serializer.is_valid(raise_exception=True)
    return build_validated_plan(serializer.validated_data, extraction["rows"])


def build_validated_plan(data, originals, catalogs=None, live_products=None, catalog_units=None):
    """检查入口和普通预览共用一次校验后的展开逻辑。"""
    with localcontext() as context:
        context.prec = 64
        return _build(data, originals, catalogs or {}, live_products or {}, catalog_units or {})


def _build(data, originals, catalogs, live_products, catalog_units):
    questions, lines, groups = [], [], {}
    products = product_context(data, questions)
    parts = part_index(data["rows"], products)
    seen = defaultdict(set)
    blocked = set()
    for index, row in enumerate(data["rows"]):
        ask = question_for(questions, index, row)
        key = purchase_key(row)
        scope = applicable_products(row, products)
        if not scope:
            ask("SCOPE_UNKNOWN", "请指定该行适用的款色和数量，未分配制造或采购量。")
            blocked.add(key)
            continue
        position = row["sheet"], row["cell"], row["role"], row["item_key"]
        if seen[position].intersection(scope):
            ask("DUPLICATE_ROW", "原格、物件及适用款色重复，请核对是否为同一项。")
            blocked.add(key)
            continue
        seen[position].update(scope)
        material = row["role"] == "MATERIAL"
        required = material and row["supply"] == "自购"
        if material and row["supply"] == "待核":
            ask("SUPPLY_UNKNOWN", "请确认是自购、客供、外供还是使用库存。")
            required = None
        if material and not required:
            blocked.add(key)
        raw_pipe = row["category"] in ("管材类", "管材", "型材", "PROFILE", "TUBE") and row["unit"] in ("支", "根")
        if "pipe" in row or raw_pipe:
            converted = ("切段", row["quantity"], {})
            if required and "pipe" not in row:
                ask("PIPE_INPUT", "请补齐长料长度和切割参数，不能把采购支数当成米数。")
                blocked.add(key)
        else:
            converted = convert(row, ask)
        if converted is None:
            blocked.add(key)
            continue
        unit, quantities, formulas = converted
        per_only = unit_only(row)
        size = None
        if per_only:
            source_text = " ".join((row["source_text"], row["specification"], row.get("remark", "")))
            if required and non_purchase(source_text):
                ask("SUPPLY_CONFLICT", "原文写明非自购或使用库存，请核实供料方式。")
            catalog = catalogs.get(row.get("material_catalog_id"))
            if row["category"] == "包材类" and carton(row["name"], getattr(catalog, "template_key", "")):
                # 分款实装数不同时，要求拆行，不能用一款的装箱数套给其他款。
                sizes = {packing_size(source_text + " " + (getattr(live_products.get(pid), "packaging_method", "") or ""),
                                      row.get("units_per_box")) for pid in scope}
                size = sizes.pop() if len(sizes) == 1 else None
                if not size and required:
                    ask("PACKING_SIZE", "请核实纸箱实际每箱件数，不能按近似单耗反推。")
                if size and quantities["per_unit"] is None:
                    quantities = {**quantities, "per_unit": carton_rate(size)}
            elif "units_per_box" in row:
                ask("PACKING_SIZE", "这项包材不是纸箱，请核对分区和装箱依据。")
            if required and (quantities["per_unit"] == 0 or quantities["purchase_total"] == 0
                             or quantities["purchase_per_unit"] == 0):
                ask("ZERO_PURCHASE", "自购料出现零用量或零采购，请先核实供料方式和单耗。")
            if (quantities["per_unit"] is None and quantities["net_total"] is not None
                    and (len(scope) == 1 or not quantities["net_total"])):
                ask("USAGE_MISSING", "只填单耗的物料须明确每件用量，不能拿合计代替。")
        inferred, reason = None, ""
        if (material and row["category"] in USAGE_SECTIONS and "pipe" not in row
                and quantities["per_unit"] is None and quantities["net_total"] is None
                and quantities["purchase_per_unit"] is not None):
            selected = catalog_units.get((row.get("material_catalog_id"), row.get("material_selection", {}).get("unit_id")))
            inferred, reason = usage_from_purchase(
                category=row["category"], supply=row["supply"], unit=row["unit"],
                target_unit=unit if unit != row["unit"] else (selected or unit),
                purchase_per_unit=quantities["purchase_per_unit"], purchase_total=quantities["purchase_total"],
                source_text=" ".join(row.get(k, "") for k in ("source_text", "source_material", "specification", "remark")),
                has_net=row["has_net"], has_loss=row["has_loss"])
            if reason:
                ask("USAGE_REVIEW", reason)
                blocked.add(key)
            else:
                quantities = {**quantities, "per_unit": inferred}
        # 旧结构化接口已按成品填写，原表入口会显式标记片数口径或待核。
        if row["role"] == "CUT_PIECE" and ("cut_basis" in row or "cut_cell" in row):
            rates, totals, cut_details = cut_usage(row, scope, parts, ask)
        else:
            rates, cut_details = dict.fromkeys(scope, quantities["per_unit"]), {}
            totals = dict.fromkeys(scope) if reason else usage_totals(quantities, scope, ask)
        weight = hardware_weight(row, ask) if material and "pipe" not in row else None
        for product_id, count in scope.items():
            per = rates[product_id]
            total = totals[product_id]
            line = {"source_index": index, "product_id": product_id, "order_quantity": count,
                    "sheet": row["sheet"], "cell": row["cell"], "source_row": row["source_row"],
                    "role": row["role"], "name": row["name"], "category": row["category"],
                    "unit": unit, "per_unit": text(per), "net_total": None if per_only else text(total),
                    "batch_usage": None if per_only else batch_usage(products[product_id], count, per, total),
                    "purchase_required": required, "conversions": formulas}
            if product_id in cut_details:
                line.update(cut_details[product_id])
            if size:
                line["units_per_box"] = size
            if inferred is not None:
                line["usage_basis"] = "purchase_per_unit"
            if material and required is False and not per_only:
                line["purchase_per_unit"] = text(quantities["purchase_per_unit"])
            if weight:
                line["hardware_weight"] = weight
            lines.append(line)
        if required and not per_only:
            if quantities["net_total"] is not None and None in totals.values():
                blocked.add(key)
            add_purchase(groups, row, index, scope, unit, quantities, formulas, ask)

    pipes, purchases = [], []
    unresolved = {pipe_purchase_identity(row["pipe"]) for row in data["rows"]
                  if "pipe" in row and purchase_key(row) in blocked and row["supply"] in ("自购", "待核")}
    for key, (row, purchase, ask, _) in groups.items():
        if key in blocked or purchase.get("blocked"):
            if "pipe" in row:
                unresolved.add(pipe_purchase_identity(row["pipe"]))
            if key in blocked:
                ask("PURCHASE_BLOCKED", "同一采购格存在未解决的归属、供料或用量问题，暂不汇总。")
            continue
        purchase["order_quantity"] = sum(purchase["product_quantities"].values())
        if "pipe" in row:
            pipes.append((row, purchase, ask))
        elif purchase["purchase_total"] is None:
            ask("PURCHASE_MISSING", "原表采购量为空，请确认采购数量。")
            continue
        purchases.append(purchase)
    # 工作簿页序、AI 提交顺序都可能与任务款色序号不同。预览和入库使用同一顺序。
    order = ({key: live_products[key].line_number for key in products}
             if pipes and live_products and products.keys() <= live_products.keys()
             else {key: i for i, key in enumerate(products, 1)})
    finish_pipes(pipes, order, unresolved)
    return {"task": data["task"], "products": list(products.values()), "sources": deepcopy(originals),
            "lines": lines, "purchases": [p for p in purchases if not p.get("blocked")], "questions": questions}

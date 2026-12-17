"""从已校验的原格、P1 计划和任务资料中取证。只在同款、同表内解析裁片关联。"""
import re
import unicodedata
from collections import defaultdict
from decimal import localcontext

from rest_framework.exceptions import ValidationError

from apps.material_catalog.definitions import CATEGORY_TEMPLATES

from ..catalog_selection import SECTION_CATEGORIES, required_fields
from .checks import check_observations
from .pipes import bar_choice_question
from .quantity_evidence import fabric_purchases, quantities, tube_weights
from .service import build_validated_plan


PE = re.compile(r"(?<![a-z])PE\s*(?:[/+(]\s*)?涂[层層]|涂[层層]\s*[:=为是]?\s*PE(?![a-z])", re.I)
FIBER = re.compile(r"聚酯纤维|涤纶|锦纶|尼龙|涤棉|纯棉|尼龍|POLYESTER|NYLON", re.I)
NUMBER = r"(\d+(?:\.\d+)?)"
MULT = r"\s*[*×xX]\s*"
END_WIDTHS = re.compile(NUMBER + MULT + NUMBER + r"\s*/\s*" + NUMBER)
LABELLED = re.compile("长\\s*" + NUMBER + MULT + "(?:上宽|大宽)\\s*" + NUMBER + MULT + "(?:下宽|小宽)\\s*" + NUMBER)


def filled(value):
    return value is not None and str(value).strip() not in {"", "/", "-", "—"}


def product_evidence(p, live):
    point = {"product_id": p["id"], "sheet": p.get("sheet"), "cell": p.get("cell")}
    task, bom = live.material_snapshot.strip(), p.get("material")
    yield "R16", dict(point, field="task_product.material"), {
        "draft": {"filled": filled(task)}, "_actual": task, "_expected": "已填写",
    }, "核对任务本款成品材质"
    yield "R17", dict(point, field="bom_product.material"), {
        "draft": {"filled": filled(bom), "matches_task": bom == task},
        "_unknown": "未提供本款 BOM 材质字段" if "material" not in p else None,
        "_actual": bom, "_expected": task or "已填写且与任务一致",
    }, "核对 BOM 与任务成品材质"
    catalog = live.product_catalog
    selected = {v for v in (task, bom) if filled(v)}
    same = bool(catalog and not catalog.archived_at and p.get("product_catalog_id") == str(catalog.pk))
    materials = catalog.materials if catalog else []
    known = isinstance(materials, list)
    has = known and bool(selected) and selected <= {str(v).strip() for v in materials if filled(v)}
    unknown = None
    if "product_catalog_id" not in p:
        unknown = "未提供本款选定的产品档案"
    elif same and (not known or not selected or "material" not in p):
        unknown = "产品档案选项或本款所选材质未读全"
    yield "R18", dict(point, field="product_catalog.materials"), {
        "draft": {"same_catalog": same, "contains_material": has}, "_unknown": unknown,
    }, "任务与计划须关联同一有效产品档案，并收录本款材质"
    yield "R22", dict(point, field="bom_product.quantity"), {
        "draft": {"same_product": p["id"] == str(live.pk), "task": live.quantity, "bom": p["quantity"]},
    }, "按任务产品行比对订单数量"


def catalog_evidence(row, line, catalogs, units):
    key, selection = row.get("material_catalog_id"), row.get("material_selection", {})
    catalog = catalogs.get(key)
    attrs = selection.get("attributes", {})
    unit = units.get((key, selection.get("unit_id")))
    correct_unit = unit == line["unit"] or ("pipe" in row and unit in {"米", "支", "根"})
    bound = bool(catalog and catalog.category_key == SECTION_CATEGORIES.get(line["category"])
                 and selection.get("scope") == "BASE" and selection.get("processing_state") == "RAW")
    bad, enough = [], False
    if catalog:
        template = catalog.template_key
        valid = {f["key"] for f in CATEGORY_TEMPLATES[catalog.category_key][template]["fields"] if f["kind"] != "unit"}
        try:
            required = required_fields(template, attrs, category=catalog.category_key, require_tube_length=False)
        except ValidationError:
            bad.append("规格、尺寸或型号")
        else:
            bad.extend(k for k in required if not filled(attrs.get(k)))
        bad.extend(k for k, v in attrs.items() if k not in valid or not filled(v))
        for source, target in (("material", "material"), ("color", "color"), ("width", "width"),
                               ("specification", "fabric_spec" if template == "FABRIC" else "specification")):
            if target in attrs and filled(row[source]) and attrs[target] != row[source]:
                bad.append(target)
        enough = not bad
        if selection.get("catalog_version", catalog.updated_at.isoformat()) != catalog.updated_at.isoformat():
            bound = False
    data = {"bound": bound, "unit_selected": correct_unit, "attributes_ok": enough}
    return {"draft": data, "_actual": {**data, "缺少或不符的属性": sorted(set(bad))}}


def use_of(row, original):
    if row["role"] != "MATERIAL":
        return "制造"
    if "塑粉" in original:
        return "粉料"
    if "珍珠棉" in original and re.search("成品防护|包装防护|包装用|包装内衬|包材", original):
        return "成品包装防护"
    if "use" in row:
        return row["use"]
    if re.search("裁片|面料|坐布|靠背|坐面|布面|床面", original):
        return "面料来源"
    if re.search("珍珠棉|网布", original):
        return None
    return "面料来源" if row["category"] == "面料类" else "其他"


def width_tokens(original, width, spec):
    values = re.findall(r"(\d+(?:\.\d+)?)\s*(?:cm|m|厘米|米)?\s*(?:门幅|幅宽|布幅)", original, re.I)
    values += re.findall(r"(?:门幅|幅宽|布幅)\s*[:：]?\s*(\d+(?:\.\d+)?)", original)
    values += re.findall(r"\d+(?:\.\d+)?", width)
    return [m[0] for n in values if (m := re.search(
        r"(?<![\d.])" + re.escape(n) + r"\s*(?:cm|m|厘米|米)(?![a-z\d])", spec, re.I))]


def row_evidence(row, line, saved_text):
    raw = unicodedata.normalize("NFKC", row["source_text"])
    material = unicodedata.normalize("NFKC", row.get("source_material", raw))
    original = raw + " " + material if "source_material" in row else raw
    use = use_of(row, original)
    source = {"name": original, "material_text": original, "role": row["role"]}
    if use is not None:
        source["use"] = use
    draft = {"role": line["role"], "edit_partition": line["category"]}
    for code, term in (("R01", "塑粉"), ("R02", "喷胶棉"), ("R03", "珍珠棉|网布"), ("R04", "珍珠棉")):
        context = {"draft": draft, "source": source}
        if line["role"] == "MATERIAL" and re.search(term, line["name"]) and not re.search(term, original):
            context.update(source={"role": "MATERIAL"}, _unknown="原格缺少该品名的依据")
        elif use is None and re.search(term, original):
            context["_unknown"] = "原格缺少面料或包装用途依据"
        yield code, dict(line, field="category"), context, "根据原料用途核对分区"
    attrs = row.get("material_selection", {}).get("attributes", {})
    specs = {"specification": row["specification"]}
    catalog_spec = attrs.get("fabric_spec") or attrs.get("specification")
    if catalog_spec and catalog_spec != row["specification"]:
        specs["catalog_specification"] = catalog_spec
    for field, spec in specs.items():
        yield "R05", dict(line, field=field), {
            "source": {"explicit_roll_width": width_tokens(original, row["width"], spec)},
            "draft": dict(draft, specification=spec),
        }, "核对面料规格与门幅"
    yield "R06", dict(line, field="remark"), {"draft": {"remark": row["remark"]}}, "业务备注不带原表行号"
    source = {**source, "coating": "PE" if PE.search(material) else "",
              "base_status": "有明示" if FIBER.search(material) else "未写"}
    yield "R10", dict(line, field="finish"), {
        "source": source, "draft": {"finish": row["finish"]},
    }, "原料列明确写 PE 涂层时核对涂层"
    for field, value in (("material", row["material"]), ("catalog_material", attrs.get("material"))):
        yield "R11", dict(line, field=field), {
            "source": source, "draft": {"material": value},
        }, "不得用涂层推定基布材质"
    if line["role"] == "CUT_PIECE":
        matches = [*END_WIDTHS.finditer(raw), *LABELLED.finditer(raw)]
        if matches:
            match = matches[0]
            unit = re.match(r"\s*(cm|mm|厘米|毫米|米|m)", raw[match.end():], re.I)
            other = raw[:match.start()] + raw[match.end():]
            # A×B/C×D 的 C 属于后一组尺寸，不能当作第一片的另一端宽。
            next_dimension = match.re is END_WIDTHS and re.match(MULT + NUMBER, raw[match.end():])
            ambiguous = (len(matches) != 1 or next_dimension
                         or re.search(r"\d\s*[*×xX]\s*\d|[2-9]\s*片|多片", other))
            yield "R12", dict(line, field="specification"), {
                "source": {"size_form": "单片明确两端宽", "length": match[1], "widths": [match[2], match[3]],
                           "unit": unit[1] if unit else "", "original_size_text": row["source_text"]},
                "evidence": {"original_size_text": saved_text}, "draft": {"size": row["specification"]},
                "_unknown": "同格多组尺寸或多片，请确认片型" if ambiguous else None,
            }, "按单片最大宽核对裁片并保留原格原文"


def supply_of(row):
    text = row["source_text"]
    match = re.search(r"(?<!非)(?<!不)(客供|外供|客户供料)(?!(?:的)?(?:样品|图纸|样图|色卡|色样|设计稿))", text)
    if match:
        return match[1]
    if re.search(r"(?:面料|布料|原料|材料|配件|辅料)(?:由)?客户提供|客户提供(?:的)?(?:面料|布料|原料|材料|配件|辅料)", text):
        return "客供"
    return row["supply"]


def cut_links(row, line, index, rows, catalogs):
    links = row.get("links", {})
    flags = {}
    ambiguous = False
    for key, role, name in (("fabric_source_row", "MATERIAL", "fabric"), ("parent_part_row", "SEWN_PART", "parent")):
        targets = index.get((line["product_id"], line["sheet"], links.get(key), role), [])
        ambiguous |= len(targets) > 1
        valid = len(targets) == 1
        if valid and name == "fabric":
            target = targets[0]
            source = rows[target["source_index"]]
            valid = target["category"] in {"面料类", "辅料类"}
            if target["category"] == "辅料类" and target["unit"] in {"个", "颗", "只", "副", "套", "千只"}:
                valid = False
            if source.get("material_catalog_id"):
                catalog = catalogs.get(source["material_catalog_id"])
                valid = bool(valid and catalog and catalog.category_key == SECTION_CATEGORIES.get(target["category"])
                             and source.get("material_selection", {}).get("processing_state") == "RAW")
        flags[name] = valid
    return {"draft": flags, "_unknown": "同款同表的目标行包含多件相同角色的用料" if ambiguous else None}


def observations(data, plan, products, catalogs, units):
    rows = data["rows"]
    for product in plan["products"]:
        yield from product_evidence(product, products[product["id"]])
    index, purchases, formula_snapshots = defaultdict(list), defaultdict(list), {}
    for line in plan["lines"]:
        index[line["product_id"], line["sheet"], line["source_row"], line["role"]].append(line)
    for purchase in plan["purchases"]:
        for i in purchase["source_indices"]:
            purchases[i].append(purchase)
    for line in plan["lines"]:
        i = line["source_index"]
        row = rows[i]
        yield from row_evidence(row, line, plan["sources"][i]["source_text"])
        yield from quantities(row, line, purchases[i])
        if line["role"] == "MATERIAL":
            yield "R15", dict(line, field="purchase_required"), {
                "draft": {"supply": supply_of(row), "purchase_required": line["purchase_required"]},
                "_unknown": "供料方式待核，尚未决定是否采购" if line["purchase_required"] is None else None,
            }, "客供、外供不应采购"
            yield "R20", dict(line, field="material_selection"), catalog_evidence(
                row, line, catalogs, units,
            ), "核对原料目录、有效单位和模板必填属性"
            if line["category"] in ("管材类", "管材", "型材", "TUBE", "PROFILE"):
                yield from tube_weights(row, line, purchases[i], formula_snapshots)
        if line["role"] == "CUT_PIECE":
            yield "R21", dict(line, field="links"), cut_links(
                row, line, index, rows, catalogs,
            ), "裁片须关联本款面料和父部位"
    yield from fabric_purchases(rows, plan)


def check_import_plan(data, originals, products, catalogs, units):
    plan = build_validated_plan(data, originals, catalogs, products, units)
    return check_built_plan(data, plan, products, catalogs, units)


def check_built_plan(data, plan, products, catalogs, units):
    """检查同一份展开结果，避免保存入口重新拼装检查数据。"""
    for purchase in plan["purchases"]:
        if purchase.get("bar_comparison", {}).get("requires_choice"):
            plan["questions"].append(bar_choice_question(purchase))
        if purchase.get("requires_confirmation"):
            plan["questions"].append({
                "code": "PIPE_CONFIRMATION", "sheet": purchase["sheet"], "cell": purchase["cell"],
                "source_index": purchase["source_indices"][0], "product_id": purchase.get("allowance_product_id"),
                "base_bars_by_product": purchase["base_bars_by_product"],
                "suggested_extra_bars": purchase["suggested_extra_bars"],
                "message": "请核对各款基础根数、整单余量及最后使用款，自动建议尚未确认。",
            })
    covered = {line["product_id"] for line in plan["lines"] if line["role"] == "MATERIAL"}
    for product in plan["products"]:
        if product["id"] not in covered:
            plan["questions"].append({"code": "NO_MATERIAL", "product_id": product["id"],
                                      "message": "本款尚无可核对的材料行，请核对用料和适用范围。"})
    with localcontext() as context:
        context.prec = 64
        return check_observations(observations(data, plan, products, catalogs, units), plan["questions"])

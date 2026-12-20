"""Translate worksheet material blocks into the sections and fields used by the BOM editor."""
from collections import defaultdict
from decimal import Decimal
import re
import unicodedata

from .tube_dimensions import SHAPES as TUBE_SHAPES, read_tube_dimensions
from .workbook_pipe_quantity import apply_workbook_pipe_inputs

SECTION_TYPE = {
    "管材类": "PROFILE", "五金件": "ACCESSORY", "塑料件类": "ACCESSORY", "包材类": "ACCESSORY",
    "辅料类": "FABRIC", "面料类": "FABRIC", "裁剪明细": "FABRIC", "待核分类": "ACCESSORY",
}
AUXILIARY = re.compile(r"塑粉|喷胶棉|魔术贴|粘扣带|包边带?|织带|缝纫线|松紧带|弹力绳|束口绳|袋口绳|拉链头|拉链条|拉链绳")
CORD_NAMES = {"棉绳", "涤棉绳", "尼龙绳", "涤纶绳", "丙纶绳"}
PACKAGING = re.compile(r"纸箱|外箱|邮购[盒箱袋]|半盖箱|全盖箱|(?:号|俄卡)/?(?:半盖|全盖)|包装袋|塑料袋|PE袋|OPP袋", re.I)
HARDWARE = re.compile(r"铆钉|螺钉|螺丝|螺栓|螺母|螺帽|铁件|铁.?垫片|钢筋|铁丝|弹簧$")
POLYMER = re.compile(r"(?<![a-z])(?:HDPE|LDPE|ABS|PVC|PA66|PP|PE|POM|TPR|EVA)(?![a-z])", re.I)
COATING = re.compile(r"(?:镀)?(?:蓝白|彩|黑|白|黄|蓝)锌|本色|黑色|银色|白色")
NUMBER = re.compile(r"\d+(?:\.\d+)?\Z")
SOURCE_TAGS = {"塑料件类": r"塑料|塑件", "包材类": r"包材|包装",
               "五金件": r"五金|铁件", "面料类": r"面料", "辅料类": r"辅料"}


def workbook_catalog_categories():
    from apps.material_catalog.models import MaterialCatalog
    from .catalog_selection import SECTION_CATEGORIES

    titles = {key: title for title, key in SECTION_CATEGORIES.items()}
    by_name = defaultdict(set)
    for name, key in MaterialCatalog.objects.filter(archived_at__isnull=True).values_list("name", "category_key"):
        if key in titles:
            by_name[_text(name)].add(titles[key])
    return {name: next(iter(options)) for name, options in by_name.items() if len(options) == 1}


def is_auxiliary_name(name):
    # 拉链盖、织带垫布等为可裁的布片，保留给面料解析。
    return (name == "背带" or name in CORD_NAMES or bool(AUXILIARY.search(name))) and not re.search(r"垫布|裁片|开口布", name)


def _text(value):
    return unicodedata.normalize("NFKC", str(value or "")).strip()


def _field(raw, headers, aliases, fallback=""):
    for column, header in headers.items():
        if str(header).strip() in aliases:
            return raw.get(column, "")
    return raw.get(fallback, "")


def _tagged(text):
    return [title for title, pattern in SOURCE_TAGS.items() if re.search(pattern, text)]


def _issue(line, message):
    reasons = line["raw_values"].setdefault("import_review_reasons", [])
    if message not in reasons:
        reasons.append(message)


def _piece_question(line, section, unit):
    """裁片在 ERP 关联来源后不另计采购。关系未核定前不能把原采购量清空。"""
    raw = line["raw_values"]
    raw["workbook_category_hint"] = "裁剪明细"
    raw["workbook_review_kind"] = "component_candidate"
    name_col = raw.get("workbook_name_cell", "").rstrip("0123456789")
    header = "".join(section["headers"].get(name_col, "").split())
    if not header.startswith("裁片名称"):
        return "目录指向裁剪明细，但品名不在裁片名称列，请核对实际用料。"
    if unit in {"m", "米"}:
        return "目录指向裁剪明细，原表按米计量，请核对来源面料和是否共用采购量。"
    pieces = _text(line.get("cut_piece_quantity"))
    if unit not in {"片", "pcs", "pc"} or not re.fullmatch(r"[1-9]\d*(?:\.0+)?", pieces):
        return "目录指向裁剪明细，请核对实际裁片数和计量单位，不能拿单采购量代替片数。"
    purchase = _text(line.get("purchase_consumption"))
    if not NUMBER.fullmatch(purchase) or Decimal(purchase) != Decimal(pieces):
        return "目录指向裁剪明细，裁片量与单采购量不能直接对应，请核实部位数和采购口径。"
    raw["workbook_review_kind"] = "component_source"
    return "裁片名称、目录和片数一致，须核实所属部位、来源面料及是否另行采购。"


def _resolve_mixed(line, section, name, categories):
    """仅处理原分类器无法细分的行。只归区，不按名称绑定档案、修改采购量或补造裁片关系。"""
    raw = line["raw_values"]
    fabric = section["section_type"] == "FABRIC"
    unit = _text(line.get("unit")).casefold()
    spec = _text(line.get("raw_material") if fabric else line.get("specification"))

    def pending(reason):
        _issue(line, reason)
        return "待核分类"

    if re.search(r"印刷|刺绣|印花|^彩画$|^(?:箱唛|唛头)$", name):
        return pending("请确认印刷、图案或唛头是工艺要求还是独立采购的物料。")

    # 合并标题“塑料件及包材”和“五金配件过盐雾测试”等说明不能当作单一分类。
    title = re.fullmatch(r"(五金件?|塑料件?|塑件|包材|辅料)(?:类|配件)?(?:清单|明细表?)?",
                         "".join(_text(section["title"]).split()))
    expected = _tagged(title[1]) if title else []
    labels = _tagged("".join(_text(line["category"]).split())) if not fabric else []
    exact = categories.get(name)
    if exact == "裁剪明细":
        if fabric:
            return pending(_piece_question(line, section, unit))
        return pending("配件区出现同名裁剪档案，请核实实际用途。")

    reason = "目录同名品名只有一个分区" if exact else ""
    candidate = ""
    if fabric:
        # 规格里的另一种珠子名也可能是目录品名。只能提示冲突，不能代替原表品名归区。
        if name.endswith("珠"):
            for value in (spec.split("/")[0], line["material"]):
                other = re.sub(r"(?:黑色|白色)$", "", _text(value))
                if other.endswith("珠") and other != name and other in categories and categories[other] != exact:
                    raw["workbook_review_kind"] = "category_conflict"
                    return pending("品名和规格可能指向不同的珠子类别，请核对用途，不能按规格中的另一品名归区。")
        elif re.fullmatch(r"(?:外袋|侧袋|冰包)?(?:\d+[号#])?拉链(?:\d+[号#])?头?", name):
            candidate = "拉链头" if name.endswith("头") else "拉链"
        elif name == "靠背直立板" and unit in {"片", "pcs", "个"}:
            candidate = "直立板"
        elif re.fullmatch(r"(?:外袋)?手提带(?:\d+cm(?:\*\d+)?)?", name, re.I) and "织带" in spec and unit in {"米", "m"}:
            candidate = "织带"
    elif re.fullmatch(r"\d+(?:\.\d+)?(?:g|克)重?干燥剂", name, re.I) and "包材类" in labels:
        candidate = "干燥剂"
    elif name == "PP袋" and spec == "塑料自封袋":
        candidate = spec
    elif name == "伸缩套" and exact == "塑料件类" and exact not in expected:
        # 已明确塑料材质或塑料件分区的行先由 _classify 处理。适配管径、颜色不能证明材质。
        return pending("伸缩套缺少明确塑料材质或分类依据，请核实。")
    elif name == "管套" and re.fullmatch(r"匹配\d+圆管", spec):
        candidate = "圆管管套"

    derived = categories.get(candidate) if candidate and candidate != name else None
    if derived:
        reason = f"原格品名和规格可核对目录「{candidate}」的唯一分区"
    elif not fabric and re.fullmatch(r"垫片\d*", name) and re.search(r"(?:蓝白|彩|黑|白|黄|蓝)锌", spec):
        derived, reason = "五金件", "配件垫片明确注明镀锌"
    choices = {v for v in (exact, derived, *expected) if v}
    if len(choices) > 1 or (choices and labels and not choices.intersection(labels)):
        raw["workbook_review_kind"] = "category_conflict"
        return pending("品名、原料或分区给出的类别不一致，请核实实际用途。")
    if choices:
        result, = choices
        if result in {"管材类", "裁剪明细"} or result == "面料类" and unit not in {"m", "米"}:
            return pending("目录分区与原表用途或单位不符，请核实。")
        raw["workbook_category_evidence"] = reason or "独立的单一类别分区标题"
        if fabric:
            raw["workbook_component_status"] = "material"
        return result
    if fabric:
        return pending("请确认面辅料行是用料、部位裁片还是工艺要求。")
    return pending("原表配件分区混有多类用料，请确认此行的实际类别。")


def _classify(line, section, catalog_categories):
    source = section["section_type"]
    name = _text(line["part_name"]).replace(" ", "")
    spec = line["specification"]
    if name in ("塑粉", "喷塑粉"):
        return "辅料类"
    if source == "PROFILE":
        if name == "表面处理":
            _issue(line, "表面处理行需要核实是工艺要求还是独立用料。")
            return "待核分类"
        return "管材类"
    if re.search(r"丝印|LOGO", name, re.I) and not re.search(r"贴纸|标牌", name):
        _issue(line, "请确认丝印或标志是工艺要求还是需单独采购的物料。")
        return "待核分类"
    if "珍珠棉" in name and "包材" in line["notes"]:
        return "包材类"
    if PACKAGING.search(name):
        return "包材类"
    if is_auxiliary_name(name):
        return "辅料类"
    if source == "FABRIC":
        if re.search(r"圆珠|袋口珠|绳扣", name) and POLYMER.search(line["raw_material"]):
            return "塑料件类"
        if name in {"网布", "珍珠棉", "面布", "布料"}:
            return "面料类"
        if _tagged(line["category"]) == ["辅料类"]:
            catalog = catalog_categories.get(name)
            if catalog and catalog != "辅料类":
                line["raw_values"].update(workbook_category_hint=catalog, workbook_review_kind="category_conflict")
                _issue(line, f"原表标为辅料，目录同名指向{catalog}，请核对用途与采购口径。")
            return "辅料类"
        if name in catalog_categories:
            return _resolve_mixed(line, section, name, catalog_categories)
        if re.search(r"牛津布|网布|珍珠棉|\d+D(?:\W|$)", line["raw_material"], re.I):
            return "面料类"
        return _resolve_mixed(line, section, name, catalog_categories)
    if re.search(r"塑件|塑料", name):
        return "塑料件类"
    if HARDWARE.search(name):
        return "五金件"
    labels = _text(line["category"]).replace(" ", "")
    material = _text(line["material"]).replace(" ", "")
    if POLYMER.search(spec) or POLYMER.fullmatch(material) or ("塑" in labels and re.search(r"塞|杯圈|半圆皮|长方皮|皮圈|伸缩套|管套|扶手.?左|扶手.?右|平衡块", name)):
        return "塑料件类"
    if "铝合金" in spec or "铝合金" in material:
        return "五金件"
    if name == "杂志袋":
        _issue(line, "请确认杂志袋的用料类别及组成。")
        return "待核分类"
    for label in (material, labels):
        candidates = _tagged(label)
        if len(candidates) == 1:
            return candidates[0]
    return _resolve_mixed(line, section, name, catalog_categories)


DIMENSION = r"\d+(?:\.\d+)?"
ROUND_SYMBOLS = "ΦФφØø∅⌀"


def _pipe(line, headers, settings):
    raw = line["raw_values"]
    cells = raw.pop("tube_source_columns", None)
    if cells is None:
        cells = {"E": raw.get("tube_shape", raw.get("E", "")),
                 "F": raw.get("tube_diameter", raw.get("F", "")),
                 "G": raw.get("tube_thickness", raw.get("G", ""))}
    values = [_text(v) for v in cells.values()]
    e, f, wall = (values + ["", "", ""])[:3]
    if len(values) == 4:
        e, f, wall = values[-3:]
    elif len(values) == 2:
        e, f, wall = "", e, f
    pair = rf"({DIMENSION})\s*[*×xX]\s*({DIMENSION})"
    paired = re.fullmatch(pair, e) or re.fullmatch(pair, f)
    explicit = next((shape for shape in TUBE_SHAPES if shape in e or shape in line["part_name"]), "")
    geometry = read_tube_dimensions(cells, settings.get("tube_shape") or explicit)
    if geometry:
        dimensions, wall = list(geometry.sides), geometry.wall
    elif paired:
        dimensions = list(paired.groups())
    elif NUMBER.fullmatch(e) and NUMBER.fullmatch(f):
        dimensions = [e, f]
    else:
        single = re.fullmatch(rf"[{ROUND_SYMBOLS}]?\s*({DIMENSION})", f) or re.fullmatch(rf"[{ROUND_SYMBOLS}]\s*({DIMENSION})", e)
        dimensions = [single.group(1)] if single else []
    shape = geometry.shape if geometry else settings.get("tube_shape") or explicit
    if not shape and len(dimensions) == 1 and (e in set(ROUND_SYMBOLS) or f[:1] in set(ROUND_SYMBOLS) or e[:1] in set(ROUND_SYMBOLS)):
        shape = "圆管"
    if not shape and len(dimensions) == 2:
        area = next((line["source_formulas"].get(col, "") for col, header in headers.items() if "配件面积" in header), "")
        row = line["source_row_number"]
        # 只认原表本行与截面边长一致的四边周长。长度/单耗列和约当圆公式不能证明形状。
        formula = area.upper().replace(" ", "").replace("$", "")
        sides = [re.escape(size) for size in dimensions]
        first = f"(?:{sides[0]}|E{row})" if e == dimensions[0] else sides[0]
        second = f"(?:{sides[1]}|F{row})" if f == dimensions[1] else sides[1]
        perimeter = rf"\({first}\+{second}\)\*2(?![.\d])"
        square = dimensions[0] == dimensions[1] and re.search(rf"(?<![.\dA-Z]){first}\*4(?![.\d])", formula)
        if square or re.search(perimeter, formula):
            shape = "方管" if dimensions[0] == dimensions[1] else "矩形管"
            raw["workbook_tube_shape_evidence"] = "本行配件面积公式按四边周长计算，草稿按此识别，截面以实物图纸为准。"
    if shape == "圆管" and len(dimensions) != 1:
        shape = ""
    if shape in ("椭圆管", "扁圆管") and len(dimensions) != 2:
        shape = ""
    if not NUMBER.fullmatch(wall) or not 0 < Decimal(wall) < 10:
        wall = ""
        _issue(line, "请核对管材壁厚（毫米），不能用截面边长或切割长度代替。")
    size = "*".join(dimensions)
    raw.update(tube_shape=shape or "", tube_diameter=size, tube_thickness=wall if NUMBER.fullmatch(wall) else "")
    if not size or not shape:
        _issue(line, f"请核对管材截面形状及规格，原表规格栏为 {e or '空'} / {f or '空'}。")
    if not line["material"]:
        _issue(line, "管材行和对应任务未能确定材质，请核对原表的铁、铝等要求。")
    prefix = "Φ" if shape == "圆管" else (shape + " " if shape else "")
    line["specification"] = prefix + size + (" × " + wall + " mm" if NUMBER.fullmatch(wall) else "")
    apply_workbook_pipe_inputs(line, headers)


def _powder(line, section):
    raw = line["raw_values"]
    headers = section["headers"]
    if re.search(r"氧化|电镀", line["specification"]) and not re.search(r"喷塑|涂粉", line["specification"]):
        _issue(line, "本行品名是塑粉，规格却标为氧化或电镀；请确认是否需要单独采购塑粉。")
    line.update(material="", raw_material="", length_value="", hardness="", original_material_length="",
                branch_count="", unit_consumption="", total_consumption="", unit="", budget_quantity="")
    for key in tuple(raw):
        if key.startswith("tube_"):
            raw.pop(key)
    quantity = ""
    box_columns = [col for col, name in headers.items() if name.strip() in {"箱数", "塑粉箱数"}]
    net_values = [(r["source_row_number"], col, r["raw_values"][col])
                  for r in section["lines"] if r["part_name"].strip() not in ("塑粉", "喷塑粉")
                  for col in box_columns if NUMBER.fullmatch(r["raw_values"].get(col, ""))]
    powders = sum(r["part_name"].strip() in ("塑粉", "喷塑粉") for r in section["lines"])
    if powders == len(net_values) == 1:
        row, col, amount = net_values[0]
        line["unit"] = "箱"
        line["total_consumption"] = amount
        raw["workbook_powder_net_cell"] = f"{col}{row}"
        raw.setdefault("workbook_quantity_cells", {})["total_consumption"] = f"{col}{row}"
    cells = [(col, _text(value)) for col, value in raw.items() if re.fullmatch(r"[A-Z]", col)]
    for col, value in cells:
        if value not in {"箱", "公斤", "千克", "kg", "KG"}:
            continue
        line["unit"] = value
        # 数量可能在单位前或后。优先使用明确标作采购/预算数量的列。
        for offset in (1, -1, -2):
            neighbor = chr(ord(col) + offset)
            amount = raw.get(neighbor, "")
            if NUMBER.fullmatch(amount) and re.search(r"预算|采购", headers.get(neighbor, "")):
                quantity = amount
                break
        if not quantity:
            for offset in (1, -1, -2):
                neighbor = chr(ord(col) + offset)
                if NUMBER.fullmatch(raw.get(neighbor, "")) and not re.search(r"面积|[㎡]", headers.get(neighbor, "")):
                    quantity = raw[neighbor]
                    break
        if quantity:
            refs = raw.setdefault("workbook_quantity_cells", {})
            refs["budget_quantity"] = refs["total_purchase_quantity"] = f"{neighbor}{line['source_row_number']}"
        break
    if not quantity:
        _issue(line, "请核对塑粉的采购数量及计量单位；喷涂面积仅保留为面积。")
    line["budget_quantity"] = line["total_purchase_quantity"] = quantity
    raw["accessory_color"] = line["specification"]


def _clean_material(line):
    material = _text(line.get("material"))
    if material in {"标准件", "非标件", "定制件", "五金件", "塑料件", "包材", "辅料", "外供"} or re.fullmatch(r"塑料件[及和与]包材(?:清单)?", material) or re.fullmatch(r"H[A-Z]{1,4}[-－]?[0-9]+[A-Z0-9-]*", material, re.I):
        line["material"] = ""


def _append_note(line, value):
    line["notes"] = "；".join(dict.fromkeys(v for v in (line.get("notes"), value) if v))


def _protective_foam(line):
    size = re.fullmatch(rf"珍珠棉(?:\d+[-－])?\s*({DIMENSION}\s*[*×x]\s*{DIMENSION}\s*(?:cm|mm|厘米|毫米))",
                        _text(line["part_name"]), re.I)
    if not size:
        _issue(line, "请核实成品防护珍珠棉的裁切尺寸。")
        return
    attributes = defaultdict(set)
    for token in re.split(r"[/；;]", _text(line["specification"])):
        token = token.strip()
        width = re.fullmatch(rf"({DIMENSION})\s*(?:m|米)?\s*(?:门幅|幅宽)", token, re.I)
        thickness = re.fullmatch(rf"({DIMENSION})\s*(?:mm|毫米)\s*厚(?:度)?", token, re.I)
        if width:
            attributes["workbook_packaging_width"].add(width.group(1))
        elif thickness:
            attributes["workbook_packaging_thickness"].add(thickness.group(1))
        elif re.fullmatch(r"[\u4e00-\u9fff]{1,8}色", token):
            attributes["packaging_color"].add(token)
        elif token:
            _issue(line, f"请核实成品防护珍珠棉的规格明细「{token}」。")
    for key, label in (("workbook_packaging_width", "幅宽"), ("workbook_packaging_thickness", "厚度"), ("packaging_color", "颜色")):
        values = attributes[key]
        if len(values) == 1:
            line["raw_values"][key] = values.pop()
        else:
            _issue(line, f"请核实成品防护珍珠棉的{label}。")
    line.update(part_name="成品防护珍珠棉", specification=size.group(1))


def _hardware(line, headers):
    _clean_material(line)
    raw = line["raw_values"]
    spec = _text(line["specification"])
    color = COATING.search(spec)
    if color:
        line["specification"] = spec[:color.start()].strip(" /,，") + spec[color.end():].strip(" /,，")
    direct_color = _text(_field(raw, headers, {"镀色", "颜色", "表面处理"}, "H"))
    if color or COATING.fullmatch(direct_color):
        raw["hardware_color"] = color.group() if color else direct_color
    if spec in {"φ", "Φ", "Ф", "Ø"} and NUMBER.fullmatch(raw.get("F", "")) and NUMBER.fullmatch(raw.get("G", "")):
        line["specification"] = f"Φ{raw['F']}×{raw['G']}"
    weight = line["weight_grams"]
    if NUMBER.fullmatch(weight) and Decimal(weight) > 0 and any(re.search(r"重量\s*[/（(]\s*[gG克]", h) for h in headers.values()):
        raw["unit_material_weight_kg"] = format(Decimal(weight) / 1000, "f")


def _plastic(line, headers):
    _clean_material(line)
    raw = line["raw_values"]
    spec = _text(line["specification"] or line.get("raw_material")).translate(str.maketrans("Фφ∅Ø", "ΦΦΦΦ"))
    polymer = POLYMER.search(spec)
    if polymer:
        line["material"] = polymer.group().upper()
        spec = spec[:polymer.start()] + spec[polymer.end():]
    color = re.search(r"黑色|白色|灰色|银灰色|透明|原色", spec)
    direct_color = _field(raw, headers, {"颜色"}, "H")
    if color:
        raw["plastic_color"] = color.group()
        spec = spec[:color.start()] + spec[color.end():]
    elif direct_color and len(direct_color) <= 12 and "色" in direct_color:
        raw["plastic_color"] = direct_color
    spec = spec.strip(" /,，").removeprefix("半通孔")
    fitting = re.search(r"匹配|适配|配合|配", spec)
    if fitting:
        _append_note(line, spec[fitting.start():])
        fit_value, *tail = re.split(r"--+|[;；]", spec[fitting.end():].strip(), maxsplit=1)
        if re.fullmatch(rf"(?:Φ|直径)?{DIMENSION}(?:(?:与|和|/)(?:Φ)?{DIMENSION})?(?:mm|毫米)?(?:圆管|管)?", fit_value, re.I):
            raw["tube_size"] = "Φ" + "/".join(re.findall(DIMENSION, fit_value))
        spec = spec[:fitting.start()]
        if tail:
            # “配Φ19圆管--30cm长-5mm厚/光面”同时给了适配管和套体尺寸。
            measures = re.fullmatch(rf"({DIMENSION}\s*(?:cm|mm|厘米|毫米)\s*长\s*[-/]\s*{DIMENSION}\s*(?:mm|毫米)\s*厚)(?:/.*)?", tail[0].strip(), re.I)
            if measures:
                spec = "/".join(filter(None, (spec.strip(" /"), measures.group(1))))
    spec = "/".join(piece.strip() for piece in spec.split("/") if piece.strip() and piece.strip() != "外供")
    bore = re.fullmatch(rf"(Φ{DIMENSION}(?:/{DIMENSION})?)半通孔", spec)
    if bore:
        spec = bore.group(1)
    if ("圆珠" in line.get("part_name", "") or "袋口珠" in line.get("part_name", "")):
        measured = re.search(rf"{DIMENSION}\s*[*×]\s*{DIMENSION}\s*(?:mm|毫米|cm|厘米)?", spec, re.I)
        if measured:
            spec = measured.group().strip()
    line["specification"] = spec.strip(" /,，")


def _auxiliary(line, headers):
    _clean_material(line)
    raw = line["raw_values"]
    name = line["part_name"]
    spec = _text(_field(raw, headers, {"裁片尺寸", "原材料", "规格", "规格尺寸"}, "H"))
    kept = []
    for token in re.split(r"[/；;]", _text(line.get("material"))):
        weight = re.fullmatch(rf"({DIMENSION})\s*(?:g|克)", token, re.I) if "喷胶棉" in name else None
        if weight:
            raw["workbook_gram_weight"] = weight.group(1)
        elif re.search(r"(?:请|详)?见(?:原表|附件|图)|按图|回厂|裁好|单根|单条|单个|每条|每根|长度|\d\s*(?:cm|mm|厘米|毫米)\s*长", token, re.I):
            _append_note(line, token)
        elif token:
            kept.append(token)
    line["material"] = "/".join(kept)
    if not spec:
        return
    line["specification"] = spec
    tokens = [v.strip() for v in re.split(r"[/；;]", spec) if v.strip()]
    color = _field(raw, headers, {"颜色"}, "I")
    embedded = next((v for v in tokens if re.fullmatch(r"(?:深|浅|亮|哑|墨|藏)?(?:黑|白|灰|蓝|红|黄|绿|粉|银灰|透明)色", v)), "")
    if embedded or (color and len(color) <= 24 and not re.search(r"[*×/／]", color)):
        raw["accessory_color"] = embedded or color
    if any(key in name for key in ("织带", "包边", "背带", "魔术贴", "粘扣带")):
        width = re.search(rf"{DIMENSION}\s*(?:cm|mm|厘米|毫米)", spec, re.I)
        if width:
            side = next((token for token in tokens if token in ("毛", "齿", "勾", "钩")), "")
            line["specification"] = (side + "/" if side else "") + width.group()
        if "平纹" in spec:
            line["material"] = "宽平纹" if "宽平纹" in spec else "平纹"
        for token in tokens:
            if re.search(rf"长(?:度)?\s*{DIMENSION}|{DIMENSION}(?:cm|mm|厘米|毫米)?长", token, re.I):
                _append_note(line, token)
    elif name in CORD_NAMES or "袋口绳" in name or "束口绳" in name:
        traits = [token for token in tokens if re.fullmatch(rf"(?:{DIMENSION}D|[ΦφФØ∅]{DIMENSION}(?:mm|毫米)?)", token, re.I)]
        materials = {token for token in tokens if token in {"棉", "涤棉", "涤纶", "丙纶", "尼龙", "锦纶", "PP", "PE"}}
        if len(materials) == 1 and not line["material"]:
            line["material"] = materials.pop()
        if traits:
            line["specification"] = "/".join(traits)
            for token in tokens:
                if re.fullmatch(rf"{DIMENSION}(?:cm|厘米|米|m)", token, re.I):
                    _append_note(line, "长度" + token)


def _purchase_fields(line):
    raw = line["raw_values"]
    if line.get("component_kind") in {"CUT_PIECE", "SEWN_PART"}:
        return
    per = line.get("purchase_consumption", "")
    if not (per or line.get("source_order_quantity") or line.get("total_purchase_quantity") or line.get("unit")):
        return
    line["unit_consumption"] = per
    cells = raw.get("workbook_quantity_cells", {})
    if per and cells.get("purchase_consumption"):
        cells["unit_consumption"] = cells["purchase_consumption"]
    raw["workbook_quantity"] = {key: line.get(key, "") for key in (
        "unit", "unit_consumption", "source_order_quantity", "total_purchase_quantity")}
    if any("外供" in raw.get(c, "") and not re.search(r"非外供|不外供|不是外供", raw[c]) for c in raw if re.fullmatch(r"[A-Z]+", c)):
        raw["purchase_required"] = False


def _check_amounts(line):
    """原格始终留存。说明、斜杠、日期等不得作为有效数量继续算料。"""
    raw = line["raw_values"]
    for field, ref in raw.get("workbook_quantity_cells", {}).items():
        value = line.get(field)
        if not value or NUMBER.fullmatch(str(value)):
            continue
        line[field] = ""
        evidence = raw.get("workbook_quantity", {})
        if field in evidence:
            evidence[field] = ""
        raw.setdefault("workbook_invalid_amounts", {})[field] = ref
        _issue(line, f"{ref} 不是有效的非负数量，保留原格，请核对。")


def canonicalize_import_sections(source_sections, *, overrides=None, catalog_categories=None):
    from .workbook_components import split_fabric_components

    output = {}
    catalog_categories = catalog_categories or {}
    for section in source_sections:
        fabric = section["section_type"] == "FABRIC"
        tagged = split_fabric_components(section, overrides=overrides) if fabric else (("", line) for line in section["lines"])
        first_target = None
        for component_title, line in tagged:
            raw = line["raw_values"]
            raw["workbook_source_title"] = section["title"]
            raw["workbook_source_category"] = line["category"]
            raw["workbook_source_header_row"] = section["source_header_row"]
            settings = (overrides or {}).get(line["source_row_number"], {})
            title = component_title or settings.get("section_title") or _classify(line, section, catalog_categories)
            if title in SECTION_TYPE:
                line["category"] = title
            _clean_material(line)
            if title == "管材类":
                _pipe(line, section["headers"], settings)
            elif title == "辅料类" and line["part_name"].strip() in ("塑粉", "喷塑粉"):
                _powder(line, section)
                _purchase_fields(line)
                if line["total_consumption"]:
                    raw["workbook_quantity"]["total_consumption"] = line["total_consumption"]
            elif title == "五金件":
                _hardware(line, section["headers"])
            elif title == "塑料件类":
                _plastic(line, section["headers"])
            elif title == "包材类" and "珍珠棉" in line["part_name"] and "成品防护珍珠棉" in line["notes"]:
                _protective_foam(line)
            elif title == "辅料类" and fabric:
                _auxiliary(line, section["headers"])
            if fabric:
                _purchase_fields(line)
            _check_amounts(line)
            target = output.setdefault(title, {
                "section_type": SECTION_TYPE.get(title, section["section_type"]), "title": title,
                "source_title_row": section["source_title_row"], "source_header_row": section["source_header_row"],
                "headers": section["headers"], "calculation_rows": [], "lines": [], "line_count": 0,
            })
            if first_target is None:
                first_target = target
            target["lines"].append(line)
            target["line_count"] += 1
            if raw.get("import_review_reasons"):
                raw["import_material_matching_deferred"] = True
        if first_target is not None:
            first_target["calculation_rows"].extend(section["calculation_rows"])
    return list(output.values())

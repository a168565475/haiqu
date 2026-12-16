"""必填项的取证。ERP 空值、关系失效与取不到必要资料分别交给硬规则判断。"""
import re
from collections import defaultdict

# 对齐本次的 check_material_links.py 字段约定，离线检查无需执行个人技能脚本。
CATEGORIES = {"管材类": "TUBE", "五金件": "HARDWARE", "塑料件类": "PLASTIC", "辅料类": "AUXILIARY",
              "面料类": "FABRIC", "包材类": "PACKAGING", "裁剪明细": "FABRIC_SEMI"}
INVENTORY_FIELDS = {"五金件": "source_raw_material_id", "塑料件类": "source_raw_material_id",
                    "包材类": "source_packaging_material_id", "裁剪明细": "source_cutting_material_id"}
REFERENCE_FIELDS = {"辅料类": ("source_accessory_product_name_id", "source_accessory_specification_id",
                             "source_accessory_color_id", "source_accessory_material_id"),
                    "面料类": ("source_fabric_material_id", "source_fabric_specification_id",
                             "source_fabric_width_id", "source_product_color_id")}
REQUIRED_TOGETHER = {"TUBE": {"material", "shape", "section_size", "thickness"},
                     "FABRIC": {"material", "fabric_spec", "width", "color"}}
IDENTIFYING = {"HARDWARE": {"specification", "size", "thread"}, "PLASTIC": {"specification", "model", "size", "tube_size"},
               "CARTON": {"size", "model"}, "BAG": {"size", "model"}, "PACKAGING_GENERAL": {"specification", "model"},
               "TAPE": {"specification", "width"}, "COTTON": {"specification", "thickness", "width"},
               "AUXILIARY_GENERAL": {"specification"}, "FABRIC_SEMI": {"size", "specification", "model"}}
COMPONENTS = {"CUT_PIECE", "SEWN_PART"}


def value_present(value):
    return value is not None and str(value).strip() not in {"", "/", "-", "—"}


def supply_evidence(src):
    refs = src.get("cell_refs") or {}
    fields = ("name","part","source_material","fabric_material","source_type","note","spec","weight","supply")
    values = [(src.get(k),refs.get(k)) for k in fields]
    values.extend((value,f"{col}{src['row']}") for col,value in (src.get("raw_cells") or {}).items()
                  if src.get("row") and isinstance(col,str) and re.fullmatch(r"[A-Z]{1,3}",col))
    for value, cell in values:
        text = str(value or "")
        match = re.search(r"(?<!非)(?<!不)(客供|外供|客户供料)", text)
        if match and not re.match(r"(?:的)?(?:样品|图纸|样图|色卡|色样|设计稿)",text[match.end():]):
            return match[1],cell
        if re.search(r"(?:面料|布料|布面|床面|原料|材料|配件|辅料)(?:由)?客户提供|客户提供(?:的)?(?:面料|布料|布面|床面|原料|材料|配件|辅料)", text):
            return "客供",cell
    if src.get("supply")=="客户提供":
        return "客供",refs.get("supply")
    return "",None


def supply_kind(src):
    return supply_evidence(src)[0]


def surface_process(text):
    other = re.search(r"氧化|电镀|镀锌|镀铬|不喷塑|免喷塑|本色无处理|无表面处理",text)
    spray = re.search(r"(?<!不)(?<!免)喷塑|喷粉|喷涂|粉末涂装",text)
    if other and not spray:
        return "其他工艺"
    return "喷塑" if spray and not other else ""


def observation(rule, point, field, data, actual, expected, reason, unknown=None):
    return rule, dict(point, field=field), {"draft": data, "_actual": actual, "_expected": expected,
                                           "_unknown": unknown}, reason


def material_key(value):
    return str(value or "").strip()


def product_contexts(bill, point):
    task, bom, catalog = (bill.get(k) for k in ("task_product", "bom_product", "product_catalog"))
    for rule, field, obj in (("R16", "task_product.material", task), ("R17", "bom_product.material", bom)):
        value = (obj or {}).get("material")
        data = {"filled": value_present(value)}
        if rule == "R17":
            data["matches_task"] = material_key(value) == material_key((task or {}).get("material"))
        unknown = None if obj is not None and "material" in obj else "未读到对应产品行的材质字段"
        if rule == "R17" and value_present(value) and (task is None or "material" not in task):
            unknown = "未读到任务材质，无法比对 BOM 材质"
        yield observation(rule, point, field, data, value, "已填写" if rule=="R16" else "已填写且与任务一致",
                          "核对本款成品材质", unknown)
    options = (catalog or {}).get("materials")
    required = {material_key(obj.get("material")) for obj in (task, bom) if obj and value_present(obj.get("material"))}
    catalog_ids = [(obj or {}).get("product_catalog_id") for obj in (task, bom)]
    selected = {material_key(v) for v in options if value_present(v)} if isinstance(options, list) else set()
    same_catalog = bool(catalog and catalog.get("id") and all(str(v)==str(catalog["id"]) for v in catalog_ids))
    unknown = None
    if task is None or bom is None:
        unknown = "任务或 BOM 产品行未读到，无法核实档案关联"
    elif all(catalog_ids) and (not isinstance(options, list) or not catalog):
        unknown = "选定档案的可选材质未读到"
    elif same_catalog and selected and not required:
        unknown = "缺本款已选材质，无法核实产品档案是否含该选项"
    data = {"same_catalog":same_catalog, "contains_material":bool(selected) and required <= selected}
    yield observation("R18", point, "product_catalog.materials", data,
                      {"关联一致":same_catalog,"本款材质收录":bool(selected) and bool(required) and required<=selected},
                      "任务与 BOM 关联同一成品档案，且收录本款实选材质", "核对选中产品档案的材质选项", unknown)
    quantities = {k:(obj or {}).get("quantity") for k,obj in (("task",task),("bom",bom))}
    quantities["same_product"] = bool(task and bom and task.get("id") and task["id"] == bom.get("id"))
    yield observation("R22", point, "bom_product.quantity", quantities, quantities["bom"], quantities["task"],
                      "本款 BOM 的订单数量与关联任务产品行逐款核对",
                      "未读取到可对应的任务或 BOM 产品行" if not task or not bom else None)


def catalog_context(point, line):
    snap = line.get("material_selection_snapshot") or {}
    catalog = line.get("material_catalog_id")
    exception = line.get("selection_exception") or {}
    mode = exception.get("mode")
    if not catalog and mode in {"inventory","reference"} and exception.get("confirmation") and exception.get("source"):
        if mode == "inventory":
            fields = ["source_inventory_material_id",INVENTORY_FIELDS.get(line["category"])]
            selected = any(line.get(k) for k in fields if k)
            attrs = line.get("inventory_specification_attributes") or {}
            attrs_ok = any(value_present(v) for v in attrs.values())
        else:
            fields = REFERENCE_FIELDS.get(line["category"], ())
            selected = bool(fields and line.get(fields[0]))
            attrs_ok = bool(fields) and all(line.get(k) for k in fields[1:])
        data = {"bound":bool(selected), "unit_selected":value_present(line.get("unit")), "attributes_ok":bool(attrs_ok)}
        yield observation("R20",point,"已确认替代选料",data,data,"已批准的来源实际有选档、单位和属性",
                          "按本行已确认的替代选料方式核对实存字段")
        return
    attrs = snap.get("attributes") or {}
    keys = {k for k,v in attrs.items() if value_present(v)}
    together, identifying = REQUIRED_TOGETHER, IDENTIFYING
    template = snap.get("template_key")
    if template in together:
        enough = together[template] <= keys
    elif template in identifying:
        enough = bool(identifying[template] & keys)
        if template=="AUXILIARY_GENERAL" and snap.get("category_key")=="FABRIC":
            enough = enough or {"material","color"}<=keys
    else:
        enough = False
    expected = line.get("expected_attributes") or {}
    mismatches = [k for k,v in expected.items() if value_present(v) and material_key(attrs.get(k))!=material_key(v)]
    category_ok = snap.get("category_key") == CATEGORIES.get(line["category"],"未识别分区")
    data = {"bound":bool(catalog and str(catalog)==str(snap.get("catalog_id")) and category_ok),
            "attributes_ok":enough and not mismatches, "unit_selected":bool(snap.get("unit_id"))}
    yield observation("R20",point,"material_catalog_id / material_selection_snapshot",data,
                      {**data,"目录类别正确":category_ok,"缺少或不符的属性":sorted(set(mismatches) | (together.get(template,set()) - keys))}, "目录和快照对应，选择单位和模板要求的属性", "核对本行实际选料")


def completeness_contexts(bills, items):
    by_bill = defaultdict(dict)
    for item in items:
        by_bill[item["bom"]][item["line_id"]] = item["live"]
    for num, bill in bills.items():
        point = dict(bom=num,task=bill["task"],line_id=None,row=None,cell="",sheet=bill.get("sheet"),sha256=None)
        yield from product_contexts(bill,point)
    for item in items:
        line, src = item["live"], item["source"] or {}
        role = line["role"]
        texts = [str(src.get(k) or "") for k in ("name","source_material","note","spec","color","surface_treatment")]
        if role not in COMPONENTS:
            supply, cell = supply_evidence(src)
            if supply:
                actual = line.get("purchase_required")
                yield observation("R15",dict(item,cell=cell or item.get("cell","")),"purchase_required",{"supply":supply,"purchase_required":actual},
                                  actual,False,"原表注明供料方，检查采购标志",
                                  "详情未读到是否采购" if "purchase_required" not in line else None)
            yield from catalog_context(item,line)
        if line.get("category")=="管材类" and role not in COMPONENTS:
            treatment = surface_process(str(src.get("tube_treatment") or " ".join(texts)))
            if treatment != "其他工艺":
                actual = line.get("tube_coating_color")
                yield observation("R19",item,"tube_coating_color",{"filled":value_present(actual)},actual,"填写该管适用的喷塑色",
                                  "核对管材喷塑颜色", "原格未能确定此管采用的表面处理" if not treatment
                                  else "未读取喷塑色字段" if "tube_coating_color" not in line else None)
        if role == "CUT_PIECE":
            rows = by_bill[item["bom"]]
            fabric_id, parent_id = line.get("fabric_source_line_id"),line.get("parent_part_id")
            fabric, parent = rows.get(fabric_id) or {}, rows.get(parent_id) or {}
            category = fabric.get("category")
            valid_fabric = category in {"面料类","辅料类"} and fabric.get("role")=="MATERIAL"
            if valid_fabric and fabric.get("material_catalog_id"):
                snapshot = fabric.get("material_selection_snapshot") or {}
                valid_fabric = (snapshot.get("processing_state")=="RAW"
                                and snapshot.get("category_key")=={"面料类":"FABRIC","辅料类":"AUXILIARY"}[category])
            if category == "辅料类":
                unit = str((fabric.get("material_selection_snapshot") or {}).get("unit_name") or fabric.get("unit") or "").strip().lower()
                if unit in {"个","颗","只","副","套","千只"}:
                    valid_fabric = False
            valid_parent = parent.get("role")=="SEWN_PART"
            data = {"fabric":valid_fabric, "parent":valid_parent}
            yield observation("R21",item,"fabric_source_line_id / parent_part_id",data,data,
                              "本 BOM 的面料行和父部位均有效","逐个解析裁片两条关联")

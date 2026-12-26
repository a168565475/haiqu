"""旧写法清理：找出写法不规范和只差写法的属性选项，算出改成什么、哪些单据在用、改完会不会撞。只读。

规则和新录入的选项同一套（writing.py）。单据只存文字、不存选项编号，所以按“品名编号 + 属性 + 原文”去各表的选料快照里找。
"""
from collections import defaultdict
from copy import copy
import hashlib
import json
import re

from django.apps import apps
from django.db.models import JSONField
from rest_framework.exceptions import ValidationError

from .definitions import CATEGORY_CHOICES, TEMPLATES
from .models import MaterialAttributeValue, MaterialCatalog
from .writing import DIAMETER, ROUND_TUBE, compare_key, display_value


DIAMETERS, MULTIPLY, CHARACTERS, DUPLICATES = "1 直径符号换成∅", "2 乘号换成*", "3 全角字符或多余空格", "4 重复合并"
COLORS = "5 颜色名（默认不动）"  # 颜色另有色卡、色号的身份规则，单独问
NAMES, TUBES, BARE = "6 品名", "7 配圆管的写法", "8 塑料件只写了一个数字"
# 塑料件规格只写“19”的，说的是配多粗的圆管。2026-12-26 对过正式站：在用的 18 个，同一张 BOM 里都有同样粗的圆管。
TUBE_SIZES = {"13", "14", "15", "16", "18", "19", "22", "24", "25"}
NOT_ON_TUBES = ("杯圈", "螺母盖", "弹簧套", "钢筋套")
# 对照表：{(品名编号, 属性, 旧): 新}。属性是 NAME 的指品名本身，新值是 None 的指这个属性整个去掉。
NAME = ""
NAME_TEXTS = ("part_name", "part_name_snapshot", "material_name_snapshot")
# 日志、对话、获客这些不是业务单据：日志要保留当时的原样，其余和物料无关。
NOT_DOCUMENTS = {"audit", "assistant", "assistant_api", "outreach", "mailer", "crm", "knowledge_base", "journal_mcp", "wecom",
                 "ai_gateway", "codex_connection", "email_accounts", "preferences", "sessions", "admin", "workflow", "attendance"}


def field_label(catalog, key, scope="BASE"):
    if scope == "SPRAY":
        return "喷塑颜色" if key == "color" else f"喷塑{key}"
    fields = TEMPLATES[catalog.template_key]["fields"] if catalog else []
    return next((item["label"] for item in fields if item["key"] == key), key)


SELECTED = ("material_selection_snapshot", "material_selection")
SPECIFICATION = ("fabric_spec", "specification", "section_size", "size", "model", "width")  # 单据上的“规格”由这些拼成
BOM_FIELDS = {"tube_shape": "shape", "tube_diameter": "section_size", "tube_thickness": "thickness", "fabric_width": "width"}


def chosen(value):
    """这一层自己带的选料：[(键, 品名编号, 属性)]。没填完的 BOM 行里，编号写在外面一层。"""
    found = []
    for key in SELECTED:
        selected = value.get(key)
        if isinstance(selected, dict) and isinstance(selected.get("attributes"), dict):
            if catalog := selected.get("catalog_id") or value.get("material_catalog_id"):
                found.append((key, str(catalog), selected["attributes"]))
    return found


def selections(value):
    """一段 JSON 里的全部选料，不管套了几层。"""
    if isinstance(value, dict):
        if "catalog_id" in value and isinstance(value.get("attributes"), dict):
            yield value
        for key, catalog, attributes in chosen(value):
            if "catalog_id" not in value[key]:
                yield {"catalog_id": catalog, "attributes": attributes}
        for item in value.values():
            yield from selections(item)
    elif isinstance(value, list):
        for item in value:
            yield from selections(item)


def _new_attributes(catalog, attributes, mapping):
    result = {key: mapping.get((str(catalog), key, text), text) if isinstance(text, str) else text for key, text in attributes.items()}
    return {key: text for key, text in result.items() if text is not None}


def _new_display_name(selected, attributes, name):
    """显示名是“品名 / 各属性 / 单位”。按位置换，不能按字找：规格是“2”的，单靠找字会改到别处。"""
    old = selected["display_name"]
    color = " ".join(filter(None, (selected.get("color_card"), selected.get("color_code"), selected.get("color_name"))))
    def written(name, values):
        return " / ".join([str(name), *(color if key == "color" and color else str(text) for key, text in values.items()),
                           str(selected.get("unit_name"))])
    if written(selected.get("name"), selected["attributes"]) == old:
        return written(name, attributes)
    padded = f" / {old} / "
    for before, after in ((selected.get("name"), name), *((text, attributes.get(key)) for key, text in selected["attributes"].items())):
        if before != after:
            padded = padded.replace(f" / {before} / ", f" / {after} / " if after else " / ", 1)
    return padded[3:-3]


def _copied_texts(catalog, attributes, mapping):
    """选料旁边另存的材质、规格文字：{栏目: {旧: 新}}。"""
    new = _new_attributes(catalog, attributes, mapping)
    if new == attributes:
        return {}
    texts = defaultdict(dict)
    for key, text in attributes.items():
        if key in new and new[key] != text:
            texts["specification" if key in SPECIFICATION else key][text] = new[key]
    for keys in (tuple(key for key in SPECIFICATION if attributes.get(key)), tuple(attributes)):
        joined, after = (" / ".join(str(values[key]) for key in keys if key in values) for values in (attributes, new))
        if joined != after:
            texts["specification"][joined] = after
    for field, key in BOM_FIELDS.items():
        if new.get(key) != attributes.get(key):
            texts[field][attributes[key]] = new[key]
    return dict(texts)


def _name_texts(value, catalog, mapping):
    found = {}
    for field in NAME_TEXTS:
        if isinstance(value.get(field), str) and (new := mapping.get((catalog, NAME, value[field]))):
            found.setdefault("part_name", {})[value[field]] = found.setdefault("material_name", {})[value[field]] = new
    return found


def _with_texts(value, texts):
    """只换认得的栏目，遇到自己带选料的下一层就停，那一层按它自己的选料换。"""
    if isinstance(value, list):
        return [_with_texts(item, texts) for item in value]
    if not isinstance(value, dict) or chosen(value) or "catalog_id" in value:
        return value
    if set(value) >= {"key", "value"} and isinstance(value["value"], str):
        return {**value, "value": texts.get(value["key"], {}).get(value["value"], value["value"])}
    return _siblings(value, texts)


def _siblings(value, texts):
    return {key: texts.get(key.removesuffix("_snapshot"), {}).get(item, item) if isinstance(item, str)
            else item if key in SELECTED else _with_texts(item, texts) for key, item in value.items()}


def _with_identity(result):
    from apps.inventory.catalog_stock_identity import build_catalog_stock_identity
    snapshot = result["identity_snapshot"]
    selected = snapshot["material_selection_snapshot"]
    identity = build_catalog_stock_identity(material_catalog_id=selected["catalog_id"], material_selection_snapshot=selected,
                                            raw_bar_length_m=snapshot.get("raw_bar_length_m"))
    return {**result, "identity_key": identity["identity_key"], "identity_snapshot": identity["identity_snapshot"]}


def rewritten(value, mapping):
    """旧写法换成新写法，返回副本：选料本身、旁边另存的材质规格文字、按选料算出来的库存身份。别的内容不动。"""
    if isinstance(value, list):
        return [rewritten(item, mapping) for item in value]
    if not isinstance(value, dict):
        return value
    result = {key: rewritten(item, mapping) for key, item in value.items()}
    if "catalog_id" in value and isinstance(value.get("attributes"), dict):
        result["attributes"] = _new_attributes(value["catalog_id"], value["attributes"], mapping)
        if name := value.get("name"):
            result["name"] = mapping.get((str(value["catalog_id"]), NAME, name), name)
        if (result["attributes"], result.get("name")) != (value["attributes"], name) and isinstance(value.get("display_name"), str):
            result["display_name"] = _new_display_name(value, result["attributes"], result.get("name"))
    for key, catalog, attributes in chosen(value):
        if "catalog_id" not in value[key]:
            result[key] = {**result[key], "attributes": _new_attributes(catalog, attributes, mapping)}
        if texts := {**_copied_texts(catalog, attributes, mapping), **_name_texts(value, catalog, mapping)}:
            result = _siblings(result, texts)
    if "identity_key" in value and result.get("identity_snapshot") != value.get("identity_snapshot"):
        result = _with_identity(result)
    return result


def document_selections():
    """业务表里的全部选料：(表名, 单据行编号, 选料)。"""
    for model in apps.get_models():
        if model._meta.app_label in NOT_DOCUMENTS or not model._meta.managed:
            continue
        fields = [field.name for field in model._meta.concrete_fields if isinstance(field, JSONField)]
        if not fields:
            continue
        for pk, *values in model._base_manager.values_list("pk", *fields).iterator(chunk_size=500):
            for selected in selections(values):
                yield model._meta.label, str(pk), selected


def document_uses():
    """{(品名编号, 属性, 原文): {表名: {单据行编号}}}。"""
    uses = defaultdict(lambda: defaultdict(set))
    for table, pk, selected in document_selections():
        catalog = str(selected["catalog_id"])
        for key, text in selected["attributes"].items():
            uses[catalog, key, text][table].add(pk)
        if selected.get("name"):
            uses[catalog, NAME, selected["name"]][table].add(pk)
    return uses


def _repeated_fits():
    """“适配管材尺寸”和规格里写的是同一个数，例如规格“配19圆管”又另写适配“19”。同一种料会因此分成两份，去掉多写的那个。"""
    found = defaultdict(list)
    for _, _, selected in document_selections():
        if fit := selected["attributes"].get("tube_size"):
            tubes = re.findall(r"∅(\d+(?:\.\d+)?)圆管", display_value(selected["attributes"].get("specification", "")))
            found[str(selected["catalog_id"]), fit].append(tubes == [display_value(fit).removeprefix("∅")])
    return {key for key, same in found.items() if all(same)}


def final_text(option):
    text = display_value(option.value, option.field_key)
    catalog = option.catalog
    if option.scope == "BASE" and catalog.category_key == "PLASTIC" and option.field_key == "specification":
        size = re.fullmatch(r"∅?(\d+)", text)
        if size and size[1] in TUBE_SIZES and not any(word in catalog.name for word in NOT_ON_TUBES):
            return f"配∅{size[1]}圆管"
    return text


def _batch(option):
    value = option.value
    if final_text(option) != display_value(value, option.field_key):
        return BARE
    if option.field_key == "color":
        return COLORS
    if ROUND_TUBE.search(re.sub(f"[{DIAMETER}]", "∅", value)) or re.search("(配置|适配)", value):
        return TUBES
    if any(char in value for char in DIAMETER):
        return DIAMETERS
    return MULTIPLY if re.search(r"\d\s*[×xXｘＸ＊]\s*[\d∅]|\d\s+\*|\*\s+[\d∅]", value) else CHARACTERS


def _identity(option):
    return (option.catalog_id, option.scope, option.field_key,
            compare_key(option.parent.value, "shape") if option.parent_id else "", option.color_card, option.color_code)


def cleanup_entries(options, uses):
    """每个要动的选项一条：原来写什么、改成什么、属于哪一批。"""
    active = [option for option in options if option.archived_at is None and option.catalog.archived_at is None]
    used = lambda option: sum(map(len, uses.get((str(option.catalog_id), option.field_key, option.value), {}).values()))
    entries, grouped = [], defaultdict(list)
    for option in active:
        if not option.product_color_id:  # 色卡里的颜色按色卡编号认，不按文字
            grouped[(*_identity(option), compare_key(final_text(option), option.field_key))].append(option)
    merged, repeated = set(), _repeated_fits()
    for option in options:
        if option.field_key == "tube_size" and (str(option.catalog_id), option.value) in repeated:
            merged.add(option.pk)
            entries.append((TUBES, option, None, "规格里已经写了配多粗的管，去掉重复的"))
    for members in grouped.values():
        members = [option for option in members if option.pk not in merged]
        if len(members) < 2:
            continue
        in_use = [option for option in members if used(option)]
        # 只有一个在用的留它；都在用或都没用的，留写法规范的，再看谁用得多、谁先建。
        keep = in_use[0] if len(in_use) == 1 else min(members, key=lambda option: (
            option.value != final_text(option), -used(option), option.created_at))
        final = final_text(keep)
        merged.update(option.pk for option in members)
        for option in sorted(members, key=lambda option: option.pk != keep.pk):
            if option.pk != keep.pk or option.value != final:
                entries.append((DUPLICATES, option, final, "合并到" if option.pk != keep.pk else "留下，改写法"))
    for option in options:
        final = final_text(option)
        if option.pk in merged or option.value == final or option.product_color_id:
            continue
        if option in active:
            entries.append((_batch(option), option, final, ""))
        elif used(option):
            entries.append((_batch(option), option, final, "已停用的选项，旧单据还在用"))
    return entries


def name_entries(uses):
    """品名本身的写法：(档案, 原来的, 改成, 说明)。已归档的品名，旧单据还在用的才改。"""
    result, catalogs = [], {str(catalog.pk): catalog for catalog in MaterialCatalog.objects.order_by("created_at", "id")}
    for catalog in catalogs.values():
        final = display_value(catalog.name)
        used = uses.get((str(catalog.pk), NAME, catalog.name))
        if final != catalog.name and (catalog.archived_at is None or used):
            result.append((catalog, catalog.name, final, "已停用的品名，旧单据还在用" if catalog.archived_at else ""))
    # 档案后来改过名的，单据里还是当时的老名字。只统一写法，不换成新名字。
    for catalog, key, text in uses:
        if key == NAME and catalog in catalogs and text != catalogs[catalog].name and display_value(text) != text:
            result.append((catalogs[catalog], text, display_value(text), f"档案现在叫“{catalogs[catalog].name}”，旧单据里还是老名字"))
    return result


def _name_clashes(names):
    final = {catalog.pk: new for catalog, before, new, _ in names if before == catalog.name}
    found = defaultdict(list)
    for pk, category, name in MaterialCatalog.objects.filter(archived_at__isnull=True).values_list("pk", "category_key", "name"):
        found[category, final.get(pk, name)].append(name)
    return [" ＝ ".join(rows) for rows in found.values() if len(rows) > 1]


def _duplicate_bom_lines(mapping):
    from apps.boms.duplicate_lines import _material_key
    from apps.boms.models import BomLine
    found = defaultdict(list)
    for line in BomLine.objects.select_related("section__bom").filter(material_catalog__isnull=False, section__bom__archived_at__isnull=True):
        changed = copy(line)
        changed.material_selection_snapshot = rewritten(line.material_selection_snapshot, mapping)
        for state, item in (("before", line), ("after", changed)):
            if key := _material_key(item):
                found[state, line.section_id, key, line.purchase_required].append(line)
    return [f"{lines[0].section.bom.bom_number} {lines[0].section.title}第 {'、'.join(str(line.line_number) for line in lines)} 行"
            for (state, section, key, purchase), lines in found.items()
            if state == "after" and len(lines) > 1 and len(lines) > len(found.get(("before", section, key, purchase), []))]


def _stock_clashes(mapping):
    from apps.inventory.catalog_stock_identity import build_catalog_stock_identity
    from apps.inventory.models import PublicStockBalance
    found, broken = defaultdict(list), []
    for balance in PublicStockBalance.objects.all():
        selected = (balance.identity_snapshot or {}).get("material_selection_snapshot")
        if not selected:
            continue
        try:
            new = rewritten(selected, mapping)
            key = build_catalog_stock_identity(material_catalog_id=new["catalog_id"], material_selection_snapshot=new,
                                               raw_bar_length_m=balance.identity_snapshot.get("raw_bar_length_m"))["identity_key"]
        except (ValidationError, KeyError) as error:
            if new != selected:
                broken.append(f"{selected.get('display_name')}：{error}")
            continue
        found[balance.stock_kind, key, balance.unit_id, balance.zone_id, balance.quality].append(selected.get("display_name"))
    return [" ＝ ".join(names) for names in found.values() if len(names) > 1], broken


def _purchase_clashes(mapping):
    from apps.procurement.models import PurchaseGroupLine
    from apps.procurement.multi_bom_sources import purchase_merge_key
    found = defaultdict(list)
    for line in PurchaseGroupLine.objects.select_related("purchase_group__production_task").filter(purchase_group__archived_at__isnull=True):
        try:
            before, after = (purchase_merge_key(snapshot) for snapshot in (line.source_snapshot, rewritten(line.source_snapshot, mapping)))
        except (ValidationError, KeyError, TypeError):
            continue
        found[line.purchase_group_id, after].append((before, line))
    return [f"{rows[0][1].purchase_group.production_task.task_number}：{rows[0][1].source_snapshot.get('part_name_snapshot')}"
            for rows in found.values() if len({before for before, _ in rows}) > 1]


def _option_clashes(options, entries):
    """改完以后，同一品名同一属性下还有两个一模一样、又不在合并名单里的。"""
    final = {option.pk: (new, batch) for batch, option, new, _ in entries}
    found = defaultdict(list)
    for option in options:
        if not option.product_color_id:
            new, batch = final.get(option.pk, (option.value, ""))
            found[option.catalog_id, option.scope, option.field_key, option.parent_id, option.color_card, option.color_code, new].append(
                (option, batch))
    return [f"{rows[0][0].catalog.name} {field_label(rows[0][0].catalog, rows[0][0].field_key, rows[0][0].scope)}："
            + " ＝ ".join(option.value + ("（已停用）" if option.archived_at else "") for option, _ in rows)
            for rows in found.values() if len(rows) > 1 and not any(batch == DUPLICATES for _, batch in rows)]


def _look_alikes(options, entries):
    """去掉空格和括号才一样的：可能是同一个，也可能不是，只列出来给人看。"""
    final = {option.pk: new for _, option, new, _ in entries}
    found = defaultdict(dict)
    for option in options:
        if option.archived_at is None and option.catalog.archived_at is None and not option.product_color_id:
            text = final.get(option.pk, option.value)
            found[(*_identity(option), re.sub(r"[\s()]", "", compare_key(text, option.field_key)))][compare_key(text, option.field_key)] = (option, text)
    result = []
    for rows in found.values():
        if len(rows) > 1:
            option = next(iter(rows.values()))[0]
            result.append({"category": option.catalog.get_category_key_display(), "name": option.catalog.name,
                           "field": field_label(option.catalog, option.field_key, option.scope),
                           "values": [text for _, text in rows.values()]})
    return result


def _bare_numbers(options, uses):
    """塑料件规格只写了一个数字的。认不出是配管的，列出来由人定。"""
    return [{"name": option.catalog.name, "value": option.value, "bom_lines": len(uses.get(
                (str(option.catalog_id), option.field_key, option.value), {}).get("boms.BomLine", ()))}
            for option in options if option.archived_at is None and option.catalog.archived_at is None
            and option.catalog.category_key == "PLASTIC" and option.field_key == "specification"
            and final_text(option) == option.value and re.fullmatch(r"\d+(\.\d+)?", option.value)]


def build_plan():
    options = list(MaterialAttributeValue.objects.select_related("catalog", "parent").order_by("created_at", "id"))
    uses = document_uses()
    entries, names = cleanup_entries(options, uses), name_entries(uses)
    mapping = {(str(option.catalog_id), option.field_key, option.value): new for _, option, new, _ in entries if option.value != new}
    mapping.update({(str(catalog.pk), NAME, before): new for catalog, before, new, _ in names})
    categories = dict(CATEGORY_CHOICES)
    from apps.boms.models import BomLine
    bom_of = {str(pk): str(bom) for pk, bom in BomLine.objects.values_list("pk", "section__bom_id")}
    rows, documents = [], defaultdict(set)
    for batch, option, new, note in entries:
        tables = uses.get((str(option.catalog_id), option.field_key, option.value), {})
        for table, pks in tables.items():
            documents[table] |= pks
        rows.append({
            "batch": batch, "option_id": str(option.pk), "category": categories.get(option.catalog.category_key, option.catalog.category_key),
            "name": option.catalog.name, "field": field_label(option.catalog, option.field_key, option.scope), "field_key": option.field_key,
            "before": option.value, "after": new, "note": note, "catalog_id": str(option.catalog_id), "boms": len({bom_of[pk] for pk in tables.get("boms.BomLine", ())}),
            "leftover": bool(new and re.search(r"[×xX]\s*\d", new)),  # 规则只认数字之间的乘号，“5cmx27”这种还夹着 x
            "uses": {table: sorted(pks) for table, pks in sorted(tables.items())},
        })
    for catalog, before, new, note in names:
        tables = uses.get((str(catalog.pk), NAME, before), {})
        for table, pks in tables.items():
            documents[table] |= pks
        rows.append({
            "batch": NAMES, "option_id": str(catalog.pk), "category": categories.get(catalog.category_key, catalog.category_key),
            "name": catalog.name, "field": "品名", "field_key": NAME, "before": before, "after": new, "note": note,
            "catalog_id": str(catalog.pk), "boms": len({bom_of[pk] for pk in tables.get("boms.BomLine", ())}), "leftover": False,
            "uses": {table: sorted(pks) for table, pks in sorted(tables.items())},
        })
    rows.sort(key=lambda row: (row["batch"], row["category"], row["name"], row["field"], row["after"] or "", row["before"]))
    known = {(str(option.catalog_id), option.field_key, option.value) for option in options}
    catalogs = {str(catalog.pk): catalog for catalog in MaterialCatalog.objects.all()}
    stock, broken = _stock_clashes(mapping)
    content = [[row["batch"], row["option_id"], row["before"], row["after"], row["uses"]] for row in rows]
    return {
        "fingerprint": hashlib.sha256(json.dumps(content, ensure_ascii=False, sort_keys=True).encode()).hexdigest(),
        "active_options": sum(option.archived_at is None and option.catalog.archived_at is None for option in options),
        "rows": rows, "documents": {table: len(pks) for table, pks in sorted(documents.items())},
        "clashes": {"两条库存会变成一条": stock, "库存身份算不出来": broken, "同一张 BOM 里两行会变成一样": _duplicate_bom_lines(mapping),
                    "同一张采购单里两行会变成一样": _purchase_clashes(mapping), "两个选项会变成一样": _option_clashes(options, [entry for entry in entries if entry[2]]),
                    "两个品名会变成一样": _name_clashes(names)},
        "look_alikes": _look_alikes(options, [entry for entry in entries if entry[2]]),
        "bare_numbers": _bare_numbers(options, uses),
        "unknown": sorted(({"name": catalogs[catalog].name if catalog in catalogs else "品名已不存在", "field": field_label(catalogs.get(catalog), key), "value": text,
                            "bom_lines": len(tables["boms.BomLine"])}
                           for (catalog, key, text), tables in uses.items()
                           if key and "boms.BomLine" in tables and (catalog, key, text) not in known), key=lambda row: (row["field"], row["name"], row["value"])),
    }

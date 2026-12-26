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
from .writing import DIAMETER, compare_key, display_value


DIAMETERS, MULTIPLY, CHARACTERS, DUPLICATES = "1 直径符号换成∅", "2 乘号换成*", "3 全角字符或多余空格", "4 重复合并"
COLORS = "5 颜色名（默认不动）"  # 颜色另有色卡、色号的身份规则，单独问
# 日志、对话、获客这些不是业务单据：日志要保留当时的原样，其余和物料无关。
NOT_DOCUMENTS = {"audit", "assistant", "assistant_api", "outreach", "mailer", "crm", "knowledge_base", "journal_mcp", "wecom",
                 "ai_gateway", "codex_connection", "email_accounts", "preferences", "sessions", "admin", "workflow", "attendance"}


def field_label(catalog, key, scope="BASE"):
    if scope == "SPRAY":
        return "喷塑颜色" if key == "color" else f"喷塑{key}"
    fields = TEMPLATES[catalog.template_key]["fields"] if catalog else []
    return next((item["label"] for item in fields if item["key"] == key), key)


def selections(value):
    """一段 JSON 里的全部选料快照，不管套了几层。"""
    if isinstance(value, dict):
        if "catalog_id" in value and isinstance(value.get("attributes"), dict):
            yield value
        for item in value.values():
            yield from selections(item)
    elif isinstance(value, list):
        for item in value:
            yield from selections(item)


def rewritten(value, mapping):
    """把快照里的旧写法换成新写法，返回副本；别的内容不动。"""
    if isinstance(value, list):
        return [rewritten(item, mapping) for item in value]
    if not isinstance(value, dict):
        return value
    result = {key: rewritten(item, mapping) for key, item in value.items()}
    if "catalog_id" in value and isinstance(value.get("attributes"), dict):
        for key, text in value["attributes"].items():
            new = mapping.get((str(value["catalog_id"]), key, text)) if isinstance(text, str) else None
            if new:
                result["attributes"][key] = new
                if isinstance(result.get("display_name"), str):
                    result["display_name"] = result["display_name"].replace(text, new)
    return result


def document_uses():
    """{(品名编号, 属性, 原文): {表名: {单据行编号}}}，扫全部业务表。"""
    uses = defaultdict(lambda: defaultdict(set))
    for model in apps.get_models():
        if model._meta.app_label in NOT_DOCUMENTS or not model._meta.managed:
            continue
        fields = [field.name for field in model._meta.concrete_fields if isinstance(field, JSONField)]
        if not fields:
            continue
        for pk, *values in model._base_manager.values_list("pk", *fields).iterator(chunk_size=500):
            for selected in selections(values):
                for key, text in selected["attributes"].items():
                    uses[str(selected["catalog_id"]), key, text][model._meta.label].add(str(pk))
    return uses


def _batch(option):
    value = option.value
    if option.field_key == "color":
        return COLORS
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
            grouped[(*_identity(option), compare_key(option.value, option.field_key))].append(option)
    merged = set()
    for members in grouped.values():
        if len(members) < 2:
            continue
        in_use = [option for option in members if used(option)]
        # 只有一个在用的留它；都在用或都没用的，留写法规范的，再看谁用得多、谁先建。
        keep = in_use[0] if len(in_use) == 1 else min(members, key=lambda option: (
            option.value != display_value(option.value, option.field_key), -used(option), option.created_at))
        final = display_value(keep.value, keep.field_key)
        merged.update(option.pk for option in members)
        for option in sorted(members, key=lambda option: option.pk != keep.pk):
            if option.pk != keep.pk or option.value != final:
                entries.append((DUPLICATES, option, final, "合并到" if option.pk != keep.pk else "留下，改写法"))
    for option in options:
        final = display_value(option.value, option.field_key)
        if option.pk in merged or option.value == final or option.product_color_id:
            continue
        if option in active:
            entries.append((_batch(option), option, final, ""))
        elif used(option):
            entries.append((_batch(option), option, final, "已停用的选项，旧单据还在用"))
    return entries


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


def build_plan():
    options = list(MaterialAttributeValue.objects.select_related("catalog", "parent").order_by("created_at", "id"))
    uses = document_uses()
    entries = cleanup_entries(options, uses)
    mapping = {(str(option.catalog_id), option.field_key, option.value): new for _, option, new, _ in entries if option.value != new}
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
            "before": option.value, "after": new, "note": note, "boms": len({bom_of[pk] for pk in tables.get("boms.BomLine", ())}),
            "leftover": bool(re.search(r"[×xX]\s*\d", new)),  # 规则只认数字之间的乘号，“5cmx27”这种还夹着 x
            "uses": {table: sorted(pks) for table, pks in sorted(tables.items())},
        })
    rows.sort(key=lambda row: (row["batch"], row["category"], row["name"], row["field"], row["after"], row["before"]))
    known = {(str(option.catalog_id), option.field_key, option.value) for option in options}
    catalogs = {str(catalog.pk): catalog for catalog in MaterialCatalog.objects.all()}
    stock, broken = _stock_clashes(mapping)
    content = [[row["batch"], row["option_id"], row["before"], row["after"], row["uses"]] for row in rows]
    return {
        "fingerprint": hashlib.sha256(json.dumps(content, ensure_ascii=False, sort_keys=True).encode()).hexdigest(),
        "active_options": sum(option.archived_at is None and option.catalog.archived_at is None for option in options),
        "rows": rows, "documents": {table: len(pks) for table, pks in sorted(documents.items())},
        "clashes": {"两条库存会变成一条": stock, "库存身份算不出来": broken, "同一张 BOM 里两行会变成一样": _duplicate_bom_lines(mapping),
                    "同一张采购单里两行会变成一样": _purchase_clashes(mapping), "两个选项会变成一样": _option_clashes(options, entries)},
        "look_alikes": _look_alikes(options, entries),
        "unknown": sorted(({"name": catalogs[catalog].name if catalog in catalogs else "品名已不存在", "field": field_label(catalogs.get(catalog), key), "value": text,
                            "bom_lines": len(tables["boms.BomLine"])}
                           for (catalog, key, text), tables in uses.items()
                           if "boms.BomLine" in tables and (catalog, key, text) not in known), key=lambda row: (row["field"], row["name"], row["value"])),
        "catalog_names": sorted(({"category": categories.get(key, key), "before": name, "after": display_value(name)}
                                 for key, name in MaterialCatalog.objects.filter(archived_at__isnull=True).values_list("category_key", "name")
                                 if name != display_value(name)), key=lambda row: (row["category"], row["before"])),
    }

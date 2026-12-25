"""BOM 草稿里没填完的行：填了什么原样存下，不检查也不核算，确认时才要求补全。

页面保存时把没填完的行标上 save_unfinished，读回来是 unfinished；名字分开，旧页面把读到的原样交回时不会误标。整行内容存在 raw_values["unfinished_input"]，读取时盖在这一行上面，
所以重新打开看到的就是上次填的。行本身仍是一条真实的 BomLine，图片、顺序和编号照常；
原来已填完、后来改成没填完的行，行上保留上一次填完时的数。
"""
import json
from uuid import UUID

from rest_framework import serializers


KEY = "unfinished_input"
MAX_BYTES = 20000
# 只用来把这一行再显示出来，下次保存仍按选料重新核对，不会当成依据。
DISPLAY_FIELDS = ("material_selection_snapshot",)
LINKS = (("fabric_source_client_key", "fabric_source_line_id"), ("parent_part_client_key", "parent_part_id"))
NOT_STORED = {"id", "client_key", "draft_image_ids", "save_unfinished"}


def is_unfinished(line):
    """数据库里的行，或保存时解析出来的行。"""
    if isinstance(line, dict):
        return KEY in line
    return KEY in (line.raw_values or {})


def _uuid(value, label):
    if value in (None, ""):
        return None
    try:
        return UUID(str(value))
    except ValueError as error:
        raise serializers.ValidationError(f"{label}无效，请刷新后重试。") from error


def parse_unfinished(data, fields):
    """只认已有字段，大小有上限；编号和图片照常处理，其余不检查。"""
    names = [name for name, field in fields.items() if not field.read_only and name not in NOT_STORED]
    stored = {name: data[name] for name in (*names, *DISPLAY_FIELDS) if name in data}
    try:
        size = len(json.dumps(stored, ensure_ascii=False).encode())
    except (TypeError, ValueError) as error:
        raise serializers.ValidationError("这一行内容无法保存，请刷新后重试。") from error
    if size > MAX_BYTES:
        raise serializers.ValidationError("这一行内容太长，请缩短备注后再保存。")
    images = data.get("draft_image_ids") or []
    if not isinstance(images, list) or len(images) > 20:
        raise serializers.ValidationError("每条用料明细最多保留 20 张图片。")
    line = {KEY: stored, "client_key": _uuid(data.get("client_key"), "用料明细的临时标识"),
            "draft_image_ids": [_uuid(value, "草稿图片") for value in images]}
    if data.get("id"):
        line["id"] = _uuid(data["id"], "用料明细")
    return line


def mark_dependents(sections):
    """裁片用的面料或所属部位没填完，裁片也先原样存下，不能去核对一条还没填完的来源。"""
    lines = [line for section in sections if isinstance(section, dict)
             for line in section.get("lines") or [] if isinstance(line, dict)]
    unfinished = {str(line[key]) for line in lines if line.get("save_unfinished") for key in ("id", "client_key") if line.get(key)}
    changed = bool(unfinished)
    while changed:
        changed = False
        for line in lines:
            if not line.get("save_unfinished") and any(str(line.get(name) or "") in unfinished for pair in LINKS for name in pair):
                line["save_unfinished"] = changed = True
                unfinished.update(str(line[key]) for key in ("id", "client_key") if line.get(key))


def finished_sections(sections):
    return [{**section, "lines": [line for line in section["lines"] if not is_unfinished(line)]} for section in sections]


def store_unfinished(line, stored):
    """新行只记品名和部位类型，已有行保留上次填完时的数，页面显示以存下的内容为准。"""
    if line._state.adding:
        line.part_name = str(stored.get("part_name") or "").strip()[:300]
        kind = stored.get("component_kind")
        line.component_kind = kind if kind in ("CUT_PIECE", "SEWN_PART") else ""
    line.raw_values = {**(line.raw_values or {}), KEY: stored}


def link_saved_lines(lines, saved_by_client_key):
    """同一次保存里的新行这时有了正式编号，临时标识下次打开就失效，要换掉。"""
    for line in filter(is_unfinished, lines):
        stored = dict(line.raw_values[KEY])
        for client_field, id_field in LINKS:
            source = saved_by_client_key.get(_safe_uuid(stored.pop(client_field, None)))
            if source is not None:
                stored[id_field] = str(source.pk)
        line.raw_values = {**line.raw_values, KEY: stored}


def relink_copied_lines(copied_by_source):
    """复制 BOM 时，没填完的行里记的来源和部位也换成新单里的行。"""
    for line in filter(is_unfinished, copied_by_source.values()):
        stored = dict(line.raw_values[KEY])
        for _, id_field in LINKS:
            source = copied_by_source.get(_safe_uuid(stored.get(id_field)))
            if stored.get(id_field):
                stored[id_field] = str(source.pk) if source is not None else None
        line.raw_values = {**line.raw_values, KEY: stored}
        line.save(update_fields=["raw_values"])


def _safe_uuid(value):
    try:
        return UUID(str(value))
    except ValueError:
        return None


def unfinished_representation(values, line, versions):
    """读取时用存下的内容盖住这一行。品名资料后来改过的，带上最新版本，免得一保存就要求重选。"""
    raw = line.raw_values or {}
    values["raw_values"] = {key: value for key, value in raw.items() if key != KEY}
    if KEY not in raw:
        return values
    stored = dict(raw[KEY])
    selection = stored.get("material_selection")
    catalog_id = _safe_uuid(stored.get("material_catalog_id"))
    if isinstance(selection, dict) and catalog_id:
        if catalog_id not in versions:
            from apps.material_catalog.models import MaterialCatalog
            versions[catalog_id] = MaterialCatalog.objects.filter(pk=catalog_id).values_list("updated_at", "template_key").first()
        if versions[catalog_id]:
            updated_at, template_key = versions[catalog_id]
            stored["material_selection"] = {**selection, "catalog_version": updated_at.isoformat(), "template_key": template_key}
    values.update(stored)
    return values


def unfinished_messages(bom):
    from .models import BomLine
    lines = BomLine.objects.filter(section__bom=bom, raw_values__has_key=KEY).select_related("section").order_by(
        "section__line_number", "line_number")
    return [f"{line.section.title}第 {line.line_number} 行「{line.raw_values[KEY].get('part_name') or '还没选品名'}」：还没填完"
            for line in lines]

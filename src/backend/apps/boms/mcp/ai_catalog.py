"""按经验证的原表证据增补目录。新建和 BOM 选档是两项独立的操作。"""
import re
from difflib import SequenceMatcher
from uuid import uuid4

from django.db import connection, transaction
from django.db.models import Q
from rest_framework.exceptions import ValidationError

from apps.core.api.concurrency import etag_for_instance
from apps.material_catalog.api.serializers import AttributeValueCreateSerializer, CatalogCreateSerializer
from apps.material_catalog.definitions import CATEGORY_TEMPLATES, RETIRED_PACKAGING_FIELDS, TEMPLATE_CHOICES
from apps.material_catalog.models import AiCatalogOrigin, MaterialCatalog
from apps.material_catalog.services import add_value, create_catalog
from apps.material_catalog.writing import compare_key
from apps.reference_data.models import ProductionUnit
from ..catalog_selection import SECTION_CATEGORIES
from ..import_plan.selectors import task_context
from ..models import BomAttributeAlias
from .attribute_tools import confirmed_options
from .catalog_choices import name_stem, similar_name
from .identity import lock_valid_token, require_access
from .material_aliases import confirmed_history, name_key
from .plans import PlanRequest, validate
from .specifications import parse_specification, same_attribute_value, unit_key
from .state import retrieve, store
from .confirmed_choices import apply_selection, selection_for
from .queries import search_catalog


def specs(obj, ID, TEXT):
    address = {"type": "string", "pattern": "^[A-Z]{1,3}[1-9][0-9]{0,6}$"}
    pk = {"type": "string", "pattern": "^[a-fA-F0-9]{8}(-[a-fA-F0-9]{4}){3}-[a-fA-F0-9]{12}$"}
    source = {"extraction_id": ID, "sheet": TEXT, "cell": address}
    catalog = obj({**source, "template_key": {"type": "string", "enum": [k for k, _ in TEMPLATE_CHOICES]}},
                  *source, "template_key")
    option = obj({**source, "catalog_id": pk, "field_key": {**TEXT, "maxLength": 40},
                  "value": {**TEXT, "maxLength": 300}, "value_cell": address, "parent_id": pk},
                 *source, "catalog_id", "field_key", "value")
    tube = obj({**source, "tube_dimensions": {"const": True, "type": "boolean"}}, *source, "tube_dimensions")
    # MCP 工具发现要求根节点是 object。
    schema = obj({**catalog["properties"], **option["properties"], **tube["properties"]}, *source)
    schema["oneOf"] = [catalog, option, tube]
    return ((create_material_entry, "先 search_catalog 查全目录。仅限 submit_extraction 中待核物料的品名格 cell。"
             "对 tube_updates 按原格传 tube_dimensions=true，不传属性或档案 ID。ERP 补齐明确的管材尺寸，"
             "自动选档通过才写入，后续使用返回的新 extraction_id。"
             "建品名只传 template_key；补同名档案选项传 catalog_id、field_key、原格 value 和规格格址 value_cell，"
             "section_size 另传 shape 的 parent_id。review 转人工，禁止换写法规避。created 只代表 AI 新建，"
             "重新搜索且仅 decision=auto 才能选档。", schema),)


def _review(reason, candidates=()):
    return {"decision": "review", "reason": reason, "candidates": list(candidates)[:3], "origins": []}


def _source(request, args):
    entry = retrieve(request.employee, "extraction", args["extraction_id"])
    body = validate(entry["body"])
    data = body["extraction"]
    task, _ = task_context(request, body["production_task_id"], data, lock=True)
    rows = [(row, src) for row, src in zip(data["rows"], entry["catalog_sources"], strict=True)
            if row["role"] == "MATERIAL" and (row["sheet"], row["cell"]) == (args["sheet"], args["cell"])]
    if not rows or not all(row["pending_new"] for row, _ in rows):
        raise ValidationError("请指定本次已提交、尚未选档的物料品名格。")
    src = rows[0][1]
    category = SECTION_CATEGORIES.get(src["category"])
    if (not src["verified"] or src.get("lookup_only") or not category or category == "FABRIC_SEMI" or not src["unit"]
            or not name_stem(src["name"]) or len(src["name"]) > 200
            or not all(other == src and row["category"] == src["category"]
                       and name_key(row["name"]) == name_key(src["name"])
                       and unit_key(row["unit"], category) == unit_key(src["unit"], category)
                       for row, other in rows)):
        raise ValidationError("无法按原格核实品名、分区和单位。请经办人核对，不可建档。")
    return entry, src, {"name": src["name"], "category_key": category, "employee_id": request.employee.pk,
                        "task_number": task.task_number, "sheet": src["sheet"], "name_cell": src["cell"],
                        "cell": src["cell"], "source_kind": "WORKBOOK", "source_text": src["name"],
                        "source_sha256": entry["sha256"]}


def _similar(left, right):
    # 单字差异（如防松/放松）、前后缀、名称换序仅用于拦截，绝不据此认定两个档案相同。
    a, b = name_stem(left), name_stem(right)
    if not a or not b:
        return False
    if a == b or similar_name(a, b) or sorted(a) == sorted(b):
        return True
    if min(len(a), len(b)) < 3:
        return False
    matcher = SequenceMatcher(None, a, b, autojunk=False)
    return matcher.quick_ratio() >= 2 / 3 and matcher.ratio() >= 2 / 3


def _matches(request, src, category):
    manual = {}
    aliases, _ = confirmed_history(request, src["name"], set(), manual=manual, specification=src["specification"],
                                   category=category, unit=src["unit"])
    # 全目录含归档、跨分区和手选别名；只在返回提示时截取前三项。
    candidates = []
    for item in MaterialCatalog.objects.values("id", "category_key", "name", "archived_at"):
        pk = str(item["id"])
        if pk in aliases or pk in manual or _similar(src["name"], item["name"]):
            candidates.append({"id": pk, "name": item["name"], "category_key": item["category_key"],
                               "archived": item["archived_at"] is not None})
    # 只影响待核时展示的顺序。相同号数、同分区和同名项优先，不能据此自动选档。
    return sorted(candidates, key=lambda item: _review_order(src["name"], category, item))


def _review_order(source, category, item):
    left, right = name_stem(source), name_stem(item["name"])
    numbers = re.findall(r"\d+", left)
    return (left != right, item["category_key"] != category,
            bool(numbers) and numbers != re.findall(r"\d+", right),
            -SequenceMatcher(None, left, right, autojunk=False).ratio(), item["archived"], item["name"], item["id"])


def _created(origins):
    first = origins[0]
    return {"decision": "created", "reason": "AI 新建。请重新检索，未获自动建议时留给经办人选档。",
            "catalog_id": str(first.catalog_id), "option_id": str(first.option_id) if first.option_id else None,
            "origins": [{"kind": o.kind, "name": o.name, "field_key": o.field_key, "value": o.value,
                         "option_id": str(o.option_id) if o.option_id else None,
                         "source_kind": o.source_kind, "cell": o.cell} for o in origins]}


def _create_name(request, args, src, origin):
    category = origin["category_key"]
    canonical = unit_key(src["unit"], category)
    names = [name for name in ProductionUnit.objects.filter(status="ACTIVE", archived_at=None)
             .values_list("unit_name", flat=True) if unit_key(name, category) == canonical]
    if src["unit"] in names:
        names = [src["unit"]]
    if len(names) != 1:
        return _review("原表单位没有唯一有效的公共单位，请经办人核实。")
    # 在目录服务解析 unit_name 之前锁住已有公共单位，不允许顺带新建单位、色卡或仓库。
    if not ProductionUnit.objects.select_for_update().filter(unit_name=names[0], status="ACTIVE", archived_at=None).exists():
        return _review("公共单位发生了变动，请重新查询。")
    data = CatalogCreateSerializer(data={
        "category_key": category, "template_key": args["template_key"], "name": src["name"], "values": [],
        "units": [{"id": str(uuid4()), "scope": "BASE", "unit_name": names[0]}],
    })
    data.is_valid(raise_exception=True)
    detail, _ = create_catalog(data=data.validated_data, request=request)
    origins = [AiCatalogOrigin.objects.create(**origin, catalog_id=detail["id"], kind="CATALOG")]
    # 例如纸箱的彩盒、棕盒由 ERP 既有模板自动添加。独立留痕，不能冒称原表给出了颜色。
    for item in detail["values"]:
        origins.append(AiCatalogOrigin.objects.create(
            **{**origin, "source_kind": "TEMPLATE"}, kind="OPTION", catalog_id=detail["id"],
            option_id=item["id"], field_key=item["field_key"], value=item["value"],
        ))
    return _created(origins)


def _value_source(request, entry, src, args):
    if not entry.get("workbook_id"):
        raise ValidationError("请先重新提交本次用料表。")
    book = retrieve(request.employee, "workbook", entry["workbook_id"])
    if book["sha256"] != entry["sha256"]:
        raise ValidationError("用料表已变更，请重新提交。")
    # 校验由后端识别的规格原格，禁止把备注、任意格、部分数字或型号子串当成新选项。
    sheet = next(s for s in book["sheets"] if s["name"] == src["sheet"])
    number = src["cell"].lstrip("ABCDEFGHIJKLMNOPQRSTUVWXYZ")
    matches = []
    value = args["value"].strip()
    for c in sheet["cells"]:
        ref = c["ref"]
        if (ref == src["cell"] or ref != args.get("value_cell", ref)
                or ref.lstrip("ABCDEFGHIJKLMNOPQRSTUVWXYZ") != number):
            continue
        raw = str(c["text"] if c["text"] is not None else "").strip()
        if not raw or raw not in src["specification"] or f"  {ref} {raw}" not in src["source_text"]:
            continue
        # 「Ф16/PE/黑色」可取 PE；「M8 × 18」「1/2」不能单取 18 或 2。
        parts = re.split(r"[，,、；;]|(?<![0-9 ])[/／]|[/／](?![0-9 ])", raw)
        if value == raw or value in {p.strip() for p in parts}:
            matches.append((ref, raw))
    if not value or len(matches) != 1:
        raise ValidationError("请提供原表同一行规格格址和明确的属性原文。新写法先核对含义，不得拆取部分数字。")
    return matches[0]


def _qualified_option(value, original):
    """已有属性后追加括号说明时，不把工艺条件直接建成第二个选项。"""
    left, right = name_key(value), name_key(original)
    return left != right and any(a.startswith(b + "(") for a, b in ((left, right), (right, left)))


def _option_match(catalog, field, value, parent_id):
    confirmed = confirmed_options(catalog.pk, field, value)
    if not confirmed and BomAttributeAlias.objects.filter(
        option__catalog=catalog, source_key=name_key(value), option__archived_at=None,
    ).exists():
        return _review("已有同一写法的待核或变更记录，请先核对属性含义。")
    options = catalog.attribute_values.filter(scope="BASE").select_related("product_color")
    matches = []
    for option in options:
        same_field = option.field_key == field
        if same_field and option.parent_id != parent_id:
            continue
        original = option.product_color.color_name if option.product_color_id else option.value
        equivalent = same_attribute_value(value, original, catalog.category_key, field)
        if field == "specification" and catalog.template_key == "TAPE":
            equivalent |= same_attribute_value(value, original, catalog.category_key, "width")
        if same_field and (str(option.pk) in confirmed or equivalent):
            matches.append(option)
        elif (same_field and _qualified_option(value, original)
              or same_field and not re.search(r"\d", value + original) and _similar(value, original)
              or not same_field and equivalent):
            return _review("该品名已有近似选项或其他字段有同一写法，请核对属性含义。")
    if not matches:
        return None
    if len(matches) != 1 or matches[0].archived_at or (
        matches[0].product_color_id and (matches[0].product_color.archived_at or matches[0].product_color.status != "ACTIVE")
    ):
        return _review("相同写法对应多个选项或已停用，请经办人核对。")
    return {"decision": "existing", "reason": "该品名已有等价选项，不重复新建。",
            "catalog_id": str(catalog.pk), "option_id": str(matches[0].pk), "origins": []}


def _create_option(request, args, entry, src, origin):
    ref, raw = _value_source(request, entry, src, args)
    params = {k: args[k] for k in ("field_key", "value", "parent_id") if k in args}
    serializer = AttributeValueCreateSerializer(data={**params, "scope": "BASE"})
    serializer.is_valid(raise_exception=True)
    data = serializer.validated_data
    catalog = MaterialCatalog.objects.select_for_update().filter(
        pk=args["catalog_id"], category_key=origin["category_key"], archived_at=None,
    ).first()
    if not catalog or name_key(catalog.name) != name_key(src["name"]):
        return _review("档案或原名已变更，请重新搜索。")
    category = catalog.category_key
    units = catalog.allowed_units.filter(
        Q(unit__catalog_owner__isnull=True) | Q(unit__catalog_owner=catalog),
        scope="BASE", archived_at=None, unit__status="ACTIVE", unit__archived_at=None,
    ).values_list("unit__unit_name", flat=True)
    if not any(unit_key(u, category) == unit_key(src["unit"], category) for u in units):
        return _review("本品名没有与原格相符的有效单位，请先核实。")
    field, value = data["field_key"], data["value"]
    fields = CATEGORY_TEMPLATES[category][catalog.template_key]["fields"]
    if (not any(f["key"] == field and f["kind"] != "unit" for f in fields)
            or category == "PACKAGING" and field in RETIRED_PACKAGING_FIELDS):
        raise ValidationError("该模板不支持此属性。")
    if category == "TUBE" and field in ("section_size", "thickness"):
        # 兼容旧包传来的独立属性格。组合格只能让服务端自行拆分，不能接收截出的数字。
        tube = src.get("tube_dimensions")
        if not tube or not same_attribute_value(value, tube[field], category, field):
            return _review("请按原格核对截面和壁厚，不能将组合尺寸当成单个选项。")
        if field == "section_size":
            if ref not in tube["section_cells"] or not catalog.attribute_values.filter(
                pk=data["parent_id"], field_key="shape", scope="BASE", value=tube["shape"], archived_at=None,
            ).exists():
                return _review("请核对截面原格和所属的管材形状。")
        elif ref != tube["thickness_cell"] or data["parent_id"]:
            return _review("请核对壁厚原格。")
        return _link_tube(request, entry, src, origin, str(catalog.pk))
    parsed = parse_specification(value)
    if parsed and (
        field in {"color", "material", "shape", "surface_finish", "finish"}
        or field in {"thickness", "width", "length"} and (
            parsed["kind"] != "dimension" or len(parsed["dimensions"]) != 1
            or parsed["qualifier"] not in ("", {"width": "宽度", "thickness": "厚度"}.get(field))
            or re.search(r"[φфø∅⌀]", name_key(value)))
    ):
        return _review("原格的尺寸方向或属性和所选字段不符，请核实。")
    if value in {"外供", "自购", "库存", "客供", "待定", "待确认", "按样品", "设计待提供"}:
        return _review("这是供料或待定说明，请核实具体属性。")
    parent = None
    if field == "section_size":
        parent = catalog.attribute_values.filter(pk=data["parent_id"], scope="BASE", field_key="shape",
                                                 archived_at=None).first()
        if not parent:
            raise ValidationError("请提供该品名有效截面形状的选项 ID。")
    elif data["parent_id"]:
        raise ValidationError("只有截面尺寸可指定上级形状。")
    existing = _option_match(catalog, field, value, data["parent_id"])
    if existing:
        return existing
    return _created([_write_option(request, catalog, data, origin, ref, raw, parent)])


def _write_option(request, catalog, data, origin, ref, raw, parent):
    # 在同一行锁内检索、校验模板、写入并更新主档 ETag，沿用原料管理审计服务。
    context = PlanRequest(request, data, etag_for_instance(catalog))
    add_value(catalog_id=catalog.pk, data=data, request=context)
    # 存下来的写法可能已经统一过（例如 Φ19 存成 ∅19），以档案里的为准。
    key = compare_key(data["value"], data["field_key"])
    option = next(row for row in catalog.attribute_values.filter(
        **{name: item for name, item in data.items() if name != "value"},
        archived_at=None, product_color_id=None, color_card="", color_code="").order_by("created_at", "pk")
        if compare_key(row.value, data["field_key"]) == key)
    return AiCatalogOrigin.objects.create(
        **{**origin, "name": catalog.name, "cell": ref, "source_text": raw},
        catalog_id=catalog.pk, option_id=option.pk, kind="OPTION", field_key=data["field_key"],
        value=option.value, parent_value=parent.value if parent else "",
    )


@transaction.atomic
def create_material_entry(request, args):
    option = "catalog_id" in args or args.get("tube_dimensions", False)
    permission = "change_materialcatalog" if option else "add_materialcatalog"
    policy = lock_valid_token(request)
    if not policy.ai_create_enabled:
        return _review("管理员已关闭 AI 新建品名和属性选项。请保留原格，转人工核对，未新建档案。")
    require_access(request, "material_catalog.view_materialcatalog", "material_catalog." + permission)
    entry, src, origin = _source(request, args)
    # 不同员工可能同时提出两个近名，按名称加锁无法覆盖拼写差异。让 AI 检查和写入串行完成。
    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_advisory_xact_lock(hashtextextended('bom-ai-catalog-v1', 0))")
    candidates = _matches(request, src, origin["category_key"])
    if candidates:
        if (len(candidates) != 1 or candidates[0]["archived"] or candidates[0]["category_key"] != origin["category_key"]
                or name_key(candidates[0]["name"]) != name_key(src["name"])):
            return _review("全目录发现相近品名、其他分区、历史别名或归档记录，请经办人核实。", candidates)
        if not option:
            return {"decision": "existing", "reason": "已有同名品名，不重复新建。",
                    "catalog_id": candidates[0]["id"], "origins": []}
        if args.get("tube_dimensions"):
            return _link_tube(request, entry, src, origin, candidates[0]["id"])
        if candidates[0]["id"] == args["catalog_id"].lower():
            return _create_option(request, args, entry, src, origin)
    if option:
        return _review("选项只能加在原表对应的唯一同名档案下，请核对。", candidates)
    return _create_name(request, args, src, origin)


@transaction.atomic
def _link_tube(request, entry, src, origin, catalog_id):
    # 关联失败时连同本次已补的属性、来源与审计一起回滚。
    result = _complete_tube(request, entry, src, origin, catalog_id)
    if result["decision"] == "review":
        transaction.set_rollback(True)
    return result


def _complete_tube(request, entry, src, origin, catalog_id):
    """仅处理后端从有效管材行还原的毫米规格。与保存时使用同一条自动选档规则。"""
    tube = src.get("tube_dimensions")
    if not tube or origin["category_key"] != "TUBE" or not entry.get("workbook_id"):
        return _review("没有可核实的管材规格原格，请核对形状、截面和壁厚。")
    book = retrieve(request.employee, "workbook", entry["workbook_id"])
    if book["sha256"] != entry["sha256"]:
        raise ValidationError("用料表已变更，请重新提交。")
    rows = entry["body"]["extraction"]["rows"]
    validated = validate(entry["body"])["extraction"]["rows"]
    indices = [i for i, other in enumerate(entry["catalog_sources"]) if other == src]
    for i in indices:
        row = validated[i]
        pipe = row.get("pipe")
        if (not pipe or not row["pending_new"] or row["role"] != "MATERIAL"
                or pipe.get("hardness") not in (None, "", tube["hardness"])
                or row.get("material") not in (None, "", tube["material"], tube["raw_material"], tube["material"].split("-")[0])):
            return _review("管材的原格与提交内容不一致，请核对材质、硬度和部位。")
    catalog = MaterialCatalog.objects.select_for_update().get(pk=catalog_id)
    if (catalog.archived_at or catalog.template_key != "TUBE" or name_key(catalog.name) != name_key(src["name"])):
        return _review("管材档案已变化，请重新查档。")
    shape = None
    created = []
    for field in ("shape", "section_size", "thickness"):
        parent = shape if field == "section_size" else None
        parent_id = parent.pk if parent else None
        value = tube[field]
        found = _option_match(catalog, field, value, parent_id)
        if found:
            if found["decision"] == "review":
                return found
            option_id = found["option_id"]
        else:
            cells = [tube["thickness_cell"]] if field == "thickness" else tube["section_cells"]
            raw = "  ".join(f'{cell} {tube["cells"][cell]}' for cell in cells)
            serializer = AttributeValueCreateSerializer(data={
                "scope": "BASE", "field_key": field, "value": value, "parent_id": str(parent_id) if parent else None,
            })
            serializer.is_valid(raise_exception=True)
            record = _write_option(request, catalog, serializer.validated_data, origin, cells[0], raw, parent)
            created.append(record)
            option_id = record.option_id
            catalog.refresh_from_db()
        if field == "shape":
            shape = catalog.attribute_values.get(pk=option_id, field_key="shape", archived_at=None)
    result = search_catalog(request, {"text": src["name"], "specification": src["specification"],
                                      "category": src["category"], "unit": src["unit"]})
    if result["decision"] != "auto" or result["auto_selected_id"] != catalog_id:
        return _review("未新增或关联。" + result["reason"])
    candidate = next(item for item in result["items"] if item["id"] == catalog_id)
    for i in indices:
        selection = selection_for(validated[i], src, candidate)
        if not selection or not all(same_attribute_value(
            selection["attributes"].get(k, ""), tube[k], "TUBE", k
        ) for k in ("shape", "section_size", "thickness", "material")):
            return _review("请核对管材原格与目录的材质、形状、截面、壁厚和单位。")
        apply_selection(rows[i], candidate, selection)
        rows[i]["pipe"]["hardness"] = tube["hardness"]
        rows[i]["specification"] = selection["attributes"]["section_size"]
    validate(entry["body"])
    saved = _created(created) if created else {"decision": "existing", "origins": [], "catalog_id": catalog_id}
    return {**saved, "reason": "已按原格核实并关联，后续请使用本次返回的提取编号。尚未保存草稿。",
            "linked": True, "extraction_id": store(request.employee, "extraction", entry),
            "sheet": src["sheet"], "cell": src["cell"], "attributes": selection["attributes"]}

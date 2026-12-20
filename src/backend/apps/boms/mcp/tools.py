"""BOM 固定工具，同一份 JSON Schema 同时用于工具发现和执行前校验。"""
from functools import lru_cache

from jsonschema import Draft202012Validator
from rest_framework import serializers
from rest_framework.exceptions import ValidationError

from ..catalog_selection import SECTION_CATEGORIES
from ..import_plan.check_serializers import ImportPlanCheckRequestSerializer
from ..import_plan.serializers import Amount
from . import attribute_tools
from . import ai_catalog, batch_choices
from .plans import build_import_plan, check_import_plan, save_bom_draft, submit_extraction
from .queries import get_task_context, search_catalog
from .verification import readback_diff
from .workbooks import KINDS, read_workbook

ID = {"type": "string", "pattern": "^[a-f0-9]{32}$"}
KEY = {"type": "string", "pattern": "^[!-~]{1,128}$"}
TEXT = {"type": "string", "minLength": 1, "maxLength": 200}
PAGE = {"offset": {"type": "integer", "minimum": 0}, "limit": {"type": "integer", "minimum": 1, "maximum": 100}}


def obj(properties, *required):
    return {"type": "object", "properties": properties, "required": list(required), "additionalProperties": False}


def field_schema(field):
    if isinstance(field, serializers.Serializer):
        properties = {name: field_schema(child) for name, child in field.fields.items()}
        schema = obj(properties, *(k for k, v in field.fields.items() if v.required))
    elif isinstance(field, (serializers.ListSerializer, serializers.ListField)):
        schema = {"type": "array", "items": field_schema(field.child), "minItems": 0 if field.allow_empty else 1}
    elif isinstance(field, serializers.DictField):
        schema = {"type": "object", "additionalProperties": field_schema(field.child)}
    elif isinstance(field, Amount):
        schema = {"type": ["integer", "string"], "minimum": 0, "description": "小数使用十进制字符串，空值和零分开。"}
    elif isinstance(field, serializers.BooleanField):
        schema = {"type": "boolean"}
    elif isinstance(field, serializers.IntegerField):
        schema = {"type": "integer"}
        if field.min_value is not None:
            schema["minimum"] = field.min_value
        if field.max_value is not None:
            schema["maximum"] = field.max_value
    elif isinstance(field, serializers.ChoiceField):
        schema = {"type": "string", "enum": list(field.choices)}
    elif isinstance(field, serializers.UUIDField):
        schema = {"type": "string", "format": "uuid"}
    elif isinstance(field, serializers.CharField):
        schema = {"type": "string", "minLength": 0 if field.allow_blank else 1}
        if field.max_length:
            schema["maxLength"] = field.max_length
    else:
        schema = {}
    if field.help_text:
        schema["description"] = str(field.help_text)
    if field.allow_null and schema:
        schema = {"anyOf": [schema, {"type": "null"}]}
    return schema


@lru_cache(maxsize=1)
def definitions():
    submit = field_schema(ImportPlanCheckRequestSerializer())
    submit["properties"]["workbook_id"] = ID
    submit["required"].append("workbook_id")
    read = obj({"workbook_id": ID, "filename": TEXT, "content_base64": {"type": "string", "maxLength": 1398104},
                "sheet": TEXT, "kind": {"type": "string", "enum": list(KINDS)}, **PAGE})
    read["oneOf"] = [{"required": ["workbook_id"], "not": {"anyOf": [{"required": ["filename"]},
                                                                     {"required": ["content_base64"]}]}},
                     {"required": ["filename", "content_base64"], "maxProperties": 2}]
    search = obj({"text": TEXT,
                  "unit": {"type": "string", "minLength": 1, "maxLength": 32,
                           "description": "原表单位。与品名、分区和规格一起提供时才判断能否自动选档。"},
                  "specification": {"type": "string", "minLength": 1, "maxLength": 500,
                                    "description": "原表规格。与品名分开填写，核对返回的 spec_match。"},
                  "category": {"type": "string", "enum": [*SECTION_CATEGORIES, *SECTION_CATEGORIES.values()],
                               "description": "可选。省略时查全部分区，指定时只查该分区。"}}, "text")
    checks = obj({"plan_id": ID, **PAGE}, "plan_id")
    plans = obj({"extraction_id": ID, **PAGE}, "extraction_id")
    ticket = obj({"checked_id": ID, "idempotency_key": KEY,
                  "color_reply": {**TEXT, "description": "多款必填。仅转交经办人看完本版方案后亲自回复的完整分款确认语。"}}, "checked_id", "idempotency_key")
    save = obj({**ticket["properties"], "additional": {"type": "array", "items": ticket, "minItems": 1,
                "maxItems": 3, "description": "同次导入的其他工作簿，各用独立检查编号和唯一键，整组同时成功或回滚。"}},
               "checked_id", "idempotency_key")
    specs = (
        (read_workbook, "用本人上传的 workbook_id 列全表，也可提交文件名及 1 MiB 内的 Base64。指定用料页 sheet，"
                        "先读 kind=bom_lines 的 ERP 解析预览，再读 kind=bom_review 的待核原格与公式。二者按 next_offset 取完。"
                        "仅对待核项补辨和选档，数量有矛盾交经办人。可用 cells、merged_cells、comments 回查。"
                        "layout_examples 只供定位。", read),
        (get_task_context, "按完整任务单号查询可导入的任务、款色、数量和交货批次。连同 workbook_id 获取原表分款建议，未能匹配须核对。",
                           obj({"task_number": TEXT, "workbook_id": ID}, "task_number")),
        (search_catalog, "按品名、规格、颜色或色号跨分区查有效候选。每项带 BOM 分区 category、代码 category_key、属性和单位。"
                         "传原格完整 specification（含材质、颜色、工艺等限定），不得缩成尺寸。核对 spec_match。"
                         "confirmed_alias 表示有可见且仍有效的经办人确认记录。"
                         "archived_replacement 表示旧品名对应的保留档案，核实规格和单位后须由经办人选择。"
                         "confirmed_bom_count 为可见的已确认 BOM 使用份数。提供 category、specification 和 unit 后，"
                         "只有 decision=auto 才可采用 auto_selected_id，仍需核实原格和属性。不可按排名自动选档。"
                         "has_duplicates 时标有重复档案。待核按分区展示前三候选，等经办人回复。alias_hints 只供再次搜索。", search),
        (submit_extraction, "提交结构化原表，校验每行原文和格址。只收当前员工的工作簿和任务。"
                            "返回 tube_updates 时，用 create_material_entry 按格补齐明确的管材尺寸并关联，"
                            "使用最新 extraction_id。review 时交经办人。"
                            "裁片原量填 quantity.per_unit 并标 cut_cell。每成品用 PER_PRODUCT，每部位用 PER_PART，"
                            "不明确填 UNKNOWN 等待经办人答复，勿预乘部位数。", submit),
        (build_import_plan, "计算逐款制造明细和整批采购，不建单。按所有 next_offset 取完每款明细和共用料整单采购，在对话中逐款展示，再请经办人确认分款。并列展示 bar_comparison 的两种支数、米数。说明同管合计、原表已含余量、末款补差和增减。差异须由经办人选择 pipe.bar_choice 后重新提交。", plans),
        (check_import_plan, "检查指定计划。按 next_offset 取完逐项结论，引用全计划的 report。draft_blockers 非空时不可保存。", checks),
        (save_bom_draft, "仅在经办人同意保存后提交检查编号和唯一键。多款每票另须原样传本版经办人 color_reply，禁止自行生成。服务端按原格复核自动选档，其他行须 pending_new=true 且无 ID 和选择属性，由员工在 ERP 手选。重试沿用原键，创建待确认版本后必须再调 readback_diff。", save),
        (readback_diff, "凭本人保存时的唯一键重新查库。引用 report，另列回读差异。", obj({"idempotency_key": KEY}, "idempotency_key")),
        *batch_choices.specs(obj, ID, TEXT),
        *attribute_tools.specs(obj, ID, TEXT),
        *ai_catalog.specs(obj, ID, TEXT),
    )
    result = {}
    writes = {"apply_catalog_batch", "save_bom_draft", "create_material_entry", "propose_attribute_alias", "confirm_attribute_alias"}
    for fn, description, schema in specs:
        Draft202012Validator.check_schema(schema)
        spec = {"name": fn.__name__, "description": description, "inputSchema": schema,
                "annotations": {"readOnlyHint": fn.__name__ not in writes, "destructiveHint": False,
                                "openWorldHint": False, "idempotentHint": fn.__name__ in writes - {"apply_catalog_batch"}}}
        result[fn.__name__] = (spec, fn, Draft202012Validator(schema))
    return result


def execute(request, name, args):
    _, fn, validator = definitions()[name]
    error = next(validator.iter_errors(args), None)
    if error:
        field = ".".join(map(str, error.absolute_path)) or "arguments"
        if error.validator == "required":
            missing = [v for v in error.validator_value if v not in error.instance]
            field += "." + ",".join(missing)
        raise ValidationError({"input": f"{field} 不符合工具输入定义，请核对必填项和类型。"})
    return fn(request, args)

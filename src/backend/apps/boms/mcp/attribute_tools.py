"""只记录本人附件中的新写法。提案与生效分开，不改原料目录和历史 BOM。"""
from collections import defaultdict
from uuid import UUID

from django.db import transaction
from django.db.models import F
from django.utils import timezone
from rest_framework.exceptions import NotFound, ValidationError

from apps.core.api.exceptions import Conflict
from apps.material_catalog.models import MaterialCatalog
from apps.material_catalog.selectors import catalog_detail
from ..catalog_selection import SECTION_CATEGORIES
from ..import_plan.drafts import digest
from ..import_plan.selectors import task_context
from ..models import BomAttributeAlias
from .identity import lock_valid_token, require_access
from .material_aliases import name_key
from .specifications import (SPEC_FIELDS, plausible_attribute_alias, parse_specification,
                             same_attribute_value)
from .state import retrieve, store


def _live_aliases(sources):
    # 属性被改名、归档或更换品名后，旧对照不得用于当前选料。
    return BomAttributeAlias.objects.filter(
        source_key__in=sources, confirmed_at__isnull=False, option__scope="BASE",
        option__archived_at__isnull=True, option__catalog__archived_at__isnull=True,
        option__field_key=F("field_key"), option__value=F("value"),
        option__catalog__name=F("catalog_name"), option__catalog__category_key=F("category_key"),
    )


def confirmed_options(catalog_id, field, source):
    rows = _live_aliases([name_key(source)]).filter(option__catalog_id=catalog_id, field_key=field)
    return {str(pk) for pk in rows.values_list("option_id", flat=True)}


def aliases_for_search(text):
    result = defaultdict(dict)
    keys = {name_key(s) for s in text.split("/") if s.strip()}
    for catalog_id, source, option_id in _live_aliases(keys).values_list(
            "option__catalog_id", "source_key", "option_id"):
        result[str(catalog_id)][source] = str(option_id)
    return result


def _target(option_id):
    catalog = MaterialCatalog.objects.select_for_update(of=("self",)).filter(
        archived_at=None, attribute_values__pk=option_id,
    ).first()
    if not catalog:
        raise NotFound("未找到可使用的原料选项。")
    detail = catalog_detail(catalog)
    candidates = [v for v in detail["values"] if v["scope"] == "BASE" and v.get("selectable", True)]
    option = next((v for v in candidates if v["id"] == str(option_id)), None)
    if not option or option["field_key"] not in SPEC_FIELDS | {"material", "color", "surface_finish", "thickness"}:
        raise ValidationError("请选择该品名可用的基础规格、尺寸、材质、颜色或表面处理。")
    if option.get("product_color_id") or sum(v["value"] == option["value"] for v in candidates) != 1:
        raise ValidationError("该属性涉及色卡身份或有多个同名选项，请在 ERP 核对。")
    return {**detail, "values": candidates}, option


def _proposal(request, args):
    entry = retrieve(request.employee, "extraction", args["extraction_id"])
    body = entry["body"]
    task, _ = task_context(request, body["production_task_id"], body["extraction"], lock=True)
    source = args["source"].strip()
    meaning = args["meaning"].strip()
    row = next((s for s in entry["catalog_sources"] if s["sheet"] == args["sheet"] and s["cell"] == args["cell"]), None)
    if (not source or not meaning or not row or not row["verified"] or len(name_key(source)) > 300
            or row.get("lookup_only") or row.get("role") in ("CUT_PIECE", "SEWN_PART")
            or source not in row["source_text"]
            or source not in [part.strip() for part in row["specification"].split("/")]):
        raise ValidationError("请提供原表品名格、完整独立属性原文及写法含义，不能截取部分文字。")
    try:
        option_id = UUID(args["option_id"])
    except ValueError as exc:
        raise ValidationError("属性选项编号不正确。") from exc
    catalog, option = _target(option_id)
    if (SECTION_CATEGORIES.get(row["category"]) != catalog["category_key"]
            or name_key(row["name"]) != name_key(catalog["name"])):
        raise ValidationError("原表品名和分区必须与所选档案一致。")
    # 新写法不能盖掉能解析的数值、单位或其他已经明确的选项。
    if parse_specification(source) or any(
        same_attribute_value(source, v["value"], catalog["category_key"], v["field_key"]) for v in catalog["values"]
    ):
        raise ValidationError("已有明确写法或尺寸，请核对已有选项，不用添加对照。")
    if not plausible_attribute_alias(source, option["value"]):
        raise ValidationError("原文与目标属性冲突或含有其他要求，请在 ERP 核对。")
    fields = dict(employee=request.employee, task_id=task.pk, task_number=task.task_number, sheet=row["sheet"],
                  cell=row["cell"], workbook_sha256=entry["sha256"], source=source, source_key=name_key(source),
                  meaning=meaning, option_id=option_id, category_key=catalog["category_key"], catalog_name=catalog["name"],
                  field_key=option["field_key"], value=option["value"])
    fingerprint = digest([request.auth.digest, args, entry["sha256"], task.pk, task.task_number,
                          catalog["id"], catalog["name"], catalog["category_key"], option])
    return fingerprint, fields, catalog["id"]


def _reply(proposal):
    return "确认写法 " + proposal.pk.hex[:8].upper()


def _result(proposal):
    confirmed = proposal.confirmed_at is not None
    return {"proposal_id": proposal.pk.hex, "task": proposal.task_number, "sheet": proposal.sheet,
            "cell": proposal.cell, "name": proposal.catalog_name, "field": proposal.field_key,
            "source": proposal.source, "value": proposal.value, "meaning": proposal.meaning,
            "confirmed": confirmed, "reply": None if confirmed else _reply(proposal)}


@transaction.atomic
def propose_attribute_alias(request, args):
    require_access(request, "material_catalog.view_materialcatalog")
    lock_valid_token(request)
    fingerprint, fields, catalog_id = _proposal(request, args)
    # 所有登记和确认按档案串行，不能同时把一种原文解释成两个选项。
    if _live_aliases([fields["source_key"]]).filter(option__catalog_id=catalog_id).exclude(
            request_digest=fingerprint).exists():
        raise Conflict("本品名下已有经办人确认过的写法，请重新查目录。")
    proposal, _ = BomAttributeAlias.objects.get_or_create(request_digest=fingerprint, defaults=fields)
    store(request.employee, "attribute_alias", args, handle=proposal.pk.hex)
    return _result(proposal)


@transaction.atomic
def confirm_attribute_alias(request, args):
    require_access(request, "material_catalog.view_materialcatalog")
    lock_valid_token(request)
    original = retrieve(request.employee, "attribute_alias", args["proposal_id"])
    fingerprint, fields, catalog_id = _proposal(request, original)
    proposal = BomAttributeAlias.objects.select_for_update().filter(
        pk=args["proposal_id"], employee=request.employee, request_digest=fingerprint,
    ).first()
    if not proposal or args["reply"] != _reply(proposal):
        raise Conflict("员工令牌、提案或回复不匹配，请重新核对。")
    if not proposal.confirmed_at:
        if _live_aliases([fields["source_key"]]).filter(option__catalog_id=catalog_id).exists():
            raise Conflict("同一写法已有人确认，请重新查目录。")
        proposal.confirmed_at = timezone.now()
        proposal.save(update_fields=["confirmed_at", "updated_at"])
    return _result(proposal)


def specs(obj, ID, TEXT):
    phrase = {"type": "string", "minLength": 1, "maxLength": 300}
    return (
        (propose_attribute_alias, "仅记录新写法供核对。不改目录、不参与选档。cell 填已提交的品名格，source 填独立属性原文，"
         "option_id 用同名档案 values 中对应项的 id，meaning 用一句话解释含义。向经办人列出来源、含义、目标和回复码。",
         obj({"extraction_id": ID, "sheet": TEXT, "cell": TEXT, "source": phrase, "meaning": phrase,
              "option_id": TEXT}, "extraction_id", "sheet", "cell", "source", "option_id", "meaning")),
        (confirm_attribute_alias, "仅在经办人回复本次提案的完整确认语后，逐字提交。生效后重新查目录，仍须满足选档条件。",
         obj({"proposal_id": ID, "reply": TEXT}, "proposal_id", "reply")),
    )

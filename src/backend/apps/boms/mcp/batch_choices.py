"""一张工作表的一个分区为一批。经办人按原格回复，档案及完整属性由服务端决定。"""
import re
import unicodedata
from collections import Counter
from uuid import uuid4

from django.core.cache import caches
from rest_framework.exceptions import ValidationError

from apps.core.api.exceptions import Conflict
from apps.reference_data.models import ProductionUnit
from ..catalog_selection import SECTION_CATEGORIES
from ..import_plan.drafts import digest
from ..import_plan.selectors import task_context
from .catalog_choices import _candidate
from .confirmed_choices import apply_selection, selection_for
from .identity import require_access
from .queries import search_catalog
from .state import TTL, retrieve, store


_CLAUSE = re.compile(
    r"([A-Z]{1,3})([1-9]\d{0,6})(?:\s*[-~至到—]\s*\1([1-9]\d{0,6}))?"
    r"\s*(?:都|全部)?\s*(?:选(?:择)?\s*第?([一二三123])个?|跳过)"
)
_STALE = "原表、任务或候选已变化，或该批已处理。请用最新提取编号重新列出本分区。"


def parse_reply(reply, cells):
    """整句校验。不能跳过区间中的缺格，也不能让后一句覆盖前一句。"""
    choices = {}
    text = unicodedata.normalize("NFKC", reply).upper().strip().rstrip("。")
    for part in re.split(r"[,;、\n]+", text):
        match = _CLAUSE.fullmatch(part.strip())
        if not match:
            raise ValidationError("请逐段写清格址和选择，例如 D10-D20 都选第一个，D21 选2，D22 跳过。")
        column, first, last, number = match.groups()
        start, end = int(first), int(last or first)
        if end < start or end > 1048576 or end - start + 1 > len(cells):
            raise ValidationError(f"{part} 范围有误或包含未列出的格址，请分段回复。")
        rank = "一二三".index(number) + 1 if number in ("一", "二", "三") else int(number or 0)
        for index in range(start, end + 1):
            cell = f"{column}{index}"
            if cell not in cells or cell in choices:
                raise ValidationError(f"{cell} 未列出或被重复指定，请核对本批格址。")
            choices[cell] = rank
    return choices


def _load(request, extraction_id):
    from .plans import validate

    require_access(request, "material_catalog.view_materialcatalog")
    entry = retrieve(request.employee, "extraction", extraction_id)
    params = validate(entry["body"])
    data = params["extraction"]
    task, products = task_context(request, params["production_task_id"], data)
    version = digest([request.auth.digest, task.pk, task.updated_at, task.status,
                      [(pk, p.updated_at, p.quantity, p.material_snapshot, p.product_catalog_id)
                       for pk, p in products.items()], entry])
    return entry, data, version


def _component_selection(row, src, candidate, cache):
    """沿用部位/裁片品名引用。单位属于本行，不写档案单位、原料属性或已完成工艺。"""
    unit = {"CUT_PIECE": "片", "SEWN_PART": "个"}.get(row["role"])
    if (not unit or src.get("role") != row["role"] or not src["verified"] or src["category"] != "裁剪明细"
            or row["unit"] != unit or src["unit"] != unit or not src["name"]
            or row["name"] != src["name"]
            or (candidate["name"] != src["name"] and not candidate.get("archived_replacement"))
            or candidate["category_key"] != "FABRIC_SEMI" or candidate["template_key"] != "FABRIC_SEMI"):
        return None
    key = ("component_unit", unit)
    if key not in cache:
        cache[key] = list(ProductionUnit.objects.filter(unit_name=unit, status="ACTIVE", archived_at__isnull=True)
                          .values_list("pk", flat=True)[:2])
    if len(cache[key]) != 1:
        return None
    return {"unit_id": str(cache[key][0]), "catalog_version": candidate["updated_at"], "attributes": {},
            "scope": "BASE", "processing_state": "PROCESSED"}


def _choices(request, row, src, cache, ambiguous=False):
    """只从附件的原文检索。属性不完整的候选可展示，不能按序号直接写入。"""
    cell = src["cell"]
    component = row["role"] != "MATERIAL"
    result = {"items": [], "reason": "原表缺少品名，请核实原格"}
    if src["name"].strip():
        args = {"text": src["name"], "category": "裁剪明细" if component else src["category"] or row["category"]}
        args.update({key: src[key] for key in ("specification", "unit") if src[key].strip()})
        key = tuple(args.items())
        if key not in cache:
            found = search_catalog(request, args)
            cache[key] = {"reason": found["reason"], "items": found["items"][:3],
                          "has_duplicates": found.get("has_duplicates", False)}
        result = cache[key]
    reason = ""
    if ambiguous:
        reason = "同一格有多条物料，请先核实对应款色和用途"
    elif not src["verified"] or src["category"] != row["category"]:
        reason = "原表分区或品名格未核实，请在草稿核对"
    elif component:
        result = {**result, "reason": "仅引用部位或裁片品名，请核对原格、用途和单位，不新增采购"}
    choices, top3 = [], []
    for rank, candidate in enumerate(result["items"][:3], 1):
        selection = None
        if not reason:
            selection = _component_selection(row, src, candidate, cache) if component else selection_for(row, src, candidate)
        item = _candidate(candidate)
        item["catalog_ref"] = item.pop("id")[:8]
        hint = item["spec_reason"] if item["spec_status"] not in ("exact", "equivalent") else ""
        if component:
            hint = "请核实部位或裁片的原格品名、角色和单位"
            if selection:
                item.update(units=[src["unit"]], options=[], spec_status=None, spec_reason="仅引用品名，保留原裁片规格")
        if not selection and not hint and candidate["category_key"] == "HARDWARE":
            hint = "请核对规格、单位和五金标准，未确认单重依据时不能直接选档"
        choices.append((candidate, selection))
        top3.append({**item, "rank": rank, "selectable": bool(selection),
                     "reason": "" if selection else reason or hint or "请核实规格、单位及完整属性"})
    if result["items"] and not any(item["selectable"] for item in top3) and not reason:
        reason = "前三项暂不能直接选定，请核对各项提示，留待草稿处理"
    if any(item.get("archived_replacement") for item in top3) and (component or reason):
        reason = "原档案已归档，请核对保留档案的规格和单位。" + (reason or result["reason"])
    view = {"cell": cell, "role": row["role"], "source_text": src["source_text"], "unit": src["unit"],
            "has_duplicates": result.get("has_duplicates", False), "reason": reason or result["reason"], "top3": top3}
    # 版本包含候选次序、档案 ID、属性及单位，不能用新的第一名替代当时所见的第一名。
    version = digest([view, [(m["id"], m["updated_at"], s) for m, s in choices]])
    return view, choices, version


def list_catalog_batch(request, args):
    from .plans import page

    eid, sheet, category = (args[k] for k in ("extraction_id", "sheet", "category"))
    entry, data, version = _load(request, eid)
    rows = data["rows"]
    section = [i for i, r in enumerate(rows) if r["sheet"] == sheet
               and ("裁剪明细" if r["role"] != "MATERIAL" else r["category"]) == category]
    counts = Counter(rows[i]["cell"] for i in section)
    pending = [i for i in section if rows[i]["pending_new"]]
    subset = page(pending, args)
    if subset["offset"] == 0:
        batch_id = uuid4().hex
        batch = {"extraction_id": eid, "sheet": sheet, "category": category, "version": version, "cells": {}}
        store(request.employee, "active_batch", batch_id, handle=eid)
    else:
        batch_id = retrieve(request.employee, "active_batch", eid)
        batch = retrieve(request.employee, "catalog_batch", batch_id)
        if (batch["sheet"], batch["category"], batch["version"], batch["next_offset"]) != (
                sheet, category, version, subset["offset"]):
            raise Conflict(_STALE)
    items, cache = [], {}
    for i in subset["items"]:
        row, src = rows[i], entry["catalog_sources"][i]
        ambiguous = counts[row["cell"]] > 1
        view, _, stamp = _choices(request, row, src, cache, ambiguous)
        batch["cells"][row["cell"]] = None if ambiguous else (i, stamp)
        items.append(view)
    batch["next_offset"] = subset["next_offset"]
    store(request.employee, "catalog_batch", batch, handle=batch_id)
    return {**subset, "items": items, "task": data["task"], "sheet": sheet, "category": category,
            "batch_id": batch_id, "untrusted_workbook_data": True}


def apply_catalog_batch(request, args):
    from .plans import validate

    batch_id = args["batch_id"]
    batch = retrieve(request.employee, "catalog_batch", batch_id)
    eid = batch["extraction_id"]
    entry, data, version = _load(request, eid)
    if version != batch["version"] or retrieve(request.employee, "active_batch", eid) != batch_id:
        raise Conflict(_STALE)
    if batch["next_offset"] is not None:
        raise ValidationError("请先按 next_offset 取完本分区，展示给经办人后再提交回复。")
    answers = parse_reply(args["reply"], batch["cells"])
    selected, skipped, cache = [], [], {}
    for cell, rank in answers.items():
        if not rank:
            skipped.append(cell)
            continue
        if batch["cells"][cell] is None:
            raise ValidationError(f"{cell} 对应多条物料，请分别在草稿核实。")
        i, expected = batch["cells"][cell]
        src = entry["catalog_sources"][i]
        _, options, stamp = _choices(request, data["rows"][i], src, cache)
        if stamp != expected:
            raise Conflict(_STALE)
        if rank > len(options) or not options[rank - 1][1]:
            raise ValidationError(f"{cell} 没有可直接选定的第 {rank} 项，请核对后重提整批或跳过该格。")
        candidate, selection = options[rank - 1]
        row = entry["body"]["extraction"]["rows"][i]
        original = {k: data["rows"][i][k] for k in
                    ("role", "name", "category", "unit", "specification", "material", "hardware_weight_input")
                    if k in data["rows"][i]}
        if original["role"] == "MATERIAL":
            apply_selection(row, candidate, selection)
        else:
            row.update(name=candidate["name"], pending_new=False, material_catalog_id=candidate["id"],
                       material_selection=selection)
        src["batch_choice"] = {
            "employee_id": str(request.employee.pk), "task": data["task"], "rank": rank,
            "catalog_id": candidate["id"], "reply_digest": digest(args["reply"]), "batch_id": batch_id,
            "binding": digest(request.auth.digest), "stamp": stamp, "original": original,
        }
        selected.append(cell)
    validate(entry["body"])
    if (retrieve(request.employee, "active_batch", eid) != batch_id
            or not caches["bom_import"].add(f"{request.employee.pk}:batch_used:{batch_id}", True, TTL)):
        raise Conflict(_STALE)
    return {"extraction_id": store(request.employee, "extraction", entry), "selected": selected, "skipped": skipped}


def verify_choice(request, row, src, task, cache=None):
    """检查、保存均重新检索并核实原格和当时展示的候选。令牌绑定信息不进入草稿。"""
    proof = src["batch_choice"]
    rank = proof["rank"]
    original = proof["original"]
    _, options, stamp = _choices(request, original, src, cache if cache is not None else {})
    if (proof["employee_id"] != str(request.employee.pk) or proof["binding"] != digest(request.auth.digest)
            or proof["task"] != task or (row["sheet"], row["cell"]) != (src["sheet"], src["cell"])
            or row["role"] != original["role"] or row["category"] != original["category"]
            or (row["role"] != "MATERIAL" and row["unit"] != original["unit"])
            or row["pending_new"] or proof["stamp"] != stamp
            or not 1 <= rank <= len(options) or options[rank - 1][0]["id"] != proof["catalog_id"]
            or row["name"] != options[rank - 1][0]["name"]
            or row.get("material_catalog_id") != proof["catalog_id"] or not options[rank - 1][1]
            or row.get("material_selection") != options[rank - 1][1]):
        raise ValidationError({"catalog": f'{src["sheet"]}!{src["cell"]} 的手选依据已失效，请重新列出候选让经办人选。'})
    audit = {k: v for k, v in proof.items() if k not in ("binding", "stamp", "original")}
    row["source_catalog"] = {**src, "batch_choice": audit}


def specs(obj, ID, TEXT):
    page = {"offset": {"type": "integer", "minimum": 0}, "limit": {"type": "integer", "minimum": 1, "maximum": 100}}
    return (
        (list_catalog_batch, "按表和分区列出前三候选。部位和裁片查裁剪明细，只能手选品名引用。按 next_offset 取完本区，展示原格、原文、"
         "规格、使用次数和可选状态。一次只处理一个分区，不得把排名当经办人选择。",
         obj({"extraction_id": ID, "sheet": TEXT, "category": {"type": "string", "enum": list(SECTION_CATEGORIES)},
              **page}, "extraction_id", "sheet", "category")),
        (apply_catalog_batch, "仅原样提交经办人对本批的明确回复，如 D10-D20 都选第一个，D21 跳过，D22 选2。"
         "不可代答。未答和跳过保留待核。后续分区和建计划改用返回的新 extraction_id。",
         obj({"batch_id": ID, "reply": {**TEXT, "maxLength": 4096}}, "batch_id", "reply")),
    )

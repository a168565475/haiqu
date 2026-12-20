"""MCP 只传原格或本次编号，展开、检查和保存调用 P1 到 P3 的同一套服务。"""
from django.db import transaction
from rest_framework.exceptions import ValidationError

from apps.core.api.exceptions import Conflict
from ..import_plan.check_serializers import ImportPlanCheckRequestSerializer
from ..import_plan.draft_serializers import ImportDraftKeySerializer
from ..import_plan.drafts import VERSION_CONFLICT, build_for_import, digest, save_import_draft
from ..import_plan.selectors import task_context
from . import batch_choices, color_plan
from .confirmed_choices import selection_for
from .identity import lock_valid_token, require_access
from .report import render, review
from .state import retrieve, store
from .verification import capture, compare, receipt_for, snapshot
from .queries import search_catalog
from .specifications import unit_key
from .workbooks import catalog_sources, verify_sources


class PlanRequest:
    """沿用已认证的员工和权限上下文，业务请求体和版本取自服务器保存的预览。"""
    def __init__(self, request, body, etag=None):
        self.original = request
        self.data = body
        self.headers = {"If-Match": etag} if etag else {}

    def __getattr__(self, attr):
        return getattr(self.original, attr)


def validate(body):
    parser = ImportPlanCheckRequestSerializer(data=body)
    parser.is_valid(raise_exception=True)
    return parser.validated_data


def submit_extraction(request, args):
    body = {k: args[k] for k in ("production_task_id", "extraction")}
    params = validate(body)
    data = params["extraction"]
    task_context(request, params["production_task_id"], data)
    book = retrieve(request.employee, "workbook", args["workbook_id"])
    verify_sources(book, data)
    # 来自工作簿的裁片未声明口径时必须核实。非工作簿接口仍接受已归一的每件用量。
    extraction = body["extraction"]
    rows = [{"cut_basis": "UNKNOWN", **r} if r.get("role") == "CUT_PIECE" else r for r in extraction["rows"]]
    body["extraction"] = {**extraction, "rows": rows}
    entry = {"body": body, "sha256": book["sha256"], "workbook_id": args["workbook_id"],
             "catalog_sources": catalog_sources(request, book, data["rows"])}
    # 同一根管材不能因为有的行漏传硬度而分成两组、重复计算余量。
    tubes = []
    for row, checked, src in zip(rows, data["rows"], entry["catalog_sources"], strict=True):
        tube = src.get("tube_dimensions")
        if not tube or "pipe" not in checked or checked["role"] != "MATERIAL" or checked["category"] != src["category"]:
            continue
        hardness = checked["pipe"].get("hardness", "")
        if hardness and hardness != tube["hardness"]:
            raise ValidationError({"pipe": f'{src["sheet"]}!{src["cell"]} 的管材硬度与原表不符，请核对。'})
        row["pipe"]["hardness"] = tube["hardness"]
        if checked["pending_new"]:
            tubes.append({"sheet": src["sheet"], "cell": src["cell"], "name": src["name"],
                          "specification": src["specification"]})
    # 这里只报告可复核的原格，读表、检索、提取和预览均不写目录。
    result = {"extraction_id": store(request.employee, "extraction", entry), "sha256": entry["sha256"],
              "rows": len(data["rows"]), "products": len(data["products"])}
    if tubes:
        result["tube_updates"] = tubes
        result["tube_instruction"] = ("逐格用最新 extraction_id、sheet、cell、tube_dimensions=true 调用 "
                                      "create_material_entry，成功后沿用返回的 extraction_id；review 留待核。")
    return result


def page(items, args):
    start, limit = args.get("offset", 0), args.get("limit", 50)
    stop = start + limit
    return {"items": items[start:stop], "total": len(items), "offset": start,
            "next_offset": stop if stop < len(items) else None}


def build_import_plan(request, args):
    entry = retrieve(request.employee, "extraction", args["extraction_id"])
    body = entry["body"]
    params = validate(body)
    result, etag = build_for_import(PlanRequest(request, body), params)
    plan = result["plan"]
    variants = color_plan.task_variants(params)
    binding = digest(request.auth.digest)
    # 逐页读取同一版本。分款确认绑定工作簿、本次提取、整个任务及当前员工令牌。
    handle = digest([args["extraction_id"], entry["sha256"], binding, variants, etag])[:32]
    purchases = page(plan["purchases"], args)
    split = {"required": False}
    if len(variants) > 1:
        details, shared = color_plan.conversation(plan, params["extraction"], entry["catalog_sources"], variants)
        lines = page(details, args)
        split = color_plan.preview(request, handle, result["plan_token"], variants, lines, purchases, page(shared, args))
    else:
        lines = page(plan["lines"], args)
    data = {**entry, "etag": etag, "plan_token": result["plan_token"], "binding": binding,
            "variants": variants, "color_reply": split.get("reply")}
    store(request.employee, "plan", data, handle=handle)
    return {"plan_id": handle, "sha256": entry["sha256"], "version": etag, "task": plan["task"],
            "products": plan["products"], "lines": lines, "purchases": purchases, "color_plan": split,
            "questions": plan["questions"]}


def _verify_choices(request, data, sources):
    """仅接受重算后的原格自动建议，或员工令牌绑定的本批候选与选择。"""
    if not sources or len(sources) != len(data["rows"]):
        raise ValidationError({"rows": "旧计划缺少选档依据，请重新提交原表。"})
    cache, errors = {}, []
    for row, src in zip(data["rows"], sources):
        row["source_catalog"] = src
        if src.get("batch_choice"):
            batch_choices.verify_choice(request, row, src, data["task"], cache)
            continue
        if row["pending_new"] or not row.get("material_catalog_id"):
            continue
        reason = "不能从原格核实品名、完整规格、分区和单位"
        if (src["verified"] and src["name"] and src["specification"] and src["unit"]
                and src["category"] == row["category"]
                and unit_key(src["unit"], src["category"]) == unit_key(row["unit"], row["category"])
                and row["role"] == "MATERIAL"):
            args = {"text": src["name"], "category": src["category"],
                    "specification": src["specification"], "unit": src["unit"]}
            key = tuple(args.values())
            if key not in cache:
                cache[key] = search_catalog(request, args)
            result = cache[key]
            reason = result["reason"]
            if result["decision"] == "auto":
                reason = "档案或所选规格不符合原格的 ERP 自动建议"
                if row["material_catalog_id"] == result["auto_selected_id"]:
                    match = next(m for m in result["items"] if m["id"] == result["auto_selected_id"])
                    expected, = match["spec_match"]["options"]
                    selection = row.get("material_selection", {})
                    attrs = selection.get("attributes", {})
                    selected_unit = selection.get("unit_id")
                    unit_ok = any(u["unit_id"] == selected_unit and u.get("selectable", True)
                                  and unit_key(u["unit_name"], src["category"]) == unit_key(src["unit"], src["category"])
                                  for u in match["units"])
                    if unit_ok and all(attrs.get(k) == v for k, v in expected.items()):
                        if result.get("history_match"):
                            proposal = selection_for(row, src, match)
                            if not proposal or any(selection.get(k) != proposal.get(k) for k in (
                                "attributes", "unit_id", "scope", "processing_state", "product_color_id", "color_card", "color_code",
                            )):
                                errors.append(f'{src["sheet"]}!{src["cell"]} 不得自行改动已核对的单位和规格属性')
                                continue
                        if result.get("has_duplicates"):
                            row["source_catalog"] = {**src, "has_duplicates": True, "reason": result["reason"]}
                        continue
        errors.append(f'{src["sheet"]}!{src["cell"]} {reason}')
    if errors:
        raise ValidationError({"catalog": "；".join(errors) + "。请去掉档案 ID 和选择属性，标记 pending_new=true，交经办人在草稿选档。"})


def check_import_plan(request, args):
    entry = retrieve(request.employee, "plan", args["plan_id"])
    body = entry["body"]
    params = validate(body)
    result, etag = build_for_import(PlanRequest(request, body), params, include_draft_validation=True)
    if (etag != entry["etag"] or result["plan_token"] != entry["plan_token"]
            or entry.get("binding") != digest(request.auth.digest)
            or entry.get("variants") != color_plan.task_variants(params)):
        raise Conflict(VERSION_CONFLICT)
    checks = result["checks"]
    if checks["exit_code"] == 2:
        return {**checks, "report": render({}, 2, {})}
    blockers = result.get("draft_blockers", {})
    if not blockers:
        try:
            _verify_choices(request, params["extraction"], entry.get("catalog_sources"))
        except ValidationError as exc:
            blockers = exc.detail
    if len(entry["variants"]) > 1 and not entry["color_reply"]:
        blockers = {**blockers, "color_plan": "请按分款方案 next_offset 取完明细和共用采购后重新检查。"}
    entry["review"] = review(result["plan"], checks, blockers)
    # 不允许客户端自己宣称已检查或覆盖退出码。凭据随本人重新领取令牌而失效。
    checked_id = store(request.employee, "checked", entry, handle=digest([args["plan_id"], entry["binding"]])[:32])
    return {**checks, **page(checks["items"], args), "checked_id": checked_id, "version": etag,
            "draft_blockers": blockers,
            "report": render(entry["review"], checks["exit_code"], checks["counts"], blocked=bool(blockers))}


@transaction.atomic
def save_bom_draft(request, args):
    require_access(request, "boms.view_bom")
    lock_valid_token(request)
    tickets = [args, *args.get("additional", [])]
    if any(len({t[field] for t in tickets}) != len(tickets) for field in ("checked_id", "idempotency_key")):
        raise ValidationError("同一批次不能重复提交检查编号或保存键。")
    result, *others = [_save_one(request, t) for t in tickets]
    if others:
        if any(item["replayed"] != result["replayed"] for item in others):
            raise Conflict("已有部分回执，请核对原批次，本次未新增草稿。")
        result["additional"] = others
    return result


def _save_one(request, args):
    entry = retrieve(request.employee, "checked", args["checked_id"])
    if entry["binding"] != digest(request.auth.digest):
        raise Conflict("员工令牌已变更，请重新检查导入计划。")
    color_plan.verify_confirmation(entry, args)
    key = ImportDraftKeySerializer(data={"idempotency_key": args["idempotency_key"]})
    key.is_valid(raise_exception=True)
    key = key.validated_data["idempotency_key"]
    body = entry["body"]
    params = {**validate(body), "plan_token": entry["plan_token"]}
    context = PlanRequest(request, body, entry["etag"])
    result, replayed = save_import_draft(
        context, params, key, catalog_sources=entry.get("catalog_sources", []), verify_choices=_verify_choices,
    )
    receipt = receipt_for(request, key)
    if not replayed:
        # 任务与产品行已经锁定。即使只改了色号、没有更新时间也不能套用旧方案。
        if entry["variants"] != color_plan.task_variants(params):
            raise Conflict(VERSION_CONFLICT)
        capture(request, receipt, entry.get("review"))
    elif not receipt.readback_basis:
        raise Conflict("该键已被其他导入入口使用，请先核对原回执。")
    else:
        # 草稿头的 ETag 未变化时，仍检查原明细是否被修改。
        diff = compare(receipt, snapshot(request, receipt))
        if not diff["matched"]:
            error = Conflict("原草稿明细已变更，本次未重复建单。")
            error.error_meta = {"readback_diff": diff}
            raise error
    return {**result, "replayed": replayed, "idempotency_key": key}

"""MCP 只传原格或本次编号，展开、检查和保存调用 P1 到 P3 的同一套服务。"""
from django.db import transaction
from rest_framework.exceptions import ValidationError

from apps.core.api.exceptions import Conflict
from ..import_plan.check_serializers import ImportPlanCheckRequestSerializer
from ..import_plan.draft_serializers import ImportDraftKeySerializer
from ..import_plan.drafts import VERSION_CONFLICT, build_for_import, digest, save_import_draft
from ..import_plan.selectors import task_context
from .identity import lock_valid_token, require_access
from .report import render, review
from .state import retrieve, store
from .verification import capture, compare, receipt_for, snapshot
from .workbooks import verify_sources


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
    entry = {"body": body, "sha256": book["sha256"]}
    return {"extraction_id": store(request.employee, "extraction", entry), "sha256": entry["sha256"],
            "rows": len(data["rows"]), "products": len(data["products"])}


def page(items, args):
    start, limit = args.get("offset", 0), args.get("limit", 50)
    stop = start + limit
    return {"items": items[start:stop], "total": len(items), "offset": start,
            "next_offset": stop if stop < len(items) else None}


def build_import_plan(request, args):
    entry = retrieve(request.employee, "extraction", args["extraction_id"])
    body = entry["body"]
    result, etag = build_for_import(PlanRequest(request, body), validate(body))
    plan = result["plan"]
    data = {**entry, "etag": etag, "plan_token": result["plan_token"]}
    # 逐页查看相同版本时只缓存一份输入。版本变化时旧预览仍指向原来的计划。
    handle = store(request.employee, "plan", data, handle=digest([args["extraction_id"], etag])[:32])
    return {"plan_id": handle, "sha256": entry["sha256"], "version": etag, "task": plan["task"],
            "products": plan["products"], "lines": page(plan["lines"], args),
            "purchases": page(plan["purchases"], args), "questions": plan["questions"]}


def check_import_plan(request, args):
    entry = retrieve(request.employee, "plan", args["plan_id"])
    body = entry["body"]
    result, etag = build_for_import(PlanRequest(request, body), validate(body), include_draft_validation=True)
    if etag != entry["etag"] or result["plan_token"] != entry["plan_token"]:
        raise Conflict(VERSION_CONFLICT)
    checks = result["checks"]
    if checks["exit_code"] == 2:
        return {**checks, "report": render({}, 2, {})}
    blockers = result.get("draft_blockers", {})
    entry["review"] = review(result["plan"], checks, blockers)
    # 不允许客户端自己宣称已检查或覆盖退出码。凭据随本人重新领取令牌而失效。
    entry["binding"] = digest(request.auth.digest)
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
    key = ImportDraftKeySerializer(data={"idempotency_key": args["idempotency_key"]})
    key.is_valid(raise_exception=True)
    key = key.validated_data["idempotency_key"]
    body = entry["body"]
    params = {**validate(body), "plan_token": entry["plan_token"]}
    context = PlanRequest(request, body, entry["etag"])
    result, replayed = save_import_draft(context, params, key)
    receipt = receipt_for(request, key)
    if not replayed:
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

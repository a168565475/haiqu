"""保存后重新查询各款草稿。持久化摘要和定位信息，不复制原文、令牌或客户资料。"""
from django.db import transaction
from rest_framework.exceptions import NotFound

from apps.core.api.concurrency import etag_for_instance
from apps.core.api.exceptions import Conflict
from ..import_plan.drafts import digest
from ..import_plan.selectors import importable_tasks
from ..models import BomImportDraftReceipt
from ..selectors import accessible_boms
from .identity import require_access
from .report import render


def receipt_for(request, key):
    receipt = BomImportDraftReceipt.objects.filter(employee=request.employee, key_digest=digest(key)).first()
    if not receipt or not receipt.result:
        raise NotFound("未找到本人这次保存的回执。")
    return receipt


def fields_hash(instance, exclude=()):
    return digest({f.attname: getattr(instance, f.attname) for f in instance._meta.concrete_fields
                   if f.name not in exclude})


def snapshot(request, receipt, *, descriptors=None):
    task_id = receipt.result["production_task_id"]
    if not importable_tasks(request).filter(pk=task_id).exists():
        raise NotFound("未找到当前可访问的任务。")
    ids = [d["id"] for d in receipt.result["drafts"]]
    rows = accessible_boms(request, permission="boms.view_bom").filter(
        production_task_id=task_id, pk__in=ids,
    ).prefetch_related("sections__lines")
    result = {}
    for bom in rows:
        sections, lines = {}, {}
        for section in bom.sections.all():
            sections[str(section.pk)] = fields_hash(section)
            for line in section.lines.all():
                origin = line.raw_values.get("import_plan", {})
                lines[str(line.pk)] = {
                    "sheet": origin.get("sheet"), "cell": origin.get("cell"), "digest": fields_hash(line),
                    "purchase_required": line.purchase_required,
                    **{f: getattr(line, f) for f in ("unit", "unit_consumption", "total_consumption",
                                                   "total_purchase_quantity", "budget_quantity")},
                }
        result[str(bom.pk)] = {"header": fields_hash(bom), "sections": sections, "lines": lines}
        if descriptors is not None:
            descriptors[str(bom.pk)] = {
                "id": str(bom.pk), "product_id": str(bom.product_line_id), "bom_number": bom.bom_number,
                "version_number": bom.version_number, "status": bom.status, "etag": etag_for_instance(bom),
                "product_confirmed": bom.product_information_confirmed_at is not None, "line_count": len(lines),
                "pending_new_count": bom.source_metadata.get("pending_new_count"),
            }
    return result


def compare(receipt, current):
    differences = []
    for descriptor in receipt.result["drafts"]:
        pk = descriptor["id"]
        before = receipt.readback_basis[pk]
        after = current.get(pk)
        point = {"bom_id": pk, "product_id": descriptor["product_id"]}
        if after is None:
            differences.append({**point, "field": "bom", "reason": "已移除、归档或不可见"})
            continue
        for field in ("header", "sections"):
            if before[field] != after[field]:
                differences.append({**point, "field": field})
        for line_id in sorted(before["lines"].keys() | after["lines"].keys()):
            left, right = before["lines"].get(line_id), after["lines"].get(line_id)
            if left == right:
                continue
            loc = {**point, "line_id": line_id, **{k: (left or right)[k] for k in ("sheet", "cell")}}
            if not left or not right:
                differences.append({**loc, "field": "line", "reason": "缺行" if left else "多行"})
                continue
            changed = [k for k in left if k != "digest" and left[k] != right[k]]
            for field in changed:
                differences.append({**loc, "field": field, "expected": left[field], "actual": right[field]})
            if not changed:
                differences.append({**loc, "field": "line", "reason": "选料、关联或其他明细字段已变化"})
    return {"matched": not differences, "checked_boms": len(current),
            "checked_lines": sum(len(b["lines"]) for b in current.values()), "differences": differences}


def capture(request, receipt, review):
    baseline = snapshot(request, receipt)
    if len(baseline) != len(receipt.result["drafts"]):
        raise Conflict("无法回读全部已建草稿，本次保存已回滚。")
    if review:
        baseline["_review"] = review
    receipt.readback_basis = baseline
    receipt.save(update_fields=["readback_basis", "updated_at"])


@transaction.atomic
def readback_diff(request, args):
    require_access(request, "boms.view_bom")
    receipt = receipt_for(request, args["idempotency_key"])
    if not receipt.readback_basis:
        raise NotFound("该键没有 MCP 草稿保存依据。")
    live = {}
    diff = compare(receipt, snapshot(request, receipt, descriptors=live))
    drafts = [live[d["id"]] for d in receipt.result["drafts"] if d["id"] in live]
    result = receipt.result
    review = receipt.readback_basis.get("_review")
    if not review:
        # 早期回执只有计数，没有保存逐项摘要或提问。
        task = importable_tasks(request).get(pk=result["production_task_id"])
        review = {"task": task.task_number}
    report = render(review, result.get("check_exit_code"), result.get("check_counts", {}),
                    saved=result["drafts"], diff=diff)
    return {**result, "drafts": drafts, "readback_diff": diff, "report": report}

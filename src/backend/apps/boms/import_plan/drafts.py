"""计划只在服务器生成。凭据绑定经办人、原格、ERP 版本、展开结果与检查结果。"""
import hashlib
import json

from django.core import signing
from django.core.serializers.json import DjangoJSONEncoder
from django.db import transaction
from rest_framework.exceptions import PermissionDenied, ValidationError

from apps.core.api.concurrency import PreconditionFailed, PreconditionRequired, etag_for_instance
from apps.core.api.exceptions import Conflict
from apps.reference_data.models import TubeCalculationFormula

from ..models import Bom, BomCreationMethod, BomImportDraftReceipt
from ..services import BOM_CREATION_TASK_STATUSES, create_bom
from .draft_lines import prepare_drafts, readback, validate_rows
from .plan_evidence import check_built_plan
from .selectors import material_options, task_context
from .service import build_validated_plan


VERSION_CONFLICT = "任务、款色、BOM 或选料资料已变化，请重新生成计划。"
SALT = "boms.import_plan.draft.v1"


def digest(value):
    encoded = json.dumps(value, ensure_ascii=False, sort_keys=True, cls=DjangoJSONEncoder,
                         separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(encoded.encode()).hexdigest()


def binding(request, params):
    return {
        "actor": digest([request.user.pk, request.employee.pk]),
        "input": digest([params["production_task_id"], request.data["extraction"]]),
    }


def check_token(request, params):
    try:
        ticket = signing.Signer(salt=SALT).unsign_object(params["plan_token"])
    except signing.BadSignature as exc:
        raise ValidationError({"plan_token": "请使用本次生成计划时返回的原始凭据。"}) from exc
    expected = binding(request, params)
    if ticket["actor"] != expected["actor"]:
        raise PermissionDenied("只能保存本人生成的导入计划。")
    if ticket["input"] != expected["input"]:
        raise ValidationError({"extraction": "生成计划后原格或候选项已更改，请重新生成计划。"})
    supplied = request.headers.get("If-Match")
    if not supplied:
        raise PreconditionRequired()
    if supplied != ticket["etag"]:
        raise Conflict(VERSION_CONFLICT)
    return ticket


def build_snapshot(request, data, task, products, catalogs, units, *, lock=False):
    formula_versions = []
    if any("pipe" in r for r in data["rows"]):
        formulas = TubeCalculationFormula.objects.order_by("group_key")
        if lock:
            formulas = formulas.select_for_update()
        formula_versions = [f.updated_at.isoformat() for f in formulas]
    plan = build_validated_plan(data, request.data["extraction"]["rows"], catalogs, products)
    checks = check_built_plan(data, plan, products, catalogs, units)
    if checks["exit_code"] == 2:
        raise ValidationError({"extraction": checks["error"]})
    selected = {p["id"] for p in data["products"]}
    history = Bom.objects.filter(product_line_id__in=selected).only(
        "id", "updated_at", "status", "archived_at", "version_number",
    ).order_by("pk")
    versions = {
        "task": [etag_for_instance(task), task.status],
        "products": {key: [etag_for_instance(p), p.quantity, p.material_snapshot,
                           etag_for_instance(p.product_catalog) if p.product_catalog else None]
                     for key, p in products.items()},
        "boms": [(etag_for_instance(b), b.status, b.archived_at, b.version_number) for b in history],
        "catalogs": {key: etag_for_instance(c) for key, c in catalogs.items()},
        "formulas": formula_versions,
    }
    version = digest([versions, plan, checks])
    return plan, checks, f'"{version}"'


def build_for_import(request, params, *, include_draft_validation=False):
    data = params["extraction"]
    task, products = task_context(request, params["production_task_id"], data)
    catalogs, units = material_options(request, data["rows"])
    plan, checks, etag = build_snapshot(request, data, task, products, catalogs, units)
    token = signing.Signer(salt=SALT).sign_object({**binding(request, params), "etag": etag})
    result = {"plan": plan, "checks": checks, "plan_token": token}
    if include_draft_validation:
        try:
            validate_rows(data, plan, checks, products, catalogs)
        except ValidationError as exc:
            result["draft_blockers"] = exc.detail
    return result, etag


def replay(receipt, request_digest, task):
    if receipt.request_digest != request_digest:
        raise Conflict("该幂等键已经用于另一份计划，请为新计划使用新键。")
    reported = {b["id"]: b["etag"] for b in receipt.result["drafts"]}
    saved = Bom.objects.filter(production_task=task, pk__in=reported, archived_at__isnull=True).only("id", "updated_at")
    if {str(b.pk): etag_for_instance(b) for b in saved} != reported:
        raise Conflict("原请求已经保存，相关 BOM 后续已变更或移除。本次未重复建单。")
    return receipt.result


@transaction.atomic
def save_import_draft(request, params, key, *, catalog_sources=None, verify_choices=None):
    ticket = check_token(request, params)
    data = params["extraction"]
    try:
        task, products = task_context(request, params["production_task_id"], data, lock=True)
    except ValidationError as exc:
        # 签名已证明输入未变，原先可用的任务或产品行在预览后发生了变化。
        raise Conflict(VERSION_CONFLICT) from exc
    catalogs, units = material_options(request, data["rows"], lock=True)
    request_digest = digest(ticket if verify_choices is None else [ticket, catalog_sources])
    receipt, created = BomImportDraftReceipt.objects.get_or_create(
        employee=request.employee, key_digest=digest(key), defaults={"request_digest": request_digest},
    )
    if not created:
        return replay(receipt, request_digest, task), True
    if task.status not in BOM_CREATION_TASK_STATUSES:
        raise Conflict("当前任务状态不能新建 BOM。")
    plan, checks, etag = build_snapshot(request, data, task, products, catalogs, units, lock=True)
    if etag != ticket["etag"]:
        raise Conflict(VERSION_CONFLICT)
    if verify_choices is not None:
        verify_choices(request, data, catalog_sources)
    try:
        drafts = prepare_drafts(request, data, plan, checks, products, catalogs)
    except PreconditionFailed as exc:
        raise Conflict(VERSION_CONFLICT) from exc
    saved = {}
    for draft in drafts:
        bom = create_bom(product_line=products[draft.product_id], creation_method=BomCreationMethod.IMPORT,
                         actor_employee=request.employee, request=request, import_draft=draft)
        saved[bom.pk] = draft
    # 必须重新查库。明细、关联、数量或核对状态不一致时整单回滚，包括本次幂等键。
    results, diff = readback(task, saved)
    receipt.result = {"production_task_id": str(task.pk), "drafts": results, "readback_diff": diff,
                      "check_exit_code": checks["exit_code"], "check_counts": checks["counts"]}
    receipt.save(update_fields=["result", "updated_at"])
    return receipt.result, False

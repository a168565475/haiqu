"""多款 Excel 只读预览、员工确认和整批保存。客户端只能重新指定等件数的任务款色。"""
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation

from django.core import signing
from django.db import transaction
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError

from apps.core.api.concurrency import PreconditionRequired, etag_for_instance
from apps.core.api.exceptions import Conflict

from .import_policy import require_import_access
from .import_plan.drafts import digest, replay
from .import_plan.selectors import importable_tasks
from .models import Bom, BomCreationMethod, BomImportDraftReceipt, BomLine, BomStatus
from .services import BOM_CREATION_TASK_STATUSES, _create_sections, create_bom
from .uploads import persist_prepared_bom_upload, prepare_bom_upload
from .workbook_color_plan import build_color_plan
from .workbook_import import BomWorkbookError


SIGNER = signing.Signer(salt="boms.workbook_colors.v1")
STALE = "任务、款色或用料方案已变化，请重新上传并核对分款。"


def _products(task, selected_id, *, lock=False):
    lines = task.products.all()
    if lock:
        lines = lines.select_for_update(of=("self",)).order_by("pk")
    products = list(lines)
    selected = next((p for p in products if p.pk == selected_id), None)
    if selected is None:
        raise Conflict(STALE)

    def identity(line):
        return tuple(field.strip() for field in (
            line.product_code_snapshot, line.product_name_snapshot, line.specification_snapshot,
        ))

    group = identity(selected)
    return sorted((p for p in products if identity(p) == group), key=lambda p: p.line_number)


def _require_unbound(task, products):
    if task.status not in BOM_CREATION_TASK_STATUSES:
        raise Conflict("当前任务状态不能创建 BOM，请先核对任务状态。")
    if Bom.objects.filter(product_line__in=products, archived_at__isnull=True).exists():
        raise Conflict("这些款色中已有 BOM，请核对原有版本。本次没有重复建单或覆盖原单。")


def _version(task, products):
    return digest([etag_for_instance(task), task.task_number, task.status,
                   [(etag_for_instance(p), p.quantity, p.line_number, p.color_name_snapshot, p.color_code_snapshot,
                     p.color_card_snapshot, p.material_snapshot, p.product_catalog_id) for p in products]])


def _binding(request, selected, prepared):
    return {
        "actor": digest([request.user.pk, request.employee.pk]),
        "input": digest([selected.pk, selected.production_task_id, prepared.original_name, prepared.content_hash]),
    }


def preview_colors(request, selected, prepared):
    task = selected.production_task
    products = _products(task, selected.pk)
    result = build_color_plan(prepared.temporary_path, prepared.original_name, products)
    if result is None:
        return None
    if not importable_tasks(request).filter(pk=task.pk).exists():
        raise NotFound("未找到可访问的生产任务。")
    _require_unbound(task, products)
    plan, _ = result
    version = _version(task, products)
    etag = f'"{digest([version, plan])}"'
    ticket = {**_binding(request, selected, prepared), "version": version, "etag": etag}
    return {**plan, "token": SIGNER.sign_object(ticket), "etag": etag}


def _check_ticket(request, selected, prepared, token):
    try:
        ticket = SIGNER.unsign_object(token)
    except signing.BadSignature as exc:
        raise ValidationError({"token": "请重新上传用料表，核对本次分款方案。"}) from exc
    expected = _binding(request, selected, prepared)
    if ticket["actor"] != expected["actor"]:
        raise PermissionDenied("只能保存本人预览的分款方案。")
    if ticket["input"] != expected["input"]:
        raise ValidationError({"workbook": "用料表或所选产品已更换，请重新预览分款。"})
    if not request.headers.get("If-Match"):
        raise PreconditionRequired()
    if request.headers["If-Match"] != ticket["etag"]:
        raise Conflict(STALE)
    return ticket


def _confirmed_plans(prepared, products, ticket, assignments):
    args = prepared.temporary_path, prepared.original_name, products
    result = build_color_plan(*args)
    if result is None or f'"{digest([ticket["version"], result[0]])}"' != ticket["etag"]:
        raise Conflict(STALE)
    plan, drafts = result
    proposed = sorted((block["key"], block["product_id"]) for block in plan["blocks"])
    if proposed != [(item["key"], item["product_id"]) for item in assignments]:
        # 改配时走同一套一一对应、件数和采购分配校验，不接受前端提交的用量。
        _, drafts = build_color_plan(*args, assignments=assignments)
    suggested = {block["key"]: block for block in plan["blocks"]}
    for row in assignments:
        block = suggested[row["key"]]
        draft = drafts[row["product_id"]]
        draft["metadata"]["color_allocation"] = {
            "source_block": block["title"], "product_id": row["product_id"],
            "suggested_product_id": block["product_id"], "manual_change": row["product_id"] != block["product_id"],
            "page_quantity": draft["metadata"]["product_quantity"], "quantity": block["quantity"],
        }
    return drafts


@dataclass
class ColorDraft:
    product_id: str
    header: dict
    source_file: object

    def persist(self, bom):
        # 共用同一份已扫描的原件，跳过产品自动核对及历史 BOM 余量刷新。
        bom.source_file = self.source_file
        bom.save(update_fields=["source_file"])
        _create_sections(bom, self.header, defer_import_material_matching=True)


def _amount(value):
    if value in (None, ""):
        return ""
    try:
        return Decimal(str(value))
    except InvalidOperation:
        return value


def _readback(bom, plan):
    bom.refresh_from_db()
    rows = BomLine.objects.filter(section__bom=bom).select_related("section", "parent_part").order_by(
        "section__line_number", "line_number",
    )
    expected = [(s["title"], line) for s in plan["sections"] for line in s["lines"]]
    if (bom.status != BomStatus.PENDING_CONFIRMATION or bom.product_information_confirmed_at
            or bom.order_quantity != plan["source_quantity"] or len(rows) != len(expected)
            or bom.source_metadata.get("color_allocation") != plan["metadata"]["color_allocation"]):
        raise Conflict("分款草稿的状态、件数或明细数量不符，已取消整批保存。")
    component_ids = {source["raw_values"]["workbook_component_key"]: line.pk
                     for line, (_, source) in zip(rows, expected)
                     if source["raw_values"].get("workbook_component_key")}
    for line, (title, source) in zip(rows, expected):
        raw = source["raw_values"]
        if (line.section.title != title or line.source_row_number != source["source_row_number"]
                or line.part_name != source["part_name"] or line.component_kind != source.get("component_kind", "")
                or line.purchase_required != (raw.get("purchase_required") is not False)
                or line.raw_values.get("units_per_box") != raw.get("units_per_box")
                or line.raw_values.get("color_allocation") != raw.get("color_allocation")):
            raise Conflict("分款草稿的物料或采购归属不符，已取消整批保存。")
        amounts = {key: source.get(key) for key in (
            "unit_consumption", "total_consumption", "purchase_consumption", "total_purchase_quantity",
            "source_order_quantity", "budget_quantity", "branch_count", "inventory_quantity",
        )}
        if line.component_kind:
            if (line.parent_part_id != component_ids.get(raw.get("workbook_parent_key"))
                    or line.fabric_source_line_id != component_ids.get(raw.get("workbook_fabric_key"))
                    or line.raw_values.get("workbook_pieces_per_product") != raw.get("workbook_pieces_per_product")):
                raise Conflict("裁片的数量依据、部位或来源面料有变化，已取消整批保存。")
            pieces, parts = source.get("pieces_per_part"), source.get("parts_per_product")
            amounts.update(parts_per_product=parts, pieces_per_part=pieces,
                           unit_consumption=pieces or parts, cut_piece_quantity=pieces)
            if line.parent_part_id:
                parts = line.parent_part.parts_per_product
            if parts and (pieces or line.component_kind == "SEWN_PART"):
                amounts["total_consumption"] = (pieces or 1) * parts * bom.order_quantity
        if any(_amount(getattr(line, key)) != _amount(value) for key, value in amounts.items()):
            raise Conflict(f"{title}原表第 {line.source_row_number} 行数量与方案不符，已取消整批保存。")
    return {"id": str(bom.pk), "product_id": str(bom.product_line_id), "bom_number": bom.bom_number,
            "etag": etag_for_instance(bom)}


def save_color_drafts(request, selected, params):
    prepared = prepare_bom_upload(params["workbook"])
    path = None
    try:
        ticket = _check_ticket(request, selected, prepared, params["token"])
        assignments = params["assignments"]
        request_digest = digest([ticket, assignments])
        with transaction.atomic():
            require_import_access(request.employee, lock=True)
            task = importable_tasks(request).select_for_update().filter(pk=selected.production_task_id).first()
            if not task:
                raise NotFound("未找到可访问的生产任务。")
            products = _products(task, selected.pk, lock=True)
            receipt, created = BomImportDraftReceipt.objects.get_or_create(
                employee=request.employee, key_digest=digest(["workbook-colors", params["token"]]),
                defaults={"request_digest": request_digest},
            )
            if not created:
                return replay(receipt, request_digest, task), True
            _require_unbound(task, products)
            if _version(task, products) != ticket["version"]:
                raise Conflict(STALE)
            try:
                plans = _confirmed_plans(prepared, products, ticket, assignments)
            except BomWorkbookError as exc:
                raise ValidationError({"workbook": str(exc)}) from exc
            source, path = persist_prepared_bom_upload(prepared, request.employee)
            results = []
            for product in products:
                plan = plans[str(product.pk)]
                draft = ColorDraft(str(product.pk), plan, source)
                bom = create_bom(product_line=product, creation_method=BomCreationMethod.IMPORT,
                                 actor_employee=request.employee, request=request, import_draft=draft)
                results.append(_readback(bom, plan))
            receipt.result = {"drafts": results}
            receipt.save(update_fields=["result", "updated_at"])
        return receipt.result, False
    except Exception:
        if path is not None:
            path.unlink(missing_ok=True)
        raise
    finally:
        prepared.cleanup()

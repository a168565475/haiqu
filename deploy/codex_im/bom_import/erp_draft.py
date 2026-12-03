"""ERP-side BOM adapter. Only the trusted bridge supplies the verified sender and user decisions."""

import hashlib
import json
import re
from contextlib import ExitStack
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from pathlib import Path
from types import SimpleNamespace
from uuid import UUID, uuid4
from zipfile import BadZipFile

from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import transaction
from django.db.models import Q, Sum
from openpyxl import load_workbook
from openpyxl.utils.cell import coordinate_to_tuple
from openpyxl.utils.exceptions import InvalidFileException
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError

from apps.access_control import module_policy
from rest_framework import serializers

from apps.boms.api.serializers import BomLineWriteSerializer, BomUpdateInputSerializer, FIXED_BOM_SECTIONS
from apps.boms.models import Bom, BomCreationMethod, BomStatus
from apps.boms.services import _quantity_snapshot, create_bom, update_bom_lines
from apps.boms.uploads import persist_prepared_bom_upload, prepare_bom_upload
from apps.boms.workbook_import import BomWorkbookError, parse_bom_workbook, validate_workbook_identity
from apps.core.api.concurrency import etag_for_instance
from apps.core.api.exceptions import Conflict
from apps.core.audit import write_audit_log
from apps.core.auth import active_employee_for
from apps.production_tasks.models import ProductionTask, ProductionTaskStatus
from apps.production_tasks.selectors import accessible_production_tasks
from apps.products.models import RawMaterialInformation
from apps.wecom.models import WeComBinding


SECTION_CATEGORY = {"管材类": "管材", "五金件": "五金", "塑料件类": "塑料件", "辅料类": "辅料",
                    "面料类": "面料", "包材类": "包材", "裁剪明细": "裁片"}
SECTION_COLOR = {"五金件": "hardware_color", "塑料件类": "plastic_color", "辅料类": "accessory_color",
                 "面料类": "fabric_color_name", "包材类": "packaging_color", "裁剪明细": "cutting_color"}
SECTION_NUMBER = {"五金件": "hardware_material_number", "塑料件类": "plastic_material_number",
                  "包材类": "packaging_material_number", "裁剪明细": "cutting_material_number"}
QUANTITY_FIELDS = {"unit_consumption", "branch_count", "cut_piece_quantity", "purchase_consumption",
                   "units_per_box", "material_quantity", "tube_cut_piece_count", "cutting_pieces_per_set"}
TEXT_FIELDS = {"part_name", "material", "specification", "unit", "length_value", "notes",
               "material_number", "color", "raw_material", "total_consumption", "weight_grams",
               "source_order_quantity", "total_purchase_quantity", "original_material_length"}
ROW_FIELDS = TEXT_FIELDS | QUANTITY_FIELDS | {
    name for name, field in BomLineWriteSerializer().fields.items()
    if isinstance(field, (serializers.CharField, serializers.DecimalField, serializers.IntegerField))
    and not isinstance(field, (serializers.UUIDField, serializers.ChoiceField))}
PRODUCT_KEYS = {"task_number", "product_code", "product_name", "color", "quantity"}


@dataclass(frozen=True)
class Actor:
    corp_id: str
    wecom_user_id: str
    user_id: int
    employee_id: UUID


def resolve_actor(*, corp_id, wecom_user_id):
    binding = WeComBinding.objects.select_related("employee__user").filter(
        corp_id=corp_id, user_id__iexact=wecom_user_id).first()
    if not binding or active_employee_for(binding.employee.user) != binding.employee:
        raise PermissionDenied("本企微账号没有绑定有效 ERP 员工。")
    return Actor(corp_id, binding.user_id, binding.employee.user_id, binding.employee_id)


def _context(actor, *, writing=False):
    qs = WeComBinding.objects.select_related("employee__user")
    if writing:
        qs = qs.select_for_update(of=("self", "employee"))
    binding = qs.filter(corp_id=actor.corp_id, user_id__iexact=actor.wecom_user_id,
                        employee_id=actor.employee_id, employee__user_id=actor.user_id).first()
    if not binding or active_employee_for(binding.employee.user) != binding.employee:
        raise PermissionDenied("企微绑定或员工状态已变化。")
    user = binding.employee.user
    if user.is_superuser and user.username != "admin":
        from apps.access_control.models import RoleSuperuserState
        from apps.access_control.superuser_services import configured, eligible_for_superuser_role
        requires_role = RoleSuperuserState.objects.filter(user=user, original_is_superuser=False).exists()
        if requires_role and not (configured() and eligible_for_superuser_role(user)):
            raise PermissionDenied("当前管理员角色已失效，请在 ERP 核对本人权限。")
    request = SimpleNamespace(user=user, employee=binding.employee, META={"HTTP_USER_AGENT": "Haiqu WeCom BOM import"},
                              request_id=str(uuid4()), FILES={}, headers={}, data={})
    return request


def _permitted_task(request, task_number, permissions):
    for code in ("production_tasks.view_productiontask", *permissions):
        if not module_policy.has_permission(request, code):
            raise PermissionDenied("当前 ERP 账号缺少权限：" + code)
    tasks = accessible_production_tasks(request, permission="production_tasks.view_productiontask")
    for code in permissions:
        tasks = tasks.filter(pk__in=accessible_production_tasks(request, permission=code).values("pk"))
    task = tasks.filter(task_number=task_number, archived_at__isnull=True).first()
    if not task:
        raise NotFound("未找到此账号可访问的生产任务。")
    return task


def lookup(actor, *, task_number):
    task = _permitted_task(_context(actor), task_number, ())
    return {"task_number": task.task_number, "status": task.status,
            "products": [{"id": str(row.pk), "product_code": row.product_code_snapshot,
                          "product_name": row.product_name_snapshot, "color": row.color_name_snapshot,
                          "color_code": row.color_code_snapshot, "quantity": row.quantity,
                          "specification": row.specification_snapshot}
                         for row in task.products.order_by("line_number")]}


def _issue(code, message, field="", sheet="", row=None):
    return {"code": code, "message": message, "field": field, "sheet": sheet, "row": row}


def _text(value):
    return "" if value is None else str(value).strip()


def _decimal(value):
    try:
        number = Decimal(_text(value))
        return number if number.is_finite() else None
    except InvalidOperation:
        return None


def _cell_reader(prepared, stack):
    if prepared.suffix == ".xlsx":
        try:
            book = load_workbook(prepared.temporary_path, read_only=False, data_only=True)
        except (BadZipFile, InvalidFileException, KeyError, ValueError) as exc:
            raise ValidationError("无法核对 XLSX 文件，请确认原文件完整且未加密。") from exc
        stack.callback(book.close)
        dimensions = {s.title: (s.max_row, s.max_column) for s in book.worksheets}
        def read(sheet, row, column):
            if sheet not in dimensions or row > dimensions[sheet][0] or column > dimensions[sheet][1]:
                return None
            return book[sheet].cell(row, column).value
    else:
        import xlrd
        try:
            book = xlrd.open_workbook(str(prepared.temporary_path), on_demand=True)
        except xlrd.XLRDError as exc:
            raise ValidationError("无法核对 XLS 文件，请确认原文件完整且未加密。") from exc
        stack.callback(book.release_resources)
        def read(sheet, row, column):
            if sheet not in book.sheet_names():
                return None
            table = book.sheet_by_name(sheet)
            if row > table.nrows or column > table.ncols:
                return None
            return table.cell_value(row - 1, column - 1)

    def value(sheet, ref, row=None):
        if not isinstance(sheet, str) or not isinstance(ref, str) or not re.fullmatch(r"[A-Za-z]{1,3}[1-9][0-9]{0,6}", ref):
            raise ValidationError("原表位置必须包含工作表及有效单元格。")
        r, col = coordinate_to_tuple(ref.upper())
        if row is not None and row != r:
            raise ValidationError("用料字段所指单元格不在指定的原表行。")
        return _text(read(sheet, r, col))
    return value


def _material(line, section, sheet, row, issues, *, for_update):
    query = RawMaterialInformation.objects.filter(archived_at__isnull=True, category__archived_at__isnull=True,
        category__status="ACTIVE", unit__status="ACTIVE", unit__archived_at__isnull=True)
    if section == "裁剪明细":
        query = query.filter(item_type="SEMI_FINISHED", category__item_type="SEMI_FINISHED")
    else:
        query = query.filter(item_type="MATERIAL", category__item_type="MATERIAL", category__category_name=SECTION_CATEGORY[section])
    if for_update:
        query = query.select_for_update(of=("self",))
    for section_fields in (SECTION_COLOR, SECTION_NUMBER):
        wrong = [name for title, name in section_fields.items() if section != title and line.get(name)]
        if wrong:
            issues.append(_issue("material_field_section", "原料字段不属于当前用料分区。", wrong[0], sheet, row))
    semi_number = None
    if section == "裁剪明细":
        semi_number = line.get("cutting_material_number") or line.get("material_number")
        if semi_number:
            query = query.filter(semi_finished_number=semi_number)
    for field, db_field in (("part_name", "material_name"),
                             ("specification", "specification"), ("material", "material"), ("unit", "unit__unit_name")):
        if line.get(field):
            query = query.filter(**{db_field: line[field]})
    for field in ("color", SECTION_COLOR.get(section)):
        if color := line.get(field):
            query = query.filter(Q(color__isnull=True, color_snapshot=color) | Q(color__color_name=color))
    for field, db_field in (("fabric_color_card", "color__color_card"), ("fabric_color_code", "color__color_code")):
        if line.get(field):
            query = query.filter(**{db_field: line[field]})
    matches = list(query.values("pk", "material_name", "material", "specification",
                                "unit__unit_name", "color_snapshot", "color__color_name")[:2])
    supplied_id = line.get("source_inventory_material_id")
    if (not (semi_number or line.get("part_name")) or len(matches) != 1
            or (supplied_id and str(matches[0]["pk"]) != str(supplied_id))):
        issues.append(_issue("material_match", "请核对品名、规格和单位，当前不能唯一对应现有物料。",
                             "source_inventory_material_id", sheet, row) |
                      {"source": {key: line[key] for key in ("material_number", "part_name", "material", "specification", "unit", "color") if line.get(key)},
                       "candidates": [{**item, "pk": str(item["pk"])} for item in matches]})
        return None
    return matches[0]


def _native_source(prepared, product, issues, *, for_update):
    try:
        plan = parse_bom_workbook(prepared.temporary_path, prepared.original_name)
    except BomWorkbookError as exc:
        issues.append(_issue("mapping_required", str(exc), "sections"))
        return {}, [], None
    issues.extend(_issue("product_mismatch", message, "product") for message in validate_workbook_identity(plan, product))
    rows = []
    for section in plan["sections"]:
        for line in section["lines"]:
            title = next((t for t in SECTION_CATEGORY if t == section["title"]), None)
            if not title:
                title = {"PROFILE": "管材类", "ACCESSORY": "五金件", "FABRIC": "面料类"}.get(section["section_type"])
            if not title:
                issues.append(_issue("section_unresolved", "需要按 ERP 分区核对表格。", "sections"))
                continue
            headers = section["headers"]
            for column, label in headers.items():
                if label.strip() in {"物料编码", "原料编码", "原材料编号", "物料编号"}:
                    line["material_number"] = line["raw_values"].get(column, "")
                elif label.strip() in {"颜色", "原料颜色", "颜色名称", "配件颜色", "面料颜色"}:
                    line["color"] = line["raw_values"].get(column, "")
            if not line.get("unit") or not any(_decimal(line.get(k)) is not None and _decimal(line[k]) > 0 for k in QUANTITY_FIELDS):
                issues.append(_issue("quantity_unresolved", "原表用料行缺少有效单位或明确用量。", "quantity",
                                     plan["sheet_name"], line["source_row_number"]))
            raw = _material(line, title, plan["sheet_name"], line["source_row_number"], issues, for_update=for_update)
            rows.append({"sheet": plan["sheet_name"], "row": line["source_row_number"],
                         "material_id": str(raw["pk"]) if raw else None})
    return plan["metadata"], rows, plan["source_quantity"]


def _source_value(ref, read, sheet, row, value, trusted_answers):
    if isinstance(ref, str):
        return read(sheet, ref, row)
    if not isinstance(ref, dict):
        raise ValidationError("字段来源应为原表单元格或本次用户答复。")
    if set(ref) == {"sheet", "cell"}:
        return read(ref["sheet"], ref["cell"])
    if set(ref) == {"answer", "quote"}:
        index, quote = ref["answer"], ref["quote"]
        if type(index) is not int or not 1 <= index <= len(trusted_answers) or not isinstance(quote, str) or not quote:
            raise ValidationError("字段答复索引或引用无效。")
        answer = trusted_answers[index - 1]
        present = isinstance(answer, str) and quote in answer
        if present and _decimal(quote) is not None:
            present = re.search(r"(?<![\d.])" + re.escape(quote) + r"(?![\d.])", answer) is not None
        if not present or value != quote.strip():
            raise ValidationError("补录的值与这次本人答复原文不符。")
        return value
    raise ValidationError("字段来源必须指向明确的原表单元格或本人答复。")


def _mapped_source(sections, read, issues, trusted_answers, *, for_update):
    if not isinstance(sections, list) or len(sections) != len(FIXED_BOM_SECTIONS):
        raise ValidationError("请提交 ERP 的固定七个分区。")
    mapped, evidence, seen = [], [], set()
    for section in sections:
        if (not isinstance(section, dict) or not isinstance(section.get("lines"), list) or
                dict(FIXED_BOM_SECTIONS).get(section.get("title")) != section.get("section_type") or
                section.get("title") not in SECTION_CATEGORY):
            raise ValidationError("分区名称、类型或用料行无效。")
        lines = []
        for line in section["lines"]:
            if not isinstance(line, dict):
                raise ValidationError("用料明细应为对象。")
            unknown = set(line) - ROW_FIELDS - {"source_sheet", "source_row_number", "source_cells", "source_inventory_material_id"}
            if unknown:
                raise ValidationError("需核对未映射的用料字段：" + "、".join(sorted(unknown)))
            sheet, row, refs = line.get("source_sheet"), line.get("source_row_number"), line.get("source_cells")
            if not isinstance(sheet, str) or type(row) is not int or row < 1 or not isinstance(refs, dict):
                raise ValidationError("用料行缺少工作表、行号或字段单元格。")
            source_item = (sheet, row, _digest(refs))
            if source_item in seen:
                raise ValidationError("该产品的同一组用料单元格被重复提交，请核对。")
            seen.add(source_item)
            values = {key: _text(line[key]) for key in ROW_FIELDS & line.keys() if _text(line[key])}
            if set(refs) != set(values):
                raise ValidationError("每个用料字段都须保留对应的原表单元格。")
            for key, value in values.items():
                actual = _source_value(refs[key], read, sheet, row, value, trusted_answers)
                if actual != value and not (key in QUANTITY_FIELDS and _decimal(actual) is not None and _decimal(actual) == _decimal(value)):
                    issues.append(_issue("source_mismatch", "提交值与原表或本人答复不符。", key, sheet, row))
            raw = _material({**values, "source_inventory_material_id": line.get("source_inventory_material_id")},
                            section["title"], sheet, row, issues, for_update=for_update)
            material_id = str(raw["pk"]) if raw else None
            erp_fields = {}
            if raw:
                for dest, key in (("part_name", "material_name"), ("unit", "unit__unit_name"),
                                  ("material", "material"), ("specification", "specification")):
                    if not values.get(dest) and raw[key]:
                        values[dest] = erp_fields[dest] = raw[key]
                color_field = SECTION_COLOR.get(section["title"])
                color_value = raw["color__color_name"] or raw["color_snapshot"]
                if color_field and color_value and not values.get(color_field):
                    values[color_field] = erp_fields[color_field] = color_value
            if not values.get("unit") or not any(_decimal(values.get(k)) is not None and _decimal(values[k]) > 0
                                                 for k in QUANTITY_FIELDS & values.keys()):
                issues.append(_issue("quantity_unresolved", "请核对本行的单位和用量口径。", "quantity", sheet, row))
            values.pop("material_number", None)
            values.pop("color", None)
            lines.append({**values, "source_inventory_material_id": material_id})
            evidence.append({"section": section["title"], "sheet": sheet, "row": row, "cells": refs,
                             "material_id": material_id, "erp_fields": erp_fields})
        mapped.append({"title": section["title"], "section_type": section["section_type"], "lines": lines})
    if not evidence:
        raise ValidationError("BOM 至少需要一条用料明细。")
    if not issues:
        serializer = BomUpdateInputSerializer(data={"sections": mapped, "intent": "draft"})
        serializer.is_valid(raise_exception=True)
    return mapped, evidence


def _digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True, default=str,
                                     separators=(",", ":"), allow_nan=False).encode()).hexdigest()


def _plan(request, *, task_number, product_line_id, filename, content, stack, for_update, sections=None,
          product_evidence=None, product_line_confirmed=False, quantity_difference_reason="", trusted_answers=(),
          revision_of=None, expected_source_rows=None):
    if type(product_line_confirmed) is not bool or not isinstance(product_evidence or {}, dict):
        raise ValidationError("产品选择与原表证据格式不正确。")
    task = _permitted_task(request, task_number, ("boms.add_bom", "boms.change_bom") if sections is not None else ("boms.add_bom",))
    product = task.products.filter(pk=product_line_id).first()
    if not product:
        raise NotFound("所选产品行不属于指定的生产任务。")
    issues = []
    if task.status not in (ProductionTaskStatus.READY, ProductionTaskStatus.IN_PRODUCTION):
        issues.append(_issue("pmc_required", "请先由 PMC 确认生产任务。", "task_number"))
    if not isinstance(content, bytes) or not isinstance(filename, str) or Path(filename).name != filename or "\\" in filename:
        raise ValidationError("需要本次已核验的原附件名称与文件内容。")
    prepared = prepare_bom_upload(SimpleUploadedFile(filename, content))
    stack.callback(prepared.cleanup)
    latest = Bom.objects.filter(product_line=product, archived_at__isnull=True).order_by("-version_number").first()
    same_file = Bom.objects.filter(product_line=product, source_file__content_hash=prepared.content_hash).exists()
    if latest and not same_file and str(latest.pk) != revision_of:
        issues.append(_issue("revision_required", f"产品行已有 {latest.bom_number}，请确认是否基于该版本创建修订稿。",
                             "revision_of") | {"existing_bom_id": str(latest.pk), "existing_bom_number": latest.bom_number})
    elif revision_of and not same_file and (not latest or str(latest.pk) != revision_of):
        issues.append(_issue("revision_changed", "基于的 BOM 版本已变化，请重新核对。", "revision_of"))
    read = _cell_reader(prepared, stack) if sections is not None or product_evidence else None
    values = {}
    for key, ref in (product_evidence or {}).items():
        if key not in PRODUCT_KEYS or not isinstance(ref, dict):
            raise ValidationError("产品来源字段无效。")
        values[key] = read(ref.get("sheet"), ref.get("cell"))
        if not values[key]:
            issues.append(_issue("empty_source", "指定的原表单元格没有可读取的值。", key))
    expected = {"task_number": {task.task_number, task.order_number, task.contract_number},
                "product_code": {product.product_code_snapshot, product.product_number_snapshot, product.item_number_snapshot},
                "product_name": {product.product_name_snapshot, product.customer_product_name_snapshot},
                "color": {product.color_name_snapshot, product.color_code_snapshot, product.customer_color_snapshot}}
    for key in expected.keys() & values.keys():
        if values[key] not in expected[key] - {""}:
            issues.append(_issue("product_mismatch", "原表与所选生产任务产品不一致。", key))
    same = task.products.filter(product_code_snapshot=product.product_code_snapshot) if product.product_code_snapshot else task.products.filter(product_name_snapshot=product.product_name_snapshot)
    if values.get("color"):
        same = same.filter(Q(color_name_snapshot=values["color"]) | Q(color_code_snapshot=values["color"])
                           | Q(customer_color_snapshot=values["color"]))
    if same.exclude(pk=product.pk).exists() and product_line_confirmed is not True:
        issues.append(_issue("product_ambiguous", "同款有多条任务产品行，请核对具体颜色和产品行。", "product_line_id"))
    if sections is None:
        _, evidence, quantity = _native_source(prepared, product, issues, for_update=for_update)
        mapped = None
    else:
        if not product_line_confirmed and not (values.get("task_number") and (values.get("product_code") or values.get("product_name"))):
            issues.append(_issue("product_evidence", "请提供原表任务号、产品编号或名称，或由本人明确选择此产品行。", "product_line_id"))
        mapped, evidence = _mapped_source(sections, read, issues, trusted_answers, for_update=for_update)
        quantity = None
    if expected_source_rows is not None:
        if not isinstance(expected_source_rows, list) or any(not isinstance(r, dict) or not isinstance(r.get("sheet"), str)
                or type(r.get("row")) is not int or r["row"] <= 0 for r in expected_source_rows):
            raise ValidationError("每条已核对的来源行需列明 sheet 与 row。")
        expected_rows = {(r["sheet"], r["row"]) for r in expected_source_rows}
        actual_rows = {(r["sheet"], r["row"]) for r in evidence}
        for sheet, row in sorted(expected_rows - actual_rows):
            issues.append(_issue("missing_source_row", "本产品用料清单中有一行未提交。", "sections", sheet, row))
        for sheet, row in sorted(actual_rows - expected_rows):
            issues.append(_issue("unexpected_source_row", "这行不属于该产品已核对的来源行。", "sections", sheet, row))
    if "quantity" in values:
        referenced_quantity = _decimal(values["quantity"])
        if quantity is not None and referenced_quantity != quantity:
            issues.append(_issue("quantity_conflict", "所选单元格的数量与标准 BOM 产品数量不符。", "quantity"))
        quantity = referenced_quantity
        if quantity is None or quantity <= 0:
            issues.append(_issue("quantity_unresolved", "原表产品数量无效。", "quantity"))
    batch_quantity = task.delivery_batches.aggregate(total=Sum("quantity"))["total"]
    reason = _text(quantity_difference_reason)
    if len(reason) > 500:
        raise ValidationError("数量差异原因最多 500 字。")
    if not reason and any(q is not None and q != product.quantity for q in (quantity, batch_quantity)):
        issues.append(_issue("quantity_conflict", f"任务产品数量 {product.quantity}，原表数量 {quantity}，交货批次数量 {batch_quantity}。请核对。", "quantity"))
    used_answers = sorted({ref["answer"] for item in evidence for ref in item.get("cells", {}).values()
                           if isinstance(ref, dict) and "answer" in ref})
    answer_records = [{"answer": i, "text": trusted_answers[i - 1]} for i in used_answers
                      if type(i) is int and 1 <= i <= len(trusted_answers)]
    digest = _digest([request.employee.pk, task.pk, product.pk, product.quantity, task.status, batch_quantity,
                      prepared.content_hash, sections, product_evidence, product_line_confirmed, reason,
                      evidence, revision_of, answer_records, expected_source_rows])
    return {"ready": not issues, "issues": issues, "preview_digest": digest, "line_count": len(evidence),
            "task_number": task.task_number, "product_line_id": str(product.pk), "source_sha256": prepared.content_hash}, (
                product, prepared, mapped, evidence, quantity, reason, answer_records)


def prepare(actor, **plan):
    with ExitStack() as stack:
        try:
            return _plan(_context(actor), stack=stack, for_update=False, **plan)[0]
        except ValidationError as exc:
            return {"ready": False, "issues": [_issue("invalid_mapping", str(exc.detail))], "preview_digest": None}


def commit(actor, *, preview_digest, **plan):
    return commit_many(actor, plans=[{**plan, "preview_digest": preview_digest}])[0]


def commit_many(actor, *, plans):
    if not isinstance(plans, list) or not plans:
        raise ValidationError("请提交本次已预览的全部 BOM 目标。")
    if len({(p["task_number"], str(p["product_line_id"])) for p in plans}) != len(plans):
        raise ValidationError("同一批次含重复的任务产品行。")
    with ExitStack() as files, ExitStack() as rollback_files:
        with transaction.atomic():
            request = _context(actor, writing=True)
            numbers = {p["task_number"] for p in plans}
            list(ProductionTask.objects.select_for_update().filter(task_number__in=numbers).order_by("pk").values_list("pk", flat=True))
            ready = []
            for p in plans:
                args = {k: v for k, v in p.items() if k != "preview_digest"}
                preview, details = _plan(request, stack=files, for_update=True, **args)
                if not preview["ready"]:
                    raise ValidationError({"issues": preview["issues"]})
                if preview["preview_digest"] != p.get("preview_digest"):
                    raise Conflict("原表、物料匹配、任务或核对答案已经变化，请重新预览。")
                ready.append((p, details))
            results = []
            for p, (product, prepared, mapped, evidence, quantity, reason, answer_records) in ready:
                matches = list(Bom.objects.filter(product_line=product, source_file__content_hash=prepared.content_hash).order_by("version_number")[:2])
                if len(matches) > 1:
                    raise Conflict("原文件已有多个历史版本，请人工核对。")
                if matches:
                    bom = matches[0]
                    if bom.archived_at or bom.status != BomStatus.PENDING_CONFIRMATION:
                        raise Conflict("同一原文件已有非待确认的 BOM，请核对既有版本。")
                    if (bom.source_metadata or {}).get("wecom_preview_digest") != p["preview_digest"]:
                        raise Conflict("同一文件及产品已保存了另一份映射，请核对既有 BOM。")
                else:
                    bom = _save(request, product, prepared, mapped, evidence, quantity, reason, answer_records, p, rollback_files)
                results.append({"bom_id": str(bom.pk), "bom_number": bom.bom_number,
                                "status": bom.status, "replayed": bool(matches)})
        rollback_files.pop_all()
        return results


def _save(request, product, prepared, mapped, evidence, quantity, reason, answer_records, plan, rollback_files):
    if mapped is None:
        bom = create_bom(product_line=product, creation_method=BomCreationMethod.IMPORT,
                         uploaded_file=SimpleUploadedFile(prepared.original_name, plan["content"]),
                         quantity_difference_reason=reason, actor_employee=request.employee, request=request)
        from django.conf import settings
        rollback_files.callback((Path(settings.MEDIA_ROOT) / bom.source_file.storage_key).unlink, missing_ok=True)
        sources = {item["row"]: item["material_id"] for item in evidence}
        # The native template keeps raw columns/formulas. Freeze the unique stock source on those original rows.
        for section in bom.sections.all():
            for line in section.lines.all():
                line.raw_values = {**line.raw_values, "source_inventory_material_id": sources[line.source_row_number]}
                line.save(update_fields=["raw_values"])
    else:
        bom = create_bom(product_line=product, creation_method=BomCreationMethod.BLANK,
                         quantity_difference_reason=reason, actor_employee=request.employee, request=request)
        initial = bom.sections.get()
        for section in mapped:
            if section["title"] == initial.title:
                section["id"] = str(initial.pk)
        request.data = {"sections": mapped, "intent": "draft"}
        request.headers = {"If-Match": etag_for_instance(bom)}
        serializer = BomUpdateInputSerializer(data=request.data, context={"bom": bom})
        serializer.is_valid(raise_exception=True)
        bom = update_bom_lines(bom=bom, sections=serializer.validated_data["sections"], actor_employee=request.employee,
                               request=request, intent="draft")
        source, path = persist_prepared_bom_upload(prepared, request.employee)
        rollback_files.callback(path.unlink, missing_ok=True)
        bom.source_file = source
        bom.creation_method = BomCreationMethod.IMPORT
        bom.source_original_name = prepared.original_name
        bom.source_quantity = quantity
        bom.order_quantity, bom.batch_quantity, bom.quantity_difference = _quantity_snapshot(product, quantity)
        bom.source_sheet_name = next(iter({e["sheet"] for e in evidence})) if len({e["sheet"] for e in evidence}) == 1 else ""
    bom.source_metadata = {**bom.source_metadata, "wecom_preview_digest": plan["preview_digest"],
                           "wecom_source_rows": evidence, "wecom_product_evidence": plan.get("product_evidence") or {},
                           "wecom_answer_records": answer_records, "wecom_revision_of": plan.get("revision_of")}
    bom.save(update_fields=["creation_method", "source_file", "source_original_name", "order_quantity",
                            "batch_quantity", "quantity_difference", "source_quantity", "source_sheet_name", "source_metadata", "updated_at"])
    write_audit_log(object_type="BOM", object_id=bom.pk, action="IMPORT_WORKBOOK_DRAFT", context_type="PRODUCTION_TASK",
                    context_id=product.production_task_id, actor_employee=request.employee, request=request,
                    after_data={"source_sha256": prepared.content_hash, "source_lines": len(evidence), "status": bom.status,
                                "creation_method": bom.creation_method, "mapped_by_fields": mapped is not None})
    return bom

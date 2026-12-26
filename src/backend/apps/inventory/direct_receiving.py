"""仓库按生产任务直接收货。只共享采购收货的物料来源结构，不创建采购单或采购批次。"""
import hashlib
import json
from decimal import Decimal
from uuid import UUID

from django.core.serializers.json import DjangoJSONEncoder
from django.db.models import Prefetch, Q
from rest_framework.exceptions import NotFound, ValidationError

from apps.audit.models import AuditLog
from apps.core.api.concurrency import PreconditionFailed, PreconditionRequired
from apps.core.api.exceptions import Conflict
from apps.core.numbering import next_business_number
from apps.procurement.group_services import SOURCE_FIELDS
from apps.procurement.models import PurchaseOrder, PurchaseOrderLine, PurchaseOrderStatus, SupplierType
from apps.procurement.selectors import active_suppliers
from apps.procurement.services import purchasable_task_statuses
from apps.production_tasks.selectors import accessible_production_tasks
from apps.reference_data.models import Currency, ReferenceStatus
from apps.reference_data.pinyin_search import build_pinyin_search

from .catalog_manual_receipts import inbound_request_snapshot, lock_manual_request
from .direct_receipt_sources import add_saved_sources, sources_by_task, task_section_choices
from .direct_receipt_totals import _lines, task_totals
from .pipe_receipt_basis import root_receipt_line_ids
from .hardware_receipts import hardware_piece_unit, is_hardware_weight
from .models import MaterialInbound, MaterialInboundLine, PURCHASE_RECEIVING_SECTION_NAMES
from .public_stock_cutover import stock_write_transaction
from .purchase_receiving_sections import assigned_receiving_sections, receiving_categories, with_receiving_section
from .selectors import material_receiving_warehouse_suggestions
from .services import create_material_inbound
from .task_receipts import plan_task_receipt, task_receipt_history


def _digest(value):
    return hashlib.sha256(json.dumps(value, cls=DjangoJSONEncoder, sort_keys=True).encode()).hexdigest()


def _tasks(request):
    return accessible_production_tasks(request, permission="inventory.receive_material").filter(
        archived_at__isnull=True, status__in=purchasable_task_statuses())


def receiving_tasks(request, search):
    tasks = _tasks(request)
    if search:
        tasks = tasks.filter(Q(task_number__icontains=search) | Q(order_number__icontains=search))
    tasks = list(tasks.only("task_number", "order_number").order_by("-created_at", "-pk")[:100])
    choices = task_section_choices(tasks, assigned_receiving_sections(request))
    return [{"id": str(task.pk), "task_number": task.task_number, "order_number": task.order_number,
             "receiving_sections": [{"id": key, "name": name} for key, name in PURCHASE_RECEIVING_SECTION_NAMES.items()
                                    if key in choices[task.pk]]} for task in tasks if choices.get(task.pk)]


def _category(section):
    return "PLASTIC_PART" if section == "PLASTIC" else section


def _suppliers(section):
    return active_suppliers().filter(is_disabled=False, supplier_type=SupplierType.MATERIAL,
        supplier_categories__contains=[_category(section)]).order_by("supplier_number", "pk")


def _get_task(request, task_id, section, *, lock=False):
    receiving_categories(assigned_receiving_sections(request), section)
    tasks = _tasks(request)
    if lock:
        tasks = tasks.select_for_update(of=("self",))
    task = tasks.filter(pk=task_id).first()
    if task is None:
        raise NotFound("生产任务单不存在、已结束或无权收货。")
    return task


def _sources(task, section, *, warnings=None):
    materials, issues = sources_by_task([task.pk], {section})
    if warnings is not None:
        warnings.extend(issues[task.pk])
    lines = list(with_receiving_section(_lines([task.pk])).filter(receiving_section=section))
    roots = root_receipt_line_ids(lines)
    add_saved_sources(materials, lines, roots)
    sources = {s["line_key"]: s for s in materials[task.pk]}
    totals = task_totals(task, sources, lines=lines, roots=roots)
    tag = _digest([task.pk, section, sources, {key: list(values.values()) for key, values in totals.items()}])
    return sources, totals, f'"{tag}"', lines


def _by_roots(source):
    selected = source.get("material_selection_snapshot")
    return (source["section_type_snapshot"] == "PROFILE" and source["source_unit_text"] == "KG"
            and (not selected or selected["processing_state"] == "RAW"))


def _receipt_line(source):
    values = {key: source[key] for key in SOURCE_FIELDS if key in source}
    if values.get("material_catalog_id"):
        values["material_catalog_id"] = UUID(str(values["material_catalog_id"]))
    return PurchaseOrderLine(**values)


def _quantity(value):
    return "" if value is None else format(Decimal(value), "f")


def _remaining(group):
    """这家订了还没到的量；没下过单的没有“未到”一说，采购已经结案的单也不再等。"""
    if group["purchased_quantity"] is None:
        return ""
    return _quantity(max(group["expected_quantity"] - group["received_quantity"], Decimal(0)))


def _row(line, source, groups, suppliers, number, warehouse, print_files):
    section = source["receiving_section"]
    hardware = is_hardware_weight(line)
    roots = _by_roots(source)
    ordered = [g for g in groups if g["purchased_quantity"] is not None]
    purchased = sum(g["purchased_quantity"] for g in ordered) if ordered else None
    supplier_id = ordered[0]["supplier_id"] if len(ordered) == 1 else None
    supplier = suppliers.get(supplier_id)
    attrs = {field: source.get(field + "_snapshot", "") for field in (
        "section_type", "section_title", "category", "material", "part_name", "specification", "raw_material")}
    return {
        **attrs, "id": source["line_key"], "line_number": number,
        "supplier_name": supplier["supplier_name"] if supplier else "", "supplier_id": supplier_id if supplier else None,
        "suggested_supplier_category": _category(section),
        "demand_quantity": _quantity(line.suggested_bar_count if roots else line.required_quantity),
        "purchased_quantity": _quantity(purchased),
        "received_quantity": _quantity(sum(g["received_quantity"] for g in groups)),
        "supplier_totals": [{"supplier_id": g["supplier_id"], "supplier_name": g["supplier_name"],
                             "purchased_quantity": _quantity(g["purchased_quantity"]),
                             "received_quantity": _quantity(g["received_quantity"]),
                             "remaining_quantity": _remaining(g)} for g in groups],
        "material_catalog_id": line.material_catalog_id, "material_selection_snapshot": line.material_selection_snapshot,
        "material_attributes_snapshot": line.material_attributes_snapshot, "suggested_warehouse_id": warehouse,
        "unit": line.source_unit_text, "weight_unit": line.source_unit_text in {"KG", "kg", "千克"},
        "piece_unit": hardware_piece_unit(line) if hardware else "",
        "quantity_unit": "根" if roots else hardware_piece_unit(line) if hardware else line.source_unit_text,
        "measurement_kind": "HARDWARE_WEIGHT" if hardware else "PIPE" if line.raw_bar_length_m else "OTHER",
        "receipt_quantity_mode": "ROOTS" if roots else None, "unit_weight_kg": line.calculation_snapshot.get("hardware_unit_weight_kg"),
        "raw_bar_length_m": str(line.raw_bar_length_m) if line.raw_bar_length_m else None,
        "raw_bar_weight_kg": str(line.raw_bar_weight_kg) if line.raw_bar_weight_kg else None,
        "actual_bar_count": int(purchased) if roots and purchased is not None else None,
        "pinyin_search": build_pinyin_search(" ".join(filter(None, attrs.values()))),
        "print_files": [file for group in groups for pk in group["purchase_ids"] for file in print_files.get(pk, [])],
    }


def _section_page(task, section):
    """一个分区的可收明细：行、本分区可选的供应商、BOM 提示、版本号和采购行。"""
    from apps.procurement.packaging_print_files import print_file_list
    warnings = []
    sources, totals, etag, purchase_lines = _sources(task, section, warnings=warnings)
    lines = [_receipt_line(snapshot) for snapshot in sources.values()]
    suggestions = material_receiving_warehouse_suggestions(lines)
    suppliers = {str(row["id"]): row for row in _suppliers(section).values("id", "supplier_name", "supplier_categories")}
    print_files = {}
    if section == "PACKAGING":
        ids = [pk for groups in totals.values() for g in groups.values() for pk in g["purchase_ids"]]
        for item in print_file_list(ids):
            print_files.setdefault(str(item["purchase_line_id"]), []).append(item)
    rows = [_row(line, source, list(totals[key].values()), suppliers, number, suggestions.get(line.pk), print_files)
            for number, (line, (key, source)) in enumerate(zip(lines, sources.items()), 1)]
    if section == "FABRIC":
        rows.sort(key=lambda r: (r["material"], r["specification"], r["part_name"]))
    return {"rows": rows, "suppliers": suppliers, "warnings": warnings, "etag": etag,
            "purchase_lines": purchase_lines, "has_sources": bool(sources)}


def _history(task, sections, purchase_lines):
    visible = with_receiving_section(MaterialInboundLine.objects.filter(
        inbound__purchase_order__production_task=task)).filter(receiving_section__in=sections)
    history = MaterialInbound.objects.filter(pk__in=visible.values("inbound_id")).select_related(
        "received_by_employee", "quality_confirmed_by_employee").prefetch_related(
        Prefetch("lines", queryset=visible.select_related("zone__warehouse", "location")))
    return task_receipt_history(history, purchase_lines)


def receiving_details(request, production_task_id, material_section):
    task = _get_task(request, production_task_id, material_section)
    page = _section_page(task, material_section)
    if not page["has_sources"] and not page["warnings"]:
        raise NotFound("该任务在本分区没有有效的 BOM 收货明细。")
    return {"task_number": task.task_number, "order_number": task.order_number, "warnings": page["warnings"],
            "material_section_display": PURCHASE_RECEIVING_SECTION_NAMES[material_section],
            "lines": page["rows"], "suppliers": list(page["suppliers"].values()),
            "inbounds": _history(task, [material_section], page["purchase_lines"])}, page["etag"]


def _save_source(source, supplier, order, number):
    line = _receipt_line(source)
    line.purchase_order = order
    line.line_number = number
    line.supplier = supplier
    line.supplier_number_snapshot = supplier.supplier_number
    line.supplier_name_snapshot = supplier.supplier_name
    line.supplier_categories_snapshot = supplier.supplier_categories
    line.supplier_type_snapshot = supplier.supplier_type
    line.calculation_snapshot = {
        **line.calculation_snapshot, "warehouse_direct": True, "direct_line_key": source["line_key"],
        "group_source_contributions": [{k: v for k, v in row.items() if k != "source_snapshot"}
                                       for row in source["source_contributions"]],
        **({"receipt_quantity_mode": "ROOTS"} if _by_roots(source) else {}),
    }
    line.save()
    return line


def _fingerprint(task_id, section, inbound_date, remark, items):
    return _digest([task_id, section, inbound_request_snapshot(inbound_date=inbound_date, remark=remark, items=items)])


def _replayed(task, actor, client_request_id, fingerprint):
    """同一个提交标识已经收过：内容一样返回原入库单，不一样报冲突；没收过返回 None。"""
    existing = MaterialInbound.objects.select_related("purchase_order").filter(client_request_id=client_request_id).first()
    if not existing:
        return None
    order = existing.purchase_order
    if order and order.production_task_id == task.pk and existing.received_by_employee_id == actor.pk:
        if order.status == PurchaseOrderStatus.RECEIPT_ONLY and order.batch_request_fingerprint == fingerprint:
            return existing
        if AuditLog.objects.filter(object_type="MATERIAL_INBOUND", object_id=existing.pk,
                action="SUBMITTED_FOR_QUALITY", after_data__task_receipt_fingerprint=fingerprint).exists():
            return existing
    raise Conflict("该提交标识已用于其他收货，请先核对入库记录。")


def _receipt_suppliers(section, items, totals):
    """本分区可选的供应商。已经向它下过单的供应商，就算档案里没勾这一类，货到了也要能收；停用的照旧不收。"""
    supplier_ids = {item["supplier_id"] for item in items}
    suppliers = {row.pk: row for row in _suppliers(section).select_for_update(no_key=True).filter(pk__in=supplier_ids)}
    missing = supplier_ids - suppliers.keys()
    if missing:
        def ordered(item):
            return (totals.get(item["line_key"], {}).get(item["supplier_id"]) or {}).get("purchased_quantity")
        if all(ordered(item) for item in items if item["supplier_id"] in missing):
            usable = active_suppliers().filter(is_disabled=False, supplier_type=SupplierType.MATERIAL)
            suppliers.update({row.pk: row for row in usable.select_for_update(no_key=True).filter(pk__in=missing)})
    if supplier_ids != suppliers.keys():
        raise ValidationError({"items": "供应商不存在、已停用或不属于所选材料类别。"})
    return suppliers


def _create_section(request, task, section, *, sources, totals, etag, client_request_id, fingerprint,
                    inbound_date, remark, items, task_receipt_id=None):
    """登记一个分区的到货，返回生成的入库单。版本和重复提交由调用方先核对。"""
    actor = request.employee
    suppliers = _receipt_suppliers(section, items, totals)
    for number, item in enumerate(items, 1):
        source = sources.get(item["line_key"])
        if not source:
            raise ValidationError({"items": "材料不属于该任务的所选分区，请重新选择。"})
        expected = ("received_bar_count" if _by_roots(source) else "received_weight_kg"
                    if source["calculation_snapshot"].get("measurement_kind") == "HARDWARE_WEIGHT" else "received_quantity")
        if expected not in item:
            raise ValidationError({"items": f"第 {number} 行到货计量方式与材料不一致。"})
    # 原采购行保留结算、套价、质检及退货关系。未采购和超出部分沿用直收。
    groups, extra = plan_task_receipt(task, section, items)
    combined = len(groups) + bool(extra) > 1
    shared = task_receipt_id or (client_request_id if combined else None)
    receipts = []
    for group in groups:
        receipts.append(create_material_inbound(
            inbound_date=inbound_date, remark=remark, items=group, actor_employee=actor, request=request,
            material_section=section, client_request_id=None if receipts else client_request_id,
            task_receipt_id=shared, task_fingerprint=fingerprint,
        ))
    if not extra:
        return receipts
    currency = Currency.objects.filter(code="CNY", status=ReferenceStatus.ACTIVE, archived_at__isnull=True).first()
    if not currency:
        raise Conflict("人民币币种不可用，请先核对币种档案。")
    order = PurchaseOrder.objects.create(
        status=PurchaseOrderStatus.RECEIPT_ONLY, order_number=next_business_number("MATERIAL_INBOUND", business_date=inbound_date),
        production_task=task, production_task_number_snapshot=task.task_number, sales_order_number_snapshot=task.order_number,
        customer_name_snapshot=task.customer_account.account_name if task.customer_account_id else "",
        currency=currency, currency_code_snapshot=currency.code, currency_symbol_snapshot=currency.symbol,
        currency_name_snapshot=currency.chinese_name, source_revision=etag.strip('"'),
        batch_request_fingerprint=fingerprint, created_by_employee=actor,
    )
    prepared = []
    for number, item in enumerate(extra, 1):
        data = dict(item)
        source = sources[data.pop("line_key")]
        supplier = suppliers[data.pop("supplier_id")]
        line = _save_source(source, supplier, order, number)
        prepared.append({**data, "purchase_order_line_id": line.pk})
    receipts.append(create_material_inbound(
        inbound_date=inbound_date, remark=remark, items=prepared, actor_employee=actor, request=request,
        material_section=section, client_request_id=None if receipts else client_request_id, direct_source=order,
        task_receipt_id=shared,
    ))
    return receipts


@stock_write_transaction
def receive_directly(request, *, production_task_id, material_section, client_request_id, inbound_date, remark, items):
    task = _get_task(request, production_task_id, material_section, lock=True)
    lock_manual_request(client_request_id)
    fingerprint = _fingerprint(production_task_id, material_section, inbound_date, remark, items)
    existing = _replayed(task, request.employee, client_request_id, fingerprint)
    if existing:
        return existing, False
    if not request.headers.get("If-Match"):
        raise PreconditionRequired()
    sources, totals, etag, _ = _sources(task, material_section)
    if request.headers["If-Match"] != etag:
        raise PreconditionFailed("任务材料、采购或实收数量已变化，请刷新后核对再提交。")
    receipts = _create_section(
        request, task, material_section, sources=sources, totals=totals, etag=etag, client_request_id=client_request_id,
        fingerprint=fingerprint, inbound_date=inbound_date, remark=remark, items=items,
    )
    return receipts[0], True

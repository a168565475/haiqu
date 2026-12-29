"""仓管按材料或供应商收一车货。一张表列出这张任务各类别的材料，提交后仍按类别各生成入库单。"""
from collections import defaultdict
from decimal import Decimal
from uuid import uuid5

from django.db import transaction
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError

from apps.core.api.concurrency import PreconditionFailed, PreconditionRequired
from apps.core.api.exceptions import Conflict
from apps.material_catalog.places import floor_zones, move_place, places_in_documents, raw_zones
from apps.material_catalog.snapshots import renamed_catalogs
from apps.procurement.models import PurchaseOrderLine, PurchaseOrderStatus
from apps.reference_data.pinyin_search import build_pinyin_search

from .catalog_manual_receipts import lock_manual_request
from .direct_receiving import (
    _create_section, _digest, _fingerprint, _history, _replayed, _section_page, _sources, _tasks,
)
from .models import MaterialInbound, MaterialInboundLine, PURCHASE_RECEIVING_SECTION_NAMES
from .public_stock_cutover import stock_write_transaction
from .purchase_receiving_sections import assigned_receiving_sections, with_receiving_section


# 分楼层收的几类；管材、五金、布面都只在一层
FLOOR_SECTIONS = ("PACKAGING", "PLASTIC", "AUXILIARY")


def _sections(request):
    """这个人有权收的类别，按固定顺序。"""
    allowed = assigned_receiving_sections(request)
    sections = [key for key in PURCHASE_RECEIVING_SECTION_NAMES if allowed is None or key in allowed]
    if not sections:
        raise PermissionDenied("当前账号无权办理材料入库。")
    return sections


def _task(request, task_id, *, lock=False):
    tasks = _tasks(request)
    if lock:
        tasks = tasks.select_for_update(of=("self",))
    task = tasks.filter(pk=task_id).first()
    if task is None:
        raise NotFound("生产任务单不存在、已结束或无权收货。")
    return task


def _etag(tags):
    """各类别的版本合成一个：任何一类的材料、采购或实收变了，整张表都要刷新。"""
    return f'"{_digest(sorted(tags.items()))}"'


def _places(lines):
    """每样料放哪，只看品名上设的，不看是谁在收。品名没说清的留空让人选，不猜。

    没有品名档案的老 BOM 行记不住，这一类只放过一个地方时才带那个地方。
    """
    named = places_in_documents(row["material_catalog_id"] for row in lines)
    used = defaultdict(dict)
    if any(not row["material_catalog_id"] for row in lines):
        placed = with_receiving_section(MaterialInboundLine.objects.filter(zone__in=raw_zones()))
        zones = {zone.pk: zone for zone in raw_zones()}
        for section, zone_id in placed.order_by().values_list("receiving_section", "zone_id").distinct():
            used[section][zone_id] = zones[zone_id]
    places = {}
    for row in lines:
        if row["material_catalog_id"]:
            selected = row["material_selection_snapshot"] or {}
            zone = named.get(str(row["material_catalog_id"])) if selected.get("processing_state") != "PROCESSED" else None
        else:
            zones = list(used[row["material_section"]].values())
            zone = zones[0] if len(zones) == 1 else None
        if zone:
            places[row["id"]] = zone
    return places


def _known_suppliers(lines):
    """每样料以前是哪几家供的，最近的在前。只用来排在前面给人选，不替人填。"""
    catalogs = {line["material_catalog_id"] for line in lines if line["material_catalog_id"]}
    known = defaultdict(dict)
    for catalog_id, supplier_id in PurchaseOrderLine.objects.filter(
        material_catalog_id__in=catalogs, supplier__isnull=False,
    ).exclude(purchase_order__status=PurchaseOrderStatus.DRAFT).order_by(
        "-purchase_order__created_at", "-pk").values_list("material_catalog_id", "supplier_id"):
        known[catalog_id].setdefault(str(supplier_id))
    return {catalog_id: list(ids) for catalog_id, ids in known.items()}


def _pending_suppliers(lines):
    """还有货没到齐的供应商，按第一次出现的顺序。"""
    pending = {}
    for line in lines:
        for group in line["supplier_totals"]:
            if group["remaining_quantity"] and Decimal(group["remaining_quantity"]) > 0:
                pending.setdefault(group["supplier_id"], group["supplier_name"])
    return [{"id": key, "supplier_name": name} for key, name in pending.items()]


def delivery_details(request, production_task_id):
    sections = _sections(request)
    task = _task(request, production_task_id)
    pages = {section: _section_page(task, section) for section in sections}
    pages = {section: page for section, page in pages.items() if page["has_sources"] or page["warnings"]}
    if not pages:
        raise NotFound("这张任务单没有可以收货的材料。")
    lines, suppliers, warnings, purchase_lines = [], {}, [], {}
    for section, page in pages.items():
        name = PURCHASE_RECEIVING_SECTION_NAMES[section]
        lines.extend({**row, "material_section": section, "material_section_display": name} for row in page["rows"])
        suppliers.update(page["suppliers"])
        warnings.extend(page["warnings"])
        purchase_lines.update({line.pk: line for line in page["purchase_lines"]})
    known, places = _known_suppliers(lines), _places(lines)
    for line in lines:
        zone = places.get(line["id"])
        line["suggested_zone_id"] = str(zone.pk) if zone else None
        if zone:
            line["suggested_warehouse_id"] = str(zone.warehouse_id)
        line["known_supplier_ids"] = known.get(line["material_catalog_id"], [])
    suppliers = [{**row, "pinyin_search": build_pinyin_search(row["supplier_name"])} for row in suppliers.values()]
    tags = {section: page["etag"] for section, page in pages.items() if page["has_sources"]}
    return {"task_number": task.task_number, "order_number": task.order_number, "warnings": warnings,
            "lines": lines, "suppliers": suppliers, "pending_suppliers": _pending_suppliers(lines),
            "floors": floor_zones([section for section in FLOOR_SECTIONS if section in pages]),
            "inbounds": _history(task, list(pages), list(purchase_lines.values()))}, _etag(tags)


@transaction.atomic
def move_delivery_place(request, *, production_task_id, line_keys, zone_id):
    """收货的人发现料放错层，改成以后都放这里；几样一起改，有一样不行就都不改。返回这张单上一起改了的行。"""
    task = _task(request, production_task_id)
    rows = {}
    for section in _sections(request):
        if section in FLOOR_SECTIONS:
            rows.update(_sources(task, section)[0])

    def raw_catalog(row):
        selected = row.get("material_selection_snapshot") or {}
        catalog_id = row.get("material_catalog_id")
        return str(catalog_id) if catalog_id and selected.get("processing_state") == "RAW" else ""

    if any(key not in rows for key in line_keys):
        raise ValidationError({"line_keys": "有料不分楼层，或当前账号无权收，请刷新后重试。"})
    if any(not raw_catalog(rows[key]) for key in line_keys):
        raise ValidationError({"line_keys": "有料没有挂品名，只能选这次放哪。"})
    ids = {raw_catalog(row) for row in rows.values()} - {""}
    renamed = renamed_catalogs(ids)
    current = {key: renamed.get(raw_catalog(row), raw_catalog(row)) for key, row in rows.items()}
    moved = {current[key] for key in line_keys}
    for catalog_id in sorted(moved):  # 固定先后，两个人同时改不会互相等
        zone = move_place(catalog_id=catalog_id, zone_id=zone_id, request=request).base_zone
    return {"line_keys": [key for key in rows if current[key] in moved],
            "zone_id": str(zone.pk), "warehouse_id": str(zone.warehouse_id)}


def _summary(plans, receipts):
    """各类别收了几行、生成了哪几张入库单。"""
    return {"sections": [{
        "material_section": section, "material_section_display": PURCHASE_RECEIVING_SECTION_NAMES[section],
        "line_count": len(items), "inbound_numbers": [receipt.inbound_number for receipt in receipts[section]],
    } for section, items, *_ in plans]}


def _submitted_receipts(first, marks):
    """重复提交时找回上一次生成的入库单：一个类别拆成几张时，后面几张靠提交标识找。"""
    ids = set(MaterialInboundLine.objects.filter(
        calculation_snapshot__task_receipt_id__in=[str(mark) for mark in marks],
        inbound__purchase_order__production_task_id=first.purchase_order.production_task_id,
        inbound__material_section=first.material_section,
    ).values_list("inbound_id", flat=True))
    ids.add(first.pk)
    return list(MaterialInbound.objects.filter(pk__in=ids).order_by("created_at", "inbound_number"))


@stock_write_transaction
def receive_delivery(request, *, production_task_id, client_request_id, inbound_date, remark, items):
    sections = _sections(request)
    task = _task(request, production_task_id, lock=True)
    actor = request.employee
    lock_manual_request(client_request_id)
    pages = {section: _sources(task, section) for section in sections}
    grouped = defaultdict(list)
    for item in items:
        section = next((key for key, (sources, *_) in pages.items() if item["line_key"] in sources), None)
        if section is None:
            raise ValidationError({"items": "有材料不属于这张任务单，或当前账号无权收这一类，请刷新后重新填写。"})
        grouped[section].append(item)
    plans = []
    for section in sections:
        if section not in grouped:
            continue
        # 每个类别各用一个由本次提交派生的标识，重复提交时各自找回原入库单。
        request_id = uuid5(client_request_id, section)
        fingerprint = _fingerprint(production_task_id, section, inbound_date, remark, grouped[section])
        plans.append((section, grouped[section], request_id, fingerprint,
                      _replayed(task, actor, request_id, fingerprint)))
    replayed = [plan[4] for plan in plans]
    marks = [client_request_id, *(plan[2] for plan in plans)]
    if all(replayed):
        return _summary(plans, {section: _submitted_receipts(first, marks) for section, *_, first in plans}), False
    if any(replayed):
        raise Conflict("该提交标识已用于其他收货，请先核对入库记录。")
    if not request.headers.get("If-Match"):
        raise PreconditionRequired()
    tags = {section: etag for section, (sources, _, etag, _) in pages.items() if sources}
    if request.headers["If-Match"] != _etag(tags):
        raise PreconditionFailed("任务材料、采购或实收数量已变化，请刷新后核对再提交。")
    shared = client_request_id if len(plans) > 1 else None
    receipts = {}
    for section, rows, request_id, fingerprint, _ in plans:
        sources, totals, etag, _ = pages[section]
        receipts[section] = _create_section(
            request, task, section, sources=sources, totals=totals, etag=etag, client_request_id=request_id,
            fingerprint=fingerprint, inbound_date=inbound_date, remark=remark, items=rows, task_receipt_id=shared,
        )
    return _summary(plans, receipts), True

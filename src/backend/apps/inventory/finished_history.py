"""成品历史台账。读表和计算只需标准库，数据库预检和整批写入共用同一份计划。"""
from __future__ import annotations

import hashlib
import json
import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

from .ledger_xlsx import LedgerWorkbook


STOCK = "成品仓出入库"
PLAN = "嗨趣2026年计划表"
MATERIAL = "材料跟踪表"
NO_ORDER = "无单号"
UNKNOWN_FLOOR = "楼层待查"
UNALLOCATED = "未分库位"
SHIP_COLUMNS = (17, 20, 23)
AUDIT_TYPE = "FINISHED_LEDGER_ORDER"


def _text(value):
    if value is None or value in ("#N/A", "#REF!", "#NAME?", "#VALUE!"):
        return ""
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value).strip()


def order_key(value):
    return _text(value).upper().removeprefix("HT").strip()


@dataclass
class ImportOptions:
    colors: dict = field(default_factory=dict)
    colors_sha256: str | None = None
    as_history: frozenset = frozenset()


def _unique_keys(pairs):
    result = {}
    for key, value in pairs:
        key = key.strip()
        if not key or key in result:
            raise ValueError(f"颜色对照的单号或原颜色为空或重复：{key!r}。")
        result[key] = value
    return result


def read_options(colors=None, as_history=None):
    numbers = frozenset(order_key(n) for n in as_history.split(",")) if as_history is not None else frozenset()
    if "" in numbers:
        raise ValueError("--as-history 请用逗号分隔非空单号。")
    options = ImportOptions(as_history=numbers)
    if colors is None:
        return options
    data = Path(colors).read_bytes()
    mapping = json.loads(data.decode("utf-8-sig"), object_pairs_hook=_unique_keys)
    if not isinstance(mapping, dict):
        raise ValueError("颜色对照须为按单号分组的 JSON 对象。")
    for key, pairs in mapping.items():
        order = order_key(key)
        if not order or order in options.colors:
            raise ValueError(f"颜色对照单号为空或重复：{key}。")
        if order in numbers:
            raise ValueError(f"{order} 不能同时指定颜色对照和按旧货导。")
        if not isinstance(pairs, dict) or not pairs or any(
            not isinstance(target, str) or not target.strip() for target in pairs.values()
        ):
            raise ValueError(f"{order} 须提供原表颜色到任务款颜色的非空文字对照。")
        options.colors[order] = {color: target.strip() for color, target in pairs.items()}
    options.colors_sha256 = hashlib.sha256(data).hexdigest()
    return options


def _integer(value):
    text = _text(value)
    return int(text) if text.isdecimal() else None


def _date(value):
    if isinstance(value, date):
        return value
    number = _integer(value)
    if number and number <= 2958465:
        return date(1899, 12, 30) + timedelta(days=number)
    return None


def _produced(value):
    text = _text(value)
    if text in ("完成", "已完成") or _date(value) is not None:
        return True
    # 实际完成日期后可能带产线，日期与产线之间不一定有分隔符。
    match = re.match(r"^(\d{4})[/年.-](\d{1,2})[/月.-](\d{1,2})(?!\d)", text)
    if not match:
        return False
    try:
        date(*map(int, match.groups()))
    except ValueError:
        return False
    return True


def _rows(book, title, header_row, fields):
    records = book.rows(title)
    for number, row in records:
        if number >= header_row:
            break
    else:
        raise ValueError(f"{title} 缺少表头。")
    if number != header_row or any(
        i >= len(row) or label not in "".join(_text(row[i]).split()) for i, label in fields.items()
    ):
        raise ValueError(f"{title} 列与原台账不一致。")
    yield from records


@dataclass(frozen=True)
class Batch:
    order: str
    name: str
    color: str
    mark: str
    item: str
    line: str
    day: date
    floor: str
    place: str
    pack: int | None


@dataclass
class Receipt:
    rows: list = field(default_factory=list)
    quantity: int = 0
    notes: dict = field(default_factory=dict)


@dataclass
class Legacy:
    quantity: int | None = None
    ship_date: date | None = None
    product_name: str = ""
    name_source: dict = field(default_factory=dict)
    # 不在计划表里的旧单按已做完处理。在表内则必须每一行都已完成。
    produced: bool = True
    notes: list = field(default_factory=list)
    plan_rows: list = field(default_factory=list)
    material_rows: list = field(default_factory=list)


@dataclass(frozen=True)
class Shipment:
    batch: Batch
    row: int
    day: date | None
    sender: str
    quantity: int


@dataclass
class Ledger:
    sha256: str = ""
    orders: dict = field(default_factory=dict)
    receipts: dict = field(default_factory=dict)
    events: list = field(default_factory=list)
    skipped: list = field(default_factory=list)
    mismatches: list = field(default_factory=list)
    names: list = field(default_factory=list)
    missing_dates: list = field(default_factory=list)
    filled_dates: list = field(default_factory=list)
    source_rows: dict = field(default_factory=lambda: defaultdict(list))
    unit_notes: list = field(default_factory=list)


def _read_name(info, value, sheet, row):
    if info.product_name:
        return
    name = _text(value)
    # 只剥去包住整个品名的括号，保留款式、规格里的括号。
    while name.startswith(("(", "（")) and name.endswith((")", "）")):
        depth = 0
        for char in name[:-1]:
            depth += (char in "(（") - (char in ")）")
            if depth == 0:
                break
        if depth != 1:
            break
        name = name[1:-1].strip()
    if not name or name in {"#N/A", "#REF!", "#NAME?", "#VALUE!", "#DIV/0!", "#NUM!", "#NULL!", "#SPILL!", "#CALC!"}:
        return
    if "DISPIMG(" in name.upper() or name in {"没写品名", "见原表图片"}:
        return
    if len(name) > 200:
        raise ValueError(f"{sheet}第 {row} 行品名超过 200 字。")
    info.product_name = name
    info.name_source = {"sheet": sheet, "row": row}


def _read_orders(ledger, plans, materials):
    for n, row in plans:
        r = row + [None] * 15
        order = order_key(r[1])
        if not order or order == "0":
            continue
        info = ledger.orders.setdefault(order, Legacy())
        _read_name(info, r[2], PLAN, n)
        day = _date(r[11])
        if day and info.ship_date and day != info.ship_date:
            raise ValueError(f"计划表第 {n} 行与同单其他行预出货日期冲突。")
        info.ship_date = day or info.ship_date
        info.plan_rows.append(n)
        info.produced = info.produced and _produced(r[14])
        if _integer(r[3]) is not None:
            info.quantity = (info.quantity or 0) + _integer(r[3])
        note = _text(r[13])
        if note and note not in info.notes:
            info.notes.append(note)
    for n, row in materials:
        r = row + [None] * 3
        info = ledger.orders.get(order_key(r[0]))
        if info is None:
            continue
        _read_name(info, r[1], MATERIAL, n)
        if info.plan_rows:
            continue
        info.material_rows.append(n)
        if _integer(r[2]) is not None:
            info.quantity = (info.quantity or 0) + _integer(r[2])


def calculate_ledger(rows, plans=(), materials=(), *, sha256=""):
    ledger = Ledger(sha256)
    previous = None
    for n, row in rows:
        r = row + [None] * 27
        order, name = order_key(r[0]), _text(r[1])
        if not order and not name:
            continue
        order = order or NO_ORDER
        ledger.source_rows[order].append(n)
        ledger.orders.setdefault(order, Legacy())
        if not name or "DISPIMG(" in name.upper():
            name = "见原表图片" if name else "没写品名"
            ledger.names.append([n, order, name])
        day = _date(r[8])
        previous = day or previous
        quantity = _integer(r[9])
        sent = [_integer(r[i+1]) if _text(r[i+1]) else 0 for i in SHIP_COLUMNS]
        balance = _integer(r[14])
        # 无效收发也列出原表差异；按可识别数量试算，仅供核对，整行不入账。
        difference = (quantity or 0) - sum(q or 0 for q in sent)
        invalid = not quantity or None in sent
        if balance is not None and balance != difference:
            ledger.mismatches.append([n, order, name, balance, difference, "不导，按可识别数量试算" if invalid else ""])
        if invalid:
            ledger.skipped.append([n, order, name, "入库数量无效" if not quantity else "发货数量无效",
                                   _text(r[9]), *(_text(r[i+1]) for i in SHIP_COLUMNS)])
            continue
        if not previous:
            raise ValueError(f"第 {n} 行无可沿用的入库日期。")
        floor = _text(r[11]) or UNKNOWN_FLOOR
        floor = {"4楼": "四楼", "1楼": "一楼"}.get(floor, floor)
        if floor not in ("一楼", "四楼", UNKNOWN_FLOOR):
            raise ValueError(f"第 {n} 行楼层无法识别。")
        batch = Batch(order, name, _text(r[4]), _text(r[3]), _text(r[6]), _text(r[7]),
                      previous, floor, _text(r[10]), _integer(r[12]) or None)
        receipt = ledger.receipts.setdefault(batch, Receipt())
        receipt.rows.append(n)
        receipt.quantity += quantity
        if not day:
            receipt.notes["日期按上一行补"] = None
            ledger.filled_dates.append([n, order, _text(r[8]), previous])
        if _text(r[5]) != "件":
            unit = _text(r[5]) or "空"
            receipt.notes[f"原单位：{unit}"] = None
            ledger.unit_notes.append([n, order, unit])
        if _text(r[26]):
            receipt.notes[_text(r[26])] = None
        for i, q in zip(SHIP_COLUMNS, sent):
            if q:
                event = Shipment(batch, n, _date(r[i]), _text(r[i+2]), q)
                ledger.events.append(event)
                if not event.day:
                    ledger.missing_dates.append([n, order, _text(r[i]), previous, q, event.sender])
    if not ledger.receipts:
        raise ValueError("没有可导入的成品入库。")
    _read_orders(ledger, plans, materials)
    return ledger


def read_finished_ledger(path):
    path = Path(path)
    if path.suffix.lower() != ".xlsx":
        raise ValueError("请使用 XLSX 原表。")
    data = path.read_bytes()
    with LedgerWorkbook(data) as book:
        fields = {0: "单号", 1: "名称", 3: "唛头", 4: "颜色", 5: "单位", 6: "货号", 7: "产线",
                  8: "入库日期", 9: "入库数量", 10: "库位", 11: "楼层", 12: "每箱个数", 14: "库存", 26: "备注"}
        for i in SHIP_COLUMNS:
            fields.update({i: "发货日期", i+1: "发货数量", i+2: "发货人"})
        return calculate_ledger(
            _rows(book, STOCK, 1, fields),
            _rows(book, PLAN, 3, {1: "订单号", 2: "名称", 3: "数量", 11: "预出货日期", 13: "备注", 14: "实际完成日期"}),
            _rows(book, MATERIAL, 2, {0: "单号", 1: "名称", 2: "数量"}),
            sha256=hashlib.sha256(data).hexdigest(),
        )


@dataclass
class Allocation:
    remaining: dict
    shipments: dict = field(default_factory=lambda: defaultdict(Counter))
    excess: list = field(default_factory=list)


def allocate(ledger, excluded=()):
    """先抵各批自己的发货，再用真正剩余的货补超发，避免挤占后续正常发货。"""
    result = Allocation({k: r.quantity for k, r in ledger.receipts.items() if k not in excluded})
    by_order = defaultdict(list)
    for batch in sorted(result.remaining, key=lambda k: k.day):
        by_order[batch.order].append(batch)

    def take(event, batch, wanted):
        used = min(wanted, result.remaining[batch])
        if used:
            result.remaining[batch] -= used
            # 无发货日时，跨入库日不能共用一个 outbound_at。
            key = (event.day or event.batch.day, event.day, batch.order, event.sender)
            result.shipments[key][batch] += used
        return wanted - used

    excess = []
    for event in sorted(ledger.events, key=lambda e: e.day or e.batch.day):
        if event.batch not in result.remaining:
            continue
        short = take(event, event.batch, event.quantity)
        if short:
            excess.append((event, short))
    for event, short in excess:
        batch = event.batch
        left = short
        donors = []
        if batch.order != NO_ORDER:
            candidates = sorted(by_order[batch.order], key=lambda b: (b.name, b.color) != (batch.name, batch.color))
            for other in candidates:
                if not left:
                    break
                after = take(event, other, left)
                if after < left:
                    donors.append(f"{_row_numbers(ledger.receipts[other].rows)} 扣 {left-after}")
                left = after
        result.excess.append([event.row, batch.order, batch.name, event.day, event.quantity, short,
                              short-left, left, "、".join(donors)])
    return result


def _row_numbers(rows):
    return ",".join(str(n) for n in rows)


def totals(ledger, allocation, order=None):
    remaining = {k: q for k, q in allocation.remaining.items() if order is None or k.order == order}
    received = sum(ledger.receipts[k].quantity for k in remaining)
    stock = sum(remaining.values())
    return {"入库": received, "出库": received-stock, "库存": stock}


def summary(ledger, allocation):
    floors = Counter()
    stock = allocation.remaining
    for k, q in stock.items():
        floors[k.floor] += q
    return {
        **totals(ledger, allocation), "楼层": dict(floors), "合并入库": len(stock),
        "有库存批次": sum(q > 0 for q in stock.values()),
        "有库存单号": len({k.order for k, q in stock.items() if q}),
        "无单号库存": totals(ledger, allocation, NO_ORDER)["库存"],
        "按原发货日期合单": len({key[1:] for key in allocation.shipments}),
        "出库单": len(allocation.shipments), "明细": sum(map(len, allocation.shipments.values())),
        "跨批扣减": sum(r[6] for r in allocation.excess),
        "未扣笔数": sum(r[7] > 0 for r in allocation.excess), "未扣数量": sum(r[7] for r in allocation.excess),
    }


@dataclass
class Routing:
    options: ImportOptions = field(default_factory=ImportOptions)
    active: dict = field(default_factory=dict)
    matched: dict = field(default_factory=dict)
    manual: dict = field(default_factory=dict)
    contexts: dict = field(default_factory=dict)


def match_product(products, color, *, require_color=False):
    if len(products) == 1 and not require_color:
        return products[0]
    matches = [p for p in products if color and _text(p.color_name_snapshot).casefold() == color.casefold()]
    return matches[0] if len(matches) == 1 else None


def _match_batches(ledger, routing):
    """只替换匹配用的颜色，原批次、实收颜色及出库分配始终不变。"""
    options = routing.options
    for number in sorted(options.as_history | options.colors.keys()):
        tasks = routing.active.get(number)
        if not tasks:
            raise ValueError(f"{number} 未匹配到在办任务单。")
        if len(tasks) != 1:
            raise ValueError(f"{number} 对应多个在办任务单，无法唯一匹配。")

    by_product = defaultdict(list)
    products = {}
    unused = {(order, color) for order, pairs in options.colors.items() for color in pairs}
    for batch in ledger.receipts:
        matches = routing.active.get(batch.order)
        if not matches or batch.order in options.as_history:
            continue
        if len(matches) != 1:
            routing.manual[batch] = "对应多个任务"
            continue
        task = matches[0]
        target = options.colors.get(batch.order, {}).get(batch.color)
        if task.pk not in products:
            products[task.pk] = list(task.products.select_related("unit", "product__category"))
        line = match_product(products[task.pk], target or batch.color, require_color=bool(target))
        if target:
            unused.discard((batch.order, batch.color))
            if line is None:
                raise ValueError(f"{batch.order} 原色“{batch.color}”对照到“{target}”后不能唯一匹配任务款。")
        if task.status != "IN_PRODUCTION":
            routing.manual[batch] = "任务不在生产中"
        elif line is None:
            routing.manual[batch] = "不能唯一匹配款色"
        else:
            by_product[line].append(batch)
    if unused:
        order, color = sorted(unused)[0]
        raise ValueError(f"{order} 原表入库中没有颜色“{color}”。")
    return by_product


def _routes(ledger, request, options):
    from django.db.models import Sum
    from apps.production_tasks.models import ProductionTask
    from .assembly_receipts import load_context
    from .models import FinishedGoodsReceipt
    from .off_task_receipts import CLOSED_TASKS

    routing = Routing(options=options)
    tasks = ProductionTask.objects.filter(archived_at__isnull=True).exclude(status__in=CLOSED_TASKS)
    for task in tasks.only("task_number", "order_number", "status", "order_tolerance_percent", "updated_at"):
        for number in {order_key(task.task_number), order_key(task.order_number)} & ledger.orders.keys():
            routing.active.setdefault(number, []).append(task)

    by_product = _match_batches(ledger, routing)
    for line, batches in sorted(by_product.items(), key=lambda pair: pair[0].pk):
        task = line.production_task
        plans = list(line.schedule_products.filter(
            removed_at__isnull=True, schedule__production_task=task, schedule__record_status="ACTIVE",
            crafts__removed_at__isnull=True, crafts__plan_category="ASSEMBLY",
            crafts__craft_type_snapshot="INTERNAL", crafts__craft__status="ACTIVE",
        ).order_by().distinct())
        reason = ""
        if len(plans) != 1:
            reason = "无唯一有效的厂内装配计划"
        elif not line.unit_id or line.quantity <= 0:
            reason = "任务数量或单位不完整"
        else:
            # 预检不假借员工身份。实际写入时再走仓库直入的权限、行锁和最新额度检查。
            if request:
                plan, current, values, _ = load_context(request, plans[0].pk, lock=True, warehouse_direct=True)
                if (current.updated_at != line.updated_at or current.production_task.updated_at != task.updated_at
                        or plan.schedule.production_task_id != task.pk):
                    raise ValueError("任务或款色已变化，请重新预检。")
                pending, available = values["pending_receipt"], values["remaining_receivable"]
                routing.contexts[line.pk] = (plan, values)
            else:
                existing = FinishedGoodsReceipt.objects.filter(production_task_product=line)
                pending = existing.filter(status="PENDING").exists()
                received = existing.aggregate(total=Sum("received_quantity"))["total"] or 0
                limit = int(Decimal(line.quantity) * (1 + Decimal(task.order_tolerance_percent) / 100))
                available = max(0, limit - received)
            wanted = sum(ledger.receipts[b].quantity for b in batches)
            if pending:
                reason = "已有待确认入库"
            elif wanted > available:
                reason = f"同款合计 {wanted} 超过可入库 {available}"
        for batch in batches:
            if reason:
                routing.manual[batch] = reason
            else:
                routing.matched[batch] = line
    return routing


def _unit(actor):
    from apps.reference_data.models import ProductionUnit

    unit = ProductionUnit.objects.filter(unit_name="件").first()
    if unit:
        if unit.status != "ACTIVE" or unit.archived_at:
            raise ValueError("公共单位“件”已停用或归档。")
        return unit
    codes = ProductionUnit.all_objects.values_list("unit_code", flat=True)
    code = max((int(c) for c in codes if c.isdecimal()), default=0) + 1
    unit = ProductionUnit(unit_name="件", unit_code=f"{code:02d}", sort_order=code)
    if actor:
        unit.save(force_insert=True)
    return unit


def _locations(allocation, actor):
    from django.db.models import Sum
    from .models import FinishedGoodsReceipt, Warehouse, WarehouseLocation, WarehouseZone
    from .services import packaging_values

    warehouses = Warehouse.objects.filter(warehouse_type="FINISHED", status="ACTIVE")
    if actor:
        warehouses = warehouses.select_for_update()
    choices = list(warehouses)
    if len(choices) != 1:
        raise ValueError("需要唯一启用的成品仓，请核对仓库配置。")
    warehouse = choices[0]
    zones = warehouse.zones.order_by("id")
    if actor:
        zones = zones.select_for_update()
    floors = {z.zone_name: z for z in zones}
    for floor in ("一楼", "四楼"):
        if floor not in floors or floors[floor].status != "ACTIVE":
            raise ValueError(f"成品仓缺少启用的{floor}库区。")
    if UNKNOWN_FLOOR not in floors:
        zone = WarehouseZone(warehouse=warehouse, zone_name=UNKNOWN_FLOOR, created_by_employee=actor)
        if actor:
            zone.save(force_insert=True)
        floors[UNKNOWN_FLOOR] = zone
    elif floors[UNKNOWN_FLOOR].status != "ACTIVE":
        raise ValueError("楼层待查库区已停用。")

    locations = WarehouseLocation.objects.filter(zone__warehouse=warehouse).order_by("id")
    if actor:
        locations = locations.select_for_update(of=("self",))
    positions = {(p.zone_id, p.location_number): p for p in locations}
    for floor in ("一楼", "四楼", UNKNOWN_FLOOR):
        zone = floors[floor]
        key = (zone.pk, UNALLOCATED)
        if key not in positions:
            location = WarehouseLocation(zone=zone, location_number=UNALLOCATED, created_by_employee=actor)
            if actor:
                location.save(force_insert=True)
            positions[key] = location
        if positions[key].status != "ACTIVE" or positions[key].capacity_box_slots is not None:
            raise ValueError(f"{floor}的未分库位须启用且不限箱位。")

    occupied = Counter()
    for row in FinishedGoodsReceipt.objects.filter(
        status="CONFIRMED", remaining_quantity__gt=0, location__zone__warehouse=warehouse,
    ).order_by().values("location_id").annotate(total=Sum("remaining_box_slots")):
        occupied[row["location_id"]] = row["total"] or 0
    selected = {}
    for batch, remaining in allocation.remaining.items():
        zone = floors[batch.floor]
        location = positions.get((zone.pk, batch.place))
        slots = packaging_values(remaining, batch.pack)[2] if remaining else 0
        if (not location or location.status != "ACTIVE" or batch.floor == UNKNOWN_FLOOR
                or batch.place in ("", "盘点", "地上", "返工", "件")
                or (location.capacity_box_slots is not None and
                    (slots is None or occupied[location.pk] + slots > location.capacity_box_slots))):
            location = positions[zone.pk, UNALLOCATED]
        occupied[location.pk] += slots or 0
        selected[batch] = (location, slots if batch.pack else None)
    return selected


def _noon(day):
    from django.utils import timezone

    return timezone.make_aware(datetime.combine(day, time(12)), timezone.get_default_timezone())


def _remark(batch, receipt, location):
    notes = [f"{label}：{value}" for label, value in (("唛头", batch.mark), ("产线", batch.line)) if value]
    if batch.place and location.location_number != batch.place:
        notes.append(f"原库位：{batch.place}")
    return "；".join([*notes, *receipt.notes])


def _write_receipts(ledger, routing, locations, unit, actor):
    from apps.reference_data.pinyin_search import build_pinyin_search
    from .models import AssemblyReceiptSource, FinishedGoodsReceipt, OffTaskReceiptSource
    from .services import packaging_values

    receipts, off_task, assembly = {}, [], []
    pinyin = {}
    for index, batch in enumerate(sorted(locations, key=lambda b: b.day), 1):
        source = ledger.receipts[batch]
        location, remaining_slots = locations[batch]
        boxes, tail, slots = packaging_values(source.quantity, batch.pack)
        at = _noon(batch.day)
        line = routing.matched.get(batch)
        task = line.production_task if line else None
        number = task.task_number if task else batch.order
        if batch.order in routing.options.as_history:
            number = routing.active[batch.order][0].task_number
        if batch.name not in pinyin:
            pinyin[batch.name] = build_pinyin_search(batch.name)
        category = ""
        if line:
            category = (line.product_selection_snapshot.get("category_name", "") if line.product_catalog_id
                        else getattr(getattr(line.product, "category", None), "category_name", ""))
        receipt = FinishedGoodsReceipt(
            receipt_number=f"LS-IN-{index:05d}", status="CONFIRMED", location=location,
            source_type="PRODUCTION_ORDER" if line else "OFF_TASK", production_task_product=line,
            task_number_snapshot=number, source_document_number=number,
            order_number_snapshot=task.order_number if task else batch.order,
            product_name_snapshot=batch.name, product_name_pinyin_search=pinyin[batch.name],
            actual_color=batch.color or (line.color_name_snapshot if line else ""),
            item_number_snapshot=batch.item or (line.item_number_snapshot if line else ""),
            product_number_snapshot=line.product_number_snapshot if line else "",
            product_code_snapshot=line.product_code_snapshot if line else "", category_snapshot=category,
            specification_snapshot=line.specification_snapshot if line else "",
            material_snapshot=line.material_snapshot if line else "", unit=line.unit if line else unit,
            received_quantity=source.quantity, remaining_quantity=source.quantity, quantity_per_box=batch.pack,
            box_count=boxes, tail_quantity=tail, occupied_box_slots=slots, remaining_box_slots=remaining_slots,
            remark=_remark(batch, source, location), received_by_employee=actor, received_at=at,
            confirmed_by_employee=actor, confirmed_at=at, submitted_by_employee=actor, submitted_at=at,
        )
        receipts[batch] = receipt
        identity = f"finished-ledger:{ledger.sha256}:{receipt.receipt_number}"
        fields = dict(receipt=receipt, receipt_date=batch.day, request_id=uuid5(NAMESPACE_URL, identity),
                      payload_hash=hashlib.sha256(identity.encode()).hexdigest())
        if line:
            plan, values = routing.contexts[line.pk]
            after = values["received_total"] + source.quantity
            assembly.append(AssemblyReceiptSource(**fields, schedule_product=plan, snapshot={
                **values, "receipt_date": str(batch.day), "received_after": after, "status": "CONFIRMED",
                "confirmed_at": at.isoformat(), "confirmed_by_employee_id": str(actor.pk),
            }))
            values.update(received_total=after, confirmed_received_total=after,
                          remaining_receivable=values["order_maximum"] - after)
        else:
            off_task.append(OffTaskReceiptSource(**fields))
    return receipts, off_task, assembly


def _write_stock(ledger, allocation, routing, locations, unit, actor):
    from .models import (AssemblyReceiptSource, FinishedGoodsOutbound, FinishedGoodsOutboundLine,
                         FinishedGoodsReceipt, OffTaskReceiptSource)
    from .services import packaging_values

    receipts, off_task, assembly = _write_receipts(ledger, routing, locations, unit, actor)
    outbounds, lines = [], []
    outbound_numbers = defaultdict(list)
    for index, key in enumerate(sorted(allocation.shipments, key=lambda k: k[0]), 1):
        at, day, order, sender = key
        outbound = FinishedGoodsOutbound(
            outbound_number=f"LS-OUT-{index:05d}", responsible_name_snapshot=sender, shipment_date=day,
            outbound_at=_noon(at), outbound_by_employee=actor, used_for_order_number=order,
            remark="" if day else "原表没写发货日期",
        )
        outbounds.append(outbound)
        outbound_numbers[order].append(outbound.outbound_number)
        for batch, quantity in allocation.shipments[key].items():
            receipt = receipts[batch]
            pack = batch.pack or 1
            boxes, tail, _ = packaging_values(quantity, pack)
            before = receipt.remaining_quantity
            receipt.remaining_quantity -= quantity
            lines.append(FinishedGoodsOutboundLine(
                outbound=outbound, receipt=receipt, outbound_quantity=quantity, quantity_per_box=pack,
                box_count=boxes, tail_quantity=tail, before_quantity=before, after_quantity=receipt.remaining_quantity,
            ))
    receipt_rows = defaultdict(dict)
    for batch, receipt in receipts.items():
        if receipt.remaining_quantity != allocation.remaining[batch] or receipt.remaining_quantity < 0:
            raise ValueError(f"{receipt.receipt_number} 出入库余额不符。")
        receipt_rows[batch.order][receipt.receipt_number] = ledger.receipts[batch].rows
    # 仅写历史单据和余额，不走当天业务的流水、报工和通知入口。
    FinishedGoodsReceipt.objects.bulk_create(list(receipts.values()), batch_size=500)
    OffTaskReceiptSource.objects.bulk_create(off_task, batch_size=500)
    AssemblyReceiptSource.objects.bulk_create(assembly, batch_size=500)
    FinishedGoodsOutbound.objects.bulk_create(outbounds, batch_size=500)
    FinishedGoodsOutboundLine.objects.bulk_create(lines, batch_size=500)
    return receipt_rows, outbound_numbers


def _route_rows(ledger, routing):
    for batch, receipt in ledger.receipts.items():
        if batch.order not in routing.active:
            continue
        line = routing.matched.get(batch)
        method = "PRODUCTION_ORDER" if line else "页面补录"
        if batch.order in routing.options.as_history:
            method = "按旧货导"
        yield [_row_numbers(receipt.rows), batch.order, batch.name, batch.color, receipt.quantity,
               method, str(line.pk) if line else "", routing.manual.get(batch, ""),
               "、".join(t.task_number for t in routing.active[batch.order]),
               routing.options.colors.get(batch.order, {}).get(batch.color, "")]


def _stock_rows(ledger, allocation):
    groups = defaultdict(Counter)
    rows = defaultdict(list)
    for batch, quantity in allocation.remaining.items():
        if quantity:
            key = (batch.order, batch.name, batch.color)
            groups[key][batch.floor] += quantity
            rows[key].extend(ledger.receipts[batch].rows)
    for key, floors in sorted(groups.items()):
        yield [_row_numbers(sorted(rows[key])), *key, floors["一楼"], floors["四楼"], floors[UNKNOWN_FLOOR],
               sum(floors.values()), None]


def write_report(path, ledger, allocation, routing):
    from openpyxl import Workbook

    path = Path(path)
    if path.suffix.lower() != ".xlsx" or path.exists():
        raise ValueError("核对清单请指定不存在的 .xlsx 文件，不能覆盖原件。")
    workbook = Workbook()
    workbook.remove(workbook.active)

    def sheet(title, header, rows):
        ws = workbook.create_sheet(title)
        ws.freeze_panes = "B2"
        ws.append(header.split())
        for row in rows:
            ws.append(row)
            for cell in ws[ws.max_row]:
                if isinstance(cell.value, str):
                    cell.data_type = "s"
        ws.auto_filter.ref = ws.dimensions
        for cell in ws[1]:
            ws.column_dimensions[cell.column_letter].width = 26 if cell.value in ("原表行号", "品名", "原因") else 18

    try:
        manual = [[_row_numbers(ledger.receipts[k].rows), k.order, k.name, reason, ledger.receipts[k].quantity]
                  for k, reason in routing.manual.items()]
        sheet("没导的行", "原表行号 单号 品名 原因 入库 发货1 发货2 发货3", ledger.skipped + manual)
        sheet("库存不符", "原表行号 单号 品名 表中库存 计算库存 说明", ledger.mismatches)
        sheet("发多了", "原表行号 单号 品名 日期 本次发货 超发 跨批扣减 未导数量 补扣来源行号", allocation.excess)
        sheet("图片或空品名", "原表行号 单号 品名", ledger.names)
        sheet("在办单", "原表行号 单号 品名 颜色 入库 处理方式 任务款ID 原因 任务单号 对照颜色", _route_rows(ledger, routing))
        sheet("库存盘点", "原表行号 单号 品名 颜色 一楼 四楼 楼层待查 合计 实际数量", _stock_rows(ledger, allocation))
        sheet("发货日期待查", "原表行号 单号 原日期 出库记账日 数量 发货人", ledger.missing_dates)
        sheet("入库日期补齐", "原表行号 单号 原日期 补入日期", ledger.filled_dates)
        sheet("单位待核", "原表行号 单号 原单位", ledger.unit_notes)
        sheet("计划表同单多行", "原表行号 单号 合计数量 预出货日期",
              ([_row_numbers(v.plan_rows), k, v.quantity, v.ship_date] for k, v in ledger.orders.items()
               if len(v.plan_rows) > 1))
        with path.open("xb") as output:
            workbook.save(output)
    finally:
        workbook.close()


def _write_legacy_and_audit(ledger, routing, receipt_rows, outbound_numbers, actor):
    from apps.core.audit import write_audit_log
    from .models import LegacyFinishedOrder

    legacy = {order: LegacyFinishedOrder(order_number=order, product_name=info.product_name, order_quantity=info.quantity,
                                       ship_date=info.ship_date, produced=info.produced, note="；".join(info.notes))
              for order, info in ledger.orders.items() if order not in routing.active}
    LegacyFinishedOrder.objects.bulk_create(list(legacy.values()), batch_size=500)
    for order, info in ledger.orders.items():
        history = order in routing.options.as_history
        write_audit_log(
            object_type=AUDIT_TYPE, object_id=legacy[order].pk if order in legacy else routing.active[order][0].pk,
            action="IMPORT_HISTORY", actor_employee=actor, after_data={
                "sha256": ledger.sha256, "order_number": order, "rows": ledger.source_rows.get(order, []),
                "produced": info.produced if order in legacy else None,
                "product_name": info.product_name if order in legacy else None,
                "name_source": info.name_source if order in legacy else None,
                "colors_sha256": routing.options.colors_sha256, "colors": routing.options.colors.get(order, {}),
                "as_history": history,
                "history_task_number": routing.active[order][0].task_number if history else "",
                "plan_rows": info.plan_rows, "material_rows": info.material_rows,
                "receipts": receipt_rows.get(order, {}), "outbounds": outbound_numbers.get(order, []),
            },
        )


def _lock_import(actor):
    from types import SimpleNamespace
    from django.db import connection
    from .receipt_permissions import require_direct_finished

    request = SimpleNamespace(user=actor.user, employee=actor)
    require_direct_finished(request)
    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_advisory_xact_lock(hashtext('inventory.finished_history'))")
    return request


def fill_produced(ledger, *, audit_actor=None):
    return _fill_legacy(ledger, "produced", audit_actor)


def fill_names(ledger, *, audit_actor=None):
    return _fill_legacy(ledger, "product_name", audit_actor)


def _fill_legacy(ledger, field_name, audit_actor):
    """只补本次原表导入的旧单。按当时的审计对象认单，不按今天的任务状态重新分配。"""
    from django.db import connection, transaction
    from apps.audit.models import AuditLog
    from apps.core.audit import write_audit_log
    from .models import LegacyFinishedOrder

    names = field_name == "product_name"
    migration, label, action = (("0052", "品名", "FILL_NAMES") if names
                                else ("0051", "已做完", "FILL_PRODUCED"))
    with transaction.atomic():
        if audit_actor:
            _lock_import(audit_actor)
        original = list(AuditLog.objects.filter(object_type=AUDIT_TYPE, action="IMPORT_HISTORY").values_list(
            "object_id", "after_data__order_number", "after_data__sha256",
        ))
        if (not original or len(original) != len(ledger.orders)
                or {number for _, number, _ in original} != ledger.orders.keys()
                or any(sha != ledger.sha256 for _, _, sha in original)):
            raise ValueError(f"成品导入审计缺失、不完整或原表指纹不符，不能补填{label}。")
        ids = {number: pk for pk, number, _ in original}
        # 迁移前也能预检。只读取本次需要且已存在的列。
        with connection.cursor() as cursor:
            fields = connection.introspection.get_table_description(cursor, LegacyFinishedOrder._meta.db_table)
        migrated = any(column.name == field_name for column in fields)
        if audit_actor and not migrated:
            raise ValueError(f"请先完成 inventory.{migration} 迁移，再补填{label}。")
        rows = LegacyFinishedOrder.objects.filter(pk__in=ids.values()).order_by("pk")
        rows = rows.only("order_number", field_name) if migrated else rows.only("order_number")
        if audit_actor:
            rows = rows.select_for_update()
        changes = []
        total = available = 0
        for row in rows:
            if ids.get(row.order_number) != row.pk:
                raise ValueError(f"旧单 {row.order_number} 与导入审计的单号不一致。")
            info = ledger.orders[row.order_number]
            total += 1
            value = getattr(info, field_name)
            available += bool(value)
            before = getattr(row, field_name) if migrated else ("" if names else False)
            if value == before or (names and before):
                continue
            setattr(row, field_name, value)
            changes.append((row, before))
        if audit_actor and changes:
            LegacyFinishedOrder.objects.bulk_update([row for row, _ in changes], [field_name], batch_size=500)
            for row, before in changes:
                info = ledger.orders[row.order_number]
                source = {"name_source": info.name_source} if names else {"plan_rows": info.plan_rows}
                write_audit_log(
                    object_type="LEGACY_FINISHED_ORDER", object_id=row.pk, action=action,
                    actor_employee=audit_actor, before_data={field_name: before},
                    after_data={field_name: getattr(row, field_name), "sha256": ledger.sha256,
                                "order_number": row.order_number, **source},
                )
    counts = ({"原表有品名": available, "原表无品名": total - available} if names
              else {"已做完旧单": available, "未做完旧单": total - available})
    return {
        "mode": "apply" if audit_actor else "dry-run", "source_sha256": ledger.sha256, f"已迁移{migration}": migrated,
        "旧单资料": total, **counts,
        "需变更": len(changes), "已更新": len(changes) if audit_actor else 0,
    }


def process_ledger(ledger, *, audit_actor=None, report=None, options=None):
    from django.db import connection, transaction
    from django.utils import timezone
    from apps.audit.models import AuditLog
    from .models import FinishedGoodsOutbound, FinishedGoodsReceipt, LegacyFinishedOrder

    options = options or ImportOptions()
    original = allocate(ledger)
    result = {
        "mode": "apply" if audit_actor else "dry-run", "source_sha256": ledger.sha256,
        "原表行数": sum(map(len, ledger.source_rows.values())), "无效行": len(ledger.skipped),
        "库存差异": len(ledger.mismatches), "补入库日期": len(ledger.filled_dates),
        "缺发货日期": len(ledger.missing_dates), "单位待核": len(ledger.unit_notes),
        "全表": summary(ledger, original),
    }
    if options.colors_sha256:
        result["colors_sha256"] = options.colors_sha256
    if options.as_history:
        result["as_history"] = sorted(options.as_history)
    with transaction.atomic():
        request = _lock_import(audit_actor) if audit_actor else None
        previous = list(AuditLog.objects.filter(object_type=AUDIT_TYPE, action="IMPORT_HISTORY").values_list(
            "after_data__order_number", "after_data__sha256", "after_data__colors_sha256", "after_data__as_history",
        ))
        if previous:
            if (len(previous) != len(ledger.orders) or {row[0] for row in previous} != ledger.orders.keys()
                    or any(sha != ledger.sha256 or colors_sha != options.colors_sha256
                           for _, sha, colors_sha, _ in previous)
                    or {order for order, _, _, history in previous if history} != options.as_history):
                raise ValueError("已有导入与原表、颜色对照或按旧货导名单不一致，或审计不完整，不能重复导入。")
            return {**result, "already_imported": True, "新增": 0}
        if (FinishedGoodsReceipt.objects.filter(receipt_number__startswith="LS-IN-").exists()
                or FinishedGoodsOutbound.objects.filter(outbound_number__startswith="LS-OUT-").exists()):
            raise ValueError("历史单号已占用，请核对已有导入记录。")
        ready = LegacyFinishedOrder._meta.db_table in connection.introspection.table_names()
        if not ready and audit_actor:
            raise ValueError("旧单资料表尚未迁移，不能导入。")
        routing = _routes(ledger, request, options)
        legacy_numbers = ledger.orders.keys() - routing.active.keys()
        if ready and LegacyFinishedOrder.objects.filter(order_number__in=legacy_numbers).exists():
            raise ValueError("已有同号旧单资料，不能覆盖。")
        allocation = allocate(ledger, routing.manual) if routing.manual else original
        if allocation.remaining and max(k.day for k in allocation.remaining) > timezone.localdate():
            raise ValueError("入库日期晚于今天。")
        unit = _unit(audit_actor)
        locations = _locations(allocation, audit_actor)
        routes = {}
        for number in sorted(routing.active.keys() & {batch.order for batch in ledger.receipts}):
            reasons = sorted({why for k, why in routing.manual.items() if k.order == number})
            routes[number] = {"全表": totals(ledger, original, number), "可导": totals(ledger, allocation, number),
                              "挂任务批次": sum(k.order == number for k in routing.matched),
                              "页面补录原因": reasons}
            if number in options.as_history:
                routes[number]["处理方式"] = "按旧货导"
                routes[number]["任务单号"] = routing.active[number][0].task_number
            if number in options.colors:
                routes[number]["颜色对照"] = options.colors[number]
        result.update({
            "可导": summary(ledger, allocation), "在办单": routes, "旧单资料": len(legacy_numbers),
            "已做完旧单": sum(ledger.orders[number].produced for number in legacy_numbers),
            "旧单表已迁移": ready, "页面补录行": sum(len(ledger.receipts[k].rows) for k in routing.manual),
            "件编码": unit.unit_code, "未分库位批次": sum(p.location_number == UNALLOCATED for p, _ in locations.values()),
        })
        if audit_actor:
            rows, numbers = _write_stock(ledger, allocation, routing, locations, unit, audit_actor)
            _write_legacy_and_audit(ledger, routing, rows, numbers, audit_actor)
    if report:
        write_report(report, ledger, allocation, routing)
        result["report"] = str(report)
    return result

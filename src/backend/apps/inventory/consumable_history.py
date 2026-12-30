"""耗材台账。读取、归并和算账只用标准库；数据库和导出依赖在使用处加载。"""

import hashlib
import json
import re
from collections import Counter, defaultdict
from contextlib import ExitStack
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

from .ledger_xlsx import LedgerWorkbook


class ConsumableLedgerError(ValueError):
    pass


SHEETS = {
    "IN": ("耗材工具入库", {
        "name": (0, "货物名称"), "specification": (1, "规格型号"),
        "supplier_name": (4, "供应商"), "unit": (5, "单位"), "quantity": (6, "数量"),
        "unit_price": (7, "单价"), "source_date": (8, "入库日期"), "actor_name": (9, "入库人"),
    }),
    "OUT": ("耗材工具出库", {
        "name": (1, "货物名称"), "specification": (2, "规格型号"),
        "unit": (6, "单位"), "quantity": (7, "出库数量"), "source_date": (8, "出库日期"),
        "recipient_name": (9, "领用人"), "actor_name": (10, "出库人"),
    }),
}
PIECE_UNITS = frozenset("个只支根把条块片张件本台")
FIX_FIELDS = {"specification", "unit", "quantity", "unit_price", "source_date"}
TEXT_LIMITS = {
    "name": 200, "specification": 200, "unit": 30, "actor_name": 150,
    "supplier_name": 255, "recipient_name": 150,
}
COUNT_TITLE = "耗材盘点"
COUNT_HEADER = ["品名", "规格", "单位", "表里算出的库存", "是否补过数", "实际数量"]
PREFIX = "工厂耗材台账/"


def _text(value):
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value).strip()


def _number(value, *, allow_zero=False):
    text = _text(value)
    if not re.fullmatch(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?", text):
        raise ConsumableLedgerError("请填写有效数字。")
    try:
        number = Decimal(text)
    except InvalidOperation:
        raise ConsumableLedgerError("请填写有效数字。") from None
    if (not number.is_finite() or number < 0 or (not allow_zero and number == 0)
            or number >= 10**14 or number.as_tuple().exponent < -4):
        raise ConsumableLedgerError("数值超出范围，最多 14 位整数和 4 位小数，收发数量必须大于零。")
    return number


def ledger_date(value):
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    text = _text(value)
    if not text:
        return None
    if re.fullmatch(r"[0-9]+(?:\.[0-9]+)?", text):
        try:
            return date(1899, 12, 30) + timedelta(days=int(text.split(".")[0]))
        except (OverflowError, ValueError):
            raise ConsumableLedgerError("日期序号超出范围。") from None
    for fmt in ("%Y-%m-%d", "%Y/%m/%d", "%m/%d/%Y", "%Y年%m月%d日"):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    try:
        return datetime.fromisoformat(text).date()
    except ValueError:
        raise ConsumableLedgerError("请核对日期，缺少年份时请用修正文件指定。") from None


def _row_id(value):
    if not isinstance(value, str) or not re.fullmatch(r"(IN|OUT):[1-9][0-9]{0,6}", value):
        raise ConsumableLedgerError("行号格式应为 IN:2 或 OUT:2。")
    return value


def _read_fixes(content):
    entries = json.loads(content)
    if not isinstance(entries, list):
        raise ConsumableLedgerError("修正文件应为 JSON 数组。")
    fixes = defaultdict(dict)
    for entry in entries:
        if not isinstance(entry, dict) or set(entry) != {"row", "field", "from", "to"}:
            raise ConsumableLedgerError("每项修正须包含 row、field、from、to。")
        key = _row_id(entry["row"])
        field = entry["field"]
        if (not isinstance(field, str) or field not in FIX_FIELDS or field not in SHEETS[key.split(":")[0]][1]
                or field in fixes[key] or type(entry["to"]) not in (str, int, float, type(None))):
            raise ConsumableLedgerError(f"{key} 修正字段有误或重复。")
        fixes[key][field] = (entry["from"], entry["to"])
    return fixes


def _parse_row(direction, number, raw, corrections):
    title, fields = SHEETS[direction]
    reference = f"{PREFIX}{title}/{number:06d}"
    values = {"direction": direction, "source_reference": reference,
              "client_request_id": uuid5(NAMESPACE_URL, f"haiqu-consumables:{reference}")}
    for field, (index, label) in fields.items():
        value = raw[index]
        if field in corrections:
            original, corrected = corrections[field]
            if original != value:
                raise ConsumableLedgerError(f"{label}与修正文件的原值不一致。")
            value = corrected
        if _text(value) in {"#N/A", "#REF!", "#NAME?"}:
            value = None
        elif _text(value) in {"#DIV/0!", "#VALUE!", "#NUM!", "#NULL!"}:
            raise ConsumableLedgerError(f"{label}公式报错。")
        try:
            if field == "source_date":
                value = ledger_date(value)
            elif field == "quantity":
                value = _number(value)
            elif field == "unit_price":
                value = _number(value, allow_zero=True) if _text(value) else None
            else:
                value = _text(value)
                if (not value and field in {"name", "actor_name"}) or len(value) > TEXT_LIMITS[field]:
                    raise ConsumableLedgerError("内容缺失或过长。")
        except ConsumableLedgerError as exc:
            raise ConsumableLedgerError(f"{label}：{exc}") from exc
        values[field] = value
    return values


def _xlsx(path):
    path = Path(path)
    if not path.is_file() or path.suffix.lower() != ".xlsx":
        raise ConsumableLedgerError("请使用 XLSX 文件。")
    return path.read_bytes()


def read_consumable_ledger(inbound_file, outbound_file=None, *, fixes=None):
    """原值与修正值分开；工作簿和修正文件均从计算指纹的同一份内容解析。"""
    rows, issues, hashes = [], [], []
    books = {}
    content = Path(fixes).read_bytes() if fixes else None
    corrections = _read_fixes(content) if content is not None else {}
    with ExitStack() as stack:
        for direction, source in (("IN", inbound_file), ("OUT", outbound_file or inbound_file)):
            path = Path(source)
            if path not in books:
                document = _xlsx(path)
                hashes.append(hashlib.sha256(document).hexdigest())
                books[path] = stack.enter_context(LedgerWorkbook(document))
            title, fields = SHEETS[direction]
            records = books[path].rows(title)
            first, header = next(records, (None, []))
            if first != 1 or any(i >= len(header) or label not in _text(header[i]) for i, label in fields.values()):
                raise ConsumableLedgerError(f"「{title}」的列与原台账不一致。")
            for number, raw in records:
                if not any(_text(value) for value in raw):
                    continue
                raw.extend([None] * (11 - len(raw)))  # 保持原来的 11 列审计格式，保留额外列。
                key = f"{direction}:{number}"
                try:
                    rows.append((_parse_row(direction, number, raw, corrections.pop(key, {})), raw))
                except ConsumableLedgerError as exc:
                    issues.append(f"{title} {key} {exc}")
    if issues:
        raise ConsumableLedgerError(f"共有 {len(issues)} 行需要核对。\n" + "\n".join(issues[:20]))
    if corrections:
        raise ConsumableLedgerError(f"修正文件中有未匹配的行：{', '.join(corrections)}。")
    if {row["direction"] for row, _ in rows} != {"IN", "OUT"}:
        raise ConsumableLedgerError("请提交完整的入库表和出库表。")
    if content is not None:
        hashes.append(hashlib.sha256(content).hexdigest())
    return rows, hashes


def _stock_key(row):
    return row["name"], row["specification"]


def _source_row_id(row):
    number = int(row["source_reference"].rsplit("/", 1)[1])
    return f"{row['direction']}:{number}"


def _signed(row):
    return row["quantity"] if row["direction"] == "IN" else -row["quantity"]


def _adjustment(key, unit, delta, day, actor, reference, identity):
    return {
        "name": key[0], "specification": key[1], "unit": unit,
        "quantity": _number(abs(delta)), "direction": "IN" if delta > 0 else "OUT",
        "source_date": day, "actor_name": actor, "source_reference": reference,
        "client_request_id": uuid5(NAMESPACE_URL, f"haiqu-consumables:{identity}:{json.dumps(key)}"),
    }


@dataclass
class Ledger:
    records: list
    openings: list
    units: dict
    balances: dict
    summary: dict


def calculate_ledger(rows, *, skip_rows=""):
    """原表决定规格、主单位；跳过的行不参与记账、补数和盘点余额。"""
    skipped = {_row_id(part.strip()) for part in skip_rows.split(",")} if skip_rows else set()
    specifications = defaultdict(set)
    for row, _ in rows:
        if row["direction"] == "IN":
            specifications[row["name"]].add(row["specification"])

    frequencies = defaultdict(Counter)
    normalized = []
    filled = 0
    for original, raw in rows:
        row = original.copy()
        options = specifications[row["name"]]
        row_id = _source_row_id(row)
        if row["direction"] == "OUT" and not row["specification"] and len(options) == 1 and "" not in options:
            row["specification"] = next(iter(options))
            filled += row_id not in skipped
        if row["unit"]:
            frequencies[_stock_key(row), row["direction"]][row["unit"]] += 1
        normalized.append((row_id, row, raw))

    original_keys = {_stock_key(row) for _, row, _ in normalized}
    records, openings = [], []
    units, first_date = {}, {}
    balances = defaultdict(Decimal)
    splits = set()
    remaining = skipped.copy()
    for row_id, row, raw in normalized:
        if row_id in skipped:
            remaining.remove(row_id)
            continue
        key = _stock_key(row)
        # Counter 在次数相同时优先原表先出现的单位。
        candidates = frequencies[key, "IN"] or frequencies[key, "OUT"]
        if not candidates:
            raise ConsumableLedgerError(f"{row_id} 没有可用单位，请用修正文件指定。")
        main = candidates.most_common(1)[0][0]
        unit = row["unit"]
        if not unit or unit == main or (unit in PIECE_UNITS and main in PIECE_UNITS):
            row["unit"] = main
        else:
            row["specification"] = f"{key[1]}（按{unit}记）" if key[1] else f"按{unit}记"
            key = _stock_key(row)
            if len(key[1]) > TEXT_LIMITS["specification"] or key in original_keys:
                raise ConsumableLedgerError(f"{row_id} 拆分后的规格过长或与原规格冲突。")
            splits.add(key)
        if units.setdefault(key, row["unit"]) != row["unit"]:
            raise ConsumableLedgerError(f"{row_id} 库存单位冲突。")
        if row["source_date"] is not None:
            first_date[key] = min(first_date.get(key, row["source_date"]), row["source_date"])
        balances[key] += _signed(row)
        records.append((row, raw))
    if remaining:
        raise ConsumableLedgerError(f"跳过行未在台账中找到：{', '.join(sorted(remaining))}。")

    for key in sorted(balances):
        if balances[key] < 0:
            opening = _adjustment(key, units[key], -balances[key], first_date.get(key), "期初补数",
                                  f"{PREFIX}期初补数/{len(openings) + 1:06d}", "opening")
            openings.append((opening, []))
            balances[key] = Decimal(0)
    summary = {
        "inbound_rows": sum(row["direction"] == "IN" for row, _ in records),
        "outbound_rows": sum(row["direction"] == "OUT" for row, _ in records),
        "specifications_filled": filled, "consumable_count": len(balances), "split_count": len(splits),
        "opening_count": len(openings), "opening_quantity": sum((row["quantity"] for row, _ in openings), Decimal(0)),
        "skipped_rows": sorted(skipped),
    }
    return Ledger(records, openings, units, dict(balances), summary)


def count_sheet_rows(ledger):
    opened = {_stock_key(row) for row, _ in ledger.openings}
    for key in sorted(ledger.balances, key=lambda k: (k not in opened, k)):
        yield [*key, ledger.units[key], ledger.balances[key], "是" if key in opened else "否", None]


def write_count_sheet(ledger, path):
    from openpyxl import Workbook

    path = Path(path)
    if path.suffix.lower() != ".xlsx" or path.exists():
        raise ConsumableLedgerError("盘点清单请指定一个不存在的 .xlsx 路径，以免覆盖原件。")
    book = Workbook()
    try:
        sheet = book.active
        sheet.title = COUNT_TITLE
        sheet.freeze_panes = "A2"
        sheet.append(COUNT_HEADER)
        for number, values in enumerate(count_sheet_rows(ledger), start=2):
            sheet.append(values)
            # 品名等原文即使以等号开头，也必须当成文本。
            for column in (1, 2, 3):
                sheet.cell(number, column).data_type = "s"
        sheet.auto_filter.ref = sheet.dimensions
        for column, width in zip("ABCDEF", (32, 32, 12, 20, 16, 18)):
            sheet.column_dimensions[column].width = width
        with path.open("xb") as output:
            book.save(output)
    finally:
        book.close()


def read_count_sheet(path):
    content = _xlsx(path)
    counts = {}
    with LedgerWorkbook(content) as book:
        rows = book.rows(COUNT_TITLE, reject_formulas=True)
        if next(rows, None) != (1, COUNT_HEADER):
            raise ConsumableLedgerError("盘点清单表头与导出模板不一致。")
        for number, raw in rows:
            if len(raw) < 6 or not _text(raw[5]):
                continue
            key = (_text(raw[0]), _text(raw[1]))
            unit = _text(raw[2])
            if not key[0] or not unit or key in counts:
                raise ConsumableLedgerError(f"盘点第 {number} 行品名或单位缺失，或同一规格重复填写。")
            try:
                actual = _number(raw[5], allow_zero=True)
            except ConsumableLedgerError as exc:
                raise ConsumableLedgerError(f"盘点第 {number} 行实际数量有误：{exc}") from exc
            counts[key] = (number, unit, actual, raw)
    return counts, [hashlib.sha256(content).hexdigest()]


def calculate_counts(counts, stock, digest, day):
    """只调有实数的项；清单上的历史余额供参考，差额按 ERP 当前库存计算。"""
    changes = []
    for key, (number, unit, actual, raw) in counts.items():
        if key not in stock or stock[key][0] != unit:
            raise ConsumableLedgerError(f"盘点第 {number} 行耗材不存在或单位不符，请先核对主导入。")
        delta = actual - stock[key][1]
        if delta:
            row = _adjustment(key, unit, delta, day, "盘点", f"{PREFIX}盘点/{digest[:16]}/{number:06d}",
                              f"counts:{digest}")
            changes.append((row, raw))
    return changes


def _load_stock(keys, *, lock):
    from .consumable_selectors import consumable_stock
    from .models import Consumable

    names = {name for name, _ in keys}
    if lock:
        # 先按固定顺序锁定，再重新聚合收发记录，和日常出入库共用耗材行锁。
        list(Consumable.objects.filter(name__in=names).order_by("name", "specification")
             .select_for_update(no_key=True).values_list("pk", flat=True))
    return {(item.name, item.specification): (item.unit, item.available_quantity)
            for item in consumable_stock().filter(name__in=names)}


def _possible_duplicates(records):
    from django.db.models.functions import Coalesce, TruncDate

    from .models import ConsumableMovement

    # 同批货可能在 ERP 用了另一名称，不能先按品名过滤。
    existing = defaultdict(list)
    movements = (ConsumableMovement.objects.exclude(source_reference__startswith=PREFIX)
                 .annotate(day=Coalesce("source_date", TruncDate("created_at"))).select_related("consumable"))
    for movement in movements:
        existing[movement.direction, movement.quantity, movement.day].append(movement)
    duplicates = []
    for row, _ in records:
        if row["source_date"] is None:
            continue
        for offset in range(-3, 4):
            day = row["source_date"] + timedelta(days=offset)
            for match in existing.get((row["direction"], row["quantity"], day), ()):
                duplicates.append({
                    "row": _source_row_id(row),
                    "name": row["name"], "specification": row["specification"], "unit": row["unit"],
                    "date": row["source_date"], "quantity": row["quantity"],
                    "erp_id": match.pk, "erp_date": match.day, "erp_name": match.consumable.name,
                    "erp_specification": match.consumable.specification, "erp_unit": match.consumable.unit,
                })
    return duplicates


def _movement_fields(row):
    return {name: value for name, value in row.items() if name not in {"name", "specification", "unit"}}


def _import_plan(ledger, *, lock):
    from apps.audit.models import AuditLog

    from .models import ConsumableMovement

    stock = _load_stock(ledger.units, lock=lock)
    rows = ledger.openings + ledger.records
    existing = ConsumableMovement.objects.select_related("consumable").in_bulk(
        [row["client_request_id"] for row, _ in rows], field_name="client_request_id",
    )
    originals = dict(AuditLog.objects.filter(
        object_type="inventory.ConsumableMovement", action="IMPORT_HISTORY",
        object_id__in=[entry.pk for entry in existing.values()],
    ).values_list("object_id", "after_data"))
    pending = []
    balances = {key: quantity for key, (_, quantity) in stock.items()}
    for row, raw in rows:
        key = _stock_key(row)
        if key in stock and stock[key][0] != row["unit"]:
            raise ConsumableLedgerError(f"{row['source_reference']} 与 ERP 已有库存单位不一致。")
        previous = existing.get(row["client_request_id"])
        if previous:
            if key != (previous.consumable.name, previous.consumable.specification) or any(
                getattr(previous, field) != value for field, value in _movement_fields(row).items()
            ):
                raise ConsumableLedgerError(f"{row['source_reference']} 与已导入的原记录不一致。")
            if originals.get(previous.pk, {}).get("raw_row") != raw:
                raise ConsumableLedgerError(f"{row['source_reference']} 的原单元格有改动，须先核对。")
            continue
        balances[key] = balances.get(key, 0) + _signed(row)
        pending.append((row, raw))
    if any(balances[key] < 0 for key in ledger.units):
        raise ConsumableLedgerError("与 ERP 已导入记录合并后仍有负库存，请核对已导入批次和跳过行。")
    return pending


def _write_movements(pending, audit_actor):
    from apps.core.audit import write_audit_log
    from apps.organizations.models import Employee

    from .models import Consumable, ConsumableMovement

    actors = defaultdict(list)
    names = {row["actor_name"] for row, _ in pending}
    for employee in Employee.objects.filter(display_name__in=names).only("id", "display_name"):
        actors[employee.display_name].append(employee.pk)
    items = {}
    for row, raw in sorted(pending, key=lambda entry: _stock_key(entry[0])):
        key = _stock_key(row)
        if key not in items:
            item, _ = Consumable.objects.select_for_update(no_key=True).get_or_create(
                name=key[0], specification=key[1], defaults={"unit": row["unit"]},
            )
            if item.unit != row["unit"]:
                raise ConsumableLedgerError(f"{row['source_reference']} 的库存单位已变化。")
            items[key] = item
        matches = actors[row["actor_name"]]
        movement = ConsumableMovement.objects.create(
            consumable=items[key], actor_employee_id=matches[0] if len(matches) == 1 else None, **_movement_fields(row),
        )
        write_audit_log(
            object_type="inventory.ConsumableMovement", object_id=movement.pk, action="IMPORT_HISTORY",
            actor_employee=audit_actor, after_data={"source_reference": movement.source_reference, "raw_row": raw},
        )


def _result(pending, already_imported, *, apply):
    return {
        "mode": "apply" if apply else "dry-run",
        "inbound_to_add": sum(row["direction"] == "IN" for row, _ in pending),
        "outbound_to_add": sum(row["direction"] == "OUT" for row, _ in pending),
        "already_imported": already_imported,
    }


def _history(ledger, *, audit_actor=None):
    pending = _import_plan(ledger, lock=audit_actor is not None)
    already = len(ledger.records) + len(ledger.openings) - len(pending)
    result = {
        **ledger.summary, **_result(pending, already, apply=audit_actor is not None),
        "opening_to_add": sum(not raw for _, raw in pending),
        "possible_duplicates": _possible_duplicates(ledger.records),
    }
    if audit_actor is not None:
        _write_movements(pending, audit_actor)
    return result


def preview_consumable_ledger(rows, *, skip_rows="", count_sheet=None):
    ledger = calculate_ledger(rows, skip_rows=skip_rows)
    result = _history(ledger)
    if count_sheet:
        write_count_sheet(ledger, count_sheet)
        result["count_sheet"] = str(count_sheet)
    return result


def import_consumable_ledger(rows, *, audit_actor, skip_rows=""):
    from django.db import transaction

    ledger = calculate_ledger(rows, skip_rows=skip_rows)
    with transaction.atomic():
        return _history(ledger, audit_actor=audit_actor)


def process_counts(counts, digest, *, audit_actor=None):
    from django.db import transaction
    from django.utils import timezone

    from apps.audit.models import AuditLog
    from apps.core.audit import write_audit_log

    apply = audit_actor is not None
    batch = {
        "object_type": "inventory.ConsumableCountSheet", "action": "IMPORT_COUNTS",
        "object_id": uuid5(NAMESPACE_URL, f"haiqu-consumables:counts:{digest}"),
    }
    with transaction.atomic():
        stock = _load_stock(counts, lock=apply)
        # 连同差额为零的行一起标记，重跑旧盘点表不能冲销盘点后的正常收发。
        previous = AuditLog.objects.filter(**batch).first()
        if previous:
            return {**_result([], previous.after_data["adjusted"], apply=apply), "already_counted": True}
        pending = calculate_counts(counts, stock, digest, timezone.localdate())
        if apply and counts:
            _write_movements(pending, audit_actor)
            write_audit_log(**batch, actor_employee=audit_actor,
                            after_data={"sha256": digest, "filled": len(counts), "adjusted": len(pending)})
        return {
            **_result(pending, 0, apply=apply), "already_counted": False, "filled": len(counts),
            "adjustments": [
                {"row": counts[_stock_key(row)][0], "name": row["name"], "specification": row["specification"],
                 "unit": row["unit"], "before": stock[_stock_key(row)][1], "actual": counts[_stock_key(row)][2],
                 "direction": row["direction"], "quantity": row["quantity"]}
                for row, _ in pending
            ],
        }

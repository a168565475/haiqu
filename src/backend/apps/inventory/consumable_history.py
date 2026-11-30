from collections import defaultdict
from contextlib import ExitStack
from datetime import datetime
from decimal import Decimal
import hashlib
import json
from io import BytesIO
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

from django.core.serializers.json import DjangoJSONEncoder
from django.db import transaction
from openpyxl import load_workbook
from rest_framework import serializers

from apps.audit.models import AuditLog
from apps.core.audit import write_audit_log
from apps.organizations.models import Employee

from .consumable_selectors import consumable_stock
from .models import Consumable, ConsumableMovement


class ConsumableLedgerError(ValueError):
    pass


# Indexes refer to the factory workbook's original columns, including the outbound leading column.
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


class HistoryRowSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=200)
    specification = serializers.CharField(max_length=200, allow_blank=True)
    unit = serializers.CharField(max_length=30, allow_blank=True)
    quantity = serializers.DecimalField(max_digits=18, decimal_places=4, min_value=Decimal("0.0001"))
    source_date = serializers.DateField(allow_null=True, input_formats=("%Y-%m-%d", "%Y/%m/%d", "%m/%d/%Y"))
    actor_name = serializers.CharField(max_length=150)
    supplier_name = serializers.CharField(max_length=255, allow_blank=True, default="")
    unit_price = serializers.DecimalField(max_digits=18, decimal_places=4, min_value=Decimal("0"), allow_null=True, default=None)
    recipient_name = serializers.CharField(max_length=150, allow_blank=True, default="")


def read_consumable_ledger(inbound_file, outbound_file=None):
    rows = []
    issues = []
    documents = {}
    with ExitStack() as stack:
        for direction, source in (("IN", inbound_file), ("OUT", outbound_file or inbound_file)):
            path = Path(source)
            if not path.is_file() or path.suffix.lower() != ".xlsx":
                raise ConsumableLedgerError("请使用原工作簿导出的 XLSX 文件。")
            if path not in documents:
                documents[path] = path.read_bytes()
            books = []
            for cached_values in (True, False):
                book = load_workbook(BytesIO(documents[path]), read_only=True, data_only=cached_values)
                stack.callback(book.close)
                books.append(book)
            title, fields = SHEETS[direction]
            if title not in books[0].sheetnames:
                raise ConsumableLedgerError(f"找不到工作表「{title}」。")
            records, originals = (book[title].iter_rows(min_row=1, max_col=11) for book in books)
            header = next(records, ())
            next(originals, ())
            if any(index >= len(header) or label not in str(header[index].value) for index, label in fields.values()):
                raise ConsumableLedgerError(f"「{title}」的列与原台账不一致。")
            for row_number, (cells, formulas) in enumerate(zip(records, originals, strict=True), start=2):
                if all(cell.value in (None, "") for cell in cells) and not any(cell.data_type == "f" for cell in formulas):
                    continue
                reference = f"工厂耗材台账/{title}/{row_number:06d}"
                invalid_fields = [
                    field for field, (idx, _) in fields.items()
                    if cells[idx].data_type == "e" or (formulas[idx].data_type == "f" and cells[idx].value is None)
                ]
                if invalid_fields:
                    issues.append(f"{reference} 公式缺少结果或报错：{'、'.join(invalid_fields)}")
                    continue
                payload = {
                    field: cells[idx].value if cells[idx].value is not None else (None if field in {
                        "source_date", "unit_price", "quantity",
                    } else "")
                    for field, (idx, _) in fields.items()
                }
                value_date = payload["source_date"]
                if isinstance(value_date, datetime):
                    payload["source_date"] = value_date.date()
                serializer = HistoryRowSerializer(data=payload)
                if not serializer.is_valid():
                    issues.append(f"{reference} 字段有误：{'、'.join(serializer.errors)}")
                    continue
                values = serializer.validated_data
                values.update(direction=direction, source_reference=reference,
                              client_request_id=uuid5(NAMESPACE_URL, f"haiqu-consumables:{reference}"))
                rows.append((values, [cell.value for cell in cells]))
    if issues:
        raise ConsumableLedgerError(f"共有 {len(issues)} 行需要核对。\n" + "\n".join(issues[:20]))
    if {row["direction"] for row, _ in rows} != {"IN", "OUT"}:
        raise ConsumableLedgerError("请提交完整的入库表和出库表。")
    return rows, [hashlib.sha256(document).hexdigest() for document in documents.values()]


def _stock_key(row):
    return row["name"], row["specification"]


def _import_plan(rows, *, lock=False):
    names = {row["name"] for row, _ in rows}
    queryset = Consumable.objects.filter(name__in=names).order_by("name", "specification")
    if lock:
        queryset = queryset.select_for_update(no_key=True)
    key_to_item = {(item.name, item.specification): item for item in queryset}
    balances = {(item.name, item.specification): item.available_quantity for item in consumable_stock().filter(name__in=names)}
    existing = ConsumableMovement.objects.select_related("consumable").in_bulk(
        [row["client_request_id"] for row, _ in rows], field_name="client_request_id",
    )
    original_rows = dict(AuditLog.objects.filter(
        object_type="inventory.ConsumableMovement", action="IMPORT_HISTORY",
        object_id__in=[entry.pk for entry in existing.values()],
    ).values_list("object_id", "after_data"))
    units = defaultdict(set)
    pending = []
    for row, raw_row in rows:
        key = _stock_key(row)
        if row["unit"]:
            units[key].add(row["unit"])
        if key in key_to_item:
            units[key].add(key_to_item[key].unit)
        fields = {name: value for name, value in row.items() if name not in {"name", "specification", "unit"}}
        previous = existing.get(row["client_request_id"])
        if previous:
            if key != (previous.consumable.name, previous.consumable.specification) or any(
                getattr(previous, field) != value for field, value in fields.items()
            ):
                raise ConsumableLedgerError(f"{row['source_reference']} 与已导入的原记录不一致。")
            if original_rows.get(previous.pk, {}).get("raw_row") != json.loads(json.dumps(raw_row, cls=DjangoJSONEncoder)):
                raise ConsumableLedgerError(f"{row['source_reference']} 的原单元格有改动，须先核对。")
            continue
        signed = row["quantity"] if row["direction"] == "IN" else -row["quantity"]
        balances[key] = balances.get(key, 0) + signed
        pending.append((key, fields, raw_row))
    keys = {_stock_key(row) for row, _ in rows}
    issues = [key for key in sorted(keys) if len(units[key]) != 1]
    if issues:
        raise ConsumableLedgerError(f"{len(issues)} 个耗材规格缺少唯一库存单位。示例：{issues[:8]}")
    negatives = [key for key in sorted(keys) if balances.get(key, 0) < 0]
    if negatives:
        raise ConsumableLedgerError(f"{len(negatives)} 个耗材规格入库合计不足以覆盖出库。示例：{negatives[:8]}")
    return [(key, next(iter(units[key])), fields, raw) for key, fields, raw in pending]


def _result(rows, plan, mode):
    return {
        "mode": mode, "inbound_to_add": sum(fields["direction"] == "IN" for _, _, fields, _ in plan),
        "outbound_to_add": sum(fields["direction"] == "OUT" for _, _, fields, _ in plan),
        "already_imported": len(rows) - len(plan),
    }


def preview_consumable_ledger(rows):
    return _result(rows, _import_plan(rows), "dry-run")


@transaction.atomic
def import_consumable_ledger(rows, *, audit_actor):
    plan = _import_plan(rows, lock=True)
    actors = defaultdict(list)
    names = {fields["actor_name"] for _, _, fields, _ in plan}
    for employee in Employee.objects.filter(display_name__in=names).only("id", "display_name"):
        actors[employee.display_name].append(employee.pk)
    items = {}
    for key, unit, fields, raw_row in sorted(plan, key=lambda entry: entry[0]):
        item = items.get(key)
        if item is None:
            item, _ = Consumable.objects.select_for_update(no_key=True).get_or_create(
                name=key[0], specification=key[1], defaults={"unit": unit},
            )
            if item.unit != unit:
                raise ConsumableLedgerError(f"{fields['source_reference']} 的库存单位已变化。")
            items[key] = item
        matches = actors[fields["actor_name"]]
        movement = ConsumableMovement.objects.create(
            consumable=item, actor_employee_id=matches[0] if len(matches) == 1 else None, **fields,
        )
        write_audit_log(
            object_type="inventory.ConsumableMovement", object_id=movement.pk, action="IMPORT_HISTORY",
            actor_employee=audit_actor, after_data={"source_reference": movement.source_reference, "raw_row": raw_row},
        )
    return _result(rows, plan, "apply")

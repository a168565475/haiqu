"""按业务凭证列出管件喷塑收发。库存流水只负责记账。"""
from collections import Counter, defaultdict

from django.conf import settings
from django.db.models import F, Q

from apps.access_control.resource_scopes import filter_crafts
from apps.core.delivery_reminders import business_today, delivery_reminder, reminder_matches, reminder_order
from apps.inventory.public_stock_mode import public_flow_enabled
from apps.workshop_config.models import OutsourcingCode

from .movement_groups import grouped_movements, movement_source
from .models import TubeOutsourcingLine, TubeOutsourcingOrder, TubeOutsourcingReceiptLine, TubePlanReceiptLine
from .sewing_workbench import RETURN_REMINDER_DAYS
from .tube_selectors import VIEW_PERMISSION, saved_orders_for_permission


POWDER = OutsourcingCode.POWDER_COATING
TUBE_SOURCES = ("METAL", "RAW_PIPE", "PUBLIC_SEMI")
ENDED = ("COMPLETED", "CLOSED", "CANCELLED")


def _movement(record, *, line_id, order, task_number, source, business_date, voucher_number, quantity, unit, factory_name,
              part, responsibility, unreliable=False):
    order_number = order.public_order_number
    return {
        "id": str(line_id), "order_id": order.pk, "task_number": task_number, "source": source,
        "business_date": business_date, "created_at": record.created_at,
        "voucher_number": voucher_number or order_number,
        "quantity": quantity, "unit": unit, "factory_name": factory_name,
        "part_name": part.get("part_name") or "", "specification": part.get("specification") or "",
        "spray_color": part.get("spray_color") or "",
        "_responsibility": responsibility, "_unreliable": unreliable, "_order_number": order_number,
        "_deadline": order.expected_return_date,
        "_open": order.status not in ENDED,
    }


def _tube_movements(orders, direction):
    plans = orders.filter(is_plan=True)
    independent = orders.filter(is_plan=False, plan__isnull=True)
    if direction == "dispatch":
        # A plan's detail owns its batches. A standalone order must itself be readable.
        lines = TubeOutsourcingLine.objects.filter(
            Q(order__plan_id__in=plans.values("pk")) | Q(order_id__in=independent.values("pk")),
            order__is_plan=False, order__craft__outsourcing_code=POWDER, order__source_kind__in=TUBE_SOURCES,
            order__status__in=("PROCESSING", "COMPLETED"), order__actions__kind="DISPATCH",
        ).select_related("order__plan__sewing_group", "order__plan__product_line", "order__product_line__production_task", "factory").annotate(
            business_date=F("order__actions__actual_dispatch_date"), dispatched_at=F("order__actions__created_at"),
        )
        for line in lines:
            batch = line.order
            row = _movement(batch, line_id=line.pk, order=batch.plan or batch, source="TUBE",
                            task_number=batch.product_line.production_task.task_number,
                            business_date=line.business_date, voucher_number=batch.order_number,
                            quantity=line.quantity, unit=line.snapshot.get("unit") or "支",
                            factory_name=line.snapshot.get("factory_name") or line.factory.name, part=line.snapshot,
                            responsibility=(batch.plan_id or batch.pk, line.factory_id, line.component_identity))
            if batch.plan_id:
                row.update(movement_source(batch.plan, batch, line.factory_id, line.snapshot, "TUBE"))
            row["created_at"] = line.dispatched_at
            if line.expected_return_date:
                row["_deadline"] = line.expected_return_date
            yield row
        return

    plan_lines = TubePlanReceiptLine.objects.filter(
        receipt__order_id__in=plans.values("pk"), receipt__voided_at__isnull=True,
    )
    final_lines = TubeOutsourcingReceiptLine.objects.filter(
        receipt__order_id__in=independent.filter(status="COMPLETED").values("pk"), received_quantity__gt=0,
    )
    for queryset in (plan_lines, final_lines):
        for line in queryset.select_related("receipt__order__product_line__production_task", "receipt__order__sewing_group", "order_line__factory"):
            receipt, ordered = line.receipt, line.order_line
            part = {**ordered.snapshot, **line.snapshot}
            row = _movement(receipt, line_id=line.pk, order=receipt.order, source="TUBE",
                            task_number=receipt.order.product_line.production_task.task_number,
                            business_date=receipt.receipt_date, voucher_number=receipt.receipt_number,
                            quantity=line.received_quantity, unit=part.get("unit") or "支",
                            factory_name=ordered.snapshot.get("factory_name") or ordered.factory.name, part=part,
                            responsibility=(receipt.order_id, ordered.factory_id, ordered.component_identity))
            if receipt.order.is_plan:
                row.update(movement_source(receipt.order, receipt, ordered.factory_id, part, "TUBE"))
            if ordered.expected_return_date:
                row["_deadline"] = ordered.expected_return_date
            yield row


def _powder_sources(request, task_number, *, active_only=False):
    excluded = ENDED if active_only else ("CANCELLED",)
    if not (settings.TUBE_OUTSOURCING_ENABLED and public_flow_enabled()):
        return TubeOutsourcingOrder.objects.none()
    tube_orders = filter_crafts(saved_orders_for_permission(request), request, VIEW_PERMISSION).filter(
        craft__outsourcing_code=POWDER, source_kind__in=TUBE_SOURCES,
    ).exclude(status__in=excluded)
    if task_number:
        tube_orders = tube_orders.filter(product_line__production_task__task_number__iexact=task_number)
    return tube_orders


def _powder_movements(tube_orders, direction):
    yield from _tube_movements(tube_orders, direction)


def powder_coating_rows(request, task_number, direction, *, follow_up, owner, order_id=None, by_task=False):
    sources = _powder_sources(request, task_number)
    factory = owner.casefold()
    rows = [
        row for row in _powder_movements(sources, direction)
        if (order_id is None or row["order_id"] == order_id or (by_task and row.get("_root") == order_id))
        and factory in row["factory_name"].casefold()
    ]
    order_ids = {row["order_id"] for row in rows if row["_open"]}
    current = {}
    if order_ids:
        current = _powder_reminders(sources.filter(pk__in=order_ids).exclude(status__in=ENDED))
    matches = []
    for row in rows:
        reminder_row = current.get(row["_responsibility"]) if row["_open"] else None
        reminder = reminder_row["reminder"] if reminder_row is not None else None
        if reminder_matches(reminder, follow_up, ""):
            row["reminder"] = reminder
            matches.append(row)
    if by_task:
        matches = grouped_movements(matches, direction, powder=True)
    matches.sort(key=lambda row: (row["business_date"], row["created_at"], row["id"]), reverse=True)
    if follow_up == "FOLLOW_UP":
        matches.sort(key=lambda row: reminder_order(row["reminder"]))
    return matches


def _powder_reminders(sources):
    sent, received = defaultdict(Counter), defaultdict(Counter)
    origins, uncertain = {}, set()
    for row in _powder_movements(sources, "dispatch"):
        key = row["_responsibility"]
        origins.setdefault(key, row)
        sent[key][row["unit"]] += row["quantity"]
        if row["_unreliable"]:
            uncertain.add(key)
    for row in _powder_movements(sources, "receipt"):
        key = row["_responsibility"]
        if key in origins and row["quantity"] > 0:
            received[key][row["unit"]] += row["quantity"]
            if row["_unreliable"]:
                uncertain.add(key)

    today = business_today()
    rows = {}
    for key, row in origins.items():
        units = sent[key].keys() | received[key].keys()
        comparable = key not in uncertain and units == {"支"}
        unit = "支" if comparable else ""
        remaining = max(sent[key][unit] - received[key][unit], 0) if comparable else None
        reminder = delivery_reminder(
            today=today, window=RETURN_REMINDER_DAYS, due=row["_deadline"], quantity=remaining,
            unit=unit, action="催回厂", owner=row["factory_name"], reference=row["_order_number"],
            reason="未约定交期" if row["_deadline"] is None and not comparable else "",
        )
        if reminder is not None:
            rows[key] = {**row, "id": ":".join(str(value) for value in key), "reminder": reminder}
    return rows


def powder_coating_reminders(request, task_number, *, follow_up, owner):
    sources = _powder_sources(request, task_number, active_only=True)
    rows = (row for row in _powder_reminders(sources).values() if reminder_matches(row["reminder"], follow_up, owner))
    return sorted(rows, key=lambda row: (*reminder_order(row["reminder"]), row["task_number"], row["part_name"], row["id"]))

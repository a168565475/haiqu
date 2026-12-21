"""排产产品下的外发与领料摘要；只读冻结单据，并保留各来源权限。"""
from copy import copy
from decimal import Decimal, localcontext
from types import SimpleNamespace

from django.conf import settings
from django.db.models import Count, Prefetch

from apps.material_issues.selectors import accessible_material_issues
from apps.outsourcing.models import (
    TubeOutsourcingAction, TubeOutsourcingLine, TubeOutsourcingOrder, TubeOutsourcingReceipt,
)
from apps.outsourcing.plan_selectors import plan_quantities
from apps.outsourcing.tube_kinds import output_unit
from apps.outsourcing.tube_prices import line_price_data
from apps.outsourcing.tube_selectors import saved_orders_for_permission
from apps.outsourcing.unified_selectors import TUBE_STATUS_LABELS


OUTSOURCING_PERMISSION = "outsourcing.view_outsourcingorder"
ISSUE_PERMISSION = "material_issues.view_materialissue"


def _read_request(request, permission):
    # 各来源 selector 按自己的 view 权限取范围，不借用排产接口的 action。
    result = copy(request)
    view = SimpleNamespace(action="retrieve", action_permission_map={"retrieve": permission})
    result.parser_context = {**(getattr(request, "parser_context", None) or {}), "view": view}
    return result


def _sources_for_tasks(request, task_ids, product_ids):
    """返回排产任务下按外发查看权限可读的管材/总单外发单。"""
    if not (request.user.has_perm(OUTSOURCING_PERMISSION) and getattr(settings, "TUBE_OUTSOURCING_ENABLED", False)):
        return TubeOutsourcingOrder.objects.none()
    external_request = _read_request(request, OUTSOURCING_PERMISSION)
    return saved_orders_for_permission(external_request, permission=OUTSOURCING_PERMISSION).filter(
        product_line__production_task_id__in=task_ids,
    )


def _quantity(value):
    return format(Decimal(value).normalize(), "f") if value is not None else None


def _amount(quantity, price):
    if quantity is None or price is None:
        return None
    with localcontext() as context:
        context.prec = 48
        return format(Decimal(quantity) * price, ".2f")


def _record(order, kind, *, identity, part_name, factory_name, unit, quantity, price, access):
    return {
        "id": f"{kind}:{identity}", "order_id": str(order.pk), "order_kind": kind,
        "order_number": order.public_order_number, "craft_name": order.craft.name,
        "craft_code": order.craft.outsourcing_code or "",
        "part_name": part_name, "factory_name": factory_name,
        "planned_quantity": _quantity(quantity), "quantity_unit": unit,
        "dispatched_quantity": None, "dispatched_unit": None,
        "received_quantity": "0", "received_unit": unit, "shortage_quantity": None,
        "unit_price": _quantity(price), "price_unit": f"元/{unit}" if unit else "",
        "planned_amount": _amount(quantity, price),
        "expected_return_date": None,
        "status": order.status,
        "status_display": TUBE_STATUS_LABELS.get(order.status, order.status),
        "detail_access": access, "reason": "", "_updated_at": order.updated_at,
    }


def _tube_records(orders, product_ids):
    orders = list(orders.filter(product_line_id__in=product_ids, plan__isnull=True).select_related("craft", "sewing_group").prefetch_related(
        Prefetch("lines", queryset=TubeOutsourcingLine.objects.order_by("created_at", "id")),
        Prefetch("actions", queryset=TubeOutsourcingAction.objects.all(), to_attr="detail_actions")))
    plans = [order for order in orders if order.is_plan]
    quantities = plan_quantities(plans) if plans else {}
    receipts = {row.order_id: row for row in TubeOutsourcingReceipt.objects.filter(order__in=orders).prefetch_related("lines")}
    result = []
    for order in orders:
        order.detail_lines = list(order.lines.all())
        if order.is_plan:
            for line in order.detail_lines:
                values = quantities[str(order.pk)]["lines"][str(line.pk)]
                unit = line.snapshot.get("unit") if order.source_snapshot.get("part_flow") else output_unit(order.source_kind)
                record = _record(order, "TUBE", identity=line.pk, part_name=line.snapshot.get("part_name", ""),
                    factory_name=line.snapshot.get("factory_name", ""), unit=unit, quantity=line.quantity,
                    price=line.unit_price, access="TUBE")
                record.update(**line_price_data(line), is_plan=True, expected_return_date=line.expected_return_date or order.expected_return_date,
                    bom_quantity=values["bom_quantity"], dispatched_quantity=values["dispatched_quantity"],
                    dispatched_unit=unit, received_quantity=values["received_quantity"],
                    reason="总单累计收发；进度按BOM目标，入库不配对外发批次。")
                if "transferred_quantity" in values:
                    record.update(transferred_quantity=values["transferred_quantity"],
                                  reason="丝印交付进度按实际回仓和直送车缝厂合计，逐行计算至 BOM 需求量。")
                result.append((order.product_line_id, record))
            continue
        actions = {row.kind: row for row in order.detail_actions}
        dispatch = actions.get("DISPATCH")
        valid_dispatch = (bool(order.detail_lines) and dispatch is not None and "CANCEL" not in actions
            and isinstance(dispatch.snapshot, dict)
            and dispatch.snapshot.get("quantity") == sum(line.quantity for line in order.detail_lines))
        receipt = receipts.get(order.pk)
        receipt_lines = {row.order_line_id: row for row in receipt.lines.all()} if receipt else {}
        valid_receipt = (valid_dispatch and order.status == "COMPLETED" and len(receipt_lines) == len(order.detail_lines)
            and all(line.pk in receipt_lines and receipt_lines[line.pk].dispatched_quantity == line.quantity
                and 0 <= receipt_lines[line.pk].received_quantity <= line.quantity
                and receipt_lines[line.pk].shortage_quantity == line.quantity - receipt_lines[line.pk].received_quantity
                for line in order.detail_lines))
        for line in order.detail_lines:
            unit = output_unit(order.source_kind)
            record = _record(order, "TUBE", identity=line.pk, part_name=line.snapshot.get("part_name", ""),
                factory_name=line.snapshot.get("factory_name", ""), unit=unit, quantity=line.quantity,
                price=line.unit_price, access="TUBE")
            record.update(**line_price_data(line), expected_return_date=line.expected_return_date or order.expected_return_date)
            if valid_dispatch:
                record.update(dispatched_quantity=str(line.quantity), dispatched_unit=unit)
            else:
                record["reason"] = "尚无可核对的完整发出凭证。"
            if valid_receipt:
                returned = receipt_lines[line.pk]
                record.update(received_quantity=str(returned.received_quantity), shortage_quantity=str(returned.shortage_quantity))
            elif receipt is not None or order.status == "COMPLETED":
                record.update(received_quantity=None, reason="缺少完整有效的回货凭证，不能按零回货计算。")
            result.append((order.product_line_id, record))
    return result


def related_summary(request, schedule, products):
    """products 必须由调用方按排产权限筛选；关联记录再独立核查来源权限。"""
    products = list(products)
    outsourcing_allowed = request.user.has_perm(OUTSOURCING_PERMISSION)
    issues_allowed = request.user.has_perm(ISSUE_PERMISSION)
    result = {str(product.pk): {
        "outsourcing": {"allowed": outsourcing_allowed, "records": [], "planned_amount": "0.00" if outsourcing_allowed else None},
        "material_issues": {"allowed": issues_allowed, "records": []},
    } for product in products}
    if not products or not (outsourcing_allowed or issues_allowed):
        return result
    product_ids = {product.product_line_id: str(product.pk) for product in products}
    if outsourcing_allowed:
        tubes = _sources_for_tasks(request, [schedule.production_task_id], product_ids)
        rows = _tube_records(tubes, product_ids)
        rows.sort(key=lambda item: (item[1]["_updated_at"], item[1]["id"]), reverse=True)
        for product_id, row in rows:
            row.pop("_updated_at")
            result[product_ids[product_id]]["outsourcing"]["records"].append(row)
        for summary in result.values():
            records = summary["outsourcing"]["records"]
            with localcontext() as context:
                context.prec = 48
                summary["outsourcing"]["planned_amount"] = (None if any(row["planned_amount"] is None for row in records)
                    else format(sum((Decimal(row["planned_amount"]) for row in records), Decimal(0)), ".2f"))
    if issues_allowed:
        issues = accessible_material_issues(_read_request(request, ISSUE_PERMISSION)).filter(
            production_task_id=schedule.production_task_id, product_line_id__in=product_ids,
        ).select_related("workshop", "recipient_workshop_employee").annotate(detail_line_count=Count("lines", distinct=True)).order_by("-created_at", "-id")
        for issue in issues:
            result[product_ids[issue.product_line_id]]["material_issues"]["records"].append({
                "id": str(issue.pk), "issue_number": issue.issue_number,
                "workshop_name": issue.workshop.name if issue.workshop_id else "",
                "recipient_name": issue.recipient_name_snapshot,
                "line_count": issue.detail_line_count, "issue_at": issue.issue_at, "issued_at": issue.issued_at,
                "status": issue.status, "status_display": issue.get_status_display(),
            })
    return result

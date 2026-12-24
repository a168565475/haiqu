"""喷塑外发总单：接到现有的建单代码（``assistant_api.orders``），并把单价和其他内容分开。

单价只有本人在卡片上填。它只存在 ``ProposalItem.prices`` 里；卡片别的字段、给模型的内容、下一问的结果里都没有。
"""
from decimal import Decimal
from types import SimpleNamespace

from django.utils import timezone
from rest_framework.exceptions import PermissionDenied, ValidationError

from apps.assistant_api import orders
from apps.assistant_api.write_actions import validated
from apps.outsourcing.models import PriceUnit
from apps.outsourcing.plan_services import plan_source_context
from apps.outsourcing.tube_prices import line_price_data, planned_amount
from apps.outsourcing.tube_selectors import source_product

SOURCE = "METAL"  # 现有接口只建“厂内已加工件”的喷塑总单
PRICE_FIELDS = ("unit_price", "price_unit")
PLACEHOLDER = {"unit_price": "0", "price_unit": PriceUnit.PIECE}  # 只为先校验其他各项；算出来的金额不留


def may_create_tube(actor) -> bool:
    try:
        return bool(orders.create_permission(actor))
    except PermissionDenied:
        return False


def tube_parts(actor, schedule_product_id) -> list[dict]:
    """这个产品能发喷塑的部位和订单要多少支。"""
    product, craft = source_product(actor, schedule_product_id, orders.create_permission(actor), source_kind=SOURCE)
    rows = plan_source_context(schedule_product=product, source_kind=SOURCE, zone=None, craft=craft, for_plan=True)["rows"]
    return [{"id": row["component_identity"], "name": row["part_name"], "needed": int(Decimal(row["order_required"])), "blockers": row["blockers"]}
            for row in rows]


def _order(parameters: dict) -> dict:
    """存下的参数加上单价，拼成现有接口要的样子。没填单价时用占位的。"""
    prices = {row["id"]: {key: row[key] for key in PRICE_FIELDS} for row in parameters["prices"]}
    lines = [{**line, **(prices.get(line["component_identity"]) if prices else PLACEHOLDER)} for line in parameters["lines"]]
    return {**{key: value for key, value in parameters.items() if key != "prices"}, "lines": lines}


def _shown(actor, plan: dict) -> dict:
    """预览结果去掉价格，补上没选的部位。"""
    parts = {row["id"]: row for row in tube_parts(actor, plan["schedule_product_id"])}
    chosen = {line["component_identity"] for line in plan["lines"]}
    lines = [{**{key: value for key, value in line.items() if key not in PRICE_FIELDS}, "needed": parts[line["component_identity"]]["needed"]}
             for line in plan["lines"]]
    return {**{key: plan[key] for key in ("task_number", "schedule_product_id", "product", "craft", "planned_dispatch_date", "expected_return_date")},
            "lines": lines, "left_out": [row["name"] for key, row in parts.items() if key not in chosen and row["needed"] > 0]}


def run_tube(actor, name, target_id, form, key, credential) -> dict:
    credential.require_open(name)
    order = _order(form["parameters"])
    if form["phase"] == "preview":
        plan = orders.preview(actor, validated(orders.PlanInput, order), key, credential)
        return {"before": {}, "after": _shown(actor, plan), "confirmation": plan["confirmation"] if form["parameters"]["prices"] else ""}
    saved, created = orders.confirm(actor, validated(orders.ConfirmInput, {
        "order": order, "confirmation": form["confirmation"], "confirmed": form["confirmed"]}), key, credential)
    return {"target_id": str(saved.pk), "audit_id": "", "executed_at": timezone.now().isoformat(),
            "result": {"order_number": saved.public_order_number, "created": created}}


def tube_rows(before: dict, after: dict, parameters: dict) -> list[dict]:
    def row(name, text):
        return {"name": name, "before": "", "after": text}

    parts = [row("部位", f"{line['part_name']} {line['spray_color'] or ''}：{line['quantity']} 支".replace(" ：", "：")
                 + (f"（订单要 {line['needed']} 支）" if line["quantity"] != line["needed"] else "")) for line in after["lines"]]
    return [row("产品", after["product"]), *parts, row("加工厂", after["lines"][0]["factory"]), row("工艺", after["craft"]),
            row("计划发出", after["planned_dispatch_date"]), row("预计回货", after["expected_return_date"]),
            *([row("没选的部位", "、".join(after["left_out"]) + "。建好后不能再加，要取消重建")] if after["left_out"] else [])]


# ── 单价：只给页面 ──


def check_prices(parameters: dict, prices: list[dict]) -> list[dict]:
    """每个部位都要有，不能多也不能少。金额大小照现有规则，由重新预览去查。"""
    if sorted(row["id"] for row in prices) != sorted(line["component_identity"] for line in parameters["lines"]):
        raise ValidationError("每个部位都要填单价，请刷新后重填。")
    return [{"id": row["id"], "unit_price": str(row["unit_price"]), "price_unit": row["price_unit"]} for row in prices]


def price_lines(item) -> dict | None:
    """卡片上的单价和金额；算法和外发单页面是同一份。"""
    prices, lines, priced = {row["id"]: row for row in item.prices}, [], []
    for line in item.after.get("lines", []):
        price = prices.get(line["component_identity"], {})
        area = Decimal(line["unit_area_sqm"]) if line.get("unit_area_sqm") else None
        value = SimpleNamespace(quantity=line["quantity"], unit_area_sqm=area, price_unit=price.get("price_unit", PriceUnit.PIECE),
                                unit_price=Decimal(price["unit_price"]) if price else None)
        priced.append(value)
        lines.append({"id": line["component_identity"], "name": line["part_name"], "quantity": line["quantity"], "by_area": area is not None,
                      "price_unit": value.price_unit, "unit_price": line_price_data(value)["unit_price"], "amount": line_price_data(value)["planned_amount"]})
    return {"lines": lines, "total": planned_amount(priced)}

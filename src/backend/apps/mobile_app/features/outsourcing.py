"""外发：丝印、车缝。看得到哪些单、怎么算超期，都是外发列表那一套，这里只拼成手机要的样子。"""
from datetime import date, timedelta

from django.utils import timezone

from apps.access_control.module_policy import has_permission
from apps.access_control.resource_scopes import filter_crafts
from apps.outsourcing.tube_selectors import RETURN_PERMISSION
from apps.outsourcing.unified_selectors import unified_order_candidates, unified_order_rows, workshop_crafts
from apps.workshop_config.models import Craft

from ..todo import Row


CODES = ("SCREEN_PRINTING", "SEWING")
ROLES = frozenset({"OUTSOURCING", "MERCHANDISER"})


def sees_craft(request, code: str) -> bool:
    return workshop_crafts(request).filter(outsourcing_code=code).exists()


def way_in(request, code: str) -> str | None:
    """从哪条路看得到这道工艺的单：看得到外发单的是 ""；看不到、但归他收货的走仓库那条路，是 "warehouse"；都不行是 None。"""
    if sees_craft(request, code):
        return ""
    crafts = Craft.objects.filter(craft_type="EXTERNAL", status="ACTIVE", outsourcing_code=code)
    if has_permission(request, RETURN_PERMISSION) and filter_crafts(crafts, request, RETURN_PERMISSION, "pk").exists():
        return "warehouse"
    return None


def week_end(today: date) -> date:
    """这一周的周日。"""
    return today + timedelta(days=6 - today.weekday())


def _orders(request, codes, **dates):
    """没结束的单，按交期排。codes 里他一个都看不到时是 None。"""
    seen = [code for code in codes if sees_craft(request, code)]
    if not seen:
        return None
    return unified_order_candidates(request, {"open_only": True, "ordering": "delivery_date", "outsourcing_codes": seen, **dates})


def _overdue(request, codes=CODES):
    return _orders(request, codes, due_to=timezone.localdate() - timedelta(days=1))


def _due_this_week(request):
    today = timezone.localdate()
    return _orders(request, CODES, due_from=today, due_to=week_end(today))


def _count(orders) -> int | None:
    return None if orders is None else orders.count()


def _rows(request, orders, limit: int) -> list[Row]:
    return [] if orders is None else [order_row(row) for row in unified_order_rows(request, list(orders[:limit]), {})]


def overdue_count(request, codes=CODES) -> int | None:
    return _count(_overdue(request, codes))


def due_this_week_count(request) -> int | None:
    return _count(_due_this_week(request))


def overdue_rows(request, limit: int) -> list[Row]:
    return _rows(request, _overdue(request), limit)


def due_this_week_rows(request, limit: int) -> list[Row]:
    return _rows(request, _due_this_week(request), limit)


def _prints_cut_pieces(row: dict) -> bool:
    """是不是裁片丝印单。不能只看工艺：印在车缝好的部位上的单，工艺也是丝印，但按普通外发单办。"""
    return any("receivable_quantity" in amount for amount in row["plan_summary"]["quantity_totals"])


def _progress(row: dict) -> str:
    """还差多少。几种单位的合单没有总数，按各单位加起来算。"""
    amounts = row["plan_summary"]["quantity_totals"]

    def total(field):
        return sum(int(amount[field]) for amount in amounts)
    if _prints_cut_pieces(row):  # 丝印：发出去的还有多少没回
        if not total("dispatched_quantity"):
            return "还没发"
        missing = total("receivable_quantity")
    else:
        missing = max(total("bom_quantity") - total("received_quantity"), 0)
    return f"还差 {missing}" if missing else "已回齐"


def _name(row: dict) -> tuple[str, str]:
    """（产品名，浅色的字）。几款合成一张的不能写成只是其中一色：“月亮椅 4 色”“月亮椅 等 4 款”。"""
    count = row["product_count"]
    if count == 1:
        return row["current_product"]["product_name"], row["current_product"]["color_name"]
    names = [product["product_name"] for product in row["sewing_products"]]
    return names[0], f"{count} 色" if len(set(names)) == 1 else f"等 {count} 款"


def order_row(row: dict) -> Row:
    """外发列表的一行 → 待办里的一行。"""
    title, soft = _name(row)
    late = row["overdue_days"]
    # 超级管理员看裁片丝印单，列表给的是 TUBE；手机上还是要打开丝印单
    access = "CUT_PIECE_PRINTING" if _prints_cut_pieces(row) else row["detail_access"]
    return Row(
        title=title, soft=soft,
        tail=row["craft"]["name"] + _progress(row), number=row["production_task_number"], sub="、".join(row["line_factory_names"]),
        side=f"超 {late} 天" if late else f"{row['delivery_date']:%m-%d} 交", tone="danger" if late else "",
        target={"kind": "outsourcing_order", "id": row["id"], "access": access})

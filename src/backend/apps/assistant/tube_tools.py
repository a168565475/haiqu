"""建喷塑外发单的确认卡：核对部位、加工厂、数量、日期是不是他说的。工具里没有单价，单价由他在卡片上填。"""
import re

from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.assistant_api import orders
from apps.outsourcing.models import TubeOutsourcingOrder
from apps.outsourcing.tube_selectors import source_factories, source_product, visible_products

from .action_tools import Intent, can_any, check, offer
from .memory import plain
from .pages import GoToPage, Missing
from .spoken import knows_material, knows_task, said_dates, said_numbers
from .tool_queries import Found
from .tube_orders import PAGE, SOURCE, tube_parts

CREATE = Intent("tube-create", "建喷塑外发单", re.compile("喷|外发|发外|委外|外协|发.{0,20}(去|到|给|厂)|送.{0,20}(去|到|给|厂)"),
                re.compile("(不要|不用|先不|别|不能|暂不|还没)(再)?(发|送|外发|喷)"))
ALL = re.compile("全部|所有|全都|都发|整单|整张")
PAIRS = ("前后", "左右", "上下", "内外", "大小", "长短")  # “前后脚管”说的是前脚管和后脚管
EACH = "各|每[样种个]|分别|一样"


def can_create_tube(actor) -> bool:
    return can_any(actor, [CREATE])


def _product(actor, number: str):
    permission = orders.create_permission(actor)
    products = list(visible_products(actor, permission).filter(schedule__production_task__task_number=number)[:2])
    if not products:
        raise ValidationError(f"没有查到 {number} 能建喷塑外发单的产品：可能还没排产、排产里没有喷塑工艺，或本人看不到。")
    if len(products) > 1:
        raise GoToPage(f"{number} 有几个产品要喷塑，要在页面上分开填。", PAGE)
    return source_product(actor, products[0].pk, permission, source_kind=SOURCE)


def _factory(actor, craft, name: str) -> str:
    choices = {row.name: str(row.pk) for row in source_factories(actor, craft, orders.create_permission(actor))}
    if not name.strip():
        raise Missing("factory", f"还缺发去哪家加工厂，先问他。能做这道工艺的有：{'、'.join(choices)}")
    if not knows_material(actor.said, name) and not actor.said.picked(CREATE.action, "factory", name):
        raise Missing("factory", f"他没有说过加工厂“{name}”，先问他。")
    found = [choice for choice in choices if choice == name.strip()] or [choice for choice in choices if plain(name) in plain(choice)]
    if len(found) != 1:
        raise Missing("factory", f"加工厂“{name}”" + (f"对得上几家：{'、'.join(found)}，先问他是哪家。" if found else f"没有找到，或不做这道工艺。能选的有：{'、'.join(choices)}"),
                      f"加工厂“{name}”{'对得上几家' if found else '没有找到，或不做这道工艺'}。")
    return choices[found[0]]


def _pair_of(usable: list[dict], name: str) -> list[dict]:
    """合起来说的两个部位；这张单上两个都有，才拆。"""
    for pair in PAIRS:
        if together := re.fullmatch(f"{pair}的?(.+)", plain(name)):
            sides = [[row for row in usable if plain(row["name"]) == side + together[1]] for side in pair]
            return [rows[0] for rows in sides] if all(len(rows) == 1 for rows in sides) else []
    return []


def _as_pair(name: str) -> str:
    """前脚管、后脚管 → 前后脚管；不是成对的返回空。"""
    name = plain(name)
    return next((pair + name[1:] for pair in PAIRS if len(name) > 1 and name[0] in pair), "")


def _together(name: str) -> re.Pattern:
    """合起来说的写法：前后脚管、前后的脚管。"""
    whole = _as_pair(name)
    return re.compile(f"{whole[:2]}的?{re.escape(whole[2:])}")


def _only_together(said, name: str) -> bool:
    """只合起来说过。“前后脚管”里有“后脚管”三个字，不等于单独说了后脚管。"""
    texts = [plain(text) for text in said.words]
    return bool(_as_pair(name)) and any(_together(name).search(text) for text in texts) and not any(plain(name) in _together(name).sub("，", text) for text in texts)


def _said_in_pairs(said, usable: list[dict]) -> dict[str, bool]:
    """他合起来说到的部位 → 他有没有说每样各多少。"""
    found, texts = {}, [plain(text) for text in said.words]
    for name in (row["name"] for row in usable if _only_together(said, row["name"]) and _pair_of(usable, _as_pair(row["name"]))):
        together = _together(name)
        found[name] = any(re.search(f"{together.pattern}.{{0,6}}(?:{EACH})", text) for text in texts) or (not together.search(texts[-1]) and bool(re.search(EACH, texts[-1])))
    return found


def _lines(actor, parts: list[dict], wanted: list[dict], factory_id: str) -> list[dict]:
    usable = [row for row in parts if row["needed"] > 0 and not row["blockers"]]
    listed = "、".join(f"{row['name']}（订单要 {row['needed']} 支）" for row in usable)
    if not usable:
        raise ValidationError(f"这个产品没有能发喷塑的部位：{'；'.join(dict.fromkeys(text for row in parts for text in row['blockers'])) or 'BOM 里没有管材部位'}")
    if not wanted:
        if not ALL.search(plain(" ".join(actor.said.words[-2:]))):
            raise Missing("parts", f"还缺发哪些部位，先问他。有：{listed}")
        wanted = [{"name": row["name"]} for row in usable]
    paired = _said_in_pairs(actor.said, usable)
    wanted = [{**want, "name": name} for want in wanted for name in ([row["name"] for row in _pair_of(usable, want["name"])] or [want["name"]])]
    given = {want["name"].strip(): want for want in wanted}
    for name, want in given.items():  # 他合着说的两个，模型只给了一个：另一个照样补上
        if name in paired:
            wanted += [{**want, "name": row["name"]} for row in _pair_of(usable, _as_pair(name)) if row["name"] in paired and row["name"] not in given]
    lines = {}
    for want in wanted:
        name = want["name"].strip()
        if not (knows_material(actor.said, name) and not _only_together(actor.said, name) or name in paired or actor.said.picked(CREATE.action, "parts", name) or ALL.search(plain(" ".join(actor.said.words[-2:])))):
            raise ValidationError(f"他没有说过部位“{name}”，不要替他加。")
        found = [row for row in usable if row["name"] == name] or [row for row in usable if plain(name) in plain(row["name"])]
        if len(found) > 1:
            raise GoToPage(f"部位“{name}”对得上几个，要在页面上选。", PAGE)
        if not found:
            raise ValidationError(f"部位“{name}”没有找到。能发的有：{listed}")
        quantity = want.get("quantity")
        if quantity is not None and quantity not in said_numbers(actor.said.words):
            raise ValidationError(f"他没有说过 {quantity} 支。没说数量就不填，会按订单要的数量。")
        if quantity is not None and paired.get(name) is False:
            raise ValidationError(f"{'、'.join(paired)}是合起来说的，分不清是各 {quantity} 支，还是一共 {quantity} 支。先问他。")
        lines[found[0]["id"]] = {"component_identity": found[0]["id"], "factory_id": factory_id, "quantity": quantity or found[0]["needed"]}
    return list(lines.values())


def _dates(actor, args) -> dict[str, str]:
    labels = (("dispatch_date", "计划发出", "planned_dispatch_date"), ("return_date", "预计回货", "expected_return_date"))
    missing = [(field, label) for field, label, _ in labels if not args.get(field)]
    if missing:
        raise Missing(missing[0][0], f"还缺{'、'.join(label for _, label in missing)}的日期，一次问全。")
    known = {day.isoformat() for day in said_dates([*actor.said.words, actor.said.shown], timezone.localdate())}
    for field, label, _ in labels:
        if args[field] not in known and not actor.said.picked(CREATE.action, field, args[field]):
            raise Missing(field, f"他没有说过{label}是 {args[field]}，先问他。")
    return {target: args[field] for field, _, target in labels}


def create_tube_order(actor, args) -> Found:
    check(actor, CREATE)
    number = args.get("task_number", "").strip().upper()
    if not number:
        raise Missing("task_number", "还缺是哪张单，先问他。")
    if not knows_task(actor.said, number) and not actor.said.picked(CREATE.action, "task_number", number):
        raise Missing("task_number", f"他没有说过 {number}。请先告诉他是哪张单，等他确认。")
    product, craft = _product(actor, number)
    if TubeOutsourcingOrder.objects.filter(is_plan=True, product_line_id=product.product_line_id, craft=craft).exclude(status="CANCELLED").exists():
        raise GoToPage(f"{number} 的喷塑外发单已经建过了，不用再建。要登记发货或补料，", PAGE)
    factory_id = _factory(actor, craft, args.get("factory", ""))
    lines = _lines(actor, tube_parts(actor, product.pk), args.get("parts", []), factory_id)
    return offer(actor, CREATE, [(None, number)], {"task_number": number, "schedule_product_id": str(product.pk), **_dates(actor, args), "lines": lines})

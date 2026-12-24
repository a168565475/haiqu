"""帮着填表：把采购单、领料单页面要填的先备好，等本人核对后自己保存。这里只存草稿，不写任何业务数据。

模型只说哪张单、哪几种料；行由程序用这两个页面自己的取数和权限去找，打开页面时再找一遍，变了的不填。
单价、金额、供应商始终由本人填，草稿里没有地方放。
"""
import calendar
import re
from collections import Counter
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import ROUND_CEILING, ROUND_FLOOR, Decimal
from urllib.parse import urlencode
from uuid import UUID

from django.utils import timezone
from rest_framework.exceptions import PermissionDenied, ValidationError

from apps.access_control.module_policy import has_permission
from apps.boms.models import BomLine
from apps.core.api.permissions import BusinessActionPermission
from apps.material_issues.scopes import PLAN_WORKSHOP_NAMES, TASK_LABELS
from apps.material_issues.selectors import accessible_material_issues
from apps.procurement.models import PurchaseGroupLine, PurchaseOrder, PurchaseScope
from apps.procurement.services import purchase_task_blocker
from apps.procurement.tracking_selectors import coverage_rows
from apps.production_scheduling.selectors import schedule_items_for_category
from apps.production_tasks.dashboard import source_context
from apps.production_tasks.selectors import accessible_production_tasks

from .actor import read_only
from .grounding import normalize, without_references
from .memory import Said, plain
from .models import Draft, DraftForm
from .tool_queries import Found, _has_words, _words, category_words

KEEP = timedelta(minutes=30)
MAX_LINES = 200
SHOWN = 30
ADD = {DraftForm.PURCHASE: "procurement.add_purchaseorder", DraftForm.ISSUE: "material_issues.add_materialissue"}
DENIED = {DraftForm.PURCHASE: "本人没有新建采购单的权限。", DraftForm.ISSUE: "本人没有新建领料单的权限。"}
LEFT_TO_HIM = {DraftForm.PURCHASE: "供应商、单价", DraftForm.ISSUE: "领料人"}
BY_SETS = "车缝和装配按套数、按颜色领，要在页面弹出的选料窗口里选料、填套数。"


def can_prepare(actor) -> bool:
    return any(has_permission(actor, code) for code in ADD.values())


# ── 是不是他说的 ──

_WANTS = {DraftForm.PURCHASE: re.compile("采购|下单|买|订"), DraftForm.ISSUE: re.compile("领")}
_AGREES = re.compile("填|好|对|是|行|可以|嗯|要|没错|确认")
_AGREE_CHARS = 12
_PARTS = re.compile(r"[\s,，、/]+")
_DIGITS = {char: index for index, char in enumerate("零一二三四五六七八九")} | {"两": 2}
_UNITS = {"十": 10, "百": 100, "千": 1000}
_WEEK = "一二三四五六日"
_CN = "[零一二两三四五六七八九十百千万]"


def _asked(said: Said, form: str) -> bool:
    """这一问里他要填这张表；只答了“好、填吧”的，要接着上一次的回答或他前面的话。"""
    now, wants = plain(said.words[-1]), _WANTS[form]
    if wants.search(now):
        return True
    agrees = "填" in now or (len(now) <= _AGREE_CHARS and _AGREES.search(now))
    return bool(agrees and wants.search(" ".join((*said.words, said.shown))))


def _knows_task(said: Said, number: str) -> bool:
    digits = re.sub(r"^[A-Za-z]+", "", number)
    return (said.has(number) or (len(digits) >= 4 and said.has(digits)) or said.showed(number)
            or number in said.page.split())


def _knows_material(said: Said, text: str) -> bool:
    known = " ".join(said.meanings)
    return all(said.has(part) or said.showed(part) or plain(part) in plain(known) for part in _PARTS.split(text) if part)


def _chinese(word: str) -> int:
    total = part = digit = 0
    unit = 1
    for char in word:
        if char in _DIGITS:
            digit, unit = _DIGITS[char], 1 if char == "零" else unit
        elif char == "万":
            total, part, digit, unit = (total + part + digit) * 10000, 0, 0, 10000
        else:
            unit = _UNITS[char]
            part, digit = part + (digit or 1) * unit, 0
    return total + part + digit * (unit // 10 if unit > 10 else 1)  # “两百五”是 250


def said_numbers(texts) -> set[Decimal]:
    """他说过的数，单号和日期里的不算。"""
    found = set()
    for text in texts:
        text = without_references(text)
        for number, unit in re.findall(r"(\d+(?:\.\d+)?)\s*([百千万]?)", text):
            found.add(Decimal(number) * {**_UNITS, "万": 10000}.get(unit, 1))
        found |= {Decimal(_chinese(word)) for word in re.findall(rf"{_CN}{{1,12}}", text)}
    return found


def _day(year: int, month: int, day: int) -> date | None:
    try:
        return date(year, month, day)
    except ValueError:
        return None


def said_dates(texts, today: date) -> set[date]:
    """他说过的日子：几月几号、几号、明天、下周三、几天后、月底、年底。没写年月的取今天往后最近的。"""
    found = set()
    monday = today - timedelta(days=today.weekday())
    for text in map(normalize, texts):
        for year, month, day in re.findall(r"(?:(\d{4})\s*[-/.年]\s*)?(\d{1,2})\s*[-/月]\s*(\d{1,2})", text):
            value = _day(int(year or today.year), int(month), int(day))
            found.add(value if year or not value or value >= today else _day(today.year + 1, int(month), int(day)))
        for day in re.findall(r"(?<![\d月/-])(\d{1,2})\s*[号日]", text):
            months = ((today.year + (today.month + step - 1) // 12, (today.month + step - 1) % 12 + 1) for step in range(3))
            found.add(next((value for month in months if (value := _day(*month, int(day))) and value >= today), None))
        found |= {today + timedelta(days=days) for word, days in (("今天", 0), ("明天", 1), ("大后天", 3)) if word in text}
        if re.search("(?<!大)后天", text):
            found.add(today + timedelta(days=2))
        for later, name in re.findall(r"(下*)个?(?:周|星期|礼拜)([一二三四五六日天])", text):
            value = monday + timedelta(days=7 * len(later) + _WEEK.index(name.replace("天", "日")))
            found.add(value if later or value >= today else value + timedelta(days=7))
        for days in re.findall(rf"(\d+|{_CN}+)\s*天(?:后|内|以内|之内|以后|之后)", text):
            count = int(days) if days.isdigit() else _chinese(days)
            found.add(today + timedelta(days=count) if count <= 730 else None)
        if re.search("月底|月末", text):
            ahead = _day(today.year + today.month // 12, today.month % 12 + 1, 1) if "下" in text else today
            found.add(ahead.replace(day=calendar.monthrange(ahead.year, ahead.month)[1]))
        if "年底" in text:
            found.add(date(today.year, 12, 31))
    return found - {None}


# ── 页面上有哪些行 ──


@dataclass(frozen=True)
class Row:
    """页面上的一行。``ids`` 是它的几种编号：采购需求建立以后，行的编号会从 BOM 行换成需求行。"""

    key: str
    ids: frozenset[str]
    name: str
    specification: str
    words: tuple[str, ...]
    unit: str
    left: Decimal
    home: str = ""  # 在哪张采购需求里；空是还没建
    bom: str = ""
    free_quantity: bool = True  # 能不能改数量
    stock: Decimal = Decimal(0)
    pool: str = ""  # 几行用的是同一堆库存


@dataclass
class Sheet:
    """一张要填的表：能填的行、不能填的行和原因、页面地址。"""

    task_id: UUID
    task_number: str
    path: str = ""
    query: dict = field(default_factory=dict)
    rows: list[Row] = field(default_factory=list)
    blocked: list[tuple[Row, str]] = field(default_factory=list)
    note: str = ""


@contextmanager
def _as_page(actor, view_class, action: str, denied: str):
    """用页面自己的接口身份查，权限和范围都照它的来。"""
    with source_context(actor, view_class) as view:
        view.action = action
        if not BusinessActionPermission().has_permission(actor, view):
            raise PermissionDenied(denied)
        yield view


def _call(actor, view_class, action: str, denied: str, **params) -> dict:
    """直接用页面自己的查询接口，页面上有什么、这里就有什么。"""
    with _as_page(actor, view_class, action, denied) as view:
        actor.query_params = {key: str(value) for key, value in params.items()}
        try:
            return getattr(view, action)(actor).data["data"]
        finally:
            actor.query_params = {}


def _task(actor, **match):
    task = accessible_production_tasks(actor).filter(archived_at__isnull=True, **match).first()
    if task is None:
        raise ValidationError(f"没有查到生产任务{match.get('task_number', '')}，可能单号不对，或本人看不到。")
    return task


def _purchase_sheet(actor, args, **match) -> Sheet:
    from apps.procurement.api.group_views import PurchaseGroupViewSet
    from apps.procurement.api.views import PurchaseOrderViewSet

    denied = DENIED[DraftForm.PURCHASE]
    with _as_page(actor, PurchaseGroupViewSet, "batches", denied), _as_page(actor, PurchaseOrderViewSet, "source", denied):
        task = _task(actor, **match)
    problem = purchase_task_blocker(task)
    if problem:
        raise ValidationError(f"{task.task_number} {problem['message']}")
    options = _call(actor, PurchaseOrderViewSet, "source", denied, production_task_id=task.pk)["bom_options"]
    refused = {item["bom_id"]: "；".join(reason["message"] for reason in item["blockers"]) or "现在不能新建采购"
               for item in options if not item["can_create"]}
    found = coverage_rows(task_ids=[task.pk], purchase_scope=PurchaseScope.STANDARD)
    lines, sheet = {}, Sheet(task.pk, task.task_number)
    for line in PurchaseGroupLine.objects.filter(purchase_group_id__in={row["purchase_group_id"] for row in found} - {None}):
        ids = {str(line.pk), str(line.source_bom_line_id_snapshot)}
        ids |= {str(item.get("bom_line_id")) for item in line.source_snapshot.get("source_contributions", [])}
        for pk in (str(line.pk), str(line.source_bom_line_id_snapshot)):
            lines[str(line.purchase_group_id), pk] = (str(line.pk), frozenset(ids - {"None"}))
    boms = {str(pk): str(bom) for pk, bom in BomLine.objects.filter(
        pk__in={row["source_bom_line_id"] for row in found} - {None}).values_list("pk", "section__bom_id")}

    def make(item) -> Row:
        home, tail = item["purchase_group_id"] or "", item["row_key"].rsplit(":", 1)[-1]
        key, ids = lines.get((home, tail), (tail, frozenset([tail])))
        return Row(key, ids, item["material_name"], item["specification"] or "",
                   (item["material_name"], item["material"], item["raw_material"], item["specification"], item["product_name"],
                    category_words(item["material_category_key"])),
                   item["unit"] or "", Decimal(item["remaining_quantity"] or 0), home, "" if home else boms.get(tail, ""),
                   free_quantity=item["required_root_count"] is None)

    for item in found:
        row, home = make(item), item["purchase_group_id"]
        ready = {action["kind"] for action in item["actions"]} & {"create_batch", "create_group"}
        why = ("这张采购需求已经人工完成" if item["group_status"] == "人工完成需求" else "；".join(item["verification_notes"]) or "已经买足了" if not ready
               else refused.get(row.bom, "") if not home else "")
        if why:
            sheet.blocked.append((row, why))
        else:
            sheet.rows.append(row)
    sheet.blocked += [(make(item), "包材要到“包材采购”里填") for item in coverage_rows(task_ids=[task.pk], purchase_scope=PurchaseScope.PACKAGING)]
    return sheet


def _main_home(rows: list[Row]) -> str:
    """一次只能开一张采购需求的页面，行最多的那张先填。"""
    return Counter(row.home for row in rows).most_common(1)[0][0]


def _purchase_path(sheet: Sheet, rows: list[Row]) -> str:
    if rows[0].home:
        return f"/purchase-groups/{rows[0].home}/batches/new"
    boms = {row.bom for row in rows}
    sheet.query = {"production_task_id": str(sheet.task_id), **({"bom_id": boms.pop()} if len(boms) == 1 else {})}
    return "/purchase-orders/new"


def _issue_sheet(actor, args, **match) -> Sheet:
    from apps.material_issues.api.views import MaterialIssueViewSet
    from apps.production_scheduling.api.views import ProductionScheduleItemViewSet

    denied = DENIED[DraftForm.ISSUE]
    with _as_page(actor, MaterialIssueViewSet, "create", denied):
        pass
    with _as_page(actor, MaterialIssueViewSet, "options", denied):
        task = _task(actor, **match)
    plans = {}
    with _as_page(actor, ProductionScheduleItemViewSet, "list", "本人看不到作业计划，不能从计划领料。"):
        for category in PLAN_WORKSHOP_NAMES:
            rows = [row for row in schedule_items_for_category(actor, category).filter(schedule__production_task_id=task.pk)
                    if row.schedule.production_task.status in {"READY", "IN_PRODUCTION"}]
            if rows:
                plans[category] = rows
    if not plans:
        raise ValidationError(f"{task.task_number} 没有可以领料的作业计划：还没排产、已经结束，或本人看不到这个车间。")
    wanted = args.get("workshop") or (next(iter(plans)) if len(plans) == 1 else "")
    names = "、".join(TASK_LABELS[category] for category in plans)
    if not wanted:
        raise ValidationError(f"{task.task_number} 有{names}的作业计划，请先问清楚领哪一道的料。")
    if wanted not in plans:
        raise ValidationError(f"{task.task_number} 没有{TASK_LABELS[wanted]}的作业计划，只有{names}。")

    options = _call(actor, MaterialIssueViewSet, "options", denied, include_task_id=task.pk)
    workshop = next((row["id"] for row in options["workshops"] if row["name"] == PLAN_WORKSHOP_NAMES[wanted]), None)
    if workshop is None or all(row["id"] != str(task.pk) for row in options["production_tasks"]):
        raise ValidationError(f"{task.task_number} 现在不能领料，或本人不能给{PLAN_WORKSHOP_NAMES[wanted]}领料。")
    sheet = Sheet(task.pk, task.task_number, "/workshop/material-issues/new",
                  {"production_task_id": str(task.pk), "plan_category": wanted})
    members = plans[wanted]
    if wanted == "METAL" and len(members) == 1:  # 和作业计划上的“生产领料”一致：金工单款按款领，其余按整张任务领
        sheet.query |= {"product_line_id": str(members[0].product_line_id), "schedule_product_id": str(members[0].pk)}
        scope = {"plan_category": wanted, "product_line_id": members[0].product_line_id}
    else:
        sheet.query["issue_scope"] = f"TASK_{wanted}"
        scope = {"issue_scope": f"TASK_{wanted}"}
    if wanted in {"SEWING", "ASSEMBLY"}:
        sheet.note = BY_SETS
        return sheet
    data = _call(actor, MaterialIssueViewSet, "requirements", denied, production_task_id=task.pk, workshop_id=workshop, **scope)
    for item in data["items"]:
        snapshot = item.get("conversion_snapshot") or {}
        pipe = snapshot.get("kind") == "PIPE"
        cuts = Decimal(snapshot.get("pieces_per_bar") or 0) if pipe else Decimal(1)
        if item["line_type"] != "RAW" or cuts <= 0:
            continue
        # 金工领管材填整根数，其余按原单位填。
        roots = wanted == "METAL" and pipe
        rounding = Decimal(1) if roots else Decimal("0.0001")
        remaining = Decimal(item.get("product_order_remaining") or item["order_remaining"]) / cuts
        row = Row(item["requirement_id"], frozenset([item["requirement_id"]]), snapshot.get("part_name") or item["material_name"],
                  item["specification"] or "", (item["material_name"], snapshot.get("part_name"), *item.get("part_names", ()), item["specification"], item["color"],
                                                   category_words(item["section_code"])),
                  "根" if roots else item["unit"], remaining.quantize(rounding, ROUND_CEILING),
                  stock=(Decimal(item["max_issue_quantity"]) / cuts).quantize(rounding, ROUND_FLOOR),
                  pool=(snapshot.get("public_identity") or {}).get("identity_key") or f"{item['stock_item_id']}:{item['unit']}:{snapshot.get('raw_bar_length_m')}")
        if wanted == "METAL" and not pipe:
            sheet.blocked.append((row, "金工领料单只领管材"))
        elif row.left <= 0:
            sheet.blocked.append((row, "已经领够了"))
        elif row.stock <= 0:
            sheet.blocked.append((row, "没有可领的库存"))
        else:
            sheet.rows.append(row)
    return sheet


SHEETS = {DraftForm.PURCHASE: _purchase_sheet, DraftForm.ISSUE: _issue_sheet}


# ── 备好草稿 ──


def _text(value: Decimal) -> str:
    return f"{value.normalize():f}"


def _label(row: Row) -> str:
    return " ".join(filter(None, (row.name, row.specification)))


def _pick(said: Said, sheet: Sheet, items) -> tuple[list[tuple[Row, Decimal | None]], list[dict]]:
    """按他说的料名找行，返回（行，他说的数量）和找不到、不能填的。"""
    if not items:
        return [(row, None) for row in sheet.rows], []
    numbers, picked, missed = said_numbers(said.words), {}, []
    for item in items:
        words, asked = _words(item["material"]), item.get("quantity")
        rows = [row for row in sheet.rows if _has_words(words, *row.words)]
        missed += [{"material": _label(row), "why": why} for row, why in sheet.blocked if _has_words(words, *row.words)]
        if not rows and not any(_has_words(words, *row.words) for row, _ in sheet.blocked):
            missed.append({"material": item["material"], "why": "这张单上没有找到这种料"})
        amount = Decimal(str(asked)) if asked else None
        if len(rows) == 1 and amount == rows[0].left:
            amount = None  # 就是剩余量，页面本来就会带出来
        if amount is not None and rows:
            why = ("数量不是他说的" if amount not in numbers else f"“{item['material']}”有 {len(rows)} 行，分不清数量给哪一行" if len(rows) > 1
                   else "按根买的料，根数用页面上算好的" if not rows[0].free_quantity else "")
            if why:
                missed.append({"material": item["material"], "why": f"数量没有填：{why}"})
                amount = None
        for row in rows:
            picked.setdefault(row.key, (row, amount))
    return list(picked.values()), missed


def _amounts(form: str, picked) -> tuple[list[dict], list[dict]]:
    """领料要填数量：没说就是还没领的，几行用同一堆库存时合起来不能超过库存。采购没说数量就用页面自己带的剩余量。"""
    lines, skipped, pools = [], [], {}
    for row, asked in picked:
        amount = asked
        if form == DraftForm.ISSUE:
            free = pools.setdefault(row.pool, row.stock)
            amount = asked or min(row.left, free)
            why = ("同一种料的库存已经分给上面几行" if free <= 0 else f"要领 {_text(amount)} {row.unit}，可领的只有 {_text(free)} {row.unit}" if amount > free
                   else "要填整根数" if row.unit == "根" and amount % 1 else "")
            if why:
                skipped.append({"material": _label(row), "why": why})
                continue
            pools[row.pool] = free - amount
        lines.append({"key": row.key, "name": _label(row), "unit": row.unit, "left": _text(row.left),
                      "quantity": _text(amount) if amount else None})
    return lines, skipped


def _once(rows: list[dict]) -> list[dict]:
    return list({(row["material"], row["why"]): row for row in rows}.values())


def prepare(actor, args) -> Found:
    if actor.tester_id is not None:
        raise ValidationError("现在是管理员在用这位员工的身份测试，不能替他备草稿。")
    said, form = actor.said, args["form"]
    number = args["task_number"].strip().upper()
    if said is None or not _asked(said, form):
        raise ValidationError("他这一问没有要填这张表，不能替他填。")
    if not has_permission(actor, ADD[form]):
        raise PermissionDenied(DENIED[form])
    if not _knows_task(said, number):
        raise ValidationError(f"他没有说过 {number}。请先告诉他是哪张单，等他确认再填。")
    items = args.get("items") or []
    strange = [item["material"] for item in items if not _knows_material(said, item["material"])]
    if strange:
        raise ValidationError(f"“{'、'.join(strange)}”不是他说过的料名。请照抄他说的词，或先问清楚是哪种料。")
    today, due, notes = timezone.localdate(), args.get("due_date"), []
    if due and form == DraftForm.PURCHASE:
        day = _day(*map(int, due.split("-")))
        if day is None or day < today or day not in said_dates(said.words, today):
            due = None
            notes.append("交期没有填：日期已经过了，或不是他说的那天，请他自己选。")
    else:
        due = None
    with read_only():
        sheet = SHEETS[form](actor, args, task_number=number)
        picked, missed = _pick(said, sheet, [] if sheet.note else items)
    if sheet.note:
        notes.append(sheet.note)
    elif form == DraftForm.PURCHASE and picked:
        home = _main_home([row for row, _ in picked])
        missed += [{"material": _label(row), "why": "在另一张采购需求里，要另外填一次"} for row, _ in picked if row.home != home]
        picked = [(row, amount) for row, amount in picked if row.home == home]
        sheet.path = _purchase_path(sheet, [row for row, _ in picked])
    lines, skipped = _amounts(form, picked[:MAX_LINES])
    skipped = _once([*missed, *skipped])
    if not lines and not sheet.note:
        reasons = skipped or [{"material": _label(row), "why": why} for row, why in sheet.blocked]
        raise ValidationError("没有能填的：" + ("；".join(f"{row['material']}（{row['why']}）" for row in reasons[:10]) or "这张单没有要填的料"))
    draft = Draft.objects.create(
        employee=actor.employee, turn_id=actor.turn_id, form=form, task_number=sheet.task_number, expires_at=timezone.now() + KEEP,
        content={"task_id": str(sheet.task_id), "workshop": sheet.query.get("plan_category"),
                 "lines": [{**line, "delivery_date": due} for line in lines], "skipped": skipped[:MAX_LINES], "notes": notes})
    path = f"{sheet.path}?{urlencode({**sheet.query, 'assistant_draft': draft.pk})}"
    title = str(draft)
    shown = [{"material": line["name"], "unit": line["unit"], "delivery_date": due,
              "quantity": line["quantity"] or f"页面带出的剩余量 {line['left']}"} for line in lines]
    return Found({
        "page": title, "task_number": sheet.task_number, "saved": "没有保存，要他核对后自己点保存", "filled": len(lines), "rows": shown[:SHOWN],
        "not_filled": skipped[:SHOWN], "notes": notes, "he_fills": LEFT_TO_HIM[form],
        "first_step": "还没有建采购需求：产品已经替他选好，要他点“下一步”，再填明细" if form == DraftForm.PURCHASE and not picked[0][0].home else None,
    }, total=len(lines), truncated=len(lines) > SHOWN, action={"title": title, "path": path, "now": True})


# ── 页面来取 ──


def open_draft(actor, draft: Draft) -> dict:
    """按现在的权限和余量再找一遍。只给页面要填的几格，别的字段就算存了也不给。"""
    content, now = draft.content, timezone.now()
    result = {"id": str(draft.pk), "form": draft.form, "task_number": draft.task_number, "group_id": None, "bom_ids": [],
              "path": "", "lines": [], "skipped": content.get("skipped", []), "notes": content.get("notes", []), "problem": ""}
    if draft.expires_at <= now or not content:
        return {**result, "skipped": [], "notes": [], "problem": "这份草稿过了 30 分钟，没有填。要用请让智能体重新填一次。"}
    if draft.saved_numbers:
        return {**result, "skipped": [], "notes": [], "problem": f"这份草稿已经用过，保存成了 {'、'.join(draft.saved_numbers)}，没有再填一遍。"}
    try:
        sheet = SHEETS[draft.form](actor, {"workshop": content.get("workshop")}, pk=content["task_id"])
    except (PermissionDenied, ValidationError) as exc:
        return {**result, "problem": f"没有填：{_first(exc)}"}
    picked, gone = {}, []
    for line in content["lines"]:
        row = next((row for row in sheet.rows if line["key"] in row.ids), None)
        if row is None:
            why = next((why for row, why in sheet.blocked if line["key"] in row.ids), "这一行已经变了，或本人看不到")
            gone.append({"material": line["name"], "why": why})
        else:
            picked.setdefault(row.key, (row, line))  # 几款产品合建一张需求时，同一种料并成了一行
    picked = list(picked.values())
    if draft.form == DraftForm.PURCHASE and picked:
        home = _main_home([row for row, _ in picked])
        gone += [{"material": line["name"], "why": "在另一张采购需求里"} for row, line in picked if row.home != home]
        picked = [(row, line) for row, line in picked if row.home == home]
        rows = [row for row, _ in picked]
        sheet.path = _purchase_path(sheet, rows)
        result |= {"group_id": home or None, "bom_ids": sorted({row.bom for row in rows if row.bom})}
    lines, short = _amounts(draft.form, [(row, _amount_now(row, line)) for row, line in picked])
    due = {row.key: line["delivery_date"] for row, line in picked}
    today = timezone.localdate().isoformat()
    for line in lines:
        day = due[line["key"]]
        line["delivery_date"] = day if day and day >= today else None
    path = f"{sheet.path}?{urlencode({**sheet.query, 'assistant_draft': draft.pk})}" if sheet.path else ""
    return {**result, "path": path, "lines": [{key: line[key] for key in ("key", "name", "unit", "quantity", "delivery_date")} for line in lines],
            "skipped": _once([*result["skipped"], *gone, *short])}


def _amount_now(row: Row, line: dict) -> Decimal | None:
    """备好以后又有人领过、买过的，按现在还剩的填。"""
    amount = Decimal(line["quantity"]) if line["quantity"] else None
    return min(amount, row.left) if amount and row.left < Decimal(line["left"]) else amount


def _first(exc) -> str:
    detail = exc.detail
    while isinstance(detail, (dict, list)) and detail:
        detail = next(iter(detail.values())) if isinstance(detail, dict) else detail[0]
    return str(detail)


def mark_saved(actor, draft: Draft) -> list[str]:
    """页面保存成功后来报一声。单号由服务器自己查：这张任务上、他本人、备好草稿以后新建的。"""
    task_id = draft.content.get("task_id")
    if not task_id:
        return draft.saved_numbers
    match = {"production_task_id": task_id, "created_by_employee": actor.employee, "created_at__gte": draft.created_at}
    if draft.form == DraftForm.ISSUE:
        from apps.material_issues.api.views import MaterialIssueViewSet

        with source_context(actor, MaterialIssueViewSet):
            numbers = list(accessible_material_issues(actor).filter(**match).order_by("created_at").values_list("issue_number", flat=True))
    else:
        numbers = list(PurchaseOrder.objects.filter(**match, archived_at__isnull=True).order_by("created_at").values_list("order_number", flat=True))
    if numbers:
        draft.saved_numbers = numbers[:20]
        draft.save(update_fields=["saved_numbers", "updated_at"])
    return draft.saved_numbers


def draft_state(draft: Draft) -> str:
    return "SAVED" if draft.saved_numbers else "EXPIRED" if draft.expires_at <= timezone.now() else "OPEN"


def told_later(draft: Draft) -> str:
    """下一问告诉模型后来怎么样了。"""
    return {"SAVED": f"他已经保存：{'、'.join(draft.saved_numbers)}", "OPEN": "他还没有保存",
            "EXPIRED": "草稿过了 30 分钟，他没有从这里保存；要用得重新备一份"}[draft_state(draft)]

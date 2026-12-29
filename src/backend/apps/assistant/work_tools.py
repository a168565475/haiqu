"""厂长安排的工作：查，和拟四种确认卡（派工作、改安排、催办、验收）。

谁算厂长、能派给谁、能看哪些工作，都照现有规则（``workflow.factory_access``）。这里只核对是不是他说的，编号由程序查。
"""
import re
from dataclasses import replace
from datetime import date, datetime, time
from functools import partial

from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.workflow.factory_access import manager_work
from apps.workflow.factory_selectors import OPEN, list_work, search_assignees, work_state

from .action_tools import Intent, all_together, can_any, check, offer, one_each, point_out, said_reason
from .actions import WORK_STATUS
from .day_parts import DAY_END, said_clock
from .batch import Entry, Target, asks_which, check_one, check_together, names_number
from .memory import plain
from .pages import Missing, work_path
from .prompts import as_material
from .records import Record
from .reasons import only_the_order
from .spoken import knows_person, knows_task, made_of_his_words, said_dates, said_times
from .tool_queries import Found

NO_CRITERIA, NO_NOTE, APPROVED = "按安排做完并提交结果", "请尽快反馈进度。", "验收通过"
PRIORITY_WORDS = {"URGENT": re.compile("(?<!不)(?<!不着)(?<!不用)急"), "HIGH": re.compile("优先|重要"), "NORMAL": re.compile("不急|不着急|不用急|普通|正常")}
_FAILS = re.compile("(不|没|未|没有|不能|不给)(验收)?通过|不合格|不行|退回|退给|打回|重做|重来|重新(点|做|弄|查|核|盘|交|来|数)|返工|(?<!没)有问题|没(弄|做)(好|完|清楚|到位)|再(弄|点一|做一|查一|核一|盘一|数一)|不算完|不对|对不上|驳回|退(了|掉)(?!休)|不收(?!费|款|据|货)|重.{1,2}(了|好|完)?再?交")

_DOES = "(去|把|做|弄|查|盘|催|送|搬|装|补|核|点|数|跟|跑|买|理|办|拿|修|量|清|对|取|贴|打|洗|换)"
_DAY = "(今天|明天|后天|上午|下午|晚上|周[一二三四五六日]|[0-9]+号)"

ASSIGN = Intent("work-create", "派工作", re.compile(
    "给(?!我|你|您|咱).{1,8}?(记|添|加|排|来|下|弄)(上|多)?(个|件|项|点|一).{0,3}(活|事|任务|差事)|"  # “给吴示例记个活”
    "(让|叫|喊|找|通知|吩咐|安排)(?!我|你|您|咱).{1,12}?(问((清楚?|准|明白?)了?(?!了?(没|吗|么))|到|一?下|问|个)|打听|算(清|出|一下|算|好)|联系|确认|盯(着|紧|一下))|"  # “让王示例中午前问准了”
    f"安排|派|布置|交给|交代|分给|[找叫让喊]个?人|(让|叫|喊|找|请|麻烦|通知|吩咐).{{1,14}}{_DOES}|要.{{2,10}}去|(活|事|事情|任务).{{0,3}}给|{_DAY}(之?前)?(过)?去{_DOES}?"),
                re.compile("(不要|不用|先不|别|取消)(再)?(安排|派|让|叫)"), dated=True)
CHANGES = {
    "UPDATE": Intent("work-update", "改安排", re.compile(
        "改|延|推迟|推后|往后|往前|提前|提到|宽限|放宽|宽到|换|转给|交给|给.{1,8}(做|办|接)|接手|加急|优先|急|调|拖|(晚|早|多给|再给).{0,5}天"),
                     re.compile("(不要|不用|先不|别|不能)(改|延|推|换|转)"), dated=True),
    "REMIND": Intent("work-remind", "催办", re.compile("催|提醒|提个醒|追一|追着|抓紧|赶紧|快点|快一点|敦促|促一|说一声|盯紧|问问.{0,10}(弄|做|办)?到哪"),
                     re.compile("(不要|不用|先不|别)(再)?(催|提醒)")),
    "APPROVE": Intent("work-verify", "验收通过", re.compile("验收|通过|没问题|没有问题|合格|算.{0,4}(完成|做完|完了)|确认完成|都ok|认了|结了吧|给.{0,4}过了?$|^过(了|吧)?$", re.I),
                      re.compile(f"{_FAILS.pattern}|(等|待)(我|你|他|厂长)?验收|(要|让|叫)(我|你|他|厂长)验收|(没|未|没有)验收"), final=True),
    "RETURN": Intent("work-verify", "退回工作", _FAILS, dated=True, blames=True),
}


def can_assign(actor) -> bool:
    return can_any(actor, [ASSIGN])


def can_change_work(actor) -> bool:
    return can_any(actor, CHANGES.values())


# ── 查 ──


def factory_work(actor, args) -> Found:
    query = {"status": args.get("status", "OPEN")} if args.get("status") != "ALL" else {}
    if args.get("assignee"):
        people = [row for row in search_assignees(actor, args["assignee"].strip())["items"]]
        if len(people) != 1:
            return Found({"people": [_with_department(row) for row in people], "note": "这个名字对不上一个人，先问他是哪一位" if people else "没有查到这位员工"})
        query["assignee_id"] = people[0]["id"]
    if args.get("task_number"):
        query["task_number"] = args["task_number"].strip()
    page = list_work(actor, **query)
    rows = [{"number": item["number"], "title": as_material(item["title"]), "assignee": item["assignee"], "status": WORK_STATUS[item["status"]],
             "due_at": item["due_at"], "overdue": item["overdue"], "task_number": item["task_number"], "criteria": as_material(item["criteria"]),
             "result": as_material(item["result"]) if item["result"] else None, "blocker": as_material(item["blocker"]) if item["blocker"] else None,
             "assignee_available": item["assignee_available"]} for item in page["items"]]
    return Found({"work": rows}, total=page["count"], truncated=page["count"] > len(rows), links={item["number"]: work_path(item["id"]) for item in page["items"]},
                 records=tuple(Record("工作", work_path(item["id"]), what=item["title"]) for item in page["items"]))


# ── 核对是不是他说的 ──


def _with_department(row) -> str:
    return f"{row['name']}（{row['department'] or '没有部门'}）"


def _person(actor, action: str, name: str, department: str) -> str:
    name = name.strip()
    if not name:
        raise Missing("assignee", "还缺派给谁，先问他。")
    if picked := actor.said.picked(action, "assignee", name):
        return picked.value  # 能不能派给他，拟卡和执行时现有代码会再查
    if not knows_person(actor.said, name):
        raise Missing("assignee", f"他没有说过“{name}”。请先告诉他是哪位，等他确认。")
    found = search_assignees(actor, name)["items"]
    rows = [row for row in found if row["name"] == name]
    if not rows:
        near = "、".join(map(_with_department, found[:5]))
        raise Missing("assignee", f"没有查到能派给的员工“{name}”，可能名字不全、没有 ERP 账号，或不归他管。" + (f"名字接近的有：{near}，先问他是哪位。" if near else ""),
                      f"“{name}”派不了：可能名字不全、没有 ERP 账号，或不归你管。")
    if len(rows) > 1 and department.strip() and knows_person(actor.said, department):
        rows = [row for row in rows if department.strip() in row["department"]]
    if len(rows) != 1:
        raise Missing("assignee", f"有几位同名：{'、'.join(_with_department(row) for row in found if row['name'] == name)}。先问他是哪个部门的。", f"有几位“{name}”，请选是哪个部门的。")
    return rows[0]["id"]


def _due(actor, action: str, day: str, at: str) -> tuple[str, str]:
    """（截止时间，按什么填的）。他说了几点照他的；只说了哪一段的，按 day_parts 里的表填，不听模型的。"""
    said, now, note = actor.said, timezone.localtime(), ""
    texts = [*said.words, said.shown]
    try:
        value, clock = date.fromisoformat(day), time.fromisoformat(at) if at else None
    except ValueError:
        raise ValidationError("日期写成 2026-12-31，时间写成 17:00。") from None
    if value not in said_dates(texts, now.date()) and not said.picked(action, "due_date", day):
        raise Missing("due_date", f"他没有说过 {day} 这一天。截止时间只用他说的，没说就先问。")
    if clock is None or clock not in said_times(texts):
        spoken = said_clock(said.words, value, now.date())
        if spoken is None and clock not in (None, DAY_END):
            raise ValidationError("他没说几点，due_time 不要填，会按当天 18:00。")
        if spoken and spoken.ask:
            raise ValidationError(spoken.ask)
        clock, words = (spoken.clock, spoken.words) if spoken else (DAY_END, "")
        note = f"他说的是“{words}”，截止时间按 {clock:%H:%M} 填的。回答里说一句，要改就说几点" if words else ""
    moment = timezone.make_aware(datetime.combine(value, clock))
    if moment <= now:
        raise Missing("due_date", f"{moment:%m-%d %H:%M} 已经过了，先问他改到什么时候。", f"{moment:%m-%d %H:%M} 已经过了。")
    return moment.isoformat(), note


def _noted(offered: Found, note: str) -> Found:
    return replace(offered, data={**offered.data, "due_note": note}) if note else offered


def _his_words(actor, text: str, what: str) -> str:
    text = " ".join(text.split())
    if not made_of_his_words(actor.said, text):
        raise ValidationError(f"{what}“{text[:40]}”里有他没说过的字。只能用他的原话拼，可以删字，不能加字。")
    return text


def _priority(actor, value: str) -> str:
    if not PRIORITY_WORDS[value].search(plain(" ".join([*actor.said.words[-2:], actor.said.shown]))):
        raise ValidationError("他没有说急不急，priority 不要填。")
    return value


def _overlap(title: str, words: str) -> int:
    title = plain(title)
    return sum(title[index:index + 2] in words for index in range(len(title) - 1))


def _named_work(rows, work, text: str) -> bool:
    """这句话点到这项工作了：说了编号，或者说了负责人，而且他手上只有这一项，或内容只有这一项最像。"""
    if names_number(text, work.task.task_number):
        return True
    who = work.task.assignee_employee.display_name
    if plain(who) not in plain(text):
        return False
    scores = {row.pk: _overlap(row.task.title, plain(text)) for row in rows if row.task.assignee_employee.display_name == who}
    return [pk for pk, score in scores.items() if score == max(scores.values())] == [work.pk]


def _named_numbers(actor, mine, *, submitted: bool) -> list[str]:
    """模型漏填了编号，可他这句话说了是谁的哪一件，而且只对得上那一件：就是它，不用再让他选。"""
    states = ("SUBMITTED",) if submitted else OPEN
    likely = [row for row in mine.exclude(task__status="COMPLETED") if work_state(row) in states]
    named = [row.task.task_number for row in likely if _named_work(likely, row, actor.said.words[-1])]
    if len(named) != 1:
        raise Missing("numbers", "还缺是哪一项工作，先问他。")
    return named


def _works(actor, key: str, intent: Intent, numbers: list[str], *, submitted: bool) -> list:
    said, mine = actor.said, manager_work(actor).select_related("task__assignee_employee")
    if not numbers:
        numbers = _named_numbers(actor, mine, submitted=submitted)
    chosen = all(said.picked(key, "numbers", number) for number in numbers)
    if len(numbers) == 1 and not chosen:
        work = _work(actor, numbers[0], submitted=submitted)
        check_one(said, _target(list(mine.exclude(task__status="COMPLETED")), work), [_entry(row) for row in mine])
        return [work]
    found = {work.task.task_number: work for work in mine.filter(task__task_number__in=numbers)}
    missing = [number for number in numbers if number not in found]
    if missing:
        raise ValidationError(f"没有查到他安排的工作 {'、'.join(missing)}。先用 factory_work 查出编号。")
    works = [found[number] for number in numbers]
    if chosen:
        return works
    states = ("SUBMITTED",) if submitted else OPEN
    likely = [row for row in mine.exclude(task__status="COMPLETED") if row in works or work_state(row) in states]
    with asks_which("numbers"):
        check_together(said, intent, [_target(likely, work) for work in works], [_entry(row) for row in mine],
                       names={row.task.assignee_employee.display_name for row in likely}, by_quote=actor.by_quote)
    return works


def _able(change: str, works: list) -> list:
    """先看办不办得了，再问缺什么。几项里有办得了的就往下走，办不了的写在卡上。"""
    states = {work.pk: work_state(work) for work in works}
    judging = change in ("APPROVE", "RETURN")
    if any((state == "SUBMITTED") if judging else (state in OPEN) for state in states.values()):
        return works
    if judging and any(state in OPEN for state in states.values()):
        raise ValidationError(f"还没交上来，现在是“{WORK_STATUS[next(state for state in states.values() if state in OPEN)]}”，负责人交了结果才能验收。")
    raise ValidationError("这项工作已经验收完成了，不能再动。" if "SUBMITTED" not in states.values() else f"这项工作已经交上来了，等着验收，不能再{CHANGES[change].verb}。")


def _entry(work) -> Entry:
    return Entry(work.task.task_number, work.task.title)


def _target(likely, work) -> Target:
    return Target(_entry(work), partial(_named_work, likely, work), work.task.assignee_employee.display_name)


def _work(actor, number: str, *, submitted: bool):
    """他说的是哪项：编号或标题刚给他看过、正开着它的页面，或者按他说的人名和内容只对得上这一项。"""
    said, rows = actor.said, manager_work(actor).select_related("task__assignee_employee")
    work = rows.filter(task__task_number=number.strip().upper()).first()
    if work is None:
        raise ValidationError(f"没有查到他安排的工作 {number}。先用 factory_work 查出编号。")
    task = work.task
    if (said.has(task.task_number) or said.showed(task.task_number) or said.showed(task.title) or task.task_number in said.page.split()
            or names_number(" ".join(said.listed), task.task_number)):
        return work
    states = ("SUBMITTED",) if submitted else OPEN
    likely = [row for row in rows.exclude(task__status="COMPLETED") if row.pk == work.pk or work_state(row) in states]
    named = [row for row in likely if said.has(row.task.assignee_employee.display_name)]
    words = plain(" ".join(said.words[-2:]))
    scores = {row.pk: _overlap(row.task.title, words) for row in (named or likely)}
    best = max(scores.values())
    if [pk for pk, score in scores.items() if score == best] == [work.pk] and (named or best):
        return work
    listed = "；".join(f"{row.task.task_number} {row.task.assignee_employee.display_name} {as_material(row.task.title)}" for row in (named or likely)[:8])
    raise Missing("numbers", f"不能确定他说的是哪一项，先列给他选：{listed}")


# ── 拟卡 ──


def assign_work(actor, args) -> Found:
    check(actor, ASSIGN)
    if not args.get("title", "").strip():
        raise Missing("title", "还缺要他做什么，先问他。")
    title = _his_words(actor, args["title"], "工作内容")
    parameters = {"title": title, "assignee_id": _person(actor, ASSIGN.action, args.get("assignee", ""), args.get("department", "")),
                  "criteria": _his_words(actor, args["criteria"], "验收标准") if args.get("criteria", "").strip() else NO_CRITERIA}
    if not args.get("due_date"):
        raise Missing("due_date", "还缺哪天要，先问他。")
    parameters["due_at"], note = _due(actor, ASSIGN.action, args["due_date"], args.get("due_time", ""))
    if args.get("priority"):
        parameters["priority"] = _priority(actor, args["priority"])
    number = args.get("task_number", "").strip().upper()
    if number:
        if not knows_task(actor.said, number):
            raise ValidationError(f"他没有说过 {number}，task_number 不要填。")
        parameters["task_number"] = number
    return _noted(offer(actor, ASSIGN, [(None, title)], parameters), note)


def _why_back(actor, args) -> str:
    """退回的原因要写给负责人看：整句都是“不收、叫谁哪天重做”的，等于没说。"""
    reason = said_reason(actor, args.get("words", ""), "words", CHANGES["RETURN"])
    titles = manager_work(actor).filter(task__task_number__in=args.get("numbers") or []).values_list("task__title", flat=True)
    if only_the_order(actor.said, reason, titles):
        point_out(actor, CHANGES["RETURN"])
        raise Missing("words", "还缺原因：他只说了要退回重做，没说哪里不对。先问他，不要替他编。")
    return reason


def change_work(actor, args) -> Found:
    change = args["change"]
    intent = CHANGES[change]
    check(actor, intent)
    key = f"work-{change.lower()}"
    works, reason = all_together(
        lambda: _able(change, _works(actor, key, intent, one_each(args.get("numbers", [])), submitted=change in ("APPROVE", "RETURN"))),
        lambda: _why_back(actor, args) if change == "RETURN" else said_reason(actor, args.get("words", ""), "words", intent) if change == "UPDATE" else "")
    if change == "RETURN" and len(works) > 1:
        raise ValidationError("退回一次只能一项，每项的原因要分开说。")
    words = args.get("words", "")
    due_at, note = _due(actor, key, args["due_date"], args.get("due_time", "")) if args.get("due_date") else ("", "")
    due = {"due_at": due_at} if due_at else {}
    if change == "UPDATE":
        parameters = {**due, "reason": reason}
        if args.get("assignee"):
            parameters["assignee_id"] = _person(actor, key, args["assignee"], args.get("department", ""))
        if args.get("priority"):
            parameters["priority"] = _priority(actor, args["priority"])
        if len(parameters) == 1:
            raise Missing("due_date", "还缺改什么：换谁、改到哪天，还是急不急。先问他。")
    elif change == "REMIND":
        parameters = {"note": _his_words(actor, words, "催什么") if words.strip() else NO_NOTE}
    elif change == "APPROVE":
        parameters = {"decision": "approve", "note": _his_words(actor, words, "意见") if words.strip() else APPROVED}
    else:
        if not due:
            raise Missing("due_date", "退回要有新的截止时间，先问他改到哪天。")
        parameters = {"decision": "return", "note": reason, **due}
    return _noted(offer(actor, intent, [(work.pk, work.task.title) for work in works], parameters), note)


def can_see_work(actor) -> bool:
    """跟着办事的开关走：四个里开了一个，才查得到安排的工作。"""
    return can_assign(actor) or can_change_work(actor)


ACTION_NAMES = tuple(dict.fromkeys(intent.action for intent in (ASSIGN, *CHANGES.values())))

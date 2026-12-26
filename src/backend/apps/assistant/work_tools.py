"""厂长安排的工作：查，和拟四种确认卡（派工作、改安排、催办、验收）。

谁算厂长、能派给谁、能看哪些工作，都照现有规则（``workflow.factory_access``）。这里只核对是不是他说的，编号由程序查。
"""
import re
from datetime import date, datetime, time
from functools import partial

from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.workflow.factory_access import manager_work
from apps.workflow.factory_selectors import OPEN, list_work, search_assignees, work_state

from .action_tools import Intent, can_any, check, offer, one_each, said_reason
from .actions import WORK_STATUS
from .batch import Entry, Target, check_one, check_together, names_number
from .memory import plain
from .pages import work_path
from .prompts import as_material
from .records import Record
from .spoken import knows_person, knows_task, made_of_his_words, said_dates, said_times
from .tool_queries import Found

DAY_END = time(18)  # 他没说几点时按这个，卡片上看得到
NO_CRITERIA, NO_NOTE, APPROVED = "按安排做完并提交结果", "请尽快反馈进度。", "验收通过"
PRIORITY_WORDS = {"URGENT": re.compile("(?<!不)(?<!不着)(?<!不用)急"), "HIGH": re.compile("优先|重要"), "NORMAL": re.compile("不急|不着急|不用急|普通|正常")}
_FAILS = re.compile("(不|没|未|没有|不能|不给)(验收)?通过|不合格|不行|退回|打回|重做|重新做|返工|(?<!没)有问题|没做好|没做完|没弄好|再弄|不算完")

ASSIGN = Intent("work-create", "派工作", re.compile("安排|派|让.{1,12}(去|把|做|弄|查|盘|催|送|搬|装|补|核)|叫.{1,12}(去|把|做|弄|查|盘|催|送|搬|装|补|核)|交给|布置"),
                re.compile("(不要|不用|先不|别|取消)(再)?(安排|派)"))
CHANGES = {
    "UPDATE": Intent("work-update", "改安排", re.compile("改|延|推迟|推后|提前|宽限|换|转给|交给|加急|优先|不急|调整"), re.compile("(不要|不用|先不|别|不能)(改|延|推|换|转)")),
    "REMIND": Intent("work-remind", "催办", re.compile("催|提醒"), re.compile("(不要|不用|先不|别)(再)?(催|提醒)")),
    "APPROVE": Intent("work-verify", "验收通过", re.compile("验收|通过|没问题|没有问题|合格|算完成|确认完成"),
                      re.compile(f"{_FAILS.pattern}|(等|待)(我|你|他|厂长)?验收|(要|让|叫)(我|你|他|厂长)验收|(没|未|没有)验收")),
    "RETURN": Intent("work-verify", "退回工作", _FAILS),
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


def _person(actor, name: str, department: str) -> str:
    name = name.strip()
    if not name:
        raise ValidationError("还缺派给谁，先问他。")
    if not knows_person(actor.said, name):
        raise ValidationError(f"他没有说过“{name}”。请先告诉他是哪位，等他确认。")
    found = search_assignees(actor, name)["items"]
    rows = [row for row in found if row["name"] == name]
    if not rows:
        near = "、".join(map(_with_department, found[:5]))
        raise ValidationError(f"没有查到能派给的员工“{name}”，可能名字不全、没有 ERP 账号，或不归他管。" + (f"名字接近的有：{near}，先问他是哪位。" if near else ""))
    if len(rows) > 1 and department.strip() and knows_person(actor.said, department):
        rows = [row for row in rows if department.strip() in row["department"]]
    if len(rows) != 1:
        raise ValidationError(f"有几位同名：{'、'.join(_with_department(row) for row in found if row['name'] == name)}。先问他是哪个部门的。")
    return rows[0]["id"]


def _due(actor, day: str, at: str) -> str:
    said, now = actor.said, timezone.localtime()
    texts = [*said.words, said.shown]
    try:
        value, clock = date.fromisoformat(day), time.fromisoformat(at) if at else DAY_END
    except ValueError:
        raise ValidationError("日期写成 2026-12-31，时间写成 17:00。") from None
    if value not in said_dates(texts, now.date()):
        raise ValidationError(f"他没有说过 {day} 这一天。截止时间只用他说的，没说就先问。")
    if clock != DAY_END and clock not in said_times(texts):
        raise ValidationError("他没说几点，due_time 不要填，会按当天 18:00。")
    moment = timezone.make_aware(datetime.combine(value, clock))
    if moment <= now:
        raise ValidationError(f"{moment:%m-%d %H:%M} 已经过了，先问他改到什么时候。")
    return moment.isoformat()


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


def _works(actor, intent: Intent, numbers: list[str], *, submitted: bool) -> list:
    said, mine = actor.said, manager_work(actor).select_related("task__assignee_employee")
    if len(numbers) == 1:
        work = _work(actor, numbers[0], submitted=submitted)
        check_one(said, _target(list(mine.exclude(task__status="COMPLETED")), work), [_entry(row) for row in mine])
        return [work]
    found = {work.task.task_number: work for work in mine.filter(task__task_number__in=numbers)}
    missing = [number for number in numbers if number not in found]
    if missing:
        raise ValidationError(f"没有查到他安排的工作 {'、'.join(missing)}。先用 factory_work 查出编号。")
    works = [found[number] for number in numbers]
    states = ("SUBMITTED",) if submitted else OPEN
    likely = [row for row in mine.exclude(task__status="COMPLETED") if row in works or work_state(row) in states]
    check_together(said, intent.wants, intent.unless, [_target(likely, work) for work in works], [_entry(row) for row in mine],
                   names={row.task.assignee_employee.display_name for row in likely})
    return works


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
    raise ValidationError(f"不能确定他说的是哪一项，先列给他选：{listed}")


# ── 拟卡 ──


def assign_work(actor, args) -> Found:
    check(actor, ASSIGN)
    title = _his_words(actor, args["title"], "工作内容")
    parameters = {"title": title, "assignee_id": _person(actor, args["assignee"], args.get("department", "")),
                  "criteria": _his_words(actor, args["criteria"], "验收标准") if args.get("criteria", "").strip() else NO_CRITERIA}
    if not args.get("due_date"):
        raise ValidationError("还缺哪天要，先问他。")
    parameters["due_at"] = _due(actor, args["due_date"], args.get("due_time", ""))
    if args.get("priority"):
        parameters["priority"] = _priority(actor, args["priority"])
    number = args.get("task_number", "").strip().upper()
    if number:
        if not knows_task(actor.said, number):
            raise ValidationError(f"他没有说过 {number}，task_number 不要填。")
        parameters["task_number"] = number
    return offer(actor, ASSIGN, [(None, title)], parameters)


def change_work(actor, args) -> Found:
    change = args["change"]
    intent = CHANGES[change]
    check(actor, intent)
    works = _works(actor, intent, one_each(args["numbers"]), submitted=change in ("APPROVE", "RETURN"))
    if change == "RETURN" and len(works) > 1:
        raise ValidationError("退回一次只能一项，每项的原因要分开说。")
    words = args.get("words", "")
    due = {"due_at": _due(actor, args["due_date"], args.get("due_time", ""))} if args.get("due_date") else {}
    if change == "UPDATE":
        parameters = {**due, "reason": said_reason(actor, words)}
        if args.get("assignee"):
            parameters["assignee_id"] = _person(actor, args["assignee"], args.get("department", ""))
        if args.get("priority"):
            parameters["priority"] = _priority(actor, args["priority"])
        if len(parameters) == 1:
            raise ValidationError("还缺改什么：换谁、改到哪天，还是急不急。先问他。")
    elif change == "REMIND":
        parameters = {"note": _his_words(actor, words, "催什么") if words.strip() else NO_NOTE}
    elif change == "APPROVE":
        parameters = {"decision": "approve", "note": _his_words(actor, words, "意见") if words.strip() else APPROVED}
    else:
        if not due:
            raise ValidationError("退回要有新的截止时间，先问他改到哪天。")
        parameters = {"decision": "return", "note": said_reason(actor, words), **due}
    return offer(actor, intent, [(work.pk, work.task.title) for work in works], parameters)


def can_see_work(actor) -> bool:
    """跟着办事的开关走：四个里开了一个，才查得到安排的工作。"""
    return can_assign(actor) or can_change_work(actor)


ACTION_NAMES = tuple(dict.fromkeys(intent.action for intent in (ASSIGN, *CHANGES.values())))

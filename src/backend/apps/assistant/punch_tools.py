"""核实打卡报工的卡：一张生产任务单、一天，一张卡，对应报工记录页上的“整单提交”。

谁报了多少由页面直接从接口取来放在卡上。能提交的只有整单：现有规则不许挑几行交，数量不对的让员工改了再核。交了就算进工资。
"""
import re
from collections import defaultdict
from datetime import date, timedelta

from django.utils import timezone
from rest_framework.exceptions import PermissionDenied, ValidationError

from apps.access_control.module_policy import has_permission
from apps.assistant_api.write_actions import perform
from apps.core.api.exceptions import Conflict

from .action_tools import Intent, can_any, check, offer
from .pages import Missing
from .spoken import as_day, knows_task, normalize
from .tool_queries import Found

ACTION = "punch-submit"
SUBMIT = Intent(ACTION, "核实打卡报工", re.compile("核一|核.{0,8}(报|数|产量)|核实|核对|核了|核掉|核完|核报工|审一|审核|交了|交上去|交一?下|(现在|这就|马上|可以)交(?!代)|提交|确认|整单交|过一?[下遍]|点头|签字|清掉|补上|补核|算进(去|工资)|算工[钱资]|报上去"),
                re.compile("(不要|不用|先不|先别|别|暂不)(急着)?(核|交|提|确认|报)|还没(核|交|提|确认|报)(?!.{0,8}(现在|这就|补|马上))|考勤|交了(没|吗|几)|核了(没|吗|几)"))
# 他说了有人的数不对：一张单只能整单交，要先让员工把数改了。“对不对、没有不对的、改好了”不算
WRONG = re.compile("(?<!对)(?<!没有)(?<!没)不对(?!劲)|数.{0,4}不准(?!备)|报错|有误|(?<!没有)(?<!没)(多报|少报|报多|报少|虚报)|对不上|(把|将).{1,8}(去掉|剔掉|拿掉|除掉)|改成对的")
PUT_RIGHT = re.compile("改(好|过来|过|完|对)了|(已经|都)改|(有没有|有无|是不是|看看?有?没?有?).{0,4}(不对|报错|多报|少报|报多|报少)|(要是|如果|万一|有).{0,3}(不对|报错|多报|少报|报多|报少)的?.{0,3}(再|就|会|我)")
WEEK = "一二三四五六日"
LOOK_BACK = 30  # 这一天没有的，看看最近多少天里哪天还有


def may_submit(actor) -> bool:
    from apps.workshop_reporting import punch_reports as punch

    return has_permission(actor, punch.ADD) and has_permission(actor, punch.VIEW)


def can_submit(actor) -> bool:
    return can_any(actor, [SUBMIT])


def _past_days(texts, today: date) -> set[date]:
    """他说的是哪天，只往以前算：今天、昨天、前天、周几、几月几号、几号。"""
    found = set()
    for text in map(normalize, texts):
        found |= {today - timedelta(days=days) for words, days in (("今天|今日|今早|今晚", 0), ("昨天|昨日|昨晚", 1), ("(?<!大)前天", 2), ("大前天", 3)) if re.search(words, text)}
        for month, day in re.findall(r"(\d{1,2})\s*[-/月]\s*(\d{1,2})", text):
            value = as_day(today.year, int(month), int(day))
            found.add(value if value and value <= today else as_day(today.year - 1, int(month), int(day)))
        for day in re.findall(r"(?<![\d月/-])(\d{1,2})\s*[号日]", text):
            found.add(next((value for back in range(62) if (value := today - timedelta(days=back)).day == int(day)), None))
        for last, name in re.findall(r"(上?)个?(?:周|星期|礼拜)([一二三四五六日天])", text):
            back = (today.weekday() - WEEK.index(name.replace("天", "日"))) % 7
            found.add(today - timedelta(days=today.weekday() + 7 - WEEK.index(name.replace("天", "日")) if last else back))
    return found - {None}


def pending(actor, day: date | None = None, number: str = "") -> dict[tuple[date, str], list]:
    """等着核实的，按（哪天，哪张单）放在一起。只有他看得到的车间。"""
    from apps.workshop_reporting import punch_reports as punch

    rows = punch.visible_pending(actor).filter(confirmed_at=None, work_date__gte=timezone.localdate() - timedelta(days=LOOK_BACK))
    if day:
        rows = rows.filter(work_date=day)
    if number:
        rows = rows.filter(**{punch.TASK_NUMBER: number})
    found = defaultdict(list)
    for row in punch.pending_details(rows):
        found[row.work_date, row.current_task_number].append(row)
    return dict(sorted(found.items(), key=lambda pair: (-pair[0][0].toordinal(), pair[0][1])))


def to_submit(actor) -> dict[tuple[date, str], list]:
    """里面他能提交的：看得到、提交不了的（别的车间的）不算他的事。"""
    from apps.workshop_reporting import punch_reports as punch

    allowed = punch.confirmable_workshops(actor)
    return {key: rows for key, rows in pending(actor).items() if allowed is None or all(row.scheme_line.scheme.workshop_id in allowed for row in rows)}


def day_name(day: date) -> str:
    return {0: "今天", 1: "昨天", 2: "前天"}.get((timezone.localdate() - day).days, f"{day:%m-%d}")


def note(rows: list) -> str:
    return f"{len({row.employee_id for row in rows})} 个人，{len(rows)} 条"


def _day(actor, args) -> date:
    today = timezone.localdate()
    if not args.get("date"):
        said = _past_days(actor.said.words[-1:], today)
        if said and today not in said:  # 他说了是哪天，模型漏了填：不能换成今天的
            if len(said) > 1:
                raise ValidationError("他说了几天的，一天一张卡，先问他核哪一天。")
            return said.pop()
        return today
    day = date.fromisoformat(args["date"])
    if day != today and day not in _past_days(actor.said.words, today) and not actor.said.picked(ACTION, "date", args["date"]):
        raise ValidationError(f"他没有说过 {day}。没说哪天就不填，按今天算。")
    return day


def submit_reports(actor, args) -> Found:
    if may_submit(actor) and WRONG.search(actor.said.words[-1]) and not PUT_RIGHT.search(actor.said.words[-1]):
        raise ValidationError("他说有人报的数不对。一张单只能整单提交，不能去掉谁的、只交一部分，所以这次不出卡。请他先让员工把数改了，改好再说一声就能交。")
    check(actor, SUBMIT)
    day, number = _day(actor, args), args.get("task_number", "").strip().upper()
    if number and not knows_task(actor.said, number) and not actor.said.picked(ACTION, "task_number", number):
        raise Missing("task_number", f"他没有说过 {number}。请先告诉他是哪张单，等他确认。")
    found = pending(actor, day, number)
    if not found:
        others = "；".join(f"{day_name(when)} {task}" for when, task in list(pending(actor, number=number))[:5])
        raise ValidationError(f"{day_name(day)}{f' {number} ' if number else ''}没有等着核实的打卡报工。" + (f"别的日子还有：{others}。" if others else ""))
    if len(found) > 1:
        raise Missing("task_number", f"{day_name(day)}有 {len(found)} 张单等着核实：{'、'.join(task for _, task in found)}。先问他核哪一张，一次一张。")
    ((_, number), rows), = found.items()
    _mine(actor, rows)
    return offer(actor, SUBMIT, [(rows[0].task_id, f"{number} {day:%m-%d}")], {"date": day.isoformat()})


def _mine(actor, rows: list) -> None:
    from apps.workshop_reporting import punch_reports as punch

    allowed = punch.confirmable_workshops(actor)
    others = sorted({row.scheme_line.scheme.workshop.name for row in rows if allowed is not None and row.scheme_line.scheme.workshop_id not in allowed})
    if others:
        raise PermissionDenied(f"这张单里有{'、'.join(others)}的报工，他不能提交，请这个车间的主任来核实。")


# ── 卡 ──


def run_punch(actor, name, target_id, form, key, credential) -> dict:
    from apps.workshop_reporting import punch_reports as punch

    credential.require_open(name)
    parameters = form["parameters"]
    day = date.fromisoformat(parameters["date"])
    rows = [row for (_, _), group in pending(actor, day).items() for row in group if row.task_id == target_id]
    if not rows:
        raise Conflict("这一天的已经核实过了，或者员工又改了，没有等着核实的。")
    _mine(actor, rows)
    summary = {"task_number": rows[0].current_task_number, "date": day.isoformat(), "rows": len(rows), "people": len({row.employee_id for row in rows})}
    if not parameters.get("decision"):
        return {"before": summary, "after": {}, "confirmation": ""}
    if parameters["seen"] != punch.group_etag(rows):
        raise Conflict("员工报的数刚有变化，请看过新的再提交。")
    wanted = {"date": parameters["date"], "row_ids": sorted(str(row.pk) for row in rows), "confirm_plan_completion": bool(parameters.get("finish"))}
    result = perform(actor, name, target_id, {**form, "parameters": wanted}, key, credential)
    if form["phase"] == "preview":
        return {**result, "before": summary}
    return {**result, "result": {**summary, "reports": len(result["result"]["reports"])}}


def punch_rows(before: dict, after: dict, parameters: dict) -> list[dict]:
    return [{"name": "哪天", "before": "", "after": before["date"]}, {"name": "等着核实", "before": "", "after": f"{before['people']} 个人，{before['rows']} 条"}]


def punch_path(pk, result: dict) -> str:
    return "/workshop/work-reports"


def punch_told(result: dict) -> str:
    return f"{result['rows']} 条都算进报工记录了。报错了，用「报工记录」里的改报工、删报工。"

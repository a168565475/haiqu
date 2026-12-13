"""按企微汇报周期归属日报。所有 userid 仅用于内存中的匹配和人数去重。"""
import hashlib
import json
from collections import defaultdict
from datetime import date, datetime, timedelta

from django.utils import timezone
from django.views.decorators.debug import sensitive_variables

from .client import WeComError
from .journal_client import SHANGHAI, invalid_source, period
from .journal_selectors import member_directory
from .journal_services import read_day


ONE_DAY = timedelta(days=1)
GROUPS = ("submitted", "missing", "late")


def fingerprint(value):
    raw = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def local_time(timestamp):
    return datetime.fromtimestamp(timestamp, SHANGHAI)


@sensitive_variables()
def template_period(client, day, template, today):
    # 相邻两期也要查。上一期补交单号不得再按今天的提交时间归入今天。
    start = max(day - ONE_DAY, date(1970, 1, 2))
    status = "no_cycle"
    try:
        periods = client.statistics(start, template["template_id"], through=min(day + ONE_DAY, today))
    except WeComError as exc:
        if exc.code != "JOURNAL_STAT_DENIED" or not template["allow_stat_denied"]:
            raise
        periods, status = [], "denied"
    owners = {}
    current = None
    for cycle in periods:
        owner = local_time(cycle["start"]).date()
        for record_id in cycle["reports"]:
            if owners.setdefault(record_id, owner) != owner:
                raise invalid_source()
        if owner == day:
            if current is not None and current != cycle:
                raise invalid_source()
            current = cycle
    if current is not None:
        status = "available"
        begin, end = current["start"], current["end"]
    else:
        # 无排班时仍可能有日报，只使用该模板已配置的周期，绝不推算应交名单。
        begin = period(day)["starttime"] + template["start_hour"] * 3600
        end = begin + 86400
    return {"template": template, "begin": begin, "end": end, "status": status,
            "cycle": current, "owners": owners, "periods": periods, "rows": []}


def belongs_to_day(group, day, row):
    owner = group["owners"].get(row["id"])
    if owner is not None:
        return owner == day
    stamp = row["submitted_at"]
    for cycle in group["periods"]:
        if cycle["start"] <= stamp < cycle["end"]:
            return local_time(cycle["start"]).date() == day
    return group["begin"] <= stamp < group["end"]


@sensitive_variables()
def collect_records(client, day, groups, today):
    # 按提交日一次取全所有模板，窗口跨零点再读次日。更晚补交的单号由统计补齐。
    rows = {}
    days = [day]
    if day < today and any(g["end"] > period(day)["endtime"] + 1 for g in groups.values()):
        days.append(day + ONE_DAY)
    for submitted_day in days:
        for row in read_day(client, submitted_day, include_user_ids=True):
            if row["template_id"] in groups:
                rows[row["id"]] = row
    for template_id, group in groups.items():
        cycle = group["cycle"]
        if cycle is None:
            continue
        for record_id, item in cycle["reports"].items():
            if record_id not in rows:
                rows[record_id] = client.detail(record_id)
            row = rows[record_id]
            if row["template_id"] != template_id or row["user_id"].lower() != item["user_id"].lower():
                raise invalid_source()
    for row in sorted(rows.values(), key=lambda r: (r["submitted_at"], r["id"])):
        group = groups[row["template_id"]]
        if belongs_to_day(group, day, row):
            group["rows"].append(row)


def group_people(group):
    people = {key: {} for key in GROUPS}
    if group["cycle"]:
        for key in GROUPS:
            people[key].update((uid.lower(), uid) for uid in group["cycle"][key])
    for row in group["rows"]:
        uid = row["user_id"]
        people["submitted"][uid.lower()] = uid
        people["missing"].pop(uid.lower(), None)
    return people


def summary(people, directory, complete):
    result = {}
    for key, members in people.items():
        names = sorted(directory.get(uid, (original, []))[0] for uid, original in members.items())
        if key == "submitted" or complete:
            result[key] = {"count": len(names), "names": names}
        else:
            result[key] = {"count": None, "names": None, "known_count": len(names), "known_names": names}
    return result


@sensitive_variables()
def present_record(row, group, directory, day):
    uid = row["user_id"]
    author, departments = directory.get(uid.lower(), (uid, []))
    submitted_at = local_time(row["submitted_at"])
    item = (group["cycle"] or {}).get("reports", {}).get(row["id"])
    return {"id": row["id"], "author": author, "departments": departments,
            "submitted_at": submitted_at.isoformat(), "template": row["template"],
            "fields": row["fields"], "content_hash": fingerprint(row["fields"]),
            "is_late": item["late"] if item else None, "is_makeup": submitted_at.date() > day}


@sensitive_variables()
def read_report_day(client, day, templates):
    today = timezone.localdate(timezone=SHANGHAI)
    groups = {t["template_id"]: template_period(client, day, t, today) for t in templates}
    collect_records(client, day, groups, today)
    all_people = defaultdict(dict)
    for group in groups.values():
        group["people"] = group_people(group)
        for key, people in group["people"].items():
            all_people[key].update(people)
    directory = member_directory(client.corp_id, [uid for members in all_people.values() for uid in members])
    results, warnings = [], []
    for group in groups.values():
        template = group["template"]
        available = group["status"] == "available"
        if not available:
            reason = "企微未开放统计权限" if group["status"] == "denied" else "企微未返回当天统计周期"
            warnings.append(f"{template['name']}：{reason}，未交及迟交人数未知。")
        results.append({
            "template_id": template["template_id"], "template_name": template["name"],
            "cycle_start": local_time(group["begin"]).isoformat(),
            "cycle_end": local_time(group["end"]).isoformat(), "statistics_status": group["status"],
            "summary": summary(group["people"], directory, available),
            "records": [present_record(row, group, directory, day) for row in group["rows"]],
        })
    return results, {"summary": summary(all_people, directory, not warnings), "warnings": warnings}

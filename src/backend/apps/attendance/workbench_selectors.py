"""新版考勤月表工作台查询与月度聚合（矩阵、异常统计、工资估算）。"""
from calendar import monthrange
from datetime import date, datetime
from decimal import Decimal, ROUND_HALF_UP

from django.utils import timezone

from apps.wecom.models import WeComBinding
from apps.wecom.selectors import get_config
from .models import (
    AttendanceDayOverride,
    AttendanceMonth,
    AttendanceSalaryAdjustment,
    AttendanceSchedule,
    AttendanceWorkbenchConfig,
)
from .selectors import _department_paths, _snapshot
from .source import BEIJING, month_dates

DEFAULT_BASE_SALARY = Decimal("3000.00")
DEFAULT_FULL_ATTENDANCE_BONUS = Decimal("100.00")

OVERRIDE_LABELS = {
    "NORMAL": "正常",
    "LEAVE": "请假",
    "HALF_LEAVE": "半天假",
    "OUTSIDE": "外勤",
    "EXEMPT": "免扣",
    "ABSENT": "缺勤",
}

EXCEPTION_LABELS = {
    1: "迟到",
    2: "早退",
    3: "缺卡",
    4: "旷工",
    5: "地点异常",
    6: "设备异常",
}


def get_workbench_config(corp_id):
    cfg = AttendanceWorkbenchConfig.objects.filter(corp_id=corp_id).first()
    if cfg is not None:
        return {
            "default_base_salary": float(cfg.default_base_salary),
            "default_full_attendance_bonus": float(cfg.default_full_attendance_bonus),
            "auto_sync_employees": cfg.auto_sync_employees,
            "nightly_push_enabled": cfg.nightly_push_enabled,
            "nightly_push_user_ids": list(cfg.nightly_push_user_ids or []),
        }
    return {
        "default_base_salary": float(DEFAULT_BASE_SALARY),
        "default_full_attendance_bonus": float(DEFAULT_FULL_ATTENDANCE_BONUS),
        "auto_sync_employees": True,
        "nightly_push_enabled": True,
        "nightly_push_user_ids": [],
    }


def _parse_hhmm(iso_str):
    if not iso_str:
        return ""
    try:
        dt = datetime.fromisoformat(iso_str)
        return dt.astimezone(BEIJING).strftime("%H:%M")
    except ValueError:
        return ""


def _hhmm_to_minutes(hhmm):
    if not hhmm or ":" not in hhmm:
        return None
    try:
        h, m = hhmm.split(":", 1)
        return int(h) * 60 + int(m)
    except (TypeError, ValueError):
        return None


def _extract_raw_pair(raw_rows):
    """从当日原始打卡流水中提取上班/下班时间及异常标记（过滤企微『未打卡』占位时间）。"""
    if not raw_rows:
        return "", False, "", False, [], False

    sorted_rows = sorted(raw_rows, key=lambda r: r.get("checkin_time") or "")
    punches = []
    in_row = None
    out_row = None
    has_missing_exc = False

    for row in sorted_rows:
        hhmm = _parse_hhmm(row.get("checkin_time"))
        ctype = row.get("checkin_type") or ""
        excs = row.get("exceptions") or []
        is_unpunched = any("未打卡" in e for e in excs)
        if is_unpunched:
            has_missing_exc = True
        display_time = "缺卡" if is_unpunched else hhmm
        punches.append({
            "time": display_time,
            "type": ctype,
            "exceptions": excs,
            "group_name": row.get("group_name") or "",
            "is_unpunched": is_unpunched,
        })
        if "上班" in ctype and in_row is None:
            in_row = (display_time, excs, is_unpunched)
        elif "下班" in ctype:
            out_row = (display_time, excs, is_unpunched)

    # 若企微未区分类型或仅单次外出打卡，则按时间先后兜底
    if in_row is None and out_row is None and punches:
        in_row = (punches[0]["time"], punches[0]["exceptions"], punches[0]["is_unpunched"])
        if len(punches) > 1:
            out_row = (punches[-1]["time"], punches[-1]["exceptions"], punches[-1]["is_unpunched"])
    elif in_row is None and len(punches) > 1:
        in_row = (punches[0]["time"], punches[0]["exceptions"], punches[0]["is_unpunched"])
    elif out_row is None and len(punches) > 1:
        out_row = (punches[-1]["time"], punches[-1]["exceptions"], punches[-1]["is_unpunched"])

    def _is_warn(excs, unpunched):
        return bool(unpunched or any(e and e != "正常" for e in (excs or [])))

    in_time = in_row[0] if in_row else ""
    in_warn = _is_warn(in_row[1], in_row[2]) if in_row else False
    out_time = out_row[0] if out_row else ""
    out_warn = _is_warn(out_row[1], out_row[2]) if out_row else False
    return in_time, in_warn, out_time, out_warn, punches, has_missing_exc


def _workdays_for_month(corp_id, month_str, first_day, days_in_month):
    """优先使用已配置的月度排班，否则按周一至周六为工作日（周日休）。"""
    sched = AttendanceSchedule.objects.filter(corp_id=corp_id, month=first_day).first()
    if sched and isinstance(sched.days, list) and sched.days:
        work_dates = set()
        rest_dates = set()
        for item in sched.days:
            d_str = item.get("date")
            kind = item.get("kind")
            if d_str:
                if kind == "WORK":
                    work_dates.add(d_str)
                elif kind == "REST":
                    rest_dates.add(d_str)
        if work_dates or rest_dates:
            return work_dates, rest_dates
    work_dates = set()
    rest_dates = set()
    y, m = int(month_str[:4]), int(month_str[5:7])
    for day in range(1, days_in_month + 1):
        d = date(y, m, day)
        if d.weekday() == 6:
            rest_dates.add(d.isoformat())
        else:
            work_dates.add(d.isoformat())
    return work_dates, rest_dates


def _has_leave_sp(daily_payload):
    for item in (daily_payload or {}).get("sp_items") or []:
        if item.get("type") == 1 and (item.get("count") or 0) > 0:
            return True, (item.get("name") or "请假"), (item.get("duration") or 0)
    return False, "", 0


def _has_trip_sp(daily_payload):
    for item in (daily_payload or {}).get("sp_items") or []:
        if item.get("type") == 3 and (item.get("count") or 0) > 0:
            return True, (item.get("name") or "外出")
    return False, ""


def _daily_exception_counts(daily_payload):
    counts = {1: 0, 2: 0, 3: 0, 4: 0, 5: 0, 6: 0}
    for item in (daily_payload or {}).get("exceptions") or []:
        t = item.get("type")
        c = item.get("count") or 0
        if t in counts:
            counts[t] += c
    return counts


def _calc_salary(
    *,
    work_dates,
    cells_by_date,
    base_salary,
    full_attendance_bonus,
    bonus,
    today,
    now_hour,
):
    required_days = len(work_dates) or 1
    base = Decimal(str(base_salary)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    full_bonus_cfg = Decimal(str(full_attendance_bonus)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    bonus_dec = Decimal(str(bonus)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    daily_rate = base / Decimal(required_days)

    absent_days = 0
    half_deduct_days = 0
    today_iso = today.isoformat()

    for d_iso in sorted(work_dates):
        if d_iso > today_iso:
            continue
        cell = cells_by_date.get(d_iso)
        override_status = (cell or {}).get("override_status") or ""
        if override_status in ("NORMAL", "OUTSIDE", "EXEMPT"):
            continue
        if override_status in ("LEAVE", "ABSENT"):
            absent_days += 1
            continue
        if override_status == "HALF_LEAVE":
            half_deduct_days += 1
            continue

        if cell is None or cell.get("is_empty"):
            if d_iso < today_iso or now_hour >= 20:
                absent_days += 1
            continue

        if cell.get("leave_kind") == "FULL":
            absent_days += 1
        elif cell.get("leave_kind") == "HALF":
            half_deduct_days += 1
        elif cell.get("absent_flag"):
            absent_days += 1
        elif cell.get("missing_punch"):
            half_deduct_days += 1

    deduct_days = Decimal(absent_days) + Decimal("0.5") * Decimal(half_deduct_days)
    deduct_amount = (daily_rate * deduct_days).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    earned_full_bonus = full_bonus_cfg if (absent_days == 0 and half_deduct_days == 0) else Decimal("0.00")
    final_salary = max(Decimal("0.00"), base + earned_full_bonus - deduct_amount + bonus_dec).quantize(
        Decimal("0.01"), rounding=ROUND_HALF_UP
    )
    return {
        "base_salary": float(base),
        "required_days": required_days,
        "daily_rate": float(daily_rate.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)),
        "absent_days": absent_days,
        "half_deduct_days": half_deduct_days,
        "deduct_days": float(deduct_days),
        "deduct_amount": float(deduct_amount),
        "full_attendance_bonus_config": float(full_bonus_cfg),
        "full_attendance_bonus": float(earned_full_bonus),
        "bonus": float(bonus_dec),
        "final_salary": float(final_salary),
    }


def build_matrix(month, *, department="", search="", only_abnormal=False, include_empty=False):
    first_day, last_day = month_dates(month)
    days_in_month = monthrange(first_day.year, first_day.month)[1]
    corp_id, run, members, bindings = _snapshot(month)
    wb_config = get_workbench_config(corp_id)
    work_dates, rest_dates = _workdays_for_month(corp_id, month, first_day, days_in_month)

    now = timezone.now().astimezone(BEIJING)
    today = now.date()

    # 拉取原始快照中的 raw / daily / monthly
    raw_by_user_date = {}
    daily_by_user_date = {}
    dept_by_user = {}
    name_by_user = {}
    all_departments = set()

    if run is not None:
        for rec in run.records.order_by("date", "step_index", "row_index"):
            uid = rec.user_id.lower()
            d_iso = rec.date.isoformat()
            payload = rec.payload or {}
            if payload.get("name"):
                name_by_user[uid] = payload["name"]
            if payload.get("department_name"):
                dept_by_user[uid] = payload["department_name"]
                all_departments.update(_department_paths(payload["department_name"]))
            if rec.kind == "raw":
                raw_by_user_date.setdefault((uid, d_iso), []).append(payload)
            elif rec.kind == "daily":
                daily_by_user_date[(uid, d_iso)] = payload

    # 人工修正与薪资调整
    overrides_by_user_date = {}
    for ov in AttendanceDayOverride.objects.filter(
        corp_id=corp_id, work_date__range=(first_day, last_day)
    ):
        overrides_by_user_date[(ov.user_id.lower(), ov.work_date.isoformat())] = ov

    salary_adj_by_user = {
        adj.user_id.lower(): adj
        for adj in AttendanceSalaryAdjustment.objects.filter(corp_id=corp_id, month=month)
    }

    # 汇总所有需要展示的 user_id（企微快照成员 + 有修正记录的成员）
    all_user_ids = set(members.keys())
    for uid, _ in overrides_by_user_date:
        all_user_ids.add(uid)

    # 补充未出现在快照中但在 WeComBinding 中存在的绑定信息
    missing_bindings = all_user_ids - set(bindings.keys())
    if missing_bindings:
        for b in WeComBinding.objects.filter(corp_id=corp_id).select_related("employee"):
            key = b.user_id.lower()
            if key in missing_bindings:
                bindings[key] = b

    search_cf = (search or "").strip().casefold()
    employees = []

    for uid in all_user_ids:
        member = members.get(uid)
        binding = bindings.get(uid)
        display_name = (
            (binding.employee.display_name if binding and binding.employee else "")
            or name_by_user.get(uid)
            or (member.name if member else "")
            or uid
        )
        dept_name = dept_by_user.get(uid, "")
        if not dept_name and binding:
            snapshot = binding.department_snapshot
            if isinstance(snapshot, list):
                snap_names = [item.get("name") for item in snapshot if isinstance(item, dict)]
            elif isinstance(snapshot, dict):
                snap_names = snapshot.get("names") or []
            else:
                snap_names = []
            dept_name = ";".join(str(n) for n in snap_names if n)
            all_departments.update(_department_paths(dept_name))

        if department and department not in _department_paths(dept_name):
            continue
        if search_cf and search_cf not in f"{display_name} {uid} {dept_name}".casefold():
            continue

        cells = {}
        attendance_days = 0
        total_hours = 0.0
        late_count = 0
        early_count = 0
        missing_count = 0
        abnormal_days = 0

        for day_num in range(1, days_in_month + 1):
            d_iso = f"{month}-{day_num:02d}"
            raw_rows = raw_by_user_date.get((uid, d_iso), [])
            daily_payload = daily_by_user_date.get((uid, d_iso))
            ov = overrides_by_user_date.get((uid, d_iso))

            in_time, in_warn, out_time, out_warn, punches, raw_missing = _extract_raw_pair(raw_rows)
            exc_counts = _daily_exception_counts(daily_payload)
            has_leave, leave_name, leave_sec = _has_leave_sp(daily_payload)
            has_trip, trip_name = _has_trip_sp(daily_payload)

            # 结合日报异常补充缺卡/迟到/早退标记
            if exc_counts[1] > 0:
                in_warn = True
            if exc_counts[2] > 0:
                out_warn = True

            is_workday = d_iso in work_dates
            is_past_or_closed = d_iso < today.isoformat() or (d_iso == today.isoformat() and now.hour >= 20)
            all_unpunched = bool(punches) and all(p["is_unpunched"] for p in punches)

            missing_punch = False
            absent_flag = False
            leave_kind = ""
            label = ""

            # 弹窗会回填原始打卡时间。仅补备注或工时仍按企微记录判断异常和扣款。
            in_changed = ov and ov.punch_in and ov.punch_in != in_time
            out_changed = ov and ov.punch_out and ov.punch_out != out_time
            if ov is not None and (ov.status_override or in_changed or out_changed):
                if in_changed:
                    in_time = ov.punch_in
                    in_warn = False
                if out_changed:
                    out_time = ov.punch_out
                    out_warn = False
                if ov.status_override:
                    label = OVERRIDE_LABELS.get(ov.status_override, ov.status_override)
                    if ov.status_override in ("NORMAL", "OUTSIDE", "EXEMPT"):
                        in_warn = False
                        out_warn = False
                    elif ov.status_override in ("LEAVE", "ABSENT"):
                        absent_flag = True
                    elif ov.status_override == "HALF_LEAVE":
                        leave_kind = "HALF"
            else:
                if has_leave:
                    label = leave_name[:4]
                    leave_kind = "HALF" if (0 < leave_sec <= 4 * 3600) else "FULL"
                    if all_unpunched:
                        in_time = out_time = ""
                elif has_trip:
                    label = trip_name[:4]
                elif exc_counts[4] > 0 or (all_unpunched and (daily_payload is None or (daily_payload.get("checkin_count") or 0) == 0)):
                    absent_flag = True
                    label = "旷工"
                    in_time = out_time = ""
                    in_warn = out_warn = False
                elif exc_counts[3] > 0 or raw_missing:
                    missing_punch = True
                    if not in_time:
                        in_time = "缺卡"
                        in_warn = True
                    if not out_time:
                        out_time = "缺卡"
                        out_warn = True
                elif is_workday and is_past_or_closed and (in_time or out_time):
                    if not in_time:
                        in_time = "缺卡"
                        in_warn = True
                        missing_punch = True
                    if not out_time:
                        out_time = "缺卡"
                        out_warn = True
                        missing_punch = True

            # 计算当日工时（旷工/全天未打卡不计工时）
            day_hours = 0.0
            if ov is not None and ov.work_hours is not None:
                day_hours = float(ov.work_hours)
            elif not absent_flag and leave_kind != "FULL":
                if daily_payload and daily_payload.get("regular_work_sec"):
                    day_hours = round(daily_payload["regular_work_sec"] / 3600.0, 2)
                else:
                    m_in = _hhmm_to_minutes(in_time)
                    m_out = _hhmm_to_minutes(out_time)
                    if m_in is not None and m_out is not None and m_out > m_in:
                        day_hours = round((m_out - m_in) / 60.0, 2)

            is_empty = not (in_time or out_time or label or punches)
            is_abnormal = False
            if ov is not None and ov.status_override in ("NORMAL", "OUTSIDE", "EXEMPT"):
                is_abnormal = False
            elif ov is not None and ov.status_override in ("ABSENT", "LEAVE", "HALF_LEAVE"):
                is_abnormal = ov.status_override == "ABSENT"
            else:
                is_abnormal = bool(in_warn or out_warn or missing_punch or absent_flag)

            if not is_empty:
                # 统计出勤天数
                if ov is not None and ov.status_override in ("NORMAL", "OUTSIDE", "EXEMPT"):
                    attendance_days += 1
                elif ov is not None and ov.status_override == "HALF_LEAVE":
                    attendance_days += 0.5
                elif not absent_flag and leave_kind != "FULL":
                    if leave_kind == "HALF":
                        attendance_days += 0.5
                    elif in_time or out_time or (daily_payload and (daily_payload.get("checkin_count") or 0) > 0):
                        attendance_days += 1

                total_hours = round(total_hours + day_hours, 2)
                if not (ov is not None and ov.status_override in ("NORMAL", "OUTSIDE", "EXEMPT")):
                    late_count += exc_counts[1]
                    early_count += exc_counts[2]
                    if missing_punch:
                        missing_count += max(1, exc_counts[3])
                if is_abnormal:
                    abnormal_days += 1

            # 空白日也保留可查看的备注，但不把备注当作出勤凭据。
            if not is_empty or ov is not None:
                cells[d_iso] = {
                    "date": d_iso,
                    "in_time": in_time,
                    "in_warn": in_warn,
                    "out_time": out_time,
                    "out_warn": out_warn,
                    "label": label,
                    "hours": day_hours,
                    "is_abnormal": is_abnormal,
                    "is_empty": is_empty,
                    "has_override": ov is not None,
                    "override_status": ov.status_override if ov else "",
                    "missing_punch": missing_punch,
                    "absent_flag": absent_flag,
                    "leave_kind": leave_kind,
                    "override": (
                        {
                            "punch_in": ov.punch_in,
                            "punch_out": ov.punch_out,
                            "work_hours": float(ov.work_hours) if ov.work_hours is not None else None,
                            "status_override": ov.status_override,
                            "remark": ov.remark,
                        }
                        if ov is not None
                        else None
                    ),
                    "raw_punches": punches,
                    "daily_summary": (
                        {
                            "checkin_count": daily_payload.get("checkin_count"),
                            "group_name": daily_payload.get("group_name") or "",
                            "schedule_name": daily_payload.get("schedule_name") or "",
                            "exceptions": [
                                f"{EXCEPTION_LABELS.get(e['type'], '异常')}×{e['count']}"
                                for e in (daily_payload.get("exceptions") or [])
                                if (e.get("count") or 0) > 0
                            ],
                            "sp_items": daily_payload.get("sp_items") or [],
                            "ot_info": daily_payload.get("ot_info"),
                        }
                        if daily_payload
                        else None
                    ),
                }

        adj = salary_adj_by_user.get(uid)
        base_sal = adj.base_salary if adj else wb_config["default_base_salary"]
        full_bon = adj.full_attendance_bonus if adj else wb_config["default_full_attendance_bonus"]
        bon = adj.bonus if adj else 0.0

        salary_info = _calc_salary(
            work_dates=work_dates,
            cells_by_date=cells,
            base_salary=base_sal,
            full_attendance_bonus=full_bon,
            bonus=bon,
            today=today,
            now_hour=now.hour,
        )

        if not include_empty and not cells and not search_cf:
            continue

        if only_abnormal and abnormal_days == 0 and salary_info["deduct_days"] == 0:
            continue

        employees.append({
            "user_id": uid,
            "name": display_name,
            "department_name": dept_name,
            "employee_id": str(binding.employee_id) if binding else None,
            "employee_code": binding.employee.employee_code if binding and binding.employee else None,
            "attendance_days": attendance_days,
            "total_hours": total_hours,
            "late_count": late_count,
            "early_count": early_count,
            "missing_count": missing_count,
            "abnormal_days": abnormal_days,
            "cells": cells,
            "salary": salary_info,
        })

    employees.sort(key=lambda item: (item["department_name"], item["name"], item["user_id"]))

    summary = {
        "employee_count": len(employees),
        "total_attendance_days": round(sum(e["attendance_days"] for e in employees), 1),
        "total_hours": round(sum(e["total_hours"] for e in employees), 1),
        "abnormal_employees": sum(1 for e in employees if e["abnormal_days"] > 0 or e["salary"]["deduct_days"] > 0),
        "total_salary": round(sum(e["salary"]["final_salary"] for e in employees), 2),
    }

    available_months = list(
        AttendanceMonth.objects.filter(corp_id=corp_id, active_run__isnull=False)
        .order_by("-month")
        .values_list("month", flat=True)
    )

    return {
        "month": month,
        "days_in_month": days_in_month,
        "work_dates": sorted(work_dates),
        "rest_dates": sorted(rest_dates),
        "has_data": bool(run) or bool(overrides_by_user_date),
        "last_synced_at": run.finished_at.isoformat() if (run and run.finished_at) else None,
        "available_months": available_months,
        "departments": sorted(all_departments),
        "summary": summary,
        "config": wb_config,
        "employees": employees,
    }

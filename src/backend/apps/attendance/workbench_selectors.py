"""新版考勤月表工作台查询与月度聚合（矩阵、异常统计、工资估算）。"""
from calendar import monthrange
from collections import defaultdict
from datetime import date, datetime
from decimal import Decimal, ROUND_HALF_UP

from django.db.models import Q
from django.utils import timezone
from pypinyin import lazy_pinyin

from apps.organizations.models import Employee, EmployeeOrganizationAssignment, EmployeeStatus
from apps.wecom.models import WeComBinding
from apps.wecom.selectors import get_config
from . import schedule as schedule_engine
from .models import (
    AttendanceDayOverride,
    AttendanceMonth,
    AttendanceRuleSchedule,
    AttendanceSalaryAdjustment,
    AttendanceWorkbenchConfig,
    EmployeePayrollProfile,
)
from .payroll_engine import (
    _extract_dept_tokens,
    calculate_attendance_deduction,
    format_department_name,
    get_deduction_rule,
    is_employee_in_factory,
    serialize_deduction_rule,
)
from .payroll_selectors import employee_department_tree
from .selectors import _department_paths, _snapshot
from .source import BEIJING, month_dates

DEFAULT_BASE_SALARY = Decimal("0.00")
DEFAULT_FULL_ATTENDANCE_BONUS = Decimal("100.00")

OVERRIDE_LABELS = {
    "NORMAL": "正常",
    "LEAVE": "请假",
    "HALF_LEAVE": "半天假",
    "OUTSIDE": "外勤",
    "EXEMPT": "免扣",
    "REST": "休",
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


def get_month_submission(corp_id, month):
    row = (
        AttendanceMonth.objects.select_related("submitted_by_employee")
        .filter(corp_id=corp_id, month=month)
        .first()
    )
    if row is None or row.submitted_at is None:
        return {
            "submitted": False,
            "submitted_at": None,
            "submitted_by_name": "",
            "remark": "",
        }
    return {
        "submitted": True,
        "submitted_at": row.submitted_at.isoformat(),
        "submitted_by_name": row.submitted_by_employee.display_name if row.submitted_by_employee else "",
        "remark": row.submission_remark or "",
    }


def get_workbench_config(corp_id):
    cfg = AttendanceWorkbenchConfig.objects.filter(corp_id=corp_id).first()
    origin = (get_config().erp_origin or "https://erp.cnhitree.com").rstrip("/")
    callback_url = f"{origin}/api/v1/attendance/wecom-contacts-callback/"
    if cfg is not None:
        return {
            "default_base_salary": float(cfg.default_base_salary),
            "default_full_attendance_bonus": float(cfg.default_full_attendance_bonus),
            "auto_sync_employees": cfg.auto_sync_employees,
            "nightly_push_enabled": cfg.nightly_push_enabled,
            "nightly_push_user_ids": list(cfg.nightly_push_user_ids or []),
            "sync_leave_to_wecom": cfg.sync_leave_to_wecom,
            "has_contacts_secret": bool(cfg.contacts_secret_ciphertext),
            "has_contacts_callback_token": bool(cfg.contacts_callback_token_ciphertext),
            "has_contacts_callback_aes_key": bool(cfg.contacts_callback_aes_key_ciphertext),
            "contacts_callback_url": callback_url,
        }
    return {
        "default_base_salary": float(DEFAULT_BASE_SALARY),
        "default_full_attendance_bonus": float(DEFAULT_FULL_ATTENDANCE_BONUS),
        "auto_sync_employees": True,
        "nightly_push_enabled": True,
        "nightly_push_user_ids": [],
        "sync_leave_to_wecom": True,
        "has_contacts_secret": False,
        "has_contacts_callback_token": False,
        "has_contacts_callback_aes_key": False,
        "contacts_callback_url": callback_url,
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
    """兜底默认排班：按周一至周六为工作日（周日休）；正式排班由 AttendanceRuleSchedule 按部门匹配。"""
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


def _wecom_rule_time_map(corp_id):
    """从本地缓存的企业微信规则中提取每个考勤组的上下班分钟数（如 行政班 -> (480, 1020)）。"""
    cfg = AttendanceWorkbenchConfig.objects.filter(corp_id=corp_id).first()
    result = {}
    if not cfg or not isinstance(cfg.cached_wecom_rules, list):
        return result
    for g in cfg.cached_wecom_rules:
        gname = (g.get("groupname") or "").strip()
        if not gname:
            continue
        for blk in g.get("checkindate") or []:
            times = blk.get("checkintime") or []
            if times and isinstance(times[0], dict):
                ws = times[0].get("work_sec")
                es = times[0].get("off_work_sec")
                if isinstance(ws, int) and isinstance(es, int) and es > ws:
                    result[gname] = (ws // 60, es // 60)
                    break
    return result


def _calc_salary(
    *,
    rule,
    work_dates,
    cells_by_date,
    base_salary,
    full_attendance_bonus,
    bonus,
    late_count,
    early_count,
    late_minutes=0,
    early_minutes=0,
    patch_count=0,
    today,
    now_hour,
):
    required_days = len(work_dates) or 1
    base = Decimal(str(base_salary)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    bonus_dec = Decimal(str(bonus)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

    absent_days = 0
    leave_days = 0
    half_leave_days = 0
    missing_punch_days = 0
    today_iso = today.isoformat()

    for d_iso in sorted(work_dates):
        if d_iso > today_iso:
            continue
        cell = cells_by_date.get(d_iso)
        override_status = (cell or {}).get("override_status") or ""
        if override_status in ("NORMAL", "OUTSIDE", "EXEMPT", "REST"):
            continue
        if override_status == "LEAVE":
            leave_days += 1
            continue
        if override_status == "ABSENT":
            absent_days += 1
            continue
        if override_status == "HALF_LEAVE":
            half_leave_days += 1
            continue

        if cell is None or cell.get("is_empty"):
            # 若企微当日未返回记录（如新员工尚未入职、或企微已设为休息日），不硬造旷工
            continue

        if cell.get("leave_kind") == "FULL":
            leave_days += 1
        elif cell.get("leave_kind") == "HALF":
            half_leave_days += 1
        elif cell.get("absent_flag"):
            absent_days += 1
        elif cell.get("missing_punch"):
            missing_punch_days += 1

    ded = calculate_attendance_deduction(
        rule=rule,
        base_salary=base,
        full_bonus_standard=full_attendance_bonus,
        required_workdays=required_days,
        absent_days=absent_days,
        leave_days=leave_days,
        half_leave_days=half_leave_days,
        missing_count=missing_punch_days,
        late_count=late_count,
        early_count=early_count,
        late_minutes=late_minutes,
        early_minutes=early_minutes,
        patch_count=patch_count,
    )
    deduct_amount = Decimal(str(ded["total_deduction"]))
    earned_full_bonus = Decimal(str(ded["full_bonus_earned"]))
    final_salary = max(Decimal("0.00"), base + earned_full_bonus - deduct_amount + bonus_dec).quantize(
        Decimal("0.01"), rounding=ROUND_HALF_UP
    )
    total_leave = leave_days + 0.5 * half_leave_days
    deduct_days = round(absent_days + total_leave + 0.5 * missing_punch_days, 2)
    return {
        "base_salary": float(base),
        "required_days": required_days,
        "daily_rate": ded["daily_rate"],
        "absent_days": absent_days,
        "leave_days": total_leave,
        "half_deduct_days": missing_punch_days,
        "deduct_days": deduct_days,
        "deduct_amount": float(deduct_amount),
        "deduction_detail": ded,
        "full_attendance_bonus_config": ded["full_bonus_standard"],
        "full_attendance_bonus": float(earned_full_bonus),
        "bonus": float(bonus_dec),
        "final_salary": float(final_salary),
    }


def _days_to_work_rest(days_list):
    work_dates, rest_dates = set(), set()
    for item in days_list or []:
        d_str = item.get("date")
        kind = item.get("kind")
        if d_str:
            if kind == "WORK":
                work_dates.add(d_str)
            elif kind == "REST":
                rest_dates.add(d_str)
    return work_dates, rest_dates


def _wecom_rule_schedule_map(corp_id, first_day):
    """将本地缓存的企业微信打卡规则转为 {规则名: (work_dates, rest_dates)}，供无手工排班时自动按个人企微规则匹配。"""
    cfg = AttendanceWorkbenchConfig.objects.filter(corp_id=corp_id).first()
    if not cfg or not isinstance(cfg.cached_wecom_rules, list) or not cfg.cached_wecom_rules:
        return {}
    opts = schedule_engine.rule_options(cfg.cached_wecom_rules, first_day, corp_id).get("rules") or []
    result = {}
    for r in opts:
        name = (r.get("name") or "").strip()
        days = r.get("days") or []
        if not name or not days:
            continue
        w, rest = _days_to_work_rest(days)
        if w or rest:
            result[name] = (w, rest)
    return result


def _match_employee_schedule(
    dept_name,
    clean_dept,
    rule_schedules,
    fallback_work,
    fallback_rest,
    *,
    wecom_group_name="",
    wecom_rule_schedules=None,
):
    """优先匹配 ERP 手工保存的部门排班规则；否则自动匹配该员工所属的企业微信打卡规则；最后走默认兜底。"""
    if rule_schedules:
        emp_tokens = _extract_dept_tokens(dept_name) | _extract_dept_tokens(clean_dept)
        default_rule = None
        for rs in rule_schedules:
            if rs.is_default and default_rule is None:
                default_rule = rs
            rs_depts = {str(x).strip() for x in (rs.departments or []) if str(x).strip()}
            if rs_depts and (emp_tokens & rs_depts):
                w, r = _days_to_work_rest(rs.days)
                if w or r:
                    return w, r, rs.name
        if default_rule is not None:
            w, r = _days_to_work_rest(default_rule.days)
            if w or r:
                return w, r, default_rule.name

    gname = (wecom_group_name or "").strip()
    if gname and wecom_rule_schedules and gname in wecom_rule_schedules:
        w, r = wecom_rule_schedules[gname]
        return w, r, gname

    return fallback_work, fallback_rest, gname


def _matrix_summary(employees):
    return {
        "employee_count": len(employees),
        "total_attendance_days": round(sum(e["attendance_days"] for e in employees), 1),
        "total_hours": round(sum(e["total_hours"] for e in employees), 1),
        "abnormal_employees": sum(1 for e in employees if e["abnormal_days"] > 0 or e["salary"]["deduct_days"] > 0),
        "total_salary": round(sum(e["salary"]["final_salary"] for e in employees), 2),
    }


def _current_assignments(employee_ids):
    now = timezone.now()
    return EmployeeOrganizationAssignment.objects.filter(
        employee_id__in=employee_ids, effective_from__lte=now, organization_unit__status="ACTIVE",
        organization_unit__archived_at__isnull=True,
    ).filter(Q(effective_to__isnull=True) | Q(effective_to__gt=now))


def directory_nodes(row, units):
    # 兼岗人员在同一上级只算一次。公司节点单列直属，不能汇总到公司。
    nodes = set()
    for unit_id in row["department_ids"]:
        unit = units.get(unit_id)
        while unit and unit["id"] not in nodes:
            nodes.add(unit["id"])
            # 财务、仓储这些挂在生产部下面的没有车间，不算进“未分配车间”
            if unit["unit_code"] == "DEPT_PRODUCTION" and (row["workshop_name"] or unit["id"] in row["department_ids"]):
                nodes.add("workshop:" + row["workshop_name"])
            unit = units.get(unit["parent_id"])
            if unit and unit["unit_code"] == "HAIQU":
                break
    return nodes or {"none"}


def build_directory_matrix(*, directory="all", **query):
    """仅月表和导出按当前 ERP 归属分组，原考勤部门仍用于历史显示、排班和计薪。"""
    matrix = build_matrix(**query)
    rows = matrix["employees"]
    employee_ids = [row["employee_id"] for row in rows if row["employee_id"]]
    workshops = {
        str(pk): name or "" for pk, name in Employee.objects.filter(pk__in=employee_ids).values_list("pk", "workshop__name")
    }
    assignments = _current_assignments(employee_ids)
    assigned_ids = set()
    by_employee = defaultdict(list)
    for employee_id, unit_id in assignments.values_list("employee_id", "organization_unit_id"):
        by_employee[str(employee_id)].append(str(unit_id))
        assigned_ids.add(unit_id)

    tree = employee_department_tree(assigned_ids)
    units = {unit["id"]: unit for unit in tree}
    groups = defaultdict(list)
    for row in rows:
        row["department_ids"] = by_employee[row["employee_id"]]
        row["workshop_name"] = workshops.get(row["employee_id"], "")
        for key in directory_nodes(row, units):
            groups[key].append(row)

    matrix["department_tree"] = tree
    matrix["directory_summaries"] = {key: _matrix_summary(group) for key, group in groups.items()}
    if directory != "all":
        matrix["employees"] = groups.get(directory, [])
        matrix["summary"] = _matrix_summary(matrix["employees"])
    # 月表和 Excel 共用此处的顺序，其他工资计算及推送仍使用原始矩阵。
    matrix["employees"].sort(key=lambda r: (
        r["pay_type"] == EmployeePayrollProfile.PayType.PIECE,
        not r["department_name"], lazy_pinyin(r["department_name"]),
        not r["workshop_name"], lazy_pinyin(r["workshop_name"]),
        lazy_pinyin(r["name"]), r["user_id"],
    ))
    return matrix


def build_matrix(month, *, department="", search="", only_abnormal=False, include_empty=False, factory_only=True):
    first_day, last_day = month_dates(month)
    days_in_month = monthrange(first_day.year, first_day.month)[1]
    corp_id, run, members, bindings = _snapshot(month)
    wb_config = get_workbench_config(corp_id)
    rule = get_deduction_rule(corp_id)
    wecom_rule_times = _wecom_rule_time_map(corp_id)
    wecom_rule_schedules = _wecom_rule_schedule_map(corp_id, first_day)
    work_dates, rest_dates = _workdays_for_month(corp_id, month, first_day, days_in_month)
    rule_schedules = list(AttendanceRuleSchedule.objects.filter(corp_id=corp_id, month=first_day))
    # 若配置了默认多规则排班，则表头休息日底色优先取默认规则
    for rs in rule_schedules:
        if rs.is_default:
            w, r = _days_to_work_rest(rs.days)
            if w or r:
                work_dates, rest_dates = w, r
            break

    now = timezone.now().astimezone(BEIJING)
    today = now.date()

    # 拉取原始快照中的 raw / daily / monthly
    raw_by_user_date = {}
    daily_by_user_date = {}
    dept_by_user = {}
    name_by_user = {}
    group_by_user = {}
    all_departments = set()

    if run is not None:
        for rec in (
            run.records.order_by("date", "step_index", "row_index")
            .values("kind", "user_id", "date", "payload")
        ):
            uid = rec["user_id"].lower()
            d_iso = rec["date"].isoformat()
            payload = rec["payload"] or {}
            if payload.get("name"):
                name_by_user[uid] = payload["name"]
            if payload.get("department_name"):
                dept_by_user[uid] = payload["department_name"]
            if rec["kind"] == "raw":
                raw_by_user_date.setdefault((uid, d_iso), []).append(payload)
            elif rec["kind"] == "daily":
                daily_by_user_date[(uid, d_iso)] = payload
                gname = (payload.get("group_name") or "").strip()
                if gname:
                    group_by_user[uid] = gname

    # 人工修正与薪资调整（预取每日凭证图片）
    overrides_by_user_date = {}
    for ov in AttendanceDayOverride.objects.filter(
        corp_id=corp_id, work_date__range=(first_day, last_day)
    ).prefetch_related("attachments__business_file"):
        overrides_by_user_date[(ov.user_id.lower(), ov.work_date.isoformat())] = ov

    salary_adj_by_user = {
        adj.user_id.lower(): adj
        for adj in AttendanceSalaryAdjustment.objects.filter(corp_id=corp_id, month=month)
    }

    # 员工工厂薪资档案（用于基础工资、全勤奖标准、单人工厂开关）
    bound_emp_ids = [b.employee_id for b in bindings.values() if b and b.employee_id]
    profiles_by_emp_id = {
        p.employee_id: p
        for p in EmployeePayrollProfile.objects.filter(employee_id__in=bound_emp_ids)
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
    directory_names = defaultdict(set)
    if search_cf:
        # 查询跟随侧栏的 ERP 归属。没有有效归属时保留按考勤来源部门查找的能力。
        assignments = _current_assignments([b.employee_id for b in bindings.values() if b])
        for emp_id, dept, workshop in assignments.values_list(
            "employee_id", "organization_unit__unit_name", "employee__workshop__name",
        ):
            directory_names[emp_id].add(dept)
            if workshop:
                directory_names[emp_id].add(workshop)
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

        profile = profiles_by_emp_id.get(binding.employee_id) if (binding and binding.employee_id) else None
        pay_type = profile.pay_type if profile is not None else EmployeePayrollProfile.PayType.HOURLY
        is_pure_piece = pay_type == EmployeePayrollProfile.PayType.PIECE
        bound_emp = binding.employee if binding else None
        emp_left_at = bound_emp.left_at if bound_emp else None
        emp_is_inactive = bool(
            bound_emp
            and (bound_emp.status != EmployeeStatus.ACTIVE or bound_emp.archived_at is not None)
        )
        # 已离职/停用员工：离职日期早于本月，或未填离职日期但已非在职，自动不进本月考勤与工资
        if emp_is_inactive:
            if emp_left_at is None or emp_left_at < first_day:
                continue
        elif emp_left_at is not None and emp_left_at < first_day:
            continue
        cutoff_iso = emp_left_at.isoformat() if (emp_left_at and emp_left_at <= last_day) else None

        in_factory = is_employee_in_factory(
            department_text=dept_name,
            profile=profile,
            rule=rule,
        )
        if factory_only and not in_factory:
            continue

        clean_dept = format_department_name(dept_name)
        if clean_dept:
            for seg in clean_dept.split("；"):
                if seg.strip():
                    all_departments.add(seg.strip())

        if department and department not in _department_paths(dept_name) and department not in clean_dept:
            continue
        if search_cf:
            names = directory_names.get(binding.employee_id) if binding else None
            search_dept = " ".join(names) if names else f"{clean_dept} {dept_name}"
            if search_cf not in f"{display_name} {uid} {search_dept}".casefold():
                continue

        emp_work_dates, _emp_rest_dates, schedule_rule_name = _match_employee_schedule(
            dept_name,
            clean_dept,
            rule_schedules,
            work_dates,
            rest_dates,
            wecom_group_name=group_by_user.get(uid, ""),
            wecom_rule_schedules=wecom_rule_schedules,
        )

        cells = {}
        attendance_days = 0
        total_hours = 0.0
        overtime_hours = 0.0
        late_count = 0
        early_count = 0
        late_minutes = 0
        early_minutes = 0
        patch_count = 0
        missing_count = 0
        abnormal_days = 0
        daily_fine_total = Decimal("0.00")
        daily_fines = []
        daily_advance_total = Decimal("0.00")
        daily_advances = []

        for day_num in range(1, days_in_month + 1):
            d_iso = f"{month}-{day_num:02d}"
            # 离职日期之后的日期自动截断，不再计入企微旷工或考勤扣款
            if cutoff_iso and d_iso > cutoff_iso:
                continue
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

            is_workday = d_iso in emp_work_dates
            is_past_or_closed = d_iso < today.isoformat() or (d_iso == today.isoformat() and now.hour >= 20)
            all_unpunched = bool(punches) and all(p["is_unpunched"] for p in punches)

            missing_punch = False
            hide_in_placeholder = hide_out_placeholder = False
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
                    if ov.status_override in ("NORMAL", "OUTSIDE", "EXEMPT", "REST"):
                        in_warn = False
                        out_warn = False
                        if ov.status_override == "REST" and all_unpunched:
                            in_time = out_time = ""
                    elif ov.status_override in ("LEAVE", "ABSENT"):
                        absent_flag = True
                    elif ov.status_override == "HALF_LEAVE":
                        leave_kind = "HALF"
            else:
                if has_leave or has_trip:
                    label = (leave_name if has_leave else trip_name)[:4]
                    if has_leave:
                        leave_kind = "HALF" if (0 < leave_sec <= 4 * 3600) else "FULL"
                    # 仅隐藏企微日报未认定为缺卡的占位提示，原始流水和出勤核算仍使用原值。
                    if exc_counts[3] == 0:
                        hide_in_placeholder = in_time == "缺卡"
                        hide_out_placeholder = out_time == "缺卡"
                        if hide_in_placeholder:
                            in_warn = exc_counts[1] > 0
                        if hide_out_placeholder:
                            out_warn = exc_counts[2] > 0
                elif is_pure_piece:
                    # 纯计件员工免打卡：不标「旷工」、不标「缺卡」、不计迟到早退红字
                    if all_unpunched:
                        in_time = out_time = ""
                    in_warn = out_warn = False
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

            # 提取企业微信当日加班时长（秒 -> 小时）
            day_overtime_hours = 0.0
            if not absent_flag and leave_kind != "FULL" and daily_payload:
                ot_info = daily_payload.get("ot_info") or {}
                ot_dur = ot_info.get("ot_duration") or 0
                if ot_dur > 0:
                    day_overtime_hours = round(ot_dur / 3600.0, 1)

            is_empty = not (in_time or out_time or label or punches)
            is_abnormal = False
            if ov is not None and ov.status_override in ("NORMAL", "OUTSIDE", "EXEMPT", "REST"):
                is_abnormal = False
            elif ov is not None and ov.status_override in ("ABSENT", "LEAVE", "HALF_LEAVE"):
                is_abnormal = ov.status_override == "ABSENT"
            else:
                is_abnormal = bool(in_warn or out_warn or missing_punch or absent_flag)

            if not is_empty:
                # 统计出勤天数
                if ov is not None and ov.status_override == "REST":
                    pass
                elif ov is not None and ov.status_override in ("NORMAL", "OUTSIDE", "EXEMPT"):
                    attendance_days += 1
                elif ov is not None and ov.status_override == "HALF_LEAVE":
                    attendance_days += 0.5
                elif not absent_flag and leave_kind != "FULL":
                    if leave_kind == "HALF":
                        attendance_days += 0.5
                    elif in_time or out_time or (daily_payload and (daily_payload.get("checkin_count") or 0) > 0):
                        attendance_days += 1

                total_hours = round(total_hours + day_hours, 2)
                overtime_hours = round(overtime_hours + day_overtime_hours, 1)
                # 统计补卡次数（企微审批补卡 sp_items type=2 或 ERP 手工补录了上下班时间）
                if daily_payload:
                    for sp in daily_payload.get("sp_items") or []:
                        if sp.get("type") == 2 and (sp.get("count") or 0) > 0:
                            patch_count += int(sp["count"])
                if in_changed or out_changed:
                    patch_count += 1

                if not is_pure_piece and not (ov is not None and ov.status_override in ("NORMAL", "OUTSIDE", "EXEMPT")):
                    # 严格以企业微信返回的迟到/早退异常为准，避免把请假/外勤/半天班误算成几百分迟到
                    gname = (daily_payload.get("group_name") or "").strip() if daily_payload else ""
                    sched_start_m, sched_end_m = wecom_rule_times.get(gname, (8 * 60, 17 * 60))
                    in_m = _hhmm_to_minutes(in_time)
                    out_m = _hhmm_to_minutes(out_time)

                    if exc_counts[1] > 0:
                        if in_m is not None and in_m > sched_start_m:
                            raw_late = in_m - sched_start_m
                            if raw_late > int(rule.late_grace_minutes or 0):
                                late_minutes += raw_late - int(rule.late_grace_minutes or 0)
                                late_count += exc_counts[1]
                        else:
                            late_count += exc_counts[1]

                    if exc_counts[2] > 0:
                        if out_m is not None and out_m < sched_end_m:
                            raw_early = sched_end_m - out_m
                            if raw_early > int(rule.early_grace_minutes or 0):
                                early_minutes += raw_early - int(rule.early_grace_minutes or 0)
                                early_count += exc_counts[2]
                        else:
                            early_count += exc_counts[2]

                    if missing_punch:
                        missing_count += max(1, exc_counts[3])
                if is_abnormal:
                    abnormal_days += 1

            # 空白日也保留可查看的备注/扣款/凭证，但不把备注当作出勤凭据。
            if not is_empty or ov is not None:
                exc_texts = (
                    [
                        f"{EXCEPTION_LABELS.get(e['type'], '异常')}×{e['count']}"
                        for e in (daily_payload.get("exceptions") or [])
                        if (e.get("count") or 0) > 0
                    ]
                    if daily_payload
                    else []
                )
                ov_attachments = []
                ov_fine_amount = 0.0
                ov_advance_amount = 0.0
                if ov is not None:
                    ov_fine_amount = float(ov.fine_amount or 0)
                    ov_advance_amount = float(ov.advance_amount or 0)
                    for att in ov.attachments.all():
                        bf = att.business_file
                        ov_attachments.append({
                            "id": str(att.pk),
                            "original_name": bf.original_name,
                            "size_bytes": bf.size_bytes,
                            "content_type": bf.content_type,
                            "caption": att.caption,
                            "preview_url": f"/api/v1/attendance/matrix/override/attachments/{att.pk}/preview/",
                            "created_at": att.created_at.isoformat() if att.created_at else None,
                        })
                    if ov.fine_amount and ov.fine_amount > 0:
                        daily_fine_total += ov.fine_amount
                        daily_fines.append({
                            "date": d_iso,
                            "amount": ov_fine_amount,
                            "reason": ov.fine_reason or ov.remark or "",
                            "attachment_count": len(ov_attachments),
                        })
                    if ov.advance_amount and ov.advance_amount > 0:
                        daily_advance_total += ov.advance_amount
                        daily_advances.append({
                            "date": d_iso,
                            "amount": ov_advance_amount,
                            "reason": ov.advance_reason or ov.remark or "",
                            "attachment_count": len(ov_attachments),
                        })
                cells[d_iso] = {
                    "date": d_iso,
                    "in_time": "" if hide_in_placeholder else in_time,
                    "in_warn": in_warn,
                    "out_time": "" if hide_out_placeholder else out_time,
                    "out_warn": out_warn,
                    "label": label,
                    "hours": day_hours,
                    "overtime_hours": day_overtime_hours,
                    "is_abnormal": is_abnormal,
                    "is_empty": is_empty,
                    "has_override": ov is not None,
                    "override_status": ov.status_override if ov else "",
                    "missing_punch": missing_punch,
                    "absent_flag": absent_flag,
                    "leave_kind": leave_kind,
                    "fine_amount": ov_fine_amount,
                    "advance_amount": ov_advance_amount,
                    "attachment_count": len(ov_attachments),
                    "override": (
                        {
                            "punch_in": ov.punch_in,
                            "punch_out": ov.punch_out,
                            "work_hours": float(ov.work_hours) if ov.work_hours is not None else None,
                            "status_override": ov.status_override,
                            "fine_amount": ov_fine_amount,
                            "fine_reason": ov.fine_reason,
                            "advance_amount": ov_advance_amount,
                            "advance_reason": ov.advance_reason,
                            "remark": ov.remark,
                            "attachments": ov_attachments,
                        }
                        if ov is not None
                        else None
                    ),
                    "raw_punches": [
                        {"time": p["time"], "type": p["type"], "exceptions": p["exceptions"]}
                        for p in punches
                    ],
                    "daily_summary": {"exceptions": exc_texts} if exc_texts else None,
                }

        adj = salary_adj_by_user.get(uid)
        has_profile_salary = profile is not None and (profile.base_salary > 0 or profile.pay_type == EmployeePayrollProfile.PayType.PIECE)
        salary_configured = bool(adj is not None or has_profile_salary)
        base_sal = (
            adj.base_salary
            if adj
            else (profile.base_salary if profile is not None else Decimal("0.00"))
        )
        full_bon = (
            adj.full_attendance_bonus
            if adj
            else (
                profile.full_attendance_bonus
                if (profile is not None and profile.full_attendance_bonus is not None)
                else float(rule.default_full_attendance_bonus)
            )
        )
        bon = adj.bonus if adj else 0.0

        effective_work_dates = (
            {d for d in emp_work_dates if d <= cutoff_iso} if cutoff_iso else emp_work_dates
        )
        # 月中离职的计时员工（未在当月手工调薪时）：按在职应出勤天数比例折算当月基础工资，且离职当月不享全勤奖
        prorated_for_leave = False
        full_month_base_sal = Decimal(str(base_sal or 0))
        effective_base_sal = full_month_base_sal
        effective_full_bon = full_bon
        if (
            cutoff_iso
            and not is_pure_piece
            and adj is None
            and full_month_base_sal > 0
            and len(emp_work_dates) > 0
            and len(effective_work_dates) < len(emp_work_dates)
        ):
            effective_base_sal = (
                full_month_base_sal * Decimal(len(effective_work_dates)) / Decimal(len(emp_work_dates))
            ).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            effective_full_bon = Decimal("0.00")
            prorated_for_leave = True

        salary_info = _calc_salary(
            rule=rule,
            work_dates=effective_work_dates,
            cells_by_date=cells,
            base_salary=effective_base_sal,
            full_attendance_bonus=effective_full_bon,
            bonus=bon,
            late_count=late_count,
            early_count=early_count,
            late_minutes=late_minutes,
            early_minutes=early_minutes,
            patch_count=patch_count,
            today=today,
            now_hour=now.hour,
        )
        salary_info["salary_configured"] = salary_configured
        salary_info["prorated_for_leave"] = prorated_for_leave
        if prorated_for_leave:
            salary_info["full_month_base_salary"] = float(full_month_base_sal)
            salary_info["full_month_workdays"] = len(emp_work_dates)
            salary_info["active_workdays"] = len(effective_work_dates)
            if isinstance(salary_info.get("deduction_detail"), dict):
                salary_info["deduction_detail"]["prorated_for_leave"] = True
                salary_info["deduction_detail"]["full_month_base_salary"] = float(full_month_base_sal)
                salary_info["deduction_detail"]["full_month_workdays"] = len(emp_work_dates)
                salary_info["deduction_detail"]["active_workdays"] = len(effective_work_dates)
        if is_pure_piece:
            salary_info["absent_days"] = 0
            salary_info["half_deduct_days"] = 0
            salary_info["deduct_days"] = 0.0
            salary_info["deduct_amount"] = 0.0
            if isinstance(salary_info.get("deduction_detail"), dict):
                salary_info["deduction_detail"].update(
                    late_deduction=0.0,
                    early_deduction=0.0,
                    missing_deduction=0.0,
                    absent_deduction=0.0,
                    leave_deduction=0.0,
                    total_deduction=0.0,
                )
        if not salary_configured:
            salary_info["full_attendance_bonus"] = 0.0
            salary_info["deduct_amount"] = 0.0
            salary_info["final_salary"] = 0.0
        else:
            salary_info["final_salary"] = round(
                max(0.0, salary_info["final_salary"] - float(daily_fine_total) - float(daily_advance_total)),
                2,
            )
        salary_info["daily_fine_total"] = float(daily_fine_total)
        salary_info["daily_fines"] = daily_fines
        salary_info["daily_advance_total"] = float(daily_advance_total)
        salary_info["daily_advances"] = daily_advances
        if isinstance(salary_info.get("deduction_detail"), dict):
            salary_info["deduction_detail"]["daily_fine_total"] = float(daily_fine_total)
            salary_info["deduction_detail"]["daily_fines"] = daily_fines
            salary_info["deduction_detail"]["daily_advance_total"] = float(daily_advance_total)
            salary_info["deduction_detail"]["daily_advances"] = daily_advances

        if not include_empty and not cells and not search_cf and not is_pure_piece:
            continue

        if only_abnormal and abnormal_days == 0 and salary_info["deduct_days"] == 0 and daily_fine_total <= 0 and daily_advance_total <= 0:
            continue

        employees.append({
            "user_id": uid,
            "name": display_name,
            "department_name": clean_dept,
            "schedule_rule_name": schedule_rule_name,
            "rest_dates": sorted(_emp_rest_dates),
            "employee_id": str(binding.employee_id) if binding else None,
            "employee_code": binding.employee.employee_code if binding and binding.employee else None,
            "left_at": emp_left_at.isoformat() if emp_left_at else None,
            "pay_type": pay_type,
            "social_security_personal": float(profile.social_security_personal) if profile is not None else 0.0,
            "daily_fine_total": float(daily_fine_total),
            "daily_fines": daily_fines,
            "daily_advance_total": float(daily_advance_total),
            "daily_advances": daily_advances,
            "attendance_days": attendance_days,
            "total_hours": total_hours,
            "overtime_hours": overtime_hours,
            "late_count": late_count,
            "early_count": early_count,
            "missing_count": missing_count,
            "abnormal_days": abnormal_days,
            "cells": cells,
            "salary": salary_info,
        })

    employees.sort(key=lambda item: (not item["department_name"], item["department_name"], item["name"], item["user_id"]))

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
        "submission": get_month_submission(corp_id, month),
        "available_months": available_months,
        "departments": sorted(all_departments),
        "summary": _matrix_summary(employees),
        "config": wb_config,
        "deduction_rule": serialize_deduction_rule(rule),
        "employees": employees,
    }

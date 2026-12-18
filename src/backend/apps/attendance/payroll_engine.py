"""工厂部门白名单判定与可配置考勤扣款计算引擎（考勤月表与工资管理共用）。"""
from decimal import Decimal, ROUND_HALF_UP

from .models import (
    AttendanceDeductionRule,
    DEFAULT_FACTORY_EXCLUDED_DEPTS,
    DEFAULT_FACTORY_INCLUDED_DEPTS,
)


def get_deduction_rule(corp_id):
    rule = AttendanceDeductionRule.objects.filter(corp_id=corp_id).first()
    if rule is not None:
        return rule
    return AttendanceDeductionRule(
        corp_id=corp_id,
        included_departments=list(DEFAULT_FACTORY_INCLUDED_DEPTS),
        excluded_departments=list(DEFAULT_FACTORY_EXCLUDED_DEPTS),
    )


def serialize_deduction_rule(rule):
    return {
        "included_departments": list(rule.included_departments or []),
        "excluded_departments": list(rule.excluded_departments or []),
        "workday_basis": rule.workday_basis,
        "default_full_attendance_bonus": float(rule.default_full_attendance_bonus),
        "late_mode": rule.late_mode,
        "late_grace_minutes": rule.late_grace_minutes,
        "late_per_minute_amount": float(rule.late_per_minute_amount),
        "late_free_times": rule.late_free_times,
        "late_amount": float(rule.late_amount),
        "early_mode": rule.early_mode,
        "early_grace_minutes": rule.early_grace_minutes,
        "early_per_minute_amount": float(rule.early_per_minute_amount),
        "early_free_times": rule.early_free_times,
        "early_amount": float(rule.early_amount),
        "missing_free_patches": rule.missing_free_patches,
        "missing_mode": rule.missing_mode,
        "missing_amount": float(rule.missing_amount),
        "absent_mode": rule.absent_mode,
        "absent_multiplier": float(rule.absent_multiplier),
        "absent_amount": float(rule.absent_amount),
        "leave_mode": rule.leave_mode,
        "monthly_free_rest_days": rule.monthly_free_rest_days,
        "leave_amount": float(rule.leave_amount),
        "full_bonus_disqualifiers": list(rule.full_bonus_disqualifiers or []),
        "full_bonus_max_late": rule.full_bonus_max_late,
        "full_bonus_max_early": rule.full_bonus_max_early,
    }


def _extract_dept_tokens(text):
    tokens = set()
    for part in (text or "").replace("；", ";").split(";"):
        p = part.strip()
        if not p:
            continue
        tokens.add(p)
        for seg in p.split("/"):
            s = seg.strip()
            if s:
                tokens.add(s)
    return tokens


COMPANY_PREFIXES = ("浙江嗨趣休闲用品/", "浙江嗨趣休闲用品", "嗨趣/", "ERP系统/")


def format_department_name(text):
    """去掉公司名称和重复路径前缀，只展示干净的部门名称。"""
    if not text:
        return ""
    cleaned_parts = []
    for raw_part in str(text).replace("；", ";").split(";"):
        part = raw_part.strip()
        if not part:
            continue
        # 逐层去掉开头的公司名或「ERP系统/」技术分组前缀
        changed = True
        while changed:
            changed = False
            for prefix in COMPANY_PREFIXES:
                if part.startswith(prefix):
                    part = part[len(prefix):].strip("/")
                    changed = True
        if part and part not in cleaned_parts:
            cleaned_parts.append(part)
    # 若同时存在「生产部/装配车间」和「生产部」，去掉冗余父级只保留更具体的路径
    deduped = [
        p for p in cleaned_parts
        if not any(other != p and (other.startswith(p + "/") or other.endswith("/" + p)) for other in cleaned_parts)
    ]
    return "；".join(deduped or cleaned_parts)


def is_department_in_factory(department_text, rule, extra_dept_names=None):
    tokens = _extract_dept_tokens(department_text)
    for name in extra_dept_names or []:
        tokens.update(_extract_dept_tokens(name))
    if not tokens:
        return False

    excluded = {str(x).strip() for x in (rule.excluded_departments or []) if str(x).strip()}
    included = {str(x).strip() for x in (rule.included_departments or []) if str(x).strip()}

    # 明确排除的部门（如超群业务部、业务部、中台、总经办、技术支持）优先剔除
    for ex in excluded:
        if ex in tokens:
            return False

    for inc in included:
        if inc in tokens:
            return True
    return False


def is_employee_in_factory(*, department_text="", profile=None, extra_dept_names=None, rule=None):
    if profile is not None and profile.is_factory_payroll is not None:
        return bool(profile.is_factory_payroll)
    return is_department_in_factory(department_text, rule, extra_dept_names=extra_dept_names)


def calculate_attendance_deduction(
    *,
    rule,
    base_salary,
    full_bonus_standard,
    required_workdays,
    absent_days,
    leave_days,
    half_leave_days,
    missing_count,
    late_count,
    early_count,
    late_minutes=0,
    early_minutes=0,
    patch_count=0,
):
    base = Decimal(str(base_salary or 0)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    full_std = Decimal(str(full_bonus_standard if full_bonus_standard is not None else rule.default_full_attendance_bonus)).quantize(
        Decimal("0.01"), rounding=ROUND_HALF_UP
    )

    if rule.workday_basis == "FIXED_26":
        basis_days = Decimal("26")
    elif rule.workday_basis == "FIXED_21_75":
        basis_days = Decimal("21.75")
    else:
        basis_days = Decimal(str(max(1, int(required_workdays or 1))))

    daily_rate = (base / basis_days) if basis_days > 0 else Decimal("0.00")

    # 1. 迟到扣款（支持按分钟：5分钟内不算迟到，超出1元/分钟）
    late_n = max(0, int(late_count or 0))
    late_min = max(0, int(late_minutes or 0))
    if rule.late_mode == "PER_MINUTE":
        late_ded = Decimal(rule.late_per_minute_amount) * late_min
    elif rule.late_mode == "FIXED":
        late_ded = Decimal(rule.late_amount) * late_n
    elif rule.late_mode == "FREE_THEN_FIXED":
        billable = max(0, late_n - int(rule.late_free_times or 0))
        late_ded = Decimal(rule.late_amount) * billable
    else:
        late_ded = Decimal("0.00")

    # 2. 早退扣款（支持按分钟：1元/分钟）
    early_n = max(0, int(early_count or 0))
    early_min = max(0, int(early_minutes or 0))
    if rule.early_mode == "PER_MINUTE":
        early_ded = Decimal(rule.early_per_minute_amount) * early_min
    elif rule.early_mode == "FIXED":
        early_ded = Decimal(rule.early_amount) * early_n
    elif rule.early_mode == "FREE_THEN_FIXED":
        billable = max(0, early_n - int(rule.early_free_times or 0))
        early_ded = Decimal(rule.early_amount) * billable
    else:
        early_ded = Decimal("0.00")

    # 3. 缺卡扣款（每月允许免费补卡 missing_free_patches 次，默认 3 次；超出或未补才扣）
    miss_n = max(0, int(missing_count or 0))
    patch_n = max(0, int(patch_count or 0))
    free_patches = max(0, int(rule.missing_free_patches or 0))
    over_patches = max(0, patch_n - free_patches)
    billable_missing = miss_n + over_patches
    if rule.missing_mode == "HALF_DAY":
        missing_ded = daily_rate * Decimal("0.5") * billable_missing
    elif rule.missing_mode == "FIXED":
        missing_ded = Decimal(rule.missing_amount) * billable_missing
    else:
        missing_ded = Decimal("0.00")

    # 4. 旷工扣款（默认 3 倍日薪：旷工 1 天扣 3 天工资）
    abs_d = Decimal(str(absent_days or 0))
    if rule.absent_mode == "DAILY_RATE":
        absent_ded = daily_rate * abs_d
    elif rule.absent_mode == "MULTIPLIER":
        absent_ded = daily_rate * Decimal(rule.absent_multiplier or 1) * abs_d
    elif rule.absent_mode == "FIXED":
        absent_ded = Decimal(rule.absent_amount) * abs_d
    else:
        absent_ded = Decimal("0.00")

    # 5. 请假扣款（默认：月内休息额度内不扣钱，超出按基本工资算日薪扣）
    total_leave_days = Decimal(str(leave_days or 0)) + Decimal("0.5") * Decimal(str(half_leave_days or 0))
    free_rest = Decimal(str(max(0, int(rule.monthly_free_rest_days or 0))))
    if rule.leave_mode == "OVER_REST_QUOTA":
        billable_leave = max(Decimal("0"), total_leave_days - free_rest)
        leave_ded = daily_rate * billable_leave
    elif rule.leave_mode == "DAILY_RATE":
        billable_leave = total_leave_days
        leave_ded = daily_rate * billable_leave
    elif rule.leave_mode == "FIXED":
        billable_leave = total_leave_days
        leave_ded = Decimal(rule.leave_amount) * billable_leave
    else:
        billable_leave = Decimal("0")
        leave_ded = Decimal("0.00")

    q = lambda v: v.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    late_ded, early_ded, missing_ded, absent_ded, leave_ded = (
        q(late_ded), q(early_ded), q(missing_ded), q(absent_ded), q(leave_ded)
    )
    total_ded = q(late_ded + early_ded + missing_ded + absent_ded + leave_ded)

    # 全勤奖判定
    disq = set(rule.full_bonus_disqualifiers or [])
    reasons = []
    if "ABSENT" in disq and abs_d > 0:
        reasons.append(f"旷工{float(abs_d):g}天")
    if "LEAVE" in disq and billable_leave > 0:
        reasons.append(f"超额请假{float(billable_leave):g}天")
    if "MISSING" in disq and billable_missing > 0:
        reasons.append(f"缺卡{billable_missing}次")
    if "LATE" in disq and late_n > int(rule.full_bonus_max_late or 0):
        reasons.append(f"迟到{late_n}次")
    if "EARLY" in disq and early_n > int(rule.full_bonus_max_early or 0):
        reasons.append(f"早退{early_n}次")

    full_earned = full_std if not reasons else Decimal("0.00")

    return {
        "basis_days": float(basis_days),
        "daily_rate": float(q(daily_rate)),
        "late_minutes": late_min,
        "early_minutes": early_min,
        "patch_count": patch_n,
        "free_patches_limit": free_patches,
        "billable_leave_days": float(billable_leave),
        "late_deduction": float(late_ded),
        "early_deduction": float(early_ded),
        "missing_deduction": float(missing_ded),
        "absent_deduction": float(absent_ded),
        "leave_deduction": float(leave_ded),
        "total_deduction": float(total_ded),
        "full_bonus_standard": float(full_std),
        "full_bonus_earned": float(full_earned),
        "disqualified_reasons": reasons,
    }


# 2026 综合所得七级超额累进税率表（年度累计预扣法）
TAX_BRACKETS_2026 = (
    (Decimal("36000.00"), Decimal("0.03"), Decimal("0.00")),
    (Decimal("144000.00"), Decimal("0.10"), Decimal("2520.00")),
    (Decimal("300000.00"), Decimal("0.20"), Decimal("16920.00")),
    (Decimal("420000.00"), Decimal("0.25"), Decimal("31920.00")),
    (Decimal("660000.00"), Decimal("0.30"), Decimal("52920.00")),
    (Decimal("960000.00"), Decimal("0.35"), Decimal("85920.00")),
    (None, Decimal("0.45"), Decimal("181920.00")),
)
MONTHLY_STANDARD_DEDUCTION = Decimal("5000.00")


def calculate_cumulative_income_tax(
    *,
    current_gross,
    current_social_security=Decimal("0.00"),
    current_special_deduction=Decimal("0.00"),
    ytd_prior_gross=Decimal("0.00"),
    ytd_prior_social_security=Decimal("0.00"),
    ytd_prior_special_deduction=Decimal("0.00"),
    ytd_prior_tax=Decimal("0.00"),
    employment_months=1,
    monthly_threshold=MONTHLY_STANDARD_DEDUCTION,
):
    """按《个人所得税法》综合所得累计预扣法计算当月应预扣个人所得税。"""
    q = lambda v: Decimal(str(v or 0)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

    c_gross = max(Decimal("0.00"), q(current_gross))
    c_ss = max(Decimal("0.00"), q(current_social_security))
    c_sp = max(Decimal("0.00"), q(current_special_deduction))

    p_gross = max(Decimal("0.00"), q(ytd_prior_gross))
    p_ss = max(Decimal("0.00"), q(ytd_prior_social_security))
    p_sp = max(Decimal("0.00"), q(ytd_prior_special_deduction))
    p_tax = max(Decimal("0.00"), q(ytd_prior_tax))
    months = int(employment_months)

    cum_gross = p_gross + c_gross
    cum_std = q(monthly_threshold) * months
    cum_ss = p_ss + c_ss
    cum_sp = p_sp + c_sp
    taxable = max(Decimal("0.00"), cum_gross - cum_std - cum_ss - cum_sp)

    rate = Decimal("0.03")
    quick = Decimal("0.00")
    for upper, r, qd in TAX_BRACKETS_2026:
        if upper is None or taxable <= upper:
            rate = r
            quick = qd
            break

    cum_tax = max(Decimal("0.00"), q(taxable * rate - quick)) if taxable > 0 else Decimal("0.00")
    month_tax = max(Decimal("0.00"), q(cum_tax - p_tax))

    detail = {
        "months": months,
        "current_gross": float(c_gross),
        "current_social_security": float(c_ss),
        "current_special_deduction": float(c_sp),
        "cum_gross": float(cum_gross),
        "cum_standard_deduction": float(cum_std),
        "cum_social_security": float(cum_ss),
        "cum_special_deduction": float(cum_sp),
        "cum_taxable_income": float(taxable),
        "tax_rate": float(rate),
        "quick_deduction": float(quick),
        "cum_tax": float(cum_tax),
        "ytd_prior_tax": float(p_tax),
        "month_tax": float(month_tax),
    }
    return month_tax, detail


def resolve_company_social_security(personal_amount, scheme):
    """按个人社保额反推单位承担社保（用于统计公司人工总成本）。"""
    p = Decimal(str(personal_amount or 0)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    if p <= 0 or not scheme:
        return Decimal("0.00")
    d = lambda k: Decimal(str(scheme.get(k, 0))).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    full_p = d("pension_personal") + d("unemployment_personal") + d("medical_personal")
    med_p = d("medical_personal")
    full_c = d("pension_company") + d("unemployment_company") + d("injury_company") + d("medical_company")
    med_c = d("medical_company")
    if abs(p - full_p) <= Decimal("0.05"):
        return full_c
    if abs(p - med_p) <= Decimal("0.05"):
        return med_c
    return Decimal("0.00")

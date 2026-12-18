"""工厂薪资档案保存、考勤扣款规则保存、月度工资生成/编辑/锁账与 Excel 导出。"""
import io
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import Min, Sum
from django.utils import timezone
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from rest_framework.exceptions import NotFound, PermissionDenied

from apps.access_control import module_policy
from apps.core.api.exceptions import Conflict
from apps.core.api.permissions import HasActiveEmployee
from apps.core.audit import write_audit_log
from apps.organizations.models import Employee, EmployeeStatus
from apps.wecom.models import WeComBinding
from apps.wecom.selectors import get_config
from .wecom_contacts_sync import set_wecom_member_enabled
from .models import (
    AttendanceDeductionRule,
    AttendanceWorkbenchConfig,
    EmployeePayrollProfile,
    PayrollBatch,
    PayrollItem,
    default_social_security_scheme,
    default_tax_scheme,
)
from .payroll_engine import (
    calculate_cumulative_income_tax,
    resolve_company_social_security,
    serialize_deduction_rule,
)
from .payroll_selectors import default_pay_date, serialize_payroll_item
from .workbench_selectors import build_matrix


def require_payroll_access(request, *, manage=False):
    user = get_user_model().objects.filter(pk=request.user.pk).first()
    if user is None:
        raise PermissionDenied("当前账号已失效。")
    request.user = user
    if not HasActiveEmployee().has_permission(request, None):
        raise PermissionDenied("当前账号没有有效员工档案。")
    codes = ["attendance.view_payroll"] + (["attendance.manage_payroll"] if manage else [])
    if not all(module_policy.has_permission(request, code) for code in codes):
        raise PermissionDenied("当前账号没有工厂工资查看或管理权限。")
    return request.employee


def require_employment_status_access(request):
    """允许考勤管理员（行政）或工厂工资管理员办理在职/离职状态变更。"""
    user = get_user_model().objects.filter(pk=request.user.pk).first()
    if user is None:
        raise PermissionDenied("当前账号已失效。")
    request.user = user
    if not HasActiveEmployee().has_permission(request, None):
        raise PermissionDenied("当前账号没有有效员工档案。")
    has_att = module_policy.has_permission(request, "attendance.sync_attendance")
    has_pay = module_policy.has_permission(request, "attendance.manage_payroll")
    if not (has_att or has_pay):
        raise PermissionDenied("当前账号没有办理员工离职或恢复在职的权限。")
    return request.employee


@transaction.atomic
def save_deduction_rule(request, data):
    actor = require_payroll_access(request, manage=True)
    corp_id = get_config().corp_id
    rule, _ = AttendanceDeductionRule.objects.get_or_create(corp_id=corp_id)
    for field, val in data.items():
        if field in ("included_departments", "excluded_departments"):
            val = [str(x).strip() for x in val if str(x).strip()]
        setattr(rule, field, val)
    rule.updated_by_employee = actor
    rule.save()
    result = serialize_deduction_rule(rule)
    write_audit_log(
        object_type="ATTENDANCE_DEDUCTION_RULE",
        object_id=rule.pk,
        action="UPDATE",
        actor_employee=actor,
        request=request,
        after_data=result,
    )
    return result


@transaction.atomic
def bulk_save_employee_payroll_profiles(request, items):
    actor = require_payroll_access(request, manage=True)
    emp_ids = [row["employee_id"] for row in items]
    employees_by_id = {
        e.pk: e for e in Employee.objects.filter(pk__in=emp_ids, archived_at__isnull=True)
    }
    saved = 0
    for row in items:
        emp = employees_by_id.get(row["employee_id"])
        if emp is None:
            continue
        profile, _ = EmployeePayrollProfile.objects.get_or_create(employee=emp)
        for field in (
            "is_factory_payroll",
            "pay_type",
            "base_salary",
            "full_attendance_bonus",
            "social_security_personal",
            "special_additional_deduction",
            "income_tax_enabled",
            "payroll_remark",
        ):
            if field in row:
                setattr(profile, field, row[field])
        profile.updated_by_employee = actor
        profile.save()
        write_audit_log(
            object_type="EMPLOYEE_PAYROLL_PROFILE",
            object_id=profile.pk,
            action="BULK_UPSERT",
            actor_employee=actor,
            request=request,
            after_data={"fields": sorted(set(row) - {"employee_id"})},
        )
        saved += 1
    return {"saved": saved}


@transaction.atomic
def update_employee_employment_status(request, employee_id, *, action, left_at=None, sync_to_wecom=True):
    """在考勤月表或工厂薪资档案里快捷办理员工离职或恢复在职（并可选同步禁用/启用企业微信账号）。"""
    actor = require_employment_status_access(request)
    corp_id = get_config().corp_id
    emp = Employee.objects.select_for_update(of=("self",)).select_related("user").filter(
        pk=employee_id, archived_at__isnull=True
    ).first()
    if emp is None:
        raise NotFound("未找到该员工档案。")
    if action == "LEAVE":
        if emp.pk == actor.pk:
            raise Conflict("不能将当前登录的管理员账号设为离职。")
        effective_left = left_at or timezone.localdate()
        if emp.hired_at and effective_left < emp.hired_at:
            raise Conflict(f"离职日期不能早于入职日期（{emp.hired_at.isoformat()}）。")
        emp.status = EmployeeStatus.LEFT
        emp.workshop_status = "LEFT"
        emp.left_at = effective_left
        emp.save(update_fields=["status", "workshop_status", "left_at", "updated_at"])
        if emp.user and emp.user.is_active and not emp.user.is_superuser:
            emp.user.is_active = False
            emp.user.save(update_fields=["is_active"])
    else:
        emp.status = EmployeeStatus.ACTIVE
        emp.workshop_status = "ACTIVE"
        emp.left_at = None
        emp.save(update_fields=["status", "workshop_status", "left_at", "updated_at"])

    wecom_sync = {"synced": False, "skipped": True, "message": "未开启同步企微或该员工未绑定企业微信。"}
    if sync_to_wecom:
        binding = WeComBinding.objects.filter(corp_id=corp_id, employee=emp).first()
        if binding is not None:
            wecom_sync = set_wecom_member_enabled(
                corp_id, binding.user_id, enable=(action == "REINSTATE")
            )

    write_audit_log(
        object_type="EMPLOYEE_EMPLOYMENT_STATUS",
        object_id=emp.pk,
        action=action,
        actor_employee=actor,
        request=request,
        after_data={
            "display_name": emp.display_name,
            "status": emp.status,
            "left_at": emp.left_at.isoformat() if emp.left_at else None,
            "wecom_sync": wecom_sync,
        },
    )
    return {
        "employee_id": str(emp.pk),
        "display_name": emp.display_name,
        "status": emp.status,
        "left_at": emp.left_at.isoformat() if emp.left_at else None,
        "wecom_sync": wecom_sync,
    }


def _get_ss_scheme(corp_id):
    wb_cfg = AttendanceWorkbenchConfig.objects.filter(corp_id=corp_id).first()
    return (wb_cfg.social_security_scheme if wb_cfg and wb_cfg.social_security_scheme else default_social_security_scheme())


def _get_tax_scheme(corp_id):
    configured = AttendanceWorkbenchConfig.objects.filter(corp_id=corp_id).values_list("tax_scheme", flat=True).first()
    return {**default_tax_scheme(), **(configured or {})}


def apply_daily_deductions(item, fine, advance):
    """草稿中的罚款和税后扣款均含手填金额，只替换上次汇入的日登记部分。"""
    previous = item.attendance_deduction_detail or {}
    item.fine_amount = max(
        Decimal("0.00"), item.fine_amount + fine - Decimal(str(previous.get("daily_fine_total") or 0))
    )
    item.post_tax_deduction = max(
        Decimal("0.00"), item.post_tax_deduction + advance - Decimal(str(previous.get("daily_advance_total") or 0))
    )


def _paid_totals_by_user(batch, user_ids):
    """按发薪日累计本年度已发工资。同日先发的其他批次也要计入。"""
    rows = (
        PayrollItem.objects.filter(
            batch__corp_id=batch.corp_id,
            batch__status=PayrollBatch.Status.PAID,
            batch__pay_date__year=batch.pay_date.year,
            batch__pay_date__lte=batch.pay_date,
            user_id__in=user_ids,
        )
        .exclude(batch_id=batch.pk)
        .order_by()
        .values("user_id")
        .annotate(
            first_paid=Min("batch__pay_date"),
            gross=Sum("gross_salary"),
            personal=Sum("social_security_amount"),
            special=Sum("special_additional_deduction"),
            tax=Sum("income_tax_amount"),
        )
    )
    return {row["user_id"]: row for row in rows}


def _employment_months(item, first_paid):
    """按当年在职月份计算减除费用，无入职资料时从本年首个已知发薪月起算。"""
    pay_date = item.batch.pay_date
    employee = item.employee
    hired = employee.hired_at if employee else None
    left = employee.left_at if employee else None
    start = max(pay_date.replace(month=1, day=1), hired or first_paid or pay_date)
    end = min(left or pay_date, pay_date)
    return end.month - start.month + 1 if end >= start else 0


def recalculate_item_tax_and_net(item: PayrollItem, corp_id: str, *, scheme=None, paid_totals=None, tax_scheme=None):
    """重算应发、单位社保、当期个税与实发，保留手工覆写的个税。"""
    item.recalculate_gross()
    ss_scheme = scheme if scheme is not None else _get_ss_scheme(corp_id)
    item.social_security_company = resolve_company_social_security(item.social_security_amount, ss_scheme)

    if paid_totals is None:
        paid_totals = _paid_totals_by_user(item.batch, [item.user_id])
    prior = paid_totals.get(item.user_id, {})
    tax_scheme = tax_scheme if tax_scheme is not None else _get_tax_scheme(corp_id)
    profile = getattr(item.employee, "payroll_profile", None)
    enabled = tax_scheme["enabled"] and (profile is None or profile.income_tax_enabled)
    calc_tax, tax_detail = calculate_cumulative_income_tax(
        monthly_threshold=tax_scheme["monthly_threshold"],
        current_gross=item.gross_salary,
        current_social_security=item.social_security_amount,
        current_special_deduction=item.special_additional_deduction,
        ytd_prior_gross=prior.get("gross", 0),
        ytd_prior_social_security=prior.get("personal", 0),
        ytd_prior_special_deduction=prior.get("special", 0),
        ytd_prior_tax=prior.get("tax", 0),
        employment_months=_employment_months(item, prior.get("first_paid")),
    )
    if not item.manual_income_tax:
        item.income_tax_amount = calc_tax if enabled else Decimal("0.00")
    tax_detail["tax_enabled"] = enabled
    tax_detail["applied_tax"] = float(item.income_tax_amount)
    tax_detail["manual_override"] = bool(item.manual_income_tax)
    detail = dict(item.attendance_deduction_detail or {})
    detail["tax_detail"] = tax_detail
    item.attendance_deduction_detail = detail
    item.recalculate_net()
    return item


def sync_draft_social_security(
    corp_id, scheme, personal_by_employee, actor, *, refresh_scheme, tax_scheme, tax_employees, refresh_tax
):
    """只同步草稿，个人档位、专项扣除和个税开关一次更新。"""
    drafts = PayrollItem.objects.filter(batch__corp_id=corp_id, batch__status=PayrollBatch.Status.DRAFT)
    if not refresh_scheme and not refresh_tax:
        drafts = drafts.filter(employee_id__in=personal_by_employee.keys() | tax_employees)
    totals = {}
    for item in drafts.select_related("batch", "employee__payroll_profile").select_for_update(of=("batch", "self")):
        personal = personal_by_employee.get(item.employee_id, item.social_security_amount)
        if refresh_tax or item.employee_id in tax_employees or personal != item.social_security_amount:
            if item.employee_id in tax_employees:
                item.special_additional_deduction = item.employee.payroll_profile.special_additional_deduction
            item.social_security_amount = personal
            if item.batch_id not in totals:
                totals[item.batch_id] = _paid_totals_by_user(item.batch, item.batch.items.values("user_id"))
            recalculate_item_tax_and_net(
                item, corp_id, scheme=scheme, tax_scheme=tax_scheme, paid_totals=totals[item.batch_id]
            )
        else:
            company = resolve_company_social_security(personal, scheme)
            if item.social_security_company == company:
                continue
            item.social_security_company = company
        item.updated_by_employee = actor
        item.save()


@transaction.atomic
def generate_payroll_for_month(request, *, month, pay_date=None):
    """按工厂考勤月表 + 员工薪资档案 + 扣款规则生成或刷新月度工资草稿（保留已手填的计件/奖金/加班/罚款）。"""
    actor = require_payroll_access(request, manage=True)
    corp_id = get_config().corp_id

    batch, _ = PayrollBatch.objects.select_for_update().get_or_create(
        corp_id=corp_id,
        month=month,
        defaults={"pay_date": pay_date or default_pay_date(month)},
    )
    if batch.status != PayrollBatch.Status.DRAFT:
        raise Conflict("当前月份工资表已锁定或已发放，如需刷新考勤请先解锁退回草稿。")
    date_changed = pay_date is not None and batch.pay_date != pay_date
    if date_changed:
        batch.pay_date = pay_date
        batch.save(update_fields=["pay_date", "updated_at"])

    matrix = build_matrix(month, factory_only=True, include_empty=False)
    existing_items = {
        item.user_id.lower(): item
        for item in batch.items.select_for_update(of=("self",)).select_related("employee__payroll_profile")
    }

    emp_ids = [e["employee_id"] for e in matrix["employees"] if e.get("employee_id")]
    profiles_by_emp_id = {
        str(p.employee_id): p
        for p in EmployeePayrollProfile.objects.select_related("employee").filter(employee_id__in=emp_ids)
    }
    ss_scheme = _get_ss_scheme(corp_id)
    tax_scheme = _get_tax_scheme(corp_id)
    user_ids = {e["user_id"].lower() for e in matrix["employees"]}
    paid_totals = _paid_totals_by_user(batch, user_ids | existing_items.keys())

    created_count = 0
    updated_count = 0
    for emp in matrix["employees"]:
        uid = emp["user_id"].lower()
        sal = emp["salary"]
        profile = profiles_by_emp_id.get(emp["employee_id"]) if emp.get("employee_id") else None
        existing = existing_items.get(uid)

        deduction_detail = dict(sal.get("deduction_detail") or {})
        daily_fine_total = Decimal(str(emp.get("daily_fine_total") or 0))
        daily_advance_total = Decimal(str(emp.get("daily_advance_total") or 0))
        deduction_detail["daily_fine_total"] = float(daily_fine_total)
        deduction_detail["daily_fines"] = emp.get("daily_fines") or []
        deduction_detail["daily_advance_total"] = float(daily_advance_total)
        deduction_detail["daily_advances"] = emp.get("daily_advances") or []
        leave_days = Decimal(str(sal.get("leave_days") or 0))
        absent_days = Decimal(str(sal.get("absent_days") or 0))

        if existing is None:
            item = PayrollItem(
                batch=batch,
                employee_id=emp.get("employee_id"),
                user_id=uid,
                employee_name=emp["name"],
                department_name=emp["department_name"] or "",
                pay_type=profile.pay_type if profile else EmployeePayrollProfile.PayType.HOURLY,
                required_days=Decimal(str(sal.get("required_days") or 26)),
                attendance_days=Decimal(str(emp["attendance_days"])),
                total_hours=Decimal(str(emp["total_hours"])),
                late_count=emp["late_count"],
                early_count=emp["early_count"],
                missing_count=emp["missing_count"],
                absent_days=absent_days,
                leave_days=leave_days,
                base_salary=Decimal(str(sal["base_salary"])),
                piece_work_amount=Decimal("0.00"),
                bonus_amount=Decimal(str(sal.get("bonus") or 0)),
                overtime_amount=Decimal("0.00"),
                full_attendance_bonus=Decimal(str(sal["full_attendance_bonus"])),
                attendance_deduction=Decimal(str(sal["deduct_amount"])),
                attendance_deduction_detail=deduction_detail,
                fine_amount=daily_fine_total,
                post_tax_deduction=daily_advance_total,
                social_security_amount=profile.social_security_personal if profile else Decimal("0.00"),
                special_additional_deduction=profile.special_additional_deduction if profile else Decimal("0.00"),
                updated_by_employee=actor,
            )
            if profile:
                item.employee = profile.employee
            recalculate_item_tax_and_net(item, corp_id, scheme=ss_scheme, paid_totals=paid_totals, tax_scheme=tax_scheme)
            item.save()
            created_count += 1
        else:
            existing.employee_id = emp.get("employee_id")
            existing.employee_name = emp["name"]
            existing.department_name = emp["department_name"] or ""
            if profile:
                existing.pay_type = profile.pay_type
                # 月中办理离职后，已有草稿也要按当月有效工作日重算，不能回填整月底薪。
                old_detail = existing.attendance_deduction_detail or {}
                if sal.get("prorated_for_leave") or old_detail.get("prorated_for_leave") or not existing.base_salary:
                    existing.base_salary = Decimal(str(sal["base_salary"]))
                if existing.social_security_amount == Decimal("0.00") and profile.social_security_personal > 0:
                    existing.social_security_amount = profile.social_security_personal
                existing.employee = profile.employee
                existing.special_additional_deduction = profile.special_additional_deduction
            existing.required_days = Decimal(str(sal.get("required_days") or 26))
            existing.attendance_days = Decimal(str(emp["attendance_days"]))
            existing.total_hours = Decimal(str(emp["total_hours"]))
            existing.late_count = emp["late_count"]
            existing.early_count = emp["early_count"]
            existing.missing_count = emp["missing_count"]
            existing.absent_days = absent_days
            existing.leave_days = leave_days
            apply_daily_deductions(existing, daily_fine_total, daily_advance_total)
            existing.attendance_deduction_detail = deduction_detail
            if not existing.manual_full_bonus:
                existing.full_attendance_bonus = Decimal(str(sal["full_attendance_bonus"]))
            if not existing.manual_deduction:
                existing.attendance_deduction = Decimal(str(sal["deduct_amount"]))
            existing.updated_by_employee = actor
            recalculate_item_tax_and_net(existing, corp_id, scheme=ss_scheme, paid_totals=paid_totals, tax_scheme=tax_scheme)
            existing.save()
            updated_count += 1

    if date_changed:
        # 已保留、但本次考勤月表未列出的工资行也使用新发薪日。
        for uid in existing_items.keys() - user_ids:
            existing = existing_items[uid]
            recalculate_item_tax_and_net(existing, corp_id, scheme=ss_scheme, paid_totals=paid_totals, tax_scheme=tax_scheme)
            existing.updated_by_employee = actor
            existing.save()
            updated_count += 1

    write_audit_log(
        object_type="PAYROLL_BATCH",
        object_id=batch.pk,
        action="GENERATE",
        actor_employee=actor,
        request=request,
        after_data={"month": month, "created": created_count, "updated": updated_count},
    )
    return {"month": month, "created": created_count, "updated": updated_count}


@transaction.atomic
def update_payroll_item(request, item_id, data):
    actor = require_payroll_access(request, manage=True)
    corp_id = get_config().corp_id
    item = (
        PayrollItem.objects.select_for_update()
        .select_related("batch")
        .filter(pk=item_id, batch__corp_id=corp_id)
        .first()
    )
    if item is None:
        raise NotFound("未找到该员工的工资记录。")
    if item.batch.status != PayrollBatch.Status.DRAFT:
        raise Conflict("当前工资表已锁定或已发放，请先解锁退回草稿后再修改。")

    if data.get("reset_income_tax"):
        item.manual_income_tax = False

    for field in (
        "pay_type",
        "base_salary",
        "piece_work_amount",
        "bonus_amount",
        "overtime_amount",
        "full_attendance_bonus",
        "attendance_deduction",
        "fine_amount",
        "social_security_amount",
        "special_additional_deduction",
        "income_tax_amount",
        "post_tax_deduction",
        "remark",
    ):
        if field in data:
            if field == "full_attendance_bonus" and data[field] != item.full_attendance_bonus:
                item.manual_full_bonus = True
            if field == "attendance_deduction" and data[field] != item.attendance_deduction:
                item.manual_deduction = True
            if field == "income_tax_amount" and not data.get("reset_income_tax") and data[field] != item.income_tax_amount:
                item.manual_income_tax = True
            setattr(item, field, data[field])

    item.updated_by_employee = actor
    recalculate_item_tax_and_net(item, corp_id)
    item.save()

    write_audit_log(
        object_type="PAYROLL_ITEM",
        object_id=item.pk,
        action="UPDATE",
        actor_employee=actor,
        request=request,
        after_data={"employee_name": item.employee_name, "net_salary": str(item.net_salary)},
    )
    return serialize_payroll_item(item)


@transaction.atomic
def update_payroll_batch_status(request, *, month, status, pay_date=None, remark=None):
    actor = require_payroll_access(request, manage=True)
    corp_id = get_config().corp_id
    batches = PayrollBatch.objects.select_for_update().filter(corp_id=corp_id)
    if status == PayrollBatch.Status.PAID:
        # 同一企业的两个批次同时发放时，后一个必须读到前一个的实扣税。
        batches.order_by("pk").values_list("pk", flat=True).first()
    batch = batches.filter(month=month).first()
    if batch is None:
        raise NotFound("当前月份尚未生成工资表。")

    now = timezone.now()
    date_changed = pay_date is not None and batch.pay_date != pay_date
    if date_changed and batch.status != PayrollBatch.Status.DRAFT and not (
        batch.status == PayrollBatch.Status.CONFIRMED and status == PayrollBatch.Status.PAID
    ):
        raise Conflict("工资表已锁定或已发放，不能修改发薪日。")
    if date_changed:
        batch.pay_date = pay_date
    if date_changed or (batch.status != status and status in (PayrollBatch.Status.CONFIRMED, PayrollBatch.Status.PAID)):
        items = list(batch.items.select_for_update(of=("self",)).select_related("employee__payroll_profile"))
        paid_totals = _paid_totals_by_user(batch, [item.user_id for item in items])
        scheme = _get_ss_scheme(corp_id)
        tax_scheme = _get_tax_scheme(corp_id)
        for item in items:
            item.batch = batch
            recalculate_item_tax_and_net(item, corp_id, scheme=scheme, paid_totals=paid_totals, tax_scheme=tax_scheme)
            item.updated_by_employee = actor
            item.save()
    batch.status = status
    if remark is not None:
        batch.remark = remark
    if status == PayrollBatch.Status.CONFIRMED:
        batch.confirmed_at = now
        batch.confirmed_by_employee = actor
    elif status == PayrollBatch.Status.PAID:
        batch.paid_at = now
        batch.paid_by_employee = actor
        if not batch.confirmed_at:
            batch.confirmed_at = now
            batch.confirmed_by_employee = actor
    batch.save()

    write_audit_log(
        object_type="PAYROLL_BATCH",
        object_id=batch.pk,
        action=f"STATUS_{status}",
        actor_employee=actor,
        request=request,
        after_data={"month": month, "status": status, "pay_date": batch.pay_date.isoformat()},
    )
    return {
        "month": batch.month,
        "status": batch.status,
        "pay_date": batch.pay_date.isoformat(),
        "confirmed_at": batch.confirmed_at.isoformat() if batch.confirmed_at else None,
        "paid_at": batch.paid_at.isoformat() if batch.paid_at else None,
    }


def export_payroll_xlsx(payroll_data):
    wb = Workbook()
    ws = wb.active
    month = payroll_data["month"]
    ws.title = f"{month}工厂工资表"

    thin = Side(style="thin", color="D9E1EC")
    border = Border(left=thin, right=thin, top=thin, bottom=thin)
    header_fill = PatternFill("solid", fgColor="EEF3F9")
    total_fill = PatternFill("solid", fgColor="F8FAFC")
    header_font = Font(color="0F172A", bold=True, size=10)
    normal_font = Font(color="1E293B", size=10)
    bold_font = Font(color="047857", bold=True, size=10)
    center = Alignment(horizontal="center", vertical="center")
    right = Alignment(horizontal="right", vertical="center")

    pay_type_labels = {"HOURLY": "计时", "PIECE": "计件", "MIXED": "计时+计件"}
    headers = [
        "姓名", "部门", "计薪方式", "出勤天数", "总工时",
        "基础工资", "计件工资", "奖金", "加班费", "全勤奖",
        "考勤扣款", "罚款", "应发工资(税前)", "社保(个人)", "个人所得税",
        "借支/税后扣", "实发工资", "单位社保", "公司总成本", "备注",
    ]
    ws.append(headers)
    ws.row_dimensions[1].height = 24
    for col_idx in range(1, len(headers) + 1):
        c = ws.cell(row=1, column=col_idx)
        c.font = header_font
        c.fill = header_fill
        c.alignment = center
        c.border = border

    money_cols = set(range(6, 20))
    net_col = 17
    totals = [0.0] * len(headers)

    for item in payroll_data["items"]:
        company_cost = round(float(item.get("gross_salary") or 0) + float(item.get("social_security_company") or 0), 2)
        row_vals = [
            item["employee_name"],
            item["department_name"] or "—",
            pay_type_labels.get(item["pay_type"], item["pay_type"]),
            item["attendance_days"],
            item["total_hours"],
            item["base_salary"],
            item["piece_work_amount"],
            item["bonus_amount"],
            item["overtime_amount"],
            item["full_attendance_bonus"],
            item["attendance_deduction"],
            item["fine_amount"],
            item.get("gross_salary", 0),
            item["social_security_amount"],
            item.get("income_tax_amount", 0),
            item.get("post_tax_deduction", 0),
            item["net_salary"],
            item.get("social_security_company", 0),
            company_cost,
            item["remark"],
        ]
        ws.append(row_vals)
        r = ws.max_row
        ws.row_dimensions[r].height = 22
        for idx, val in enumerate(row_vals, start=1):
            c = ws.cell(row=r, column=idx)
            if isinstance(c.value, str):
                c.data_type = "s"
            c.border = border
            c.font = bold_font if idx == net_col else normal_font
            c.alignment = right if idx in money_cols else center
            if idx in money_cols:
                c.number_format = "#,##0.00"
                totals[idx - 1] += float(val or 0)

    # 合计行
    total_row = ["合计", f"共 {len(payroll_data['items'])} 人", "", "", ""] + [
        round(totals[i], 2) for i in range(5, 19)
    ] + [""]
    ws.append(total_row)
    tr = ws.max_row
    ws.row_dimensions[tr].height = 24
    for idx in range(1, len(headers) + 1):
        c = ws.cell(row=tr, column=idx)
        c.border = border
        c.fill = total_fill
        c.font = header_font if idx != net_col else bold_font
        c.alignment = right if idx in money_cols else center
        if idx in money_cols:
            c.number_format = "#,##0.00"

    widths = [12, 20, 10, 10, 10, 11, 11, 10, 10, 10, 11, 10, 13, 11, 11, 11, 13, 11, 13, 24]
    for i, w in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(i)].width = w
    ws.freeze_panes = "D2"

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()

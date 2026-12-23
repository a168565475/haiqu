"""员工工厂薪资档案查询与月度工资表查询。"""
from datetime import date

from django.db.models import Prefetch, Q
from django.utils import timezone

from apps.organizations.models import Employee, EmployeeOrganizationAssignment, EmployeeStatus, OrganizationUnit
from apps.organizations.selectors import without_workshop_local
from apps.wecom.models import WeComBinding
from apps.wecom.selectors import get_config
from .models import EmployeePayrollProfile, PayrollBatch, PayrollItem
from .payroll_engine import format_department_name, get_deduction_rule, is_employee_in_factory, serialize_deduction_rule


def default_pay_date(month_str):
    """默认次月 25 日发上月整月工资（如 2026-09 -> 2026-10-25）。"""
    y, m = int(month_str[:4]), int(month_str[5:7])
    if m == 12:
        return date(y + 1, 1, 25)
    return date(y, m + 1, 25)


def employee_department_tree(assigned_ids):
    """薪资、社保及考勤侧栏只需要员工当前所在部门及其上级。"""
    if not assigned_ids:
        return []
    units = {
        unit.pk: unit for unit in OrganizationUnit.objects.filter(
            archived_at__isnull=True, status="ACTIVE"
        ).only("id", "unit_code", "unit_name", "parent_id")
    }
    visible = set(assigned_ids)
    pending = list(visible)
    while pending:
        unit = units.get(pending.pop())
        if unit and unit.parent_id in units and unit.parent_id not in visible:
            visible.add(unit.parent_id)
            pending.append(unit.parent_id)
    return [
        {
            "id": str(unit.pk),
            "unit_code": unit.unit_code,
            "unit_name": unit.unit_name,
            "parent_id": str(unit.parent_id) if unit.parent_id in visible else None,
        }
        for unit in units.values() if unit.pk in visible
    ]


def list_employee_payroll_profiles(*, scope="factory", search="", department=""):
    corp_id = get_config().corp_id
    rule = get_deduction_rule(corp_id)

    now = timezone.now()
    active_assignments = Prefetch(
        "organization_assignments",
        queryset=EmployeeOrganizationAssignment.objects.filter(Q(effective_to__isnull=True) | Q(effective_to__gt=now))
        .select_related("organization_unit")
        .order_by("-is_primary", "id"),
        to_attr="active_org_assignments",
    )
    employees = (
        without_workshop_local(Employee.objects.filter(archived_at__isnull=True))
        .select_related("payroll_profile", "wecom_binding", "workshop")
        .prefetch_related(active_assignments)
        .order_by("display_name", "employee_code")
    )

    search_cf = (search or "").strip().casefold()
    dept_filter = (department or "").strip()
    all_depts = set()
    assigned_ids = set()
    rows = []
    factory_count = 0
    non_factory_count = 0
    left_count = 0

    for emp in employees:
        profile = getattr(emp, "payroll_profile", None)
        binding = getattr(emp, "wecom_binding", None)
        # 发薪白名单沿用原口径。侧栏与员工目录一致，只按当前有效的 ERP 归属匹配。
        erp_depts = [
            a.organization_unit.unit_name
            for a in emp.active_org_assignments if a.effective_to is None
        ]
        department_ids = [
            a.organization_unit_id for a in emp.active_org_assignments
            if a.effective_from <= now and a.organization_unit.archived_at is None
            and a.organization_unit.status == "ACTIVE"
        ]
        assigned_ids.update(department_ids)
        wecom_dept_text = ""
        if binding and isinstance(binding.department_snapshot, dict):
            names = binding.department_snapshot.get("names") or []
            wecom_dept_text = ";".join(str(n) for n in names if n)

        display_dept = " / ".join(erp_depts) if erp_depts else format_department_name(wecom_dept_text)
        if display_dept:
            for d in (erp_depts or [display_dept]):
                if d:
                    all_depts.add(d)

        is_left = emp.status != EmployeeStatus.ACTIVE
        in_factory = is_employee_in_factory(
            department_text=wecom_dept_text,
            profile=profile,
            extra_dept_names=erp_depts,
            rule=rule,
        )
        if is_left:
            left_count += 1
        elif in_factory:
            factory_count += 1
        else:
            non_factory_count += 1

        if scope == "left" and not is_left:
            continue
        if scope == "factory" and (is_left or not in_factory):
            continue
        if scope == "non_factory" and (is_left or in_factory):
            continue
        if scope == "all" and is_left:
            continue
        if dept_filter and dept_filter not in display_dept and dept_filter not in wecom_dept_text:
            continue
        if search_cf and search_cf not in f"{emp.display_name} {emp.employee_code} {display_dept}".casefold():
            continue

        rows.append({
            "employee_id": str(emp.pk),
            "employee_code": emp.employee_code,
            "display_name": emp.display_name,
            "department_name": display_dept or "未分配部门",
            "department_ids": [str(pk) for pk in department_ids],
            "wecom_user_id": binding.user_id if binding else "",
            "workshop_name": emp.workshop.name if emp.workshop else "",
            "status": emp.status,
            "left_at": emp.left_at.isoformat() if emp.left_at else None,
            "in_factory": in_factory,
            "is_factory_payroll": profile.is_factory_payroll if profile else None,
            "pay_type": profile.pay_type if profile else EmployeePayrollProfile.PayType.HOURLY,
            "base_salary": float(profile.base_salary) if profile else 0.0,
            "full_attendance_bonus": (
                float(profile.full_attendance_bonus)
                if (profile and profile.full_attendance_bonus is not None)
                else None
            ),
            "effective_full_attendance_bonus": (
                float(profile.full_attendance_bonus)
                if (profile and profile.full_attendance_bonus is not None)
                else float(rule.default_full_attendance_bonus)
            ),
            "social_security_personal": float(profile.social_security_personal) if profile else 0.0,
            "income_tax_enabled": bool(profile.income_tax_enabled) if profile else True,
            "special_additional_deduction": float(profile.special_additional_deduction) if profile else 0.0,
            "payroll_remark": profile.payroll_remark if profile else "",
            "has_profile": profile is not None,
        })

    rows.sort(
        key=lambda r: (
            not r["department_name"],
            r["department_name"],
            r["workshop_name"] or "",
            r["display_name"],
            r["employee_code"],
        )
    )

    return {
        "department_tree": employee_department_tree(assigned_ids),
        "counts": {
            "all": factory_count + non_factory_count,
            "factory": factory_count,
            "non_factory": non_factory_count,
            "left": left_count,
        },
        "departments": sorted(all_depts),
        "default_full_attendance_bonus": float(rule.default_full_attendance_bonus),
        "rows": rows,
    }


def serialize_payroll_item(item: PayrollItem):
    return {
        "id": str(item.pk),
        "employee_id": str(item.employee_id) if item.employee_id else None,
        "user_id": item.user_id,
        "employee_name": item.employee_name,
        "department_name": format_department_name(item.department_name),
        "pay_type": item.pay_type,
        "required_days": float(item.required_days),
        "attendance_days": float(item.attendance_days),
        "total_hours": float(item.total_hours),
        "late_count": item.late_count,
        "early_count": item.early_count,
        "missing_count": item.missing_count,
        "absent_days": float(item.absent_days),
        "leave_days": float(item.leave_days),
        "base_salary": float(item.base_salary),
        "piece_work_amount": float(item.piece_work_amount),
        "piece_work_source": item.piece_work_source,
        "bonus_amount": float(item.bonus_amount),
        "overtime_amount": float(item.overtime_amount),
        "full_attendance_bonus": float(item.full_attendance_bonus),
        "attendance_deduction": float(item.attendance_deduction),
        "attendance_deduction_detail": item.attendance_deduction_detail or {},
        "fine_amount": float(item.fine_amount),
        "gross_salary": float(item.gross_salary),
        "social_security_amount": float(item.social_security_amount),
        "social_security_company": float(item.social_security_company),
        "special_additional_deduction": float(item.special_additional_deduction),
        "income_tax_amount": float(item.income_tax_amount),
        "manual_income_tax": item.manual_income_tax,
        "post_tax_deduction": float(item.post_tax_deduction),
        "net_salary": float(item.net_salary),
        "manual_full_bonus": item.manual_full_bonus,
        "manual_deduction": item.manual_deduction,
        "remark": item.remark,
    }


def get_payroll_month(month, *, department="", search="", directory="all"):
    corp_id = get_config().corp_id
    rule = get_deduction_rule(corp_id)
    from .workbench_selectors import directory_nodes, get_month_submission
    attendance_submission = get_month_submission(corp_id, month)
    batch = PayrollBatch.objects.filter(corp_id=corp_id, month=month).first()

    if batch is None:
        return {
            "month": month,
            "exists": False,
            "attendance_submission": attendance_submission,
            "batch": {
                "id": None,
                "month": month,
                "pay_date": default_pay_date(month).isoformat(),
                "status": PayrollBatch.Status.DRAFT,
                "remark": "",
                "confirmed_at": None,
                "paid_at": None,
            },
            "rule": serialize_deduction_rule(rule),
            "departments": [],
            "department_tree": [],
            "summary": {
                "employee_count": 0,
                "base_salary_total": 0.0,
                "piece_work_total": 0.0,
                "extra_total": 0.0,
                "deduction_total": 0.0,
                "gross_salary_total": 0.0,
                "social_security_total": 0.0,
                "income_tax_total": 0.0,
                "post_tax_deduction_total": 0.0,
                "company_social_security_total": 0.0,
                "company_total_cost": 0.0,
                "net_salary_total": 0.0,
            },
            "items": [],
        }

    qs = list(batch.items.all())
    all_depts = sorted({item.department_name for item in qs if item.department_name})
    emp_ids = [item.employee_id for item in qs if item.employee_id]
    now = timezone.now()
    workshops = {
        str(pk): name or ""
        for pk, name in Employee.objects.filter(pk__in=emp_ids).values_list("pk", "workshop__name")
    }
    dept_ids_by_emp = {}
    assigned_ids = set()
    for emp_id, unit_id in EmployeeOrganizationAssignment.objects.filter(
        employee_id__in=emp_ids,
        effective_from__lte=now,
        organization_unit__status="ACTIVE",
        organization_unit__archived_at__isnull=True,
    ).filter(Q(effective_to__isnull=True) | Q(effective_to__gt=now)).values_list("employee_id", "organization_unit_id"):
        dept_ids_by_emp.setdefault(str(emp_id), []).append(str(unit_id))
        assigned_ids.add(unit_id)

    tree = employee_department_tree(assigned_ids)
    units = {unit["id"]: unit for unit in tree}
    search_cf = (search or "").strip().casefold()
    dept_cf = (department or "").strip().casefold()
    items = []
    for item in qs:
        if dept_cf and dept_cf not in (item.department_name or "").casefold():
            continue
        emp_key = str(item.employee_id) if item.employee_id else ""
        ws_name = workshops.get(emp_key, "")
        if search_cf and search_cf not in f"{item.employee_name} {item.department_name} {ws_name} {item.user_id}".casefold():
            continue
        row = serialize_payroll_item(item)
        row["department_ids"] = dept_ids_by_emp.get(emp_key, [])
        row["workshop_name"] = ws_name
        if directory != "all" and directory not in directory_nodes(row, units):
            continue
        items.append(row)

    items.sort(
        key=lambda r: (
            not r["department_name"],
            r["department_name"],
            r["workshop_name"] or "",
            r["employee_name"],
            r["user_id"],
        )
    )

    gross_total = round(sum(i["gross_salary"] for i in items), 2)
    company_ss_total = round(sum(i["social_security_company"] for i in items), 2)
    summary = {
        "employee_count": len(items),
        "base_salary_total": round(sum(i["base_salary"] for i in items), 2),
        "piece_work_total": round(sum(i["piece_work_amount"] for i in items), 2),
        "extra_total": round(
            sum(i["bonus_amount"] + i["overtime_amount"] + i["full_attendance_bonus"] for i in items), 2
        ),
        "deduction_total": round(sum(i["attendance_deduction"] + i["fine_amount"] for i in items), 2),
        "gross_salary_total": gross_total,
        "social_security_total": round(sum(i["social_security_amount"] for i in items), 2),
        "income_tax_total": round(sum(i["income_tax_amount"] for i in items), 2),
        "post_tax_deduction_total": round(sum(i["post_tax_deduction"] for i in items), 2),
        "company_social_security_total": company_ss_total,
        "company_total_cost": round(gross_total + company_ss_total, 2),
        "net_salary_total": round(sum(i["net_salary"] for i in items), 2),
    }

    return {
        "month": month,
        "exists": True,
        "attendance_submission": attendance_submission,
        "batch": {
            "id": str(batch.pk),
            "month": batch.month,
            "pay_date": batch.pay_date.isoformat(),
            "status": batch.status,
            "remark": batch.remark,
            "confirmed_at": batch.confirmed_at.isoformat() if batch.confirmed_at else None,
            "paid_at": batch.paid_at.isoformat() if batch.paid_at else None,
        },
        "rule": serialize_deduction_rule(rule),
        "departments": all_depts,
        "department_tree": tree,
        "summary": summary,
        "items": items,
    }

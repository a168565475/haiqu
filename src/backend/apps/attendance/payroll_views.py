"""员工工厂薪资档案、考勤扣款规则与月度工资管理 API 视图。"""
from decimal import Decimal, ROUND_HALF_UP
from urllib.parse import quote

from django.db import transaction
from django.http import HttpResponse
from django.utils.decorators import method_decorator
from django.views.decorators.cache import never_cache
from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework import serializers
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.api.permissions import HasActiveEmployee
from apps.core.audit import write_audit_log
from apps.organizations.models import Employee
from apps.organizations.selectors import without_workshop_local
from apps.wecom.middleware import WeComExceptionReporterFilter
from apps.wecom.selectors import get_config
from . import payroll_selectors, payroll_services
from .models import (
    AttendanceWorkbenchConfig,
    EmployeePayrollProfile,
    default_social_security_scheme,
    default_tax_scheme,
)
from .payroll_engine import get_deduction_rule, serialize_deduction_rule
from .views import ERROR_RESPONSES
from .payroll_serializers import (
    DeductionRuleSaveSerializer,
    EmployeeEmploymentStatusSerializer,
    EmployeePayrollProfileBulkSaveSerializer,
    EmployeePayrollProfileQuerySerializer,
    PayrollBatchStatusSerializer,
    PayrollGenerateSerializer,
    PayrollItemUpdateSerializer,
    PayrollMonthQuerySerializer,
)


@method_decorator(never_cache, name="dispatch")
class PayrollBaseView(APIView):
    permission_classes = [IsAuthenticated, HasActiveEmployee]
    manage_access = False

    def initial(self, request, *args, **kwargs):
        request._request.exception_reporter_filter = WeComExceptionReporterFilter()
        super().initial(request, *args, **kwargs)
        payroll_services.require_payroll_access(request, manage=self.manage_access)


class DeductionRuleView(PayrollBaseView):
    def get(self, request):
        rule = get_deduction_rule(get_config().corp_id)
        return Response({"data": serialize_deduction_rule(rule)})

    def put(self, request):
        payroll_services.require_payroll_access(request, manage=True)
        serializer = DeductionRuleSaveSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        result = payroll_services.save_deduction_rule(request, serializer.validated_data)
        return Response({"data": result})


class EmployeePayrollProfileListView(PayrollBaseView):
    def get(self, request):
        query = EmployeePayrollProfileQuerySerializer(data=request.query_params)
        query.is_valid(raise_exception=True)
        data = payroll_selectors.list_employee_payroll_profiles(**query.validated_data)
        return Response({"data": data})


class EmployeePayrollProfileBulkView(PayrollBaseView):
    manage_access = True

    def put(self, request):
        serializer = EmployeePayrollProfileBulkSaveSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        result = payroll_services.bulk_save_employee_payroll_profiles(
            request, serializer.validated_data["items"]
        )
        return Response({"data": result})


class EmployeeEmploymentStatusView(APIView):
    permission_classes = [IsAuthenticated, HasActiveEmployee]

    def initial(self, request, *args, **kwargs):
        request._request.exception_reporter_filter = WeComExceptionReporterFilter()
        super().initial(request, *args, **kwargs)
        payroll_services.require_employment_status_access(request)

    def post(self, request, employee_id):
        serializer = EmployeeEmploymentStatusSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        result = payroll_services.update_employee_employment_status(
            request, employee_id, **serializer.validated_data
        )
        return Response({"data": result})


class AttendanceEmploymentRosterView(APIView):
    """供考勤管理员（行政）办理离职/恢复在职使用的精简人员花名册（不含任何薪资与社保字段）。"""

    permission_classes = [IsAuthenticated, HasActiveEmployee]

    def initial(self, request, *args, **kwargs):
        request._request.exception_reporter_filter = WeComExceptionReporterFilter()
        super().initial(request, *args, **kwargs)
        payroll_services.require_employment_status_access(request)

    def get(self, request):
        scope = (request.query_params.get("scope") or "active").strip().lower()
        search = (request.query_params.get("search") or "").strip().casefold()
        from apps.organizations.models import EmployeeStatus

        qs = (
            without_workshop_local(Employee.objects.filter(archived_at__isnull=True))
            .select_related("workshop")
            .prefetch_related("organization_assignments__organization_unit")
            .order_by("display_name", "employee_code")
        )
        active_count = qs.filter(status=EmployeeStatus.ACTIVE).count()
        left_count = qs.filter(status=EmployeeStatus.LEFT).count()
        if scope == "left":
            qs = qs.filter(status=EmployeeStatus.LEFT)
        else:
            qs = qs.filter(status=EmployeeStatus.ACTIVE)

        rows = []
        for emp in qs:
            depts = [
                a.organization_unit.unit_name
                for a in emp.organization_assignments.all()
                if a.organization_unit and a.organization_unit.unit_name != "海趣"
            ]
            dept_name = " / ".join(dict.fromkeys(depts))
            if search and search not in emp.display_name.casefold() and search not in (emp.employee_code or "").casefold() and search not in dept_name.casefold():
                continue
            rows.append({
                "employee_id": str(emp.pk),
                "employee_code": emp.employee_code or "",
                "display_name": emp.display_name,
                "department_name": dept_name,
                "workshop_name": emp.workshop.name if emp.workshop else "",
                "status": emp.status,
                "hired_at": emp.hired_at.isoformat() if emp.hired_at else None,
                "left_at": emp.left_at.isoformat() if emp.left_at else None,
            })
        rows.sort(key=lambda r: (
            not r["department_name"], r["department_name"], r["workshop_name"], r["display_name"], r["employee_code"],
        ))
        return Response({
            "data": {
                "counts": {"active": active_count, "left": left_count},
                "rows": rows,
            }
        })


class PayrollMonthView(PayrollBaseView):
    @extend_schema(parameters=[PayrollMonthQuerySerializer], responses={
        200: OpenApiResponse(description="工资表、考勤提交状态、部门树及筛选后的工资明细"), **ERROR_RESPONSES,
    })
    def get(self, request):
        query = PayrollMonthQuerySerializer(data=request.query_params)
        query.is_valid(raise_exception=True)
        data = payroll_selectors.get_payroll_month(**query.validated_data)
        return Response({"data": data})


class PayrollGenerateView(PayrollBaseView):
    manage_access = True

    def post(self, request):
        serializer = PayrollGenerateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        result = payroll_services.generate_payroll_for_month(request, **serializer.validated_data)
        return Response({"data": result})


class PayrollItemUpdateView(PayrollBaseView):
    manage_access = True

    def put(self, request, item_id):
        serializer = PayrollItemUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        result = payroll_services.update_payroll_item(request, item_id, serializer.validated_data)
        return Response({"data": result})


class PayrollBatchStatusView(PayrollBaseView):
    manage_access = True

    def post(self, request):
        serializer = PayrollBatchStatusSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        result = payroll_services.update_payroll_batch_status(request, **serializer.validated_data)
        return Response({"data": result})


class PayrollExportView(PayrollBaseView):
    @extend_schema(parameters=[PayrollMonthQuerySerializer], responses={
        200: OpenApiResponse(description="按当前部门、车间和搜索条件导出工资表 XLSX"), **ERROR_RESPONSES,
    })
    def get(self, request):
        query = PayrollMonthQuerySerializer(data=request.query_params)
        query.is_valid(raise_exception=True)
        data = payroll_selectors.get_payroll_month(**query.validated_data)
        content = payroll_services.export_payroll_xlsx(data)
        filename = f"工厂月度工资表-{data['month']}.xlsx"
        response = HttpResponse(
            content,
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
        response["Content-Disposition"] = f"attachment; filename*=UTF-8''{quote(filename)}"
        return response


class TaxSchemeSerializer(serializers.Serializer):
    enabled = serializers.BooleanField()
    monthly_threshold = serializers.DecimalField(max_digits=10, decimal_places=2, min_value=Decimal("0"))


class EmployeeTaxSerializer(serializers.Serializer):
    employee_id = serializers.UUIDField()
    income_tax_enabled = serializers.BooleanField(required=False)
    special_additional_deduction = serializers.DecimalField(
        max_digits=10, decimal_places=2, min_value=Decimal("0"), required=False
    )


class SocialSecuritySaveSerializer(serializers.Serializer):
    scheme = serializers.DictField(child=serializers.FloatField(min_value=0), required=False)
    employee_tiers = serializers.ListField(
        child=serializers.DictField(), required=False, default=list, max_length=500
    )
    tax_scheme = TaxSchemeSerializer(required=False)
    employee_tax_settings = EmployeeTaxSerializer(many=True, required=False, max_length=500)


TAX_BRACKETS_DISPLAY = [
    {"level": 1, "range": "不超过 36,000 元", "rate": 3, "quick_deduction": 0},
    {"level": 2, "range": "36,000 – 144,000 元", "rate": 10, "quick_deduction": 2520},
    {"level": 3, "range": "144,000 – 300,000 元", "rate": 20, "quick_deduction": 16920},
    {"level": 4, "range": "300,000 – 420,000 元", "rate": 25, "quick_deduction": 31920},
    {"level": 5, "range": "420,000 – 660,000 元", "rate": 30, "quick_deduction": 52920},
    {"level": 6, "range": "660,000 – 960,000 元", "rate": 35, "quick_deduction": 85920},
    {"level": 7, "range": "超过 960,000 元", "rate": 45, "quick_deduction": 181920},
]


def _normalize_ss_scheme(raw):
    base = default_social_security_scheme()
    if isinstance(raw, dict):
        for k in base:
            if k in raw and raw[k] is not None:
                base[k] = round(float(raw[k]), 2)
    full_personal = round(base["pension_personal"] + base["unemployment_personal"] + base["medical_personal"], 2)
    full_company = round(base["pension_company"] + base["unemployment_company"] + base["injury_company"] + base["medical_company"], 2)
    medical_personal = round(base["medical_personal"], 2)
    medical_company = round(base["medical_company"], 2)
    return base, full_personal, full_company, medical_personal, medical_company


class SocialSecurityConfigView(PayrollBaseView):
    def get(self, request):
        corp_id = get_config().corp_id
        wb_cfg = AttendanceWorkbenchConfig.objects.filter(corp_id=corp_id).first()
        scheme, full_p, full_c, med_p, med_c = _normalize_ss_scheme(
            wb_cfg.social_security_scheme if wb_cfg else None
        )
        tax_scheme = {**default_tax_scheme(), **(wb_cfg.tax_scheme if wb_cfg else {})}
        profiles = payroll_selectors.list_employee_payroll_profiles(scope="all")
        employees = []
        for row in profiles["rows"]:
            amt = round(float(row["social_security_personal"] or 0), 2)
            if amt == 0:
                tier = "NONE"
            elif amt == full_p:
                tier = "FULL"
            elif amt == med_p:
                tier = "MEDICAL"
            else:
                tier = "CUSTOM"
            employees.append({
                "employee_id": row["employee_id"],
                "display_name": row["display_name"],
                "department_name": row["department_name"],
                "department_ids": row["department_ids"],
                "workshop_name": row["workshop_name"],
                "in_factory": row["in_factory"],
                "social_security_personal": amt,
                "tier": tier,
                "income_tax_enabled": bool(row.get("income_tax_enabled", True)),
                "special_additional_deduction": round(float(row.get("special_additional_deduction") or 0), 2),
            })
        return Response({
            "data": {
                "scheme": scheme,
                "tax_scheme": tax_scheme,
                "tax_brackets": TAX_BRACKETS_DISPLAY,
                "totals": {
                    "full_personal": full_p,
                    "full_company": full_c,
                    "full_total": round(full_p + full_c, 2),
                    "medical_personal": med_p,
                    "medical_company": med_c,
                    "medical_total": round(med_p + med_c, 2),
                },
                "department_tree": profiles["department_tree"],
                "employees": employees,
            }
        })

    @transaction.atomic
    def put(self, request):
        actor = payroll_services.require_payroll_access(request, manage=True)
        serializer = SocialSecuritySaveSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        d = serializer.validated_data
        corp_id = get_config().corp_id

        wb_cfg, _ = AttendanceWorkbenchConfig.objects.select_for_update().get_or_create(corp_id=corp_id)
        scheme, full_p, full_c, med_p, med_c = _normalize_ss_scheme(
            d.get("scheme") if d.get("scheme") is not None else wb_cfg.social_security_scheme
        )
        tax_scheme = {**default_tax_scheme(), **(wb_cfg.tax_scheme or {})}
        if "tax_scheme" in d:
            tax_scheme = dict(d["tax_scheme"])
            tax_scheme["monthly_threshold"] = float(tax_scheme["monthly_threshold"])
        cfg_update_fields = []
        if "scheme" in d:
            wb_cfg.social_security_scheme = scheme
            cfg_update_fields.append("social_security_scheme")
        if "tax_scheme" in d:
            wb_cfg.tax_scheme = tax_scheme
            cfg_update_fields.append("tax_scheme")
        if cfg_update_fields:
            wb_cfg.save(update_fields=[*cfg_update_fields, "updated_at"])

        tier_entries = d.get("employee_tiers") or []
        tax_entries = d.get("employee_tax_settings") or []
        all_emp_ids = {
            str(item.get("employee_id"))
            for item in [*tier_entries, *tax_entries]
            if item.get("employee_id")
        }
        emps = {str(e.pk): e for e in Employee.objects.filter(pk__in=all_emp_ids, archived_at__isnull=True)}

        touched_emp_ids = set()
        personal_by_employee = {}
        tax_employees = set()
        for item in tier_entries:
            eid = str(item.get("employee_id") or "")
            emp = emps.get(eid)
            if emp is None:
                continue
            tier = item.get("tier")
            if tier == "FULL":
                val = Decimal(str(full_p)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            elif tier == "MEDICAL":
                val = Decimal(str(med_p)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            elif tier == "NONE":
                val = Decimal("0.00")
            else:
                continue
            profile, _ = EmployeePayrollProfile.objects.get_or_create(employee=emp)
            if profile.social_security_personal != val:
                profile.social_security_personal = val
                profile.updated_by_employee = actor
                profile.save(update_fields=["social_security_personal", "updated_by_employee", "updated_at"])
                touched_emp_ids.add(emp.pk)
            personal_by_employee[emp.pk] = val

        for item in tax_entries:
            emp = emps.get(str(item["employee_id"]))
            if emp is None:
                continue
            profile, _ = EmployeePayrollProfile.objects.get_or_create(employee=emp)
            fields = []
            for field in ("income_tax_enabled", "special_additional_deduction"):
                if field in item and getattr(profile, field) != item[field]:
                    setattr(profile, field, item[field])
                    fields.append(field)
            if fields:
                profile.updated_by_employee = actor
                profile.save(update_fields=[*fields, "updated_by_employee", "updated_at"])
                touched_emp_ids.add(emp.pk)
                tax_employees.add(emp.pk)

        payroll_services.sync_draft_social_security(
            corp_id, scheme, personal_by_employee, actor, refresh_scheme="scheme" in d,
            tax_scheme=tax_scheme, tax_employees=tax_employees, refresh_tax="tax_scheme" in d,
        )
        updated = len(touched_emp_ids)

        write_audit_log(
            object_type="SOCIAL_SECURITY_CONFIG",
            object_id=wb_cfg.pk,
            action="UPDATE",
            actor_employee=actor,
            request=request,
            after_data={"scheme": scheme, "tax_scheme": tax_scheme, "updated_employees": updated},
        )
        return Response({
            "data": {
                "updated": updated,
                "full_personal": full_p,
                "medical_personal": med_p,
                "tax_scheme": tax_scheme,
            }
        })

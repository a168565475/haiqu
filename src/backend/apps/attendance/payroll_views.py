"""员工工厂薪资档案、考勤扣款规则与月度工资管理 API 视图。"""
from decimal import Decimal, ROUND_HALF_UP
from urllib.parse import quote

from django.db import transaction
from django.http import HttpResponse
from django.utils.decorators import method_decorator
from django.views.decorators.cache import never_cache
from rest_framework import serializers
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.api.permissions import HasActiveEmployee
from apps.core.audit import write_audit_log
from apps.organizations.models import Employee
from apps.wecom.middleware import WeComExceptionReporterFilter
from apps.wecom.selectors import get_config
from . import payroll_selectors, payroll_services
from .models import AttendanceWorkbenchConfig, EmployeePayrollProfile, PayrollBatch, PayrollItem, default_social_security_scheme
from .payroll_engine import get_deduction_rule, serialize_deduction_rule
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
            Employee.objects.filter(archived_at__isnull=True)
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
                "status": emp.status,
                "hired_at": emp.hired_at.isoformat() if emp.hired_at else None,
                "left_at": emp.left_at.isoformat() if emp.left_at else None,
            })
        return Response({
            "data": {
                "counts": {"active": active_count, "left": left_count},
                "rows": rows,
            }
        })


class PayrollMonthView(PayrollBaseView):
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


class SocialSecuritySaveSerializer(serializers.Serializer):
    scheme = serializers.DictField(child=serializers.FloatField(min_value=0), required=False)
    employee_tiers = serializers.ListField(
        child=serializers.DictField(), required=False, default=list, max_length=500
    )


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
            })
        # 已参保和工厂人员排在前面，方便勾选
        employees.sort(key=lambda e: (e["tier"] == "NONE", not e["in_factory"], e["department_name"], e["display_name"]))
        return Response({
            "data": {
                "scheme": scheme,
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

        wb_cfg, _ = AttendanceWorkbenchConfig.objects.get_or_create(corp_id=corp_id)
        scheme, full_p, full_c, med_p, med_c = _normalize_ss_scheme(
            d.get("scheme") if d.get("scheme") is not None else wb_cfg.social_security_scheme
        )
        if "scheme" in d:
            wb_cfg.social_security_scheme = scheme
            wb_cfg.save(update_fields=["social_security_scheme", "updated_at"])

        tier_entries = d.get("employee_tiers") or []
        emp_ids = [item.get("employee_id") for item in tier_entries if item.get("employee_id")]
        emps = {str(e.pk): e for e in Employee.objects.filter(pk__in=emp_ids, archived_at__isnull=True)}

        updated = 0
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
                updated += 1
            # 同步更新草稿状态工资表里的社保扣款
            for p_item in PayrollItem.objects.filter(
                batch__corp_id=corp_id, batch__status=PayrollBatch.Status.DRAFT, employee=emp
            ):
                if p_item.social_security_amount != val:
                    p_item.social_security_amount = val
                    p_item.recalculate_net()
                    p_item.save(update_fields=["social_security_amount", "net_salary", "updated_at"])

        write_audit_log(
            object_type="SOCIAL_SECURITY_CONFIG",
            object_id=wb_cfg.pk,
            action="UPDATE",
            actor_employee=actor,
            request=request,
            after_data={"scheme": scheme, "updated_employees": updated},
        )
        return Response({"data": {"updated": updated, "full_personal": full_p, "medical_personal": med_p}})

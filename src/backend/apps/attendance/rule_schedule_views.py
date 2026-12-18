"""按部门生效的多套月度排班规则 CRUD API。"""
import re
from datetime import date

from django.db import IntegrityError, transaction
from rest_framework import serializers
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.response import Response

from apps.core.api.exceptions import Conflict
from apps.core.audit import write_audit_log
from apps.wecom.selectors import get_config
from . import schedule
from .models import AttendanceRuleSchedule, AttendanceWorkbenchConfig
from .payroll_engine import get_deduction_rule
from .schedule_serializers import ScheduleWriteSerializer
from .views import AttendanceView

MONTH_RE = re.compile(r"^20\d{2}-(0[1-9]|1[0-2])$")


class RuleScheduleSaveSerializer(ScheduleWriteSerializer):
    name = serializers.CharField(max_length=100)
    is_default = serializers.BooleanField(required=False, default=False)
    departments = serializers.ListField(
        child=serializers.CharField(max_length=120), required=False, default=list, max_length=100
    )
    source_rule_id = serializers.IntegerField(required=False, allow_null=True, default=None)
    source_rule_name = serializers.CharField(required=False, allow_blank=True, default="", max_length=150)

    def validate_name(self, value):
        value = value.strip()
        if not value:
            raise serializers.ValidationError("请填写规则名称。")
        return value


def _month_first(month_str):
    y, m = int(month_str[:4]), int(month_str[5:7])
    return date(y, m, 1)


def _serialize_rule_schedule(obj: AttendanceRuleSchedule):
    return {
        "id": str(obj.pk),
        "month": obj.month.strftime("%Y-%m"),
        "name": obj.name,
        "is_default": obj.is_default,
        "departments": list(obj.departments or []),
        "days": list(obj.days or []),
        "source_rule_id": obj.source_rule_id,
        "source_rule_name": obj.source_rule_name,
        "updated_at": obj.updated_at.isoformat() if obj.updated_at else None,
    }


class RuleScheduleListCreateView(AttendanceView):
    def get(self, request):
        month_str = (request.query_params.get("month") or "").strip()
        if not MONTH_RE.match(month_str):
            raise ValidationError({"month": "月份格式须为 YYYY-MM。"})
        first = _month_first(month_str)
        corp_id = get_config().corp_id

        rows = list(AttendanceRuleSchedule.objects.filter(corp_id=corp_id, month=first))
        legacy = None

        # 可选工厂部门列表（来自白名单与现有排班）
        ded_rule = get_deduction_rule(corp_id)
        dept_options = list(ded_rule.included_departments or [])
        for r in rows:
            for d in r.departments or []:
                if d and d not in dept_options:
                    dept_options.append(d)

        # 本地缓存的企微规则（供一键导入）
        wb_cfg = AttendanceWorkbenchConfig.objects.filter(corp_id=corp_id).first()
        wecom_rules = []
        if wb_cfg and wb_cfg.cached_wecom_rules:
            wecom_rules = schedule.rule_options(wb_cfg.cached_wecom_rules, first, corp_id)["rules"]

        return Response({
            "data": {
                "month": month_str,
                "items": [_serialize_rule_schedule(r) for r in rows],
                "legacy": legacy,
                "department_options": dept_options,
                "wecom_rules": wecom_rules,
            }
        })

    @transaction.atomic
    def post(self, request):
        actor = schedule.require_schedule_access(request)
        serializer = RuleScheduleSaveSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        d = serializer.validated_data
        corp_id = get_config().corp_id
        first = _month_first(d["month"])

        if d["is_default"]:
            AttendanceRuleSchedule.objects.filter(corp_id=corp_id, month=first, is_default=True).update(is_default=False)

        try:
            obj = AttendanceRuleSchedule.objects.create(
                corp_id=corp_id,
                month=first,
                name=d["name"],
                is_default=d["is_default"],
                departments=[x.strip() for x in d["departments"] if x.strip()],
                days=d["days"],
                source_rule_id=d["source_rule_id"],
                source_rule_name=d["source_rule_name"],
                updated_by_employee=actor,
            )
        except IntegrityError as exc:
            raise Conflict(f"该月份已存在同名排班规则「{d['name']}」，请换一个名称。") from exc

        write_audit_log(
            object_type="ATTENDANCE_RULE_SCHEDULE",
            object_id=obj.pk,
            action="CREATE",
            actor_employee=actor,
            request=request,
            after_data={"month": d["month"], "name": obj.name, "departments": obj.departments, "is_default": obj.is_default},
        )
        return Response({"data": _serialize_rule_schedule(obj)}, status=201)


class RuleScheduleDetailView(AttendanceView):
    @transaction.atomic
    def put(self, request, schedule_id):
        actor = schedule.require_schedule_access(request)
        corp_id = get_config().corp_id
        obj = AttendanceRuleSchedule.objects.select_for_update().filter(pk=schedule_id, corp_id=corp_id).first()
        if obj is None:
            raise NotFound("未找到该排班规则。")

        serializer = RuleScheduleSaveSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        d = serializer.validated_data
        first = _month_first(d["month"])

        if d["is_default"]:
            AttendanceRuleSchedule.objects.filter(
                corp_id=corp_id, month=first, is_default=True
            ).exclude(pk=obj.pk).update(is_default=False)

        obj.name = d["name"]
        obj.is_default = d["is_default"]
        obj.departments = [x.strip() for x in d["departments"] if x.strip()]
        obj.days = d["days"]
        obj.source_rule_id = d["source_rule_id"]
        obj.source_rule_name = d["source_rule_name"]
        obj.updated_by_employee = actor
        try:
            obj.save()
        except IntegrityError as exc:
            raise Conflict(f"该月份已存在同名排班规则「{d['name']}」。") from exc

        write_audit_log(
            object_type="ATTENDANCE_RULE_SCHEDULE",
            object_id=obj.pk,
            action="UPDATE",
            actor_employee=actor,
            request=request,
            after_data={"month": d["month"], "name": obj.name, "departments": obj.departments, "is_default": obj.is_default},
        )
        return Response({"data": _serialize_rule_schedule(obj)})

    @transaction.atomic
    def delete(self, request, schedule_id):
        actor = schedule.require_schedule_access(request)
        corp_id = get_config().corp_id
        obj = AttendanceRuleSchedule.objects.select_for_update().filter(pk=schedule_id, corp_id=corp_id).first()
        if obj is None:
            raise NotFound("未找到该排班规则。")
        name, month_str = obj.name, obj.month.strftime("%Y-%m")
        obj.delete()
        write_audit_log(
            object_type="ATTENDANCE_RULE_SCHEDULE",
            object_id=schedule_id,
            action="DELETE",
            actor_employee=actor,
            request=request,
            after_data={"month": month_str, "name": name},
        )
        return Response({"data": {"deleted": True}})

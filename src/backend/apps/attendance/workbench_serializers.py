"""新版考勤月表工作台请求参数校验。"""
import re
from decimal import Decimal

from rest_framework import serializers

from .models import AttendanceDayOverride

MONTH_RE = re.compile(r"^20\d{2}-(0[1-9]|1[0-2])$")
HHMM_RE = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")


class MatrixQuerySerializer(serializers.Serializer):
    month = serializers.RegexField(MONTH_RE)
    department = serializers.CharField(required=False, allow_blank=True, default="", max_length=250)
    search = serializers.CharField(required=False, allow_blank=True, default="", max_length=150)
    only_abnormal = serializers.BooleanField(required=False, default=False)
    include_empty = serializers.BooleanField(required=False, default=False)


class DayOverrideSaveSerializer(serializers.Serializer):
    user_id = serializers.CharField(max_length=64)
    work_date = serializers.DateField()
    punch_in = serializers.CharField(required=False, allow_blank=True, default="", max_length=10)
    punch_out = serializers.CharField(required=False, allow_blank=True, default="", max_length=10)
    work_hours = serializers.DecimalField(
        required=False, allow_null=True, default=None, max_digits=5, decimal_places=2,
        min_value=Decimal("0"), max_value=Decimal("24"),
    )
    status_override = serializers.ChoiceField(
        required=False, allow_blank=True, default="",
        choices=[c[0] for c in AttendanceDayOverride.StatusOverride.choices],
    )
    remark = serializers.CharField(required=False, allow_blank=True, default="", max_length=500)
    clear = serializers.BooleanField(required=False, default=False)

    def validate_punch_in(self, value):
        value = value.strip()
        if value and not HHMM_RE.match(value):
            raise serializers.ValidationError("上班时间格式需为 HH:MM（如 08:00）。")
        return value

    def validate_punch_out(self, value):
        value = value.strip()
        if value and not HHMM_RE.match(value):
            raise serializers.ValidationError("下班时间格式需为 HH:MM（如 17:30）。")
        return value


class SalaryAdjustmentSaveSerializer(serializers.Serializer):
    month = serializers.RegexField(MONTH_RE)
    user_id = serializers.CharField(max_length=64)
    base_salary = serializers.DecimalField(
        required=False, allow_null=True, default=None, max_digits=10, decimal_places=2,
        min_value=Decimal("0"), max_value=Decimal("1000000"),
    )
    full_attendance_bonus = serializers.DecimalField(
        required=False, allow_null=True, default=None, max_digits=10, decimal_places=2,
        min_value=Decimal("0"), max_value=Decimal("100000"),
    )
    bonus = serializers.DecimalField(
        required=False, allow_null=True, default=None, max_digits=10, decimal_places=2,
        min_value=Decimal("-100000"), max_value=Decimal("1000000"),
    )
    remark = serializers.CharField(required=False, allow_blank=True, default="", max_length=250)


class QuickSyncSerializer(serializers.Serializer):
    month = serializers.RegexField(MONTH_RE)
    sync_employees = serializers.BooleanField(required=False, default=False)


class WorkbenchConfigSaveSerializer(serializers.Serializer):
    default_base_salary = serializers.DecimalField(
        required=False, max_digits=10, decimal_places=2,
        min_value=Decimal("0"), max_value=Decimal("1000000"),
    )
    default_full_attendance_bonus = serializers.DecimalField(
        required=False, max_digits=10, decimal_places=2,
        min_value=Decimal("0"), max_value=Decimal("100000"),
    )
    auto_sync_employees = serializers.BooleanField(required=False)
    nightly_push_enabled = serializers.BooleanField(required=False)
    nightly_push_user_ids = serializers.ListField(
        child=serializers.CharField(max_length=64), required=False, max_length=50,
    )

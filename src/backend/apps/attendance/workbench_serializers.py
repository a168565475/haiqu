"""新版考勤月表工作台请求参数校验。"""
import re
from decimal import Decimal

from rest_framework import serializers

from apps.workshop_config.constants import FIXED_WORKSHOP_NAMES
from .models import AttendanceDayOverride

MONTH_RE = re.compile(r"^20\d{2}-(0[1-9]|1[0-2])$")
HHMM_RE = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")


class DirectoryQuerySerializer(serializers.Serializer):
    directory = serializers.CharField(
        required=False, default="all", max_length=110,
        help_text="ERP 目录节点。all 为全部，none 为未分配部门，部门用 UUID，车间用 workshop:车间名，未分配车间用 workshop:。",
    )

    def validate_directory(self, value):
        if value in ("all", "none", "workshop:"):
            return value
        if value.startswith("workshop:"):
            if value.removeprefix("workshop:") not in FIXED_WORKSHOP_NAMES:
                raise serializers.ValidationError("请选择有效的车间。")
            return value
        return str(serializers.UUIDField().to_internal_value(value))


class MatrixQuerySerializer(DirectoryQuerySerializer):
    month = serializers.RegexField(MONTH_RE)
    department = serializers.CharField(required=False, allow_blank=True, default="", max_length=250)
    search = serializers.CharField(required=False, allow_blank=True, default="", max_length=150)
    only_abnormal = serializers.BooleanField(required=False, default=False)
    include_empty = serializers.BooleanField(required=False, default=False)
    factory_only = serializers.BooleanField(required=False, default=True)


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
    fine_amount = serializers.DecimalField(
        required=False, allow_null=True, default=Decimal("0.00"), max_digits=10, decimal_places=2,
        min_value=Decimal("0.00"), max_value=Decimal("100000.00"),
    )
    fine_reason = serializers.CharField(required=False, allow_blank=True, default="", max_length=500)
    advance_amount = serializers.DecimalField(
        required=False, allow_null=True, default=Decimal("0.00"), max_digits=10, decimal_places=2,
        min_value=Decimal("0.00"), max_value=Decimal("100000.00"),
    )
    advance_reason = serializers.CharField(required=False, allow_blank=True, default="", max_length=500)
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


class DayAttachmentUploadSerializer(serializers.Serializer):
    user_id = serializers.CharField(max_length=64)
    work_date = serializers.DateField()
    file = serializers.FileField()
    caption = serializers.CharField(required=False, allow_blank=True, default="", max_length=200)


class SalaryAdjustmentSaveSerializer(serializers.Serializer):
    month = serializers.RegexField(MONTH_RE)
    user_id = serializers.CharField(max_length=64)
    pay_type = serializers.ChoiceField(choices=["HOURLY", "PIECE", "MIXED"], required=False, allow_null=True)
    base_salary = serializers.DecimalField(
        required=False, allow_null=True, default=None, max_digits=10, decimal_places=2,
        min_value=Decimal("0"), max_value=Decimal("1000000"),
    )
    full_attendance_bonus = serializers.DecimalField(
        required=False, allow_null=True, default=None, max_digits=10, decimal_places=2,
        min_value=Decimal("0"), max_value=Decimal("100000"),
    )
    social_security_personal = serializers.DecimalField(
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


class AttendanceMonthSubmitSerializer(serializers.Serializer):
    month = serializers.RegexField(MONTH_RE)
    action = serializers.ChoiceField(choices=["SUBMIT", "RECALL"], default="SUBMIT")
    remark = serializers.CharField(required=False, allow_blank=True, default="", max_length=500)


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
    sync_leave_to_wecom = serializers.BooleanField(required=False)
    contacts_secret = serializers.CharField(
        required=False, allow_blank=True, max_length=512, write_only=True, trim_whitespace=True
    )
    clear_contacts_secret = serializers.BooleanField(required=False)
    contacts_callback_token = serializers.RegexField(
        r"^[A-Za-z0-9]{1,32}$", required=False, allow_blank=True, write_only=True
    )
    contacts_callback_aes_key = serializers.RegexField(
        r"^[A-Za-z0-9]{43}$", required=False, allow_blank=True, write_only=True
    )

"""员工薪资档案、考勤扣款规则与工厂工资模块校验器。"""
import re
from decimal import Decimal

from rest_framework import serializers

from .models import EmployeePayrollProfile, PayrollBatch
from .workbench_serializers import DirectoryQuerySerializer

MONTH_RE = re.compile(r"^20\d{2}-(0[1-9]|1[0-2])$")


class DeductionRuleSaveSerializer(serializers.Serializer):
    included_departments = serializers.ListField(
        child=serializers.CharField(max_length=120), required=False, max_length=100
    )
    excluded_departments = serializers.ListField(
        child=serializers.CharField(max_length=120), required=False, max_length=100
    )
    workday_basis = serializers.ChoiceField(
        choices=["SCHEDULE", "FIXED_26", "FIXED_21_75"], required=False
    )
    default_full_attendance_bonus = serializers.DecimalField(
        max_digits=10, decimal_places=2, min_value=Decimal("0"), max_value=Decimal("100000"), required=False
    )
    late_mode = serializers.ChoiceField(choices=["PER_MINUTE", "NONE", "FIXED", "FREE_THEN_FIXED"], required=False)
    late_grace_minutes = serializers.IntegerField(min_value=0, max_value=120, required=False)
    late_per_minute_amount = serializers.DecimalField(max_digits=8, decimal_places=2, min_value=Decimal("0"), required=False)
    late_free_times = serializers.IntegerField(min_value=0, max_value=31, required=False)
    late_amount = serializers.DecimalField(max_digits=8, decimal_places=2, min_value=Decimal("0"), required=False)
    early_mode = serializers.ChoiceField(choices=["PER_MINUTE", "NONE", "FIXED", "FREE_THEN_FIXED"], required=False)
    early_grace_minutes = serializers.IntegerField(min_value=0, max_value=120, required=False)
    early_per_minute_amount = serializers.DecimalField(max_digits=8, decimal_places=2, min_value=Decimal("0"), required=False)
    early_free_times = serializers.IntegerField(min_value=0, max_value=31, required=False)
    early_amount = serializers.DecimalField(max_digits=8, decimal_places=2, min_value=Decimal("0"), required=False)
    missing_free_patches = serializers.IntegerField(min_value=0, max_value=31, required=False)
    missing_mode = serializers.ChoiceField(choices=["HALF_DAY", "FIXED", "NONE"], required=False)
    missing_amount = serializers.DecimalField(max_digits=8, decimal_places=2, min_value=Decimal("0"), required=False)
    absent_mode = serializers.ChoiceField(choices=["DAILY_RATE", "MULTIPLIER", "FIXED", "NONE"], required=False)
    absent_multiplier = serializers.DecimalField(max_digits=4, decimal_places=2, min_value=Decimal("0"), max_value=Decimal("10"), required=False)
    absent_amount = serializers.DecimalField(max_digits=8, decimal_places=2, min_value=Decimal("0"), required=False)
    leave_mode = serializers.ChoiceField(choices=["OVER_REST_QUOTA", "DAILY_RATE", "FIXED", "NONE"], required=False)
    monthly_free_rest_days = serializers.IntegerField(min_value=0, max_value=31, required=False)
    leave_amount = serializers.DecimalField(max_digits=8, decimal_places=2, min_value=Decimal("0"), required=False)
    full_bonus_disqualifiers = serializers.ListField(
        child=serializers.ChoiceField(choices=["ABSENT", "LEAVE", "MISSING", "LATE", "EARLY"]),
        required=False,
    )
    full_bonus_max_late = serializers.IntegerField(min_value=0, max_value=31, required=False)
    full_bonus_max_early = serializers.IntegerField(min_value=0, max_value=31, required=False)


class EmployeePayrollProfileQuerySerializer(serializers.Serializer):
    scope = serializers.ChoiceField(choices=["all", "factory", "non_factory", "left"], required=False, default="factory")
    search = serializers.CharField(required=False, allow_blank=True, default="", max_length=150)
    department = serializers.CharField(required=False, allow_blank=True, default="", max_length=150)


class EmployeeEmploymentStatusSerializer(serializers.Serializer):
    action = serializers.ChoiceField(choices=["LEAVE", "REINSTATE"])
    left_at = serializers.DateField(required=False, allow_null=True)
    sync_to_wecom = serializers.BooleanField(required=False, default=True)


class EmployeePayrollProfileItemSerializer(serializers.Serializer):
    employee_id = serializers.UUIDField()
    is_factory_payroll = serializers.BooleanField(allow_null=True, required=False)
    pay_type = serializers.ChoiceField(choices=EmployeePayrollProfile.PayType.choices, required=False)
    base_salary = serializers.DecimalField(
        max_digits=10, decimal_places=2, min_value=Decimal("0"), max_value=Decimal("1000000"), required=False
    )
    full_attendance_bonus = serializers.DecimalField(
        max_digits=10, decimal_places=2, min_value=Decimal("0"), max_value=Decimal("100000"),
        allow_null=True, required=False,
    )
    social_security_personal = serializers.DecimalField(
        max_digits=10, decimal_places=2, min_value=Decimal("0"), max_value=Decimal("100000"), required=False
    )
    income_tax_enabled = serializers.BooleanField(required=False)
    special_additional_deduction = serializers.DecimalField(
        max_digits=10, decimal_places=2, min_value=Decimal("0"), max_value=Decimal("100000"), required=False
    )
    payroll_remark = serializers.CharField(max_length=250, allow_blank=True, required=False)


class EmployeePayrollProfileBulkSaveSerializer(serializers.Serializer):
    items = EmployeePayrollProfileItemSerializer(many=True, min_length=1, max_length=500)


class PayrollMonthQuerySerializer(DirectoryQuerySerializer):
    month = serializers.RegexField(MONTH_RE)
    department = serializers.CharField(required=False, allow_blank=True, default="", max_length=250)
    search = serializers.CharField(required=False, allow_blank=True, default="", max_length=150)


class PayrollGenerateSerializer(serializers.Serializer):
    month = serializers.RegexField(MONTH_RE)
    pay_date = serializers.DateField(required=False, allow_null=True)


class PayrollItemUpdateSerializer(serializers.Serializer):
    pay_type = serializers.ChoiceField(choices=EmployeePayrollProfile.PayType.choices, required=False)
    base_salary = serializers.DecimalField(max_digits=10, decimal_places=2, min_value=Decimal("0"), required=False)
    piece_work_amount = serializers.DecimalField(max_digits=10, decimal_places=2, min_value=Decimal("0"), required=False)
    bonus_amount = serializers.DecimalField(max_digits=10, decimal_places=2, min_value=Decimal("-100000"), required=False)
    overtime_amount = serializers.DecimalField(max_digits=10, decimal_places=2, min_value=Decimal("0"), required=False)
    full_attendance_bonus = serializers.DecimalField(max_digits=10, decimal_places=2, min_value=Decimal("0"), required=False)
    attendance_deduction = serializers.DecimalField(max_digits=10, decimal_places=2, min_value=Decimal("0"), required=False)
    fine_amount = serializers.DecimalField(max_digits=10, decimal_places=2, min_value=Decimal("0"), required=False)
    social_security_amount = serializers.DecimalField(max_digits=10, decimal_places=2, min_value=Decimal("0"), required=False)
    special_additional_deduction = serializers.DecimalField(max_digits=10, decimal_places=2, min_value=Decimal("0"), required=False)
    income_tax_amount = serializers.DecimalField(max_digits=10, decimal_places=2, min_value=Decimal("0"), required=False)
    reset_income_tax = serializers.BooleanField(required=False, default=False)
    post_tax_deduction = serializers.DecimalField(max_digits=10, decimal_places=2, min_value=Decimal("0"), required=False)
    remark = serializers.CharField(max_length=500, allow_blank=True, required=False)


class PayrollBatchStatusSerializer(serializers.Serializer):
    month = serializers.RegexField(MONTH_RE)
    status = serializers.ChoiceField(choices=PayrollBatch.Status.choices)
    pay_date = serializers.DateField(required=False, allow_null=True)
    remark = serializers.CharField(max_length=500, allow_blank=True, required=False)

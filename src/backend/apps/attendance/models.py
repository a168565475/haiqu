from decimal import Decimal

from django.db import models
from django.db.models import Q
from django.db.models.functions import Lower

from apps.core.models import TimeStampedModel


class AttendanceMonth(TimeStampedModel):
    corp_id = models.CharField(max_length=100)
    month = models.CharField(max_length=7)
    active_run = models.ForeignKey("AttendanceSyncRun", null=True, blank=True, on_delete=models.PROTECT,
                                   related_name="visible_months")
    current_run = models.ForeignKey("AttendanceSyncRun", null=True, blank=True, on_delete=models.PROTECT,
                                    related_name="advancing_months")
    submitted_at = models.DateTimeField(null=True, blank=True)
    submitted_by_employee = models.ForeignKey(
        "organizations.Employee",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="attendance_months_submitted",
    )
    submission_remark = models.CharField(max_length=500, blank=True)

    class Meta:
        db_table = "attendance_month"
        constraints = [models.UniqueConstraint(fields=["corp_id", "month"], name="attendance_corp_month_unique")]
        default_permissions = ()
        permissions = [
            ("view_attendance", "查看考勤"),
            ("sync_attendance", "同步考勤"),
            ("manage_schedule", "设置月度上班时间"),
            ("view_payroll", "查看工厂工资"),
            ("manage_payroll", "管理工厂工资与薪资档案"),
        ]


class AttendanceSyncRun(TimeStampedModel):
    class Status(models.TextChoices):
        PENDING = "PENDING", "待开始"
        RUNNING = "RUNNING", "进行中"
        FAILED = "FAILED", "失败可重试"
        SUCCESS = "SUCCESS", "成功"
        INVALIDATED = "INVALIDATED", "已失效"

    period = models.ForeignKey(AttendanceMonth, on_delete=models.PROTECT, related_name="runs")
    idempotency_key = models.UUIDField(unique=True)
    config_version = models.CharField(max_length=64)
    requested_by = models.CharField(max_length=64)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDING)
    steps = models.JSONField(default=list)
    completed_steps = models.PositiveIntegerField(default=0)
    roster = models.JSONField(default=dict)
    scope = models.JSONField(default=dict)
    scanned_members = models.PositiveIntegerField(default=0)
    lease_token = models.UUIDField(null=True, blank=True)
    lease_expires_at = models.DateTimeField(null=True, blank=True)
    error_code = models.CharField(max_length=80, blank=True)
    error_message = models.CharField(max_length=250, blank=True)
    retry_after = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "attendance_sync_run"
        default_permissions = ()
        constraints = [models.CheckConstraint(condition=Q(status__in=["PENDING", "RUNNING", "FAILED", "SUCCESS", "INVALIDATED"]),
                                             name="attendance_run_status_valid")]


class AttendancePerson(TimeStampedModel):
    corp_id = models.CharField(max_length=100)
    user_id = models.CharField(max_length=64)

    class Meta:
        db_table = "attendance_person"
        default_permissions = ()
        constraints = [models.UniqueConstraint("corp_id", Lower("user_id"), name="attendance_person_identity")]


class AttendanceMember(TimeStampedModel):
    run = models.ForeignKey(AttendanceSyncRun, on_delete=models.PROTECT, related_name="members")
    person = models.ForeignKey(AttendancePerson, on_delete=models.PROTECT, related_name="snapshots")
    user_id = models.CharField(max_length=64)
    name = models.CharField(max_length=150, blank=True)

    class Meta:
        db_table = "attendance_member"
        default_permissions = ()
        constraints = [models.UniqueConstraint(fields=["run", "person"], name="attendance_run_person_unique")]
        indexes = [models.Index(fields=["run", "user_id"], name="attendance_member_user_idx")]


class AttendanceRecord(TimeStampedModel):
    run = models.ForeignKey(AttendanceSyncRun, on_delete=models.PROTECT, related_name="records")
    kind = models.CharField(max_length=10, choices=[("raw", "打卡"), ("daily", "日报"), ("monthly", "月报")])
    step_index = models.PositiveIntegerField()
    row_index = models.PositiveIntegerField()
    user_id = models.CharField(max_length=64)
    date = models.DateField()
    payload = models.JSONField()

    class Meta:
        db_table = "attendance_record"
        default_permissions = ()
        constraints = [models.UniqueConstraint(fields=["run", "step_index", "row_index"], name="attendance_record_step_row"),
                       models.CheckConstraint(condition=Q(kind__in=["raw", "daily", "monthly"]), name="attendance_record_kind_valid")]
        indexes = [models.Index(fields=["run", "kind", "date", "user_id"], name="attendance_record_query_idx")]


class AttendanceRuleSchedule(TimeStampedModel):
    """按部门生效的多套月度排班规则（不同车间/职能部门可独立设置上班时间与节假日）。"""

    corp_id = models.CharField(max_length=100)
    month = models.DateField()
    name = models.CharField(max_length=100)
    is_default = models.BooleanField(default=False)
    departments = models.JSONField(default=list)
    days = models.JSONField(default=list)
    source_rule_id = models.PositiveBigIntegerField(null=True, blank=True)
    source_rule_name = models.CharField(max_length=150, blank=True)
    updated_by_employee = models.ForeignKey(
        "organizations.Employee",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="rule_schedules_updated",
    )

    class Meta:
        db_table = "attendance_rule_schedule"
        default_permissions = ()
        ordering = ["-is_default", "name", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["corp_id", "month", "name"],
                name="attendance_rule_schedule_month_name_unique",
            ),
        ]


class PersonalPunch(TimeStampedModel):
    """员工选择的打卡时段及接口回执；企微最终分类仍取个人原始记录。"""

    class Status(models.TextChoices):
        PENDING = "PENDING", "提交中"
        ACCEPTED = "ACCEPTED", "企微已接收"
        UNKNOWN = "UNKNOWN", "回执待核对"
        REJECTED = "REJECTED", "企微未接收"

    employee = models.ForeignKey("organizations.Employee", on_delete=models.PROTECT, related_name="personal_punches")
    work_date = models.DateField()
    direction = models.CharField(max_length=3, choices=[("IN", "上班"), ("OUT", "下班")])
    quantity = models.PositiveBigIntegerField(null=True)
    report_rows = models.JSONField(default=list)
    submitted_at = models.DateTimeField()
    location = models.CharField(max_length=1024)
    status = models.CharField(max_length=8, choices=Status, default=Status.PENDING)

    class Meta:
        db_table = "attendance_personal_punch"
        default_permissions = ()
        indexes = [models.Index(fields=["employee", "work_date", "direction"], name="attendance_punch_slot_idx")]
        constraints = [models.CheckConstraint(
            condition=(Q(direction="IN", quantity__isnull=True) | Q(direction="OUT")),
            name="attendance_punch_direction_qty",
        )]


class AttendanceDayOverride(TimeStampedModel):
    """新版考勤月表的人工修正/补录层，不篡改企业微信原始快照。"""

    class StatusOverride(models.TextChoices):
        AUTO = "", "自动（按打卡）"
        NORMAL = "NORMAL", "正常出勤"
        LEAVE = "LEAVE", "请假（扣1天）"
        HALF_LEAVE = "HALF_LEAVE", "半天请假（扣0.5天）"
        OUTSIDE = "OUTSIDE", "外勤/出差"
        EXEMPT = "EXEMPT", "免扣/已核准"
        REST = "REST", "休息/轮休"
        ABSENT = "ABSENT", "缺勤（扣1天）"

    corp_id = models.CharField(max_length=100)
    user_id = models.CharField(max_length=64)
    work_date = models.DateField()
    punch_in = models.CharField(max_length=10, blank=True)
    punch_out = models.CharField(max_length=10, blank=True)
    work_hours = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)
    status_override = models.CharField(max_length=20, blank=True, choices=StatusOverride.choices, default="")
    fine_amount = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("0.00"))
    fine_reason = models.CharField(max_length=500, blank=True)
    advance_amount = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("0.00"))
    advance_reason = models.CharField(max_length=500, blank=True)
    remark = models.CharField(max_length=500, blank=True)
    updated_by_employee = models.ForeignKey(
        "organizations.Employee",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="attendance_overrides_updated",
    )

    class Meta:
        db_table = "attendance_day_override"
        default_permissions = ()
        constraints = [
            models.UniqueConstraint(fields=["corp_id", "user_id", "work_date"], name="attendance_day_override_unique"),
        ]
        indexes = [
            models.Index(fields=["corp_id", "work_date"], name="attendance_override_date_idx"),
        ]


class AttendanceDayAttachment(TimeStampedModel):
    """考勤单日处理/扣款凭证图片附件。"""

    override = models.ForeignKey(
        AttendanceDayOverride,
        on_delete=models.CASCADE,
        related_name="attachments",
    )
    business_file = models.ForeignKey(
        "files.BusinessFile",
        on_delete=models.PROTECT,
        related_name="attendance_day_attachments",
    )
    caption = models.CharField(max_length=200, blank=True)
    uploaded_by_employee = models.ForeignKey(
        "organizations.Employee",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="attendance_day_attachments_uploaded",
    )

    class Meta:
        db_table = "attendance_day_attachment"
        default_permissions = ()
        ordering = ("created_at",)


class AttendanceSalaryAdjustment(TimeStampedModel):
    """新版考勤月表的月度基础工资、全勤奖与奖金调整。"""

    corp_id = models.CharField(max_length=100)
    month = models.CharField(max_length=7)
    user_id = models.CharField(max_length=64)
    base_salary = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("3000.00"))
    full_attendance_bonus = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("100.00"))
    bonus = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("0.00"))
    remark = models.CharField(max_length=250, blank=True)
    updated_by_employee = models.ForeignKey(
        "organizations.Employee",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="attendance_salary_adjustments_updated",
    )

    class Meta:
        db_table = "attendance_salary_adjustment"
        default_permissions = ()
        constraints = [
            models.UniqueConstraint(fields=["corp_id", "month", "user_id"], name="attendance_salary_adj_unique"),
        ]


def default_social_security_scheme():
    return {
        "pension_company": 819.52,
        "pension_personal": 409.76,
        "unemployment_company": 25.61,
        "unemployment_personal": 25.61,
        "injury_company": 115.25,
        "medical_company": 384.15,
        "medical_personal": 102.44,
    }


def default_tax_scheme():
    return {
        "enabled": True,
        "monthly_threshold": 5000.0,
    }


class AttendanceWorkbenchConfig(TimeStampedModel):
    """新版考勤月表的全局计薪默认项与夜间推送配置。"""

    corp_id = models.CharField(max_length=100, unique=True)
    default_base_salary = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("3000.00"))
    default_full_attendance_bonus = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("100.00"))
    auto_sync_employees = models.BooleanField(default=True)
    nightly_push_enabled = models.BooleanField(default=True)
    nightly_push_user_ids = models.JSONField(default=list)
    cached_wecom_rules = models.JSONField(default=list)
    sync_leave_to_wecom = models.BooleanField(default=True)
    contacts_secret_ciphertext = models.TextField(blank=True)
    contacts_callback_token_ciphertext = models.TextField(blank=True)
    contacts_callback_aes_key_ciphertext = models.TextField(blank=True)
    social_security_scheme = models.JSONField(default=default_social_security_scheme)
    tax_scheme = models.JSONField(default=default_tax_scheme)

    class Meta:
        db_table = "attendance_workbench_config"
        default_permissions = ()


DEFAULT_FACTORY_INCLUDED_DEPTS = [
    "生产部",
    "装配车间",
    "缝纫车间",
    "金工车间",
    "剪裁",
    "PMC",
    "仓库",
    "仓储部",
    "计划跟单",
    "外协",
    "技术品质部",
    "技术部",
    "品质部",
    "财务部",
    "行政人事部",
    "行政部",
    "采购部",
]

DEFAULT_FACTORY_EXCLUDED_DEPTS = [
    "超群业务部",
    "业务部",
    "中台",
    "总经办",
    "技术支持",
]


def default_included_depts():
    return list(DEFAULT_FACTORY_INCLUDED_DEPTS)


def default_excluded_depts():
    return list(DEFAULT_FACTORY_EXCLUDED_DEPTS)


def default_full_bonus_disqualifiers():
    return ["ABSENT", "LEAVE", "MISSING"]


class EmployeePayrollProfile(TimeStampedModel):
    """员工工厂发薪档案（仅针对工厂发薪人员设置，不影响全公司 ERP 权限）。"""

    class PayType(models.TextChoices):
        HOURLY = "HOURLY", "计时"
        PIECE = "PIECE", "计件"
        MIXED = "MIXED", "计时+计件"

    employee = models.OneToOneField(
        "organizations.Employee",
        on_delete=models.CASCADE,
        related_name="payroll_profile",
    )
    # None 表示按部门白名单自动判定；True/False 表示单人手动覆写
    is_factory_payroll = models.BooleanField(null=True, blank=True, default=None)
    pay_type = models.CharField(max_length=16, choices=PayType.choices, default=PayType.HOURLY)
    base_salary = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("0.00"))
    full_attendance_bonus = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    social_security_personal = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("0.00"))
    income_tax_enabled = models.BooleanField(default=True)
    special_additional_deduction = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("0.00"))
    payroll_remark = models.CharField(max_length=250, blank=True)
    updated_by_employee = models.ForeignKey(
        "organizations.Employee",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="payroll_profiles_updated",
    )

    class Meta:
        db_table = "attendance_employee_payroll_profile"
        default_permissions = ()


class AttendanceDeductionRule(TimeStampedModel):
    """工厂考勤部门范围与可配置扣款规则（人事定标准后在页面随时修改生效）。"""

    corp_id = models.CharField(max_length=100, unique=True)
    included_departments = models.JSONField(default=default_included_depts)
    excluded_departments = models.JSONField(default=default_excluded_depts)
    workday_basis = models.CharField(
        max_length=20,
        choices=[
            ("SCHEDULE", "按当月应出勤天数"),
            ("FIXED_26", "固定 26 天"),
            ("FIXED_21_75", "固定 21.75 天"),
        ],
        default="SCHEDULE",
    )
    default_full_attendance_bonus = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("100.00"))

    # 迟到（默认：5分钟内不算迟到，超出1元/分钟）
    late_mode = models.CharField(
        max_length=20,
        choices=[
            ("PER_MINUTE", "按分钟扣款"),
            ("NONE", "不扣款"),
            ("FIXED", "每次固定扣款"),
            ("FREE_THEN_FIXED", "超次后每次扣款"),
        ],
        default="PER_MINUTE",
    )
    late_grace_minutes = models.PositiveSmallIntegerField(default=5)
    late_per_minute_amount = models.DecimalField(max_digits=8, decimal_places=2, default=Decimal("1.00"))
    late_free_times = models.PositiveSmallIntegerField(default=0)
    late_amount = models.DecimalField(max_digits=8, decimal_places=2, default=Decimal("0.00"))

    # 早退（默认：1元/分钟）
    early_mode = models.CharField(
        max_length=20,
        choices=[
            ("PER_MINUTE", "按分钟扣款"),
            ("NONE", "不扣款"),
            ("FIXED", "每次固定扣款"),
            ("FREE_THEN_FIXED", "超次后每次扣款"),
        ],
        default="PER_MINUTE",
    )
    early_grace_minutes = models.PositiveSmallIntegerField(default=0)
    early_per_minute_amount = models.DecimalField(max_digits=8, decimal_places=2, default=Decimal("1.00"))
    early_free_times = models.PositiveSmallIntegerField(default=0)
    early_amount = models.DecimalField(max_digits=8, decimal_places=2, default=Decimal("0.00"))

    # 缺卡（每月可免费补卡 3 次，超出才扣）
    missing_free_patches = models.PositiveSmallIntegerField(default=3)
    missing_mode = models.CharField(
        max_length=20,
        choices=[("HALF_DAY", "每次扣0.5天日薪"), ("FIXED", "每次固定扣款"), ("NONE", "不扣款")],
        default="HALF_DAY",
    )
    missing_amount = models.DecimalField(max_digits=8, decimal_places=2, default=Decimal("0.00"))

    # 旷工（默认：旷工1天扣3天工资）
    absent_mode = models.CharField(
        max_length=20,
        choices=[("DAILY_RATE", "按日薪扣1倍"), ("MULTIPLIER", "按日薪倍数扣款"), ("FIXED", "每天固定扣款"), ("NONE", "不扣款")],
        default="MULTIPLIER",
    )
    absent_multiplier = models.DecimalField(max_digits=4, decimal_places=2, default=Decimal("3.00"))
    absent_amount = models.DecimalField(max_digits=8, decimal_places=2, default=Decimal("0.00"))

    # 请假（默认：月内休息额度内不扣钱，超出按基本工资日薪扣）
    leave_mode = models.CharField(
        max_length=20,
        choices=[
            ("OVER_REST_QUOTA", "月内休息不扣，超出按日薪扣"),
            ("DAILY_RATE", "按请假天数折算日薪"),
            ("FIXED", "每天固定扣款"),
            ("NONE", "不扣款"),
        ],
        default="OVER_REST_QUOTA",
    )
    monthly_free_rest_days = models.PositiveSmallIntegerField(default=4)
    leave_amount = models.DecimalField(max_digits=8, decimal_places=2, default=Decimal("0.00"))

    # 全勤奖取消条件（ABSENT / LEAVE / MISSING / LATE / EARLY）
    full_bonus_disqualifiers = models.JSONField(default=default_full_bonus_disqualifiers)
    full_bonus_max_late = models.PositiveSmallIntegerField(default=0)
    full_bonus_max_early = models.PositiveSmallIntegerField(default=0)

    updated_by_employee = models.ForeignKey(
        "organizations.Employee",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="deduction_rules_updated",
    )

    class Meta:
        db_table = "attendance_deduction_rule"
        default_permissions = ()


class PayrollBatch(TimeStampedModel):
    """工厂月度工资发薪批次（默认次月 25 日发上月工资）。"""

    class Status(models.TextChoices):
        DRAFT = "DRAFT", "草稿核算"
        CONFIRMED = "CONFIRMED", "已核对锁定"
        PAID = "PAID", "已发放"

    corp_id = models.CharField(max_length=100)
    month = models.CharField(max_length=7)
    pay_date = models.DateField()
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.DRAFT)
    remark = models.CharField(max_length=500, blank=True)
    confirmed_at = models.DateTimeField(null=True, blank=True)
    confirmed_by_employee = models.ForeignKey(
        "organizations.Employee",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="payroll_batches_confirmed",
    )
    paid_at = models.DateTimeField(null=True, blank=True)
    paid_by_employee = models.ForeignKey(
        "organizations.Employee",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="payroll_batches_paid",
    )

    class Meta:
        db_table = "attendance_payroll_batch"
        default_permissions = ()
        constraints = [
            models.UniqueConstraint(fields=["corp_id", "month"], name="attendance_payroll_batch_unique"),
        ]


class PayrollItem(TimeStampedModel):
    """工厂月度工资明细（实发为应发减个人社保、个税和税后扣减）。"""

    batch = models.ForeignKey(PayrollBatch, on_delete=models.CASCADE, related_name="items")
    employee = models.ForeignKey(
        "organizations.Employee",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="payroll_items",
    )
    user_id = models.CharField(max_length=64)
    employee_name = models.CharField(max_length=150)
    department_name = models.CharField(max_length=250, blank=True)
    pay_type = models.CharField(
        max_length=16,
        choices=EmployeePayrollProfile.PayType.choices,
        default=EmployeePayrollProfile.PayType.HOURLY,
    )

    # 考勤统计快照
    required_days = models.DecimalField(max_digits=5, decimal_places=2, default=Decimal("26.00"))
    attendance_days = models.DecimalField(max_digits=5, decimal_places=2, default=Decimal("0.00"))
    total_hours = models.DecimalField(max_digits=7, decimal_places=2, default=Decimal("0.00"))
    late_count = models.PositiveIntegerField(default=0)
    early_count = models.PositiveIntegerField(default=0)
    missing_count = models.PositiveIntegerField(default=0)
    absent_days = models.DecimalField(max_digits=5, decimal_places=2, default=Decimal("0.00"))
    leave_days = models.DecimalField(max_digits=5, decimal_places=2, default=Decimal("0.00"))

    # 工资构成项
    base_salary = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("0.00"))
    piece_work_amount = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("0.00"))
    piece_work_source = models.CharField(
        max_length=20,
        choices=[("MANUAL", "手工填写"), ("REPORTING", "报工自动汇总")],
        default="MANUAL",
    )
    bonus_amount = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("0.00"))
    overtime_amount = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("0.00"))
    full_attendance_bonus = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("0.00"))
    attendance_deduction = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("0.00"))
    attendance_deduction_detail = models.JSONField(default=dict)
    fine_amount = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("0.00"))
    gross_salary = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("0.00"))
    social_security_amount = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("0.00"))
    social_security_company = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("0.00"))
    special_additional_deduction = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("0.00"))
    income_tax_amount = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("0.00"))
    manual_income_tax = models.BooleanField(default=False)
    post_tax_deduction = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("0.00"))
    net_salary = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("0.00"))

    # 标记是否人工覆写了自动计算的全勤奖/考勤扣款，刷新考勤时避免覆盖人工调整
    manual_full_bonus = models.BooleanField(default=False)
    manual_deduction = models.BooleanField(default=False)
    remark = models.CharField(max_length=500, blank=True)
    updated_by_employee = models.ForeignKey(
        "organizations.Employee",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="payroll_items_updated",
    )

    class Meta:
        db_table = "attendance_payroll_item"
        default_permissions = ()
        constraints = [
            models.UniqueConstraint(fields=["batch", "user_id"], name="attendance_payroll_item_unique"),
        ]
        ordering = ["department_name", "employee_name", "user_id"]

    def recalculate_gross(self):
        gross = (
            Decimal(self.base_salary)
            + Decimal(self.piece_work_amount)
            + Decimal(self.bonus_amount)
            + Decimal(self.overtime_amount)
            + Decimal(self.full_attendance_bonus)
            - Decimal(self.attendance_deduction)
            - Decimal(self.fine_amount)
        )
        self.gross_salary = max(Decimal("0.00"), gross).quantize(Decimal("0.01"))
        return self.gross_salary

    def recalculate_net(self):
        self.recalculate_gross()
        total = (
            Decimal(self.gross_salary)
            - Decimal(self.social_security_amount)
            - Decimal(self.income_tax_amount)
            - Decimal(self.post_tax_deduction)
        )
        self.net_salary = max(Decimal("0.00"), total).quantize(Decimal("0.01"))
        return self.net_salary

"""企业智能体的数据表：会话、每一问、每一步查询、记忆和叫法、设置。库里存真名，发给模型前才换成代号。"""
from decimal import Decimal

from django.conf import settings
from django.db import models
from django.db.models import Q
from django.db.models.functions import Lower

from apps.ai_gateway.money import yuan
from apps.core.models import TimeStampedModel


class Conversation(TimeStampedModel):
    employee = models.ForeignKey("organizations.Employee", on_delete=models.CASCADE, related_name="assistant_conversations")
    # 管理员切换成某员工身份时的测试对话：按该员工的权限查，但只有这位管理员看得到。
    tested_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.CASCADE, related_name="+")
    title = models.CharField(max_length=100)
    customer_codes = models.JSONField(default=dict, blank=True)  # 客户 ID → 代号编号，隔天接着聊时代号不变
    last_turn_at = models.DateTimeField()

    class Meta:
        db_table = "assistant_conversation"
        ordering = ["-last_turn_at", "-id"]
        indexes = [models.Index(fields=["employee", "-last_turn_at"], name="assistant_conv_employee_idx")]

    def __str__(self):
        return self.title


class TurnStatus(models.TextChoices):
    QUEUED = "QUEUED", "排队中"
    RUNNING = "RUNNING", "处理中"
    DONE = "DONE", "已回答"
    STOPPED = "STOPPED", "已停止"
    FAILED = "FAILED", "没有答完"
    INTERRUPTED = "INTERRUPTED", "中断"


ACTIVE_STATUSES = (TurnStatus.QUEUED, TurnStatus.RUNNING)


class IssueKind(models.TextChoices):
    MISSING_TOOL = "MISSING_TOOL", "缺工具"
    ALIAS = "ALIAS", "听错叫法"
    DATA = "DATA", "ERP 数据没录"
    MODEL = "MODEL", "模型答错"
    NOT_AN_ISSUE = "NOT_AN_ISSUE", "答得没错"


class Turn(TimeStampedModel):
    conversation = models.ForeignKey(Conversation, on_delete=models.CASCADE, related_name="turns")
    number = models.PositiveIntegerField()
    question = models.TextField()
    page_path = models.CharField(max_length=300, blank=True)  # 提问时正开着的页面，只作线索
    about = models.JSONField(null=True, blank=True)  # 接着哪条消息问的，见 messages.quoted
    status = models.CharField(max_length=12, choices=TurnStatus.choices, default=TurnStatus.QUEUED)
    stop_requested = models.BooleanField(default=False)
    lease_owner = models.UUIDField(null=True, blank=True)
    lease_expires_at = models.DateTimeField(null=True, blank=True)
    started_at = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)
    answer = models.TextField(blank=True)
    error = models.CharField(max_length=300, blank=True)  # 给员工看的说明
    links = models.JSONField(default=dict, blank=True)  # 单号 → 页面地址，只含工具结果里出现过的
    actions = models.JSONField(default=list, blank=True)  # 打开页面：[{title, path, now, guide}]
    followups = models.JSONField(null=True, blank=True)  # 下一步按钮：[{key, title, ask, page, number, guide, used_at}]
    warnings = models.JSONField(default=list, blank=True)
    unverified = models.JSONField(default=list, blank=True)  # 对不上来源的单号和数字
    stop_reason = models.CharField(max_length=20, blank=True)
    model_name = models.CharField(max_length=100, blank=True)
    reasoning_effort = models.CharField(max_length=20, blank=True)
    prompt_version = models.CharField(max_length=50, blank=True)
    input_tokens = models.PositiveIntegerField(default=0)
    cached_tokens = models.PositiveIntegerField(default=0)
    output_tokens = models.PositiveIntegerField(default=0)
    cost_usd = models.DecimalField(max_digits=12, decimal_places=6, default=Decimal(0))
    first_text_ms = models.PositiveIntegerField(null=True, blank=True)
    latency_ms = models.PositiveIntegerField(default=0)
    # 员工点“答得不对”后才给管理员看。
    reported_at = models.DateTimeField(null=True, blank=True)
    report_note = models.CharField(max_length=500, blank=True)
    useful_at = models.DateTimeField(null=True, blank=True)  # 点了“有用”：这一问的问法去掉名字和单号后，可以给管理员当例子
    issue_kind = models.CharField(max_length=20, choices=IssueKind.choices, blank=True)
    issue_note = models.CharField(max_length=500, blank=True)
    issue_closed_at = models.DateTimeField(null=True, blank=True)
    issue_closed_by = models.ForeignKey("organizations.Employee", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        db_table = "assistant_turn"
        ordering = ["conversation", "number"]
        constraints = [
            models.UniqueConstraint(fields=["conversation", "number"], name="assistant_turn_number_uniq"),
            models.UniqueConstraint(fields=["conversation"], condition=Q(status__in=["QUEUED", "RUNNING"]), name="assistant_turn_one_active"),
            models.CheckConstraint(condition=Q(status__in=TurnStatus.values), name="assistant_turn_status_valid"),
        ]
        indexes = [
            models.Index(fields=["created_at"], condition=Q(status__in=["QUEUED", "RUNNING"]), name="assistant_turn_active_idx"),
            models.Index(fields=["created_at"], name="assistant_turn_created_idx"),
            models.Index(fields=["reported_at"], condition=Q(reported_at__isnull=False), name="assistant_turn_reported_idx"),
        ]

    def __str__(self):
        return self.question[:50]


class Step(TimeStampedModel):
    """一次查询。结果原文保留 30 天，之后清空，只留查了什么和查到几条。"""

    turn = models.ForeignKey(Turn, on_delete=models.CASCADE, related_name="steps")
    position = models.PositiveSmallIntegerField()
    round = models.PositiveSmallIntegerField()  # 第几轮；同一轮的几次查询要一起还给模型
    call_id = models.CharField(max_length=100)
    tool = models.CharField(max_length=50)
    arguments = models.TextField(blank=True)
    result = models.JSONField(null=True, blank=True)
    row_count = models.PositiveIntegerField(null=True, blank=True)
    succeeded = models.BooleanField(default=True)
    milliseconds = models.PositiveIntegerField(default=0)

    class Meta:
        db_table = "assistant_step"
        ordering = ["turn", "position"]
        constraints = [models.UniqueConstraint(fields=["turn", "position"], name="assistant_step_position_uniq")]

    def __str__(self):
        return self.tool


class DailyUsage(TimeStampedModel):
    """每人每天问了几次、花了多少。单独记，员工删了对话也不会把当天的额度清零。"""

    employee = models.ForeignKey("organizations.Employee", on_delete=models.CASCADE, related_name="+")
    day = models.DateField()
    questions = models.PositiveIntegerField(default=0)
    cost_usd = models.DecimalField(max_digits=12, decimal_places=6, default=Decimal(0))

    class Meta:
        db_table = "assistant_daily_usage"
        constraints = [models.UniqueConstraint(fields=["employee", "day"], name="assistant_usage_day_uniq")]

    def __str__(self):
        return f"{self.employee_id} {self.day}"


class Memory(TimeStampedModel):
    """员工让记住的习惯，存的是他的原话。只有本人能看；一直留到本人删除。"""

    employee = models.ForeignKey("organizations.Employee", on_delete=models.CASCADE, related_name="+")
    turn = models.ForeignKey(Turn, null=True, blank=True, on_delete=models.SET_NULL, related_name="memories")  # 哪一问里说的
    text = models.CharField(max_length=100)
    last_used_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "assistant_memory"
        ordering = ["created_at", "id"]
        constraints = [models.UniqueConstraint(fields=["employee", "text"], name="assistant_memory_text_uniq")]

    def __str__(self):
        return self.text


class AliasStatus(models.TextChoices):
    PRIVATE = "PRIVATE", "只对本人生效"
    PROPOSED = "PROPOSED", "待审核"
    APPROVED = "APPROVED", "全厂可用"
    REJECTED = "REJECTED", "没通过，仍对本人生效"


class Alias(TimeStampedModel):
    """叫法：“大黑管”在 ERP 里是哪种料。只换查询用的词，不带来任何权限。"""

    employee = models.ForeignKey("organizations.Employee", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")  # 谁提的
    turn = models.ForeignKey(Turn, null=True, blank=True, on_delete=models.SET_NULL, related_name="aliases")
    phrase = models.CharField(max_length=30)
    meaning = models.CharField(max_length=60)
    status = models.CharField(max_length=10, choices=AliasStatus.choices, default=AliasStatus.PRIVATE)
    reviewed_by = models.ForeignKey("organizations.Employee", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    reviewed_at = models.DateTimeField(null=True, blank=True)
    last_used_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "assistant_alias"
        ordering = ["created_at", "id"]
        constraints = [
            models.UniqueConstraint("employee", Lower("phrase"), condition=~Q(status="APPROVED"), name="assistant_alias_own_uniq"),
            models.UniqueConstraint(Lower("phrase"), condition=Q(status="APPROVED"), name="assistant_alias_company_uniq"),
            models.CheckConstraint(condition=Q(status__in=AliasStatus.values), name="assistant_alias_status_valid"),
        ]

    def __str__(self):
        return f"{self.phrase} = {self.meaning}"


class RoleNoteKind(models.TextChoices):
    NOTE = "NOTE", "岗位说明"
    ALIAS = "ALIAS", "岗位叫法"
    WAY = "WAY", "做法"  # 程序从办成的事里拼出来提的，见 ways.py；页面上不能新写


class RoleNoteStatus(models.TextChoices):
    PROPOSED = "PROPOSED", "待审核"
    APPROVED = "APPROVED", "生效"
    REJECTED = "REJECTED", "没通过"
    DISABLED = "DISABLED", "停用"


class RoleNote(TimeStampedModel):
    """岗位知识：同一个岗位的人都按它来查、来答。管理员通过才生效，见 ``role_notes.py``。"""

    kind = models.CharField(max_length=10, choices=RoleNoteKind.choices)
    phrase = models.CharField(max_length=30, blank=True)  # 只有叫法才有
    text = models.CharField(max_length=200)  # 说明的原文，或叫法在 ERP 里的名称
    roles = models.ManyToManyField("organizations.RoleProfile", blank=True, related_name="+", db_table="assistant_role_note_role")
    everyone = models.BooleanField(default=False)  # 对所有有岗位的人生效
    status = models.CharField(max_length=10, choices=RoleNoteStatus.choices, default=RoleNoteStatus.PROPOSED)
    employee = models.ForeignKey("organizations.Employee", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")  # 谁写的、谁提的
    turn = models.ForeignKey(Turn, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")  # 从哪条错题来的
    memory = models.OneToOneField(Memory, null=True, blank=True, on_delete=models.SET_NULL, related_name="role_note")  # 员工提议的那条习惯
    alias = models.OneToOneField(Alias, null=True, blank=True, on_delete=models.SET_NULL, related_name="role_note")  # 员工提议的那条叫法
    way = models.JSONField(null=True, blank=True)  # 只有做法才有：{role, tools, action, clicked}，都是程序登记的名字；改了字也认得是同一条
    reviewed_by = models.ForeignKey("organizations.Employee", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    reviewed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "assistant_role_note"
        ordering = ["created_at", "id"]
        constraints = [models.CheckConstraint(condition=Q(kind__in=RoleNoteKind.values, status__in=RoleNoteStatus.values),
                                              name="assistant_role_note_valid")]

    def __str__(self):
        return f"{self.phrase} = {self.text}" if self.phrase else self.text


class Way(TimeStampedModel):
    """一次办成的事：先查了哪几样，最后办了什么。只有程序登记的名字，没有原话、单号、客户和数量，也不连到那一问。保留 180 天。"""

    employee = models.ForeignKey("organizations.Employee", on_delete=models.CASCADE, related_name="+")
    role_code = models.CharField(max_length=50)
    tools = models.JSONField()  # 用过的查询，按先后，去掉重复
    action = models.CharField(max_length=30)  # 见 ways.DEEDS
    clicked = models.JSONField(default=list, blank=True)  # 点过的下一步按钮

    class Meta:
        db_table = "assistant_way"
        ordering = ["created_at", "id"]
        indexes = [models.Index(fields=["created_at"], name="assistant_way_created_idx")]

    def __str__(self):
        return f"{self.role_code}：{'、'.join(self.tools)} → {self.action}"


class FileKind(models.TextChoices):
    UPLOAD = "UPLOAD", "上传"
    EXPORT = "EXPORT", "导出"


class FileState(models.TextChoices):
    NEW = "NEW", "还没读"
    READY = "READY", "可用"
    FAILED = "FAILED", "读不了"


class AssistantFile(TimeStampedModel):
    """上传和导出的文件。只有本人能用，30 天后删除；内容在磁盘上，见 ``files.py``。"""

    employee = models.ForeignKey("organizations.Employee", on_delete=models.CASCADE, related_name="+")
    tested_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.CASCADE, related_name="+")
    conversation = models.ForeignKey(Conversation, null=True, blank=True, on_delete=models.CASCADE, related_name="files")
    turn = models.ForeignKey(Turn, null=True, blank=True, on_delete=models.CASCADE, related_name="files")
    kind = models.CharField(max_length=10, choices=FileKind.choices)
    number = models.PositiveSmallIntegerField(null=True, blank=True)  # 这个对话里的第几个附件，模型用它指是哪个文件
    name = models.CharField(max_length=255)
    suffix = models.CharField(max_length=10)
    size_bytes = models.PositiveIntegerField(default=0)
    content_hash = models.CharField(max_length=64, blank=True)
    scan_status = models.CharField(max_length=20, blank=True)
    state = models.CharField(max_length=10, choices=FileState.choices, default=FileState.NEW)
    outline = models.JSONField(default=dict, blank=True)  # 有哪几张表、各多少行
    error = models.CharField(max_length=300, blank=True)
    send_original = models.BooleanField(default=False)  # PDF 和图片：没法先遮客户名，本人同意后原样发
    expires_at = models.DateTimeField()

    class Meta:
        db_table = "assistant_file"
        ordering = ["created_at", "id"]
        constraints = [
            models.UniqueConstraint(fields=["conversation", "number"], condition=Q(number__isnull=False), name="assistant_file_number_uniq"),
            models.CheckConstraint(condition=Q(kind__in=FileKind.values, state__in=FileState.values), name="assistant_file_values_valid"),
        ]
        indexes = [models.Index(fields=["employee", "-created_at"], name="assistant_file_employee_idx"),
                   models.Index(fields=["expires_at"], name="assistant_file_expires_idx")]

    def __str__(self):
        return self.name


class DraftForm(models.TextChoices):
    PURCHASE = "PURCHASE", "采购单新建"
    ISSUE = "ISSUE", "生产领料单新建"


class Draft(TimeStampedModel):
    """替他备好的表。30 分钟内有效，只有本人能取；过期后只留保存成了哪张单。"""

    employee = models.ForeignKey("organizations.Employee", on_delete=models.CASCADE, related_name="+")
    turn = models.ForeignKey(Turn, null=True, blank=True, on_delete=models.CASCADE, related_name="drafts")
    form = models.CharField(max_length=10, choices=DraftForm.choices)
    task_number = models.CharField(max_length=50)
    content = models.JSONField(default=dict, blank=True)  # 见 forms.py；不含单价、金额、供应商。过期后清空
    expires_at = models.DateTimeField()
    saved_numbers = models.JSONField(default=list, blank=True)  # 他从这里保存成的单据

    class Meta:
        db_table = "assistant_draft"
        ordering = ["created_at", "id"]
        constraints = [models.CheckConstraint(condition=Q(form__in=DraftForm.values), name="assistant_draft_form_valid")]
        indexes = [models.Index(fields=["expires_at"], name="assistant_draft_expires_idx")]

    def __str__(self):
        return f"{self.get_form_display()} {self.task_number}"


class ProposalStatus(models.TextChoices):
    PRICING = "PRICING", "等他填单价"  # 只有以前的卡有
    WAITING = "WAITING", "等他确认"
    DONE = "DONE", "已执行"
    FAILED = "FAILED", "没有执行"
    CANCELLED = "CANCELLED", "已取消"


class Proposal(TimeStampedModel):
    """一张确认卡：AI 只拟，本人点了才执行，见 ``proposals.py``。过期不另存状态，看 ``expires_at``。"""

    employee = models.ForeignKey("organizations.Employee", on_delete=models.CASCADE, related_name="+")
    turn = models.ForeignKey(Turn, null=True, blank=True, on_delete=models.CASCADE, related_name="proposals")
    action = models.CharField(max_length=30)  # 见 actions.py
    by_request = models.BooleanField(default=False)  # 本人明说要办的，卡上默认全选；别处带出来的建议默认不选
    status = models.CharField(max_length=10, choices=ProposalStatus.choices, default=ProposalStatus.WAITING)
    prepared_at = models.DateTimeField()  # 签名里用它，拟卡和确认在两个进程里算，必须一字不差
    expires_at = models.DateTimeField()
    finished_at = models.DateTimeField(null=True, blank=True)
    reverses = models.ForeignKey("self", null=True, blank=True, on_delete=models.CASCADE, related_name="reversals")  # 撤回的是哪张

    class Meta:
        db_table = "assistant_proposal"
        ordering = ["created_at", "id"]
        constraints = [models.CheckConstraint(condition=Q(status__in=ProposalStatus.values), name="assistant_proposal_status_valid")]


class ProposalItem(TimeStampedModel):
    """卡上的一条。单条的确认卡也存一条，两种卡走同一套代码。"""

    proposal = models.ForeignKey(Proposal, on_delete=models.CASCADE, related_name="items")
    number = models.PositiveSmallIntegerField()
    target_id = models.UUIDField(null=True, blank=True)  # 新建的单据，执行后才有
    title = models.CharField(max_length=100)  # 单号，或工作的标题
    parameters = models.JSONField(default=dict)  # 拟卡时原样存下，确认时只用这一份
    prices = models.JSONField(default=list, blank=True)  # 以前建喷塑外发单的卡上填的单价，现在不用了；不能给模型
    before = models.JSONField(default=dict)
    after = models.JSONField(default=dict)
    confirmation = models.TextField(blank=True)  # 现有接口给的签名
    status = models.CharField(max_length=10, choices=ProposalStatus.choices, default=ProposalStatus.WAITING)
    receipt = models.JSONField(default=dict, blank=True)  # 不含价格
    error = models.CharField(max_length=300, blank=True)

    class Meta:
        db_table = "assistant_proposal_item"
        ordering = ["proposal", "number"]
        constraints = [models.UniqueConstraint(fields=["proposal", "number"], name="assistant_proposal_item_uniq")]


class PickState(models.TextChoices):
    WAITING = "WAITING", "等他选"
    CHOSEN = "CHOSEN", "选好了"
    VOID = "VOID", "作废"


class Pick(TimeStampedModel):
    """一张选项卡：办事还缺哪几项，列出来给他点，见 ``asks.py``。点完程序接着办，不再问模型。过期不另存状态，看 ``expires_at``。"""

    employee = models.ForeignKey("organizations.Employee", on_delete=models.CASCADE, related_name="+")
    turn = models.ForeignKey(Turn, null=True, blank=True, on_delete=models.CASCADE, related_name="picks")
    operation = models.CharField(max_length=30)  # 见 asks.py
    given = models.JSONField(default=dict)  # 工具的参数，缺的几项已经拿掉
    fields = models.JSONField(default=list)  # 页面上的几项和能选的，提交时重新查，不以这里为准
    chosen = models.JSONField(default=list, blank=True)  # 他点的和填的：[{field, label, choices: [{value, label}], text}]
    state = models.CharField(max_length=10, choices=PickState.choices, default=PickState.WAITING)
    expires_at = models.DateTimeField()
    after = models.ForeignKey("self", null=True, blank=True, on_delete=models.CASCADE, related_name="later")  # 接着哪一张问的
    proposal = models.OneToOneField(Proposal, null=True, blank=True, on_delete=models.SET_NULL, related_name="pick")  # 选完放出来的确认卡
    outcome = models.CharField(max_length=300, blank=True)  # 不出确认卡的，办成了什么

    class Meta:
        db_table = "assistant_pick"
        ordering = ["created_at", "id"]
        constraints = [models.CheckConstraint(condition=Q(state__in=PickState.values), name="assistant_pick_state_valid")]


class TaskStatus(models.TextChoices):
    QUEUED = "QUEUED", "排队中"
    RUNNING = "RUNNING", "处理中"
    DONE = "DONE", "做完了"
    STOPPED = "STOPPED", "已停止"
    FAILED = "FAILED", "没有做成"


class BackgroundTask(TimeStampedModel):
    """转到后台慢慢做的活，见 ``tasks.py``。只查不改；每做完一步就存一次，中断了从没做完的那步接着做。"""

    employee = models.ForeignKey("organizations.Employee", on_delete=models.CASCADE, related_name="+")
    turn = models.ForeignKey(Turn, on_delete=models.CASCADE, related_name="tasks")  # 哪一问转过来的，结果也显示在那里
    goal = models.CharField(max_length=500)
    steps = models.JSONField(default=list)  # [{title, state: WAITING|DONE|PART, note}]，note 是这一步查到的结论
    status = models.CharField(max_length=10, choices=TaskStatus.choices, default=TaskStatus.QUEUED)
    stop_requested = models.BooleanField(default=False)
    lease_owner = models.UUIDField(null=True, blank=True)
    lease_expires_at = models.DateTimeField(null=True, blank=True)
    attempts = models.PositiveSmallIntegerField(default=0)  # 被领过几次；中断太多次就不再接着做
    started_at = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)
    answer = models.TextField(blank=True)
    error = models.CharField(max_length=300, blank=True)  # 给员工看的说明：为什么没做完
    links = models.JSONField(default=dict, blank=True)
    calls = models.PositiveIntegerField(default=0)  # 一共查了几次
    cost_usd = models.DecimalField(max_digits=12, decimal_places=6, default=Decimal(0))

    class Meta:
        db_table = "assistant_task"
        ordering = ["created_at", "id"]
        constraints = [
            models.UniqueConstraint(fields=["employee"], condition=Q(status__in=["QUEUED", "RUNNING"]), name="assistant_task_one_active"),
            models.CheckConstraint(condition=Q(status__in=TaskStatus.values), name="assistant_task_status_valid"),
        ]
        indexes = [models.Index(fields=["created_at"], condition=Q(status__in=["QUEUED", "RUNNING"]), name="assistant_task_active_idx")]

    def __str__(self):
        return self.goal[:50]


class WatchKind(models.TextChoices):
    ARRIVAL = "ARRIVAL", "采购到货"
    RETURN = "RETURN", "外发回货"
    STATUS = "STATUS", "生产任务状态变化"
    DUE = "DUE", "交期前还没完工"
    MATERIAL = "MATERIAL", "缺料解除"
    SEARCH = "SEARCH", "客户搜索跑完"  # 这两种由程序建，不是他要盯的，见 lead_notices.py
    LETTERS = "LETTERS", "开发信写完"


class WatchStatus(models.TextChoices):
    ACTIVE = "ACTIVE", "在盯"
    DONE = "DONE", "等到了"
    ENDED = "ENDED", "盯不了了"
    CANCELLED = "CANCELLED", "已取消"
    EXPIRED = "EXPIRED", "到期了"


class Watch(TimeStampedModel):
    """替他盯着的一件事，见 ``watches.py``。程序隔一阵看一遍，满足了通知一次就结束。"""

    employee = models.ForeignKey("organizations.Employee", on_delete=models.CASCADE, related_name="+")
    turn = models.ForeignKey(Turn, null=True, blank=True, on_delete=models.SET_NULL, related_name="watches")  # 哪一问要盯的；对话删了照样盯
    kind = models.CharField(max_length=10, choices=WatchKind.choices)
    task_number = models.CharField(max_length=50)
    what = models.CharField(max_length=200)  # 盯什么，程序写的一句话
    state = models.JSONField(default=dict)  # 开始盯时的样子：哪几笔、哪种状态
    status = models.CharField(max_length=10, choices=WatchStatus.choices, default=WatchStatus.ACTIVE)
    next_at = models.DateTimeField()
    expires_at = models.DateTimeField()
    reminded_at = models.DateTimeField(null=True, blank=True)  # 提醒过快到期了
    failing_since = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)
    result = models.CharField(max_length=300, blank=True)  # 结束时跟他说的那句话

    class Meta:
        db_table = "assistant_watch"
        ordering = ["created_at", "id"]
        constraints = [
            models.UniqueConstraint(fields=["employee", "kind", "what"], condition=Q(status="ACTIVE"), name="assistant_watch_once"),
            models.CheckConstraint(condition=Q(kind__in=WatchKind.values), name="assistant_watch_kind_valid"),
            models.CheckConstraint(condition=Q(status__in=WatchStatus.values), name="assistant_watch_status_valid"),
        ]
        indexes = [models.Index(fields=["next_at"], condition=Q(status="ACTIVE"), name="assistant_watch_due_idx")]

    def __str__(self):
        return self.what


class ScheduleKind(models.TextChoices):
    BRIEF = "BRIEF", "每日简报"
    MATERIALS = "MATERIALS", "缺料跟催"
    DELIVERY = "DELIVERY", "下周交期检查"
    OUTSOURCING = "OUTSOURCING", "外发超期处理"


class Schedule(TimeStampedModel):
    """到点报一次的：每日简报，或某个固定检查。见 ``schedules.py``。同一样一个人只留一份，再定就是改时间。"""

    employee = models.ForeignKey("organizations.Employee", on_delete=models.CASCADE, related_name="+")
    turn = models.ForeignKey(Turn, null=True, blank=True, on_delete=models.SET_NULL, related_name="schedules")
    what = models.CharField(max_length=12, choices=ScheduleKind.choices)
    at = models.TimeField()  # 中国时间
    weekdays = models.JSONField(default=list, blank=True)  # 1 是周一；空着是每天
    active = models.BooleanField(default=True)
    stopped_why = models.CharField(max_length=200, blank=True)
    next_at = models.DateTimeField()
    last_run_at = models.DateTimeField(null=True, blank=True)
    seen = models.JSONField(null=True, blank=True)  # 上次报了什么，这次用来比；还没报过是空的
    failing_since = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "assistant_schedule"
        ordering = ["at", "created_at"]
        constraints = [
            models.UniqueConstraint(fields=["employee", "what"], condition=Q(active=True), name="assistant_schedule_once"),
            models.CheckConstraint(condition=Q(what__in=ScheduleKind.values), name="assistant_schedule_what_valid"),
        ]
        indexes = [models.Index(fields=["next_at"], condition=Q(active=True), name="assistant_schedule_due_idx")]

    def __str__(self):
        return self.get_what_display()


# 方案把库存、采购、BOM 放在第 1b 步上线：工具已经写好，默认关着，管理员可以单独打开。
def default_disabled_tools() -> list[str]:
    return ["find_stock", "purchase_arrivals", "purchase_needs", "bom_lines", "remember", "read_file", "export_excel", "prepare_form", "my_todos", "run_flow", "start_task", "watch", "schedule", "search_library", "find_leads", "lead_detail", "lead_mails", "use_skill", "read_method", "show_draft", "search_web", "next_steps", "pick_cards", "learned_ways", "my_work"]


class AssistantSettings(TimeStampedModel):
    """全系统一份。总开关默认关；关掉后入口、接口和后台程序同时停。"""

    singleton = models.BooleanField(default=True, unique=True, editable=False)
    enabled = models.BooleanField(default=False)
    model_name = models.CharField(max_length=100, default="gpt-6.2-sol")
    reasoning_effort = models.CharField(max_length=20, default="low", blank=True)
    # 两家的设置各存各的，来回换不用重填。下面到 llm_base_url 都是 OpenAI 那份（model_name、reasoning_effort 也是）。
    provider = models.CharField(max_length=20, choices=[("openai", "OpenAI"), ("deepseek", "DeepSeek")], default="openai", db_default="openai")
    deepseek_model = models.CharField(max_length=100, default="deepseek-flash", db_default="deepseek-flash")
    deepseek_effort = models.CharField(max_length=20, default="low", db_default="low")
    own_connection = models.BooleanField(default=False)  # 关着时 Key 和地址沿用获客的；开了只用自己的
    llm_base_url = models.CharField(max_length=250, blank=True)  # 单独设置时用，空表示 OpenAI 默认地址
    disabled_tools = models.JSONField(default=default_disabled_tools, blank=True)
    raw_files_enabled = models.BooleanField(default=False)  # 允许上传 PDF 和图片，原样发给模型公司
    enabled_actions = models.JSONField(default=list, blank=True)  # 能在对话里办的事，默认一个都不开
    role_notes_enabled = models.BooleanField(default=False)  # 提问时带上本岗位的约定和叫法
    # 到了就停并提示，不会自动放宽。
    # 页面上看和填都是人民币，库里和花费一样记美元；小数留够，换回去才不差一分
    daily_limit_usd = models.DecimalField(max_digits=12, decimal_places=6, default=Decimal("2"))  # 每人每天
    monthly_limit_usd = models.DecimalField(max_digits=12, decimal_places=6, default=Decimal("300"))  # 全公司每月
    updated_by_employee = models.ForeignKey("organizations.Employee", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        db_table = "assistant_settings"
        constraints = [
            models.CheckConstraint(condition=Q(singleton=True), name="assistant_settings_singleton"),
            models.CheckConstraint(condition=Q(daily_limit_usd__gte=0, monthly_limit_usd__gte=0), name="assistant_settings_limits_valid"),
        ]
        default_permissions = ()
        permissions = [("use_assistant", "使用企业智能体"), ("manage_assistant", "管理企业智能体")]

    def __str__(self):
        return "企业智能体设置"

    @property
    def daily_limit_cny(self) -> Decimal:
        return yuan(self.daily_limit_usd)

    @property
    def monthly_limit_cny(self) -> Decimal:
        return yuan(self.monthly_limit_usd)

    @classmethod
    def load(cls) -> "AssistantSettings":
        obj, _ = cls.objects.get_or_create(singleton=True)
        return obj

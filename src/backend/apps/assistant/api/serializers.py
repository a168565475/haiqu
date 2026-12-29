import json

from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from apps.ai_gateway.money import dollars
from apps.outsourcing.models import PriceUnit

from .. import asks, features, proposals, role_notes, schedules, ways
from ..actions import ACTIONS, Wording
from ..forms import draft_state
from ..models import (
    Alias, AliasStatus, AssistantFile, AssistantSettings, BackgroundTask, Conversation, Draft, FileKind, IssueKind, Memory, Pick, PickState, Proposal, ProposalItem, ProposalStatus, RoleNote, Schedule,
    RoleNoteKind, RoleNoteStatus, Step, Turn, TurnStatus, Watch,
)
from ..operations import OPERATIONS
from ..services import QUESTION_CHARS
from ..tools import TOOLS
from ..tube_orders import price_lines

_DETAILS = ("task_number", "task_numbers", "keyword", "factory", "supplier", "page", "number", "search")


class StepSerializer(serializers.ModelSerializer):
    label = serializers.SerializerMethodField(help_text="查了什么，例如“查库存”")
    detail = serializers.SerializerMethodField(help_text="按什么查的，例如“黑色 圆管”")

    class Meta:
        model = Step
        fields = ["position", "tool", "label", "detail", "row_count", "succeeded"]

    def get_label(self, obj) -> str:
        return TOOLS[obj.tool].label if obj.tool in TOOLS else "查询"

    def get_detail(self, obj) -> str:
        try:
            args = json.loads(obj.arguments or "{}")
        except ValueError:
            return ""
        if not isinstance(args, dict):
            return ""
        values = [args[name] for name in _DETAILS if args.get(name)]
        return " ".join("、".join(map(str, value)) if isinstance(value, list) else str(value) for value in values)[:80]


class RememberedSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    kind = serializers.ChoiceField(choices=["HABIT", "ALIAS"])
    text = serializers.CharField()


class FileSerializer(serializers.ModelSerializer):
    class Meta:
        model = AssistantFile
        fields = ["id", "kind", "name", "size_bytes", "state", "error", "created_at", "expires_at"]
        read_only_fields = fields


class FileUploadSerializer(serializers.Serializer):
    file = serializers.FileField()
    consent = serializers.BooleanField(default=False, help_text="同意把 PDF、图片原样发给模型公司")


class DraftSerializer(serializers.ModelSerializer):
    title = serializers.CharField(source="__str__", read_only=True)
    state = serializers.SerializerMethodField(help_text="OPEN 等他核对保存；SAVED 已保存；EXPIRED 过期了没有保存")

    class Meta:
        model = Draft
        fields = ["id", "form", "title", "state", "saved_numbers", "expires_at"]
        read_only_fields = fields

    def get_state(self, obj) -> str:
        return draft_state(obj)


class DraftLineSerializer(serializers.Serializer):
    key = serializers.CharField(help_text="采购是需求行编号，领料是需求编号")
    name = serializers.CharField()
    unit = serializers.CharField(allow_blank=True)
    quantity = serializers.CharField(allow_null=True, help_text="空表示用页面自己带的数")
    delivery_date = serializers.CharField(allow_null=True)


class DraftSkippedSerializer(serializers.Serializer):
    material = serializers.CharField()
    why = serializers.CharField()


class DraftContentSerializer(serializers.Serializer):
    """页面要填的几格。没有单价、金额、供应商。"""

    id = serializers.UUIDField()
    form = serializers.CharField()
    task_number = serializers.CharField()
    path = serializers.CharField(allow_blank=True, help_text="现在应该在哪个页面填")
    lines = DraftLineSerializer(many=True)
    skipped = DraftSkippedSerializer(many=True)
    notes = serializers.ListField(child=serializers.CharField())
    problem = serializers.CharField(allow_blank=True, help_text="整份都没填的原因")


class ChangeRowSerializer(serializers.Serializer):
    name = serializers.CharField()
    before = serializers.CharField(allow_blank=True, help_text="空表示只写改成什么")
    after = serializers.CharField(allow_blank=True)


class PriceLineSerializer(serializers.Serializer):
    id = serializers.CharField()
    name = serializers.CharField()
    quantity = serializers.IntegerField()
    by_area = serializers.BooleanField(help_text="有喷塑面积，能按平方米计价")
    area = serializers.CharField(allow_null=True, help_text="这个部位一共多少平方米")
    price_unit = serializers.CharField()
    unit_price = serializers.CharField(allow_null=True)
    amount = serializers.CharField(allow_null=True)


class PricesSerializer(serializers.Serializer):
    lines = PriceLineSerializer(many=True)
    total = serializers.CharField(allow_null=True)


class PriceInputSerializer(serializers.Serializer):
    """本人填的单价；大小和小数位和外发单页面一样。"""

    id = serializers.CharField(max_length=36)
    unit_price = serializers.DecimalField(max_digits=16, decimal_places=2, min_value=0)
    price_unit = serializers.ChoiceField(choices=PriceUnit.choices)


class PricesInputSerializer(serializers.Serializer):
    prices = PriceInputSerializer(many=True, allow_empty=False, max_length=30)


class ProposalItemSerializer(serializers.ModelSerializer):
    changes = serializers.SerializerMethodField(help_text="会改什么")
    record = serializers.SerializerMethodField(help_text="受影响的单据，办完后页面按它刷新")
    prices = serializers.SerializerMethodField(help_text="要本人填单价的卡才有；只给页面，不进对话")

    class Meta:
        model = ProposalItem
        fields = ["number", "title", "changes", "status", "error", "record", "prices"]
        read_only_fields = fields

    @extend_schema_field(ChangeRowSerializer(many=True))
    def get_changes(self, obj):
        action = ACTIONS.get(obj.proposal.action)
        return action.rows(obj.before, obj.after, obj.parameters) if action and obj.after else []  # 拟卡时就办不了的，没有改前改后

    @extend_schema_field(PricesSerializer(allow_null=True))
    def get_prices(self, obj):
        action = ACTIONS.get(obj.proposal.action)
        return price_lines(obj) if action and action.priced else None

    @extend_schema_field(serializers.DictField(child=serializers.CharField()))
    def get_record(self, obj):
        action = ACTIONS.get(obj.proposal.action)
        path = obj.receipt.get("path") or (action.path(obj.target_id, {}) if action and obj.target_id else "")
        return {"type": action.record if action else "", "id": str(obj.target_id or ""), "path": path}


class ConfirmSerializer(serializers.Serializer):
    """勾了哪几条；只有一条的卡不用带。"""

    items = serializers.ListField(child=serializers.IntegerField(min_value=1), required=False, max_length=proposals.MOST)


class ProposalSerializer(serializers.ModelSerializer):
    """确认卡。内容全由程序给，不用模型写的字。"""

    label = serializers.SerializerMethodField(help_text="例如“暂停生产任务”")
    impact = serializers.SerializerMethodField()
    change_back = serializers.SerializerMethodField(help_text="能不能改回，去哪改回")
    final = serializers.SerializerMethodField(help_text="改不回来，要醒目")
    state = serializers.SerializerMethodField(help_text="PRICING 等他填单价，WAITING、DONE、FAILED、CANCELLED，另加 EXPIRED 过期")
    can_undo = serializers.SerializerMethodField()
    items = ProposalItemSerializer(many=True, read_only=True)

    class Meta:
        model = Proposal
        fields = ["id", "label", "impact", "change_back", "final", "state", "by_request", "can_undo", "reverses_id", "expires_at", "finished_at", "items"]
        read_only_fields = fields

    def _action(self, obj):
        return ACTIONS.get(obj.action)

    def _wording(self, obj):
        return proposals.wording(obj) if self._action(obj) else Wording("已不支持的操作", "", "")

    def get_label(self, obj) -> str:
        return self._wording(obj).label

    def get_impact(self, obj) -> str:
        return self._wording(obj).impact

    def get_change_back(self, obj) -> str:
        return self._wording(obj).change_back

    def get_final(self, obj) -> bool:
        return self._wording(obj).final

    def get_state(self, obj) -> str:
        return "EXPIRED" if proposals.expired(obj) else obj.status

    def get_can_undo(self, obj) -> bool:
        action = self._action(obj)
        return bool(action and action.undo and obj.status == ProposalStatus.DONE
                    and not any(row.status == ProposalStatus.DONE for row in obj.reversals.all()))


class TaskStepSerializer(serializers.Serializer):
    title = serializers.CharField()
    state = serializers.ChoiceField(choices=["WAITING", "DONE", "PART"], help_text="PART 是这一步没查完")


class TaskSerializer(serializers.ModelSerializer):
    status_label = serializers.CharField(source="get_status_display", read_only=True)
    active = serializers.SerializerMethodField(help_text="还在排队或处理")
    steps = TaskStepSerializer(many=True, read_only=True)

    class Meta:
        model = BackgroundTask
        fields = ["id", "goal", "status", "status_label", "active", "steps", "answer", "error", "links", "created_at", "finished_at"]
        read_only_fields = fields

    def get_active(self, obj) -> bool:
        return obj.status in {"QUEUED", "RUNNING"}


class WatchSerializer(serializers.ModelSerializer):
    kind_label = serializers.CharField(source="get_kind_display", read_only=True)
    status_label = serializers.CharField(source="get_status_display", read_only=True)
    active = serializers.SerializerMethodField(help_text="还在盯")

    class Meta:
        model = Watch
        fields = ["id", "kind", "kind_label", "task_number", "what", "status", "status_label", "active", "result", "expires_at", "created_at", "finished_at"]
        read_only_fields = fields

    def get_active(self, obj) -> bool:
        return obj.status == "ACTIVE"


class ScheduleSerializer(serializers.ModelSerializer):
    label = serializers.CharField(source="get_what_display", read_only=True)
    when = serializers.SerializerMethodField(help_text="例如 每天 08:00")

    class Meta:
        model = Schedule
        fields = ["id", "what", "label", "when", "active", "stopped_why", "next_at", "last_run_at", "created_at"]
        read_only_fields = fields

    def get_when(self, obj) -> str:
        return schedules.when(obj)


class PickSerializer(serializers.ModelSerializer):
    """选项卡：还能选的时候带着选项，选过以后只说选了什么。"""

    label = serializers.SerializerMethodField(help_text="要办的是哪件事")
    state = serializers.SerializerMethodField(help_text="WAITING、CHOSEN、VOID、EXPIRED")
    fields_to_pick = serializers.SerializerMethodField(help_text="[{name, label, kind, many, optional, aside, typed, hint, rows: [{value, label, note}], more}]")
    chosen = serializers.SerializerMethodField(help_text="他选了什么：[{label, text}]")
    outcome = serializers.SerializerMethodField(help_text="接着办成了什么；下面另有卡片写着的不重复")
    left = serializers.SerializerMethodField(help_text="这一批办完以后还有几个，可以接着下一批")

    class Meta:
        model = Pick
        fields = ["id", "label", "state", "expires_at", "fields_to_pick", "chosen", "outcome", "proposal_id", "left"]
        read_only_fields = fields

    def get_label(self, obj) -> str:
        operation = OPERATIONS.get(obj.operation)
        return operation.label if operation else "这件事"

    def get_state(self, obj) -> str:
        if obj.state == PickState.WAITING and self.context.get("off"):
            return PickState.VOID
        return "EXPIRED" if asks.expired(obj) else obj.state

    def get_fields_to_pick(self, obj) -> list[dict]:
        return [{key: value for key, value in row.items() if key != "only"} for row in obj.fields] if self.get_state(obj) == PickState.WAITING else []

    def get_chosen(self, obj) -> list[dict]:
        return asks.chosen_text(obj)

    def get_outcome(self, obj) -> str:
        return "" if obj.operation in {"watch", "schedule"} else obj.outcome

    def get_left(self, obj) -> int:
        return 0 if self.context.get("off") else asks.left_over(obj)


class PickAnswerSerializer(serializers.Serializer):
    values = serializers.ListField(child=serializers.CharField(max_length=100), required=False, default=list, max_length=asks.SHOWN)
    text = serializers.CharField(max_length=500, required=False, allow_blank=True, default="")


class PickInputSerializer(serializers.Serializer):
    values = serializers.DictField(child=PickAnswerSerializer(), help_text="{哪一项: {values: [规范值], text: 自己打的字}}")


class TurnSerializer(serializers.ModelSerializer):
    followups = serializers.SerializerMethodField(help_text="下一步按钮：{key, title, used}")
    schedules = ScheduleSerializer(many=True, read_only=True)
    tasks = TaskSerializer(many=True, read_only=True)
    watches = WatchSerializer(many=True, read_only=True)
    unfinished = serializers.SerializerMethodField(help_text="查询次数或时间用完了，还没查完；可以转到后台接着查")
    drafts = DraftSerializer(many=True, read_only=True)
    picks = serializers.SerializerMethodField(help_text="选项卡；关掉以后还没选的一律作废，不再发选项")
    proposals = ProposalSerializer(many=True, read_only=True)
    uploads = serializers.SerializerMethodField(help_text="跟着这一问发来的文件")
    exports = serializers.SerializerMethodField(help_text="这一问导出的文件")
    memories = serializers.SerializerMethodField(help_text="这一问记下、还没撤销的")
    status_label = serializers.CharField(source="get_status_display", read_only=True)
    steps = StepSerializer(many=True, read_only=True)
    active = serializers.SerializerMethodField(help_text="还在排队或回答")
    reported = serializers.SerializerMethodField(help_text="本人点过“答得不对”")
    useful = serializers.SerializerMethodField(help_text="本人点过“有用”；空的是管理员没有开放，不显示这个按钮")
    queue_ahead = serializers.SerializerMethodField(help_text="排队时前面还有几个")

    class Meta:
        model = Turn
        fields = ["id", "conversation_id", "number", "question", "about", "status", "status_label", "active", "queue_ahead", "answer", "error",
                  "links", "actions", "followups", "warnings", "steps", "memories", "uploads", "exports", "drafts", "picks", "proposals", "tasks", "watches", "schedules", "unfinished", "reported", "useful", "report_note", "created_at", "finished_at"]
        read_only_fields = fields

    def _is_on(self, name: str) -> bool:
        """一次请求里只看一遍设置，一段对话有几十问。"""
        if not hasattr(self, "_disabled"):
            self._disabled = AssistantSettings.load().disabled_tools
        return features.is_on(name, self._disabled)

    @extend_schema_field(PickSerializer(many=True))
    def get_picks(self, obj):
        rows = list(obj.picks.all())
        return PickSerializer(rows, many=True, context={"off": not self._is_on(features.PICK_CARDS)}).data if rows else []

    def get_followups(self, obj) -> list[dict]:
        """替他问的那一句不给前端：点了只传 key，问什么以服务器存的为准。关掉以后，旧回答的也不给。"""
        if not obj.followups or not self._is_on(features.NEXT_STEPS):
            return []
        return [{"key": row["key"], "title": row["title"], "used": bool(row["used_at"])} for row in obj.followups or []]

    @extend_schema_field(FileSerializer(many=True))
    def get_uploads(self, obj):
        return FileSerializer([file for file in obj.files.all() if file.kind == FileKind.UPLOAD], many=True).data

    @extend_schema_field(FileSerializer(many=True))
    def get_exports(self, obj):
        return FileSerializer([file for file in obj.files.all() if file.kind == FileKind.EXPORT], many=True).data

    @extend_schema_field(RememberedSerializer(many=True))
    def get_memories(self, obj):
        rows = [("HABIT", row) for row in obj.memories.all()]
        rows += [("ALIAS", row) for row in obj.aliases.all() if row.status != AliasStatus.APPROVED]
        return [{"id": str(row.pk), "kind": kind, "text": str(row)} for kind, row in rows]

    def get_active(self, obj) -> bool:
        return obj.status in {TurnStatus.QUEUED, TurnStatus.RUNNING}

    def get_unfinished(self, obj) -> bool:
        return obj.stop_reason == "limit" and obj.status == TurnStatus.DONE

    def get_reported(self, obj) -> bool:
        return obj.reported_at is not None

    def get_useful(self, obj) -> bool | None:
        return obj.useful_at is not None if self._is_on(features.LEARNED_WAYS) else None

    def get_queue_ahead(self, obj) -> int:
        return Turn.objects.filter(status=TurnStatus.QUEUED, created_at__lt=obj.created_at).count() if obj.status == TurnStatus.QUEUED else 0


class ConversationSerializer(serializers.ModelSerializer):
    active = serializers.BooleanField(read_only=True, default=False, help_text="有正在回答的问题")

    class Meta:
        model = Conversation
        fields = ["id", "title", "last_turn_at", "active"]
        read_only_fields = ["id", "last_turn_at"]
        extra_kwargs = {"title": {"allow_blank": False}}


class ConversationDetailSerializer(ConversationSerializer):
    turns = TurnSerializer(many=True, read_only=True)

    class Meta(ConversationSerializer.Meta):
        fields = ConversationSerializer.Meta.fields + ["turns"]


class AskSerializer(serializers.Serializer):
    question = serializers.CharField(max_length=QUESTION_CHARS)
    conversation_id = serializers.UUIDField(required=False, allow_null=True)
    page = serializers.CharField(max_length=300, required=False, allow_blank=True, help_text="正开着的页面地址，只作线索")
    file_ids = serializers.ListField(child=serializers.UUIDField(), required=False, max_length=20)
    message_id = serializers.UUIDField(required=False, allow_null=True, help_text="接着哪条消息问的")


class ReportSerializer(serializers.Serializer):
    wrong = serializers.BooleanField()
    note = serializers.CharField(max_length=500, required=False, allow_blank=True, default="")


class UsefulSerializer(serializers.Serializer):
    useful = serializers.BooleanField()


class FollowupSerializer(serializers.Serializer):
    key = serializers.CharField(max_length=30)


class MessageQuerySerializer(serializers.Serializer):
    page = serializers.IntegerField(min_value=1, max_value=1000, default=1)
    after = serializers.DateTimeField(required=False, help_text="只要这个时刻以后来的、还没看过的")


class MessageSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    source = serializers.ChoiceField(choices=["WATCH", "SCHEDULE", "TASK", "ERP"])
    source_label = serializers.CharField()
    event_code = serializers.CharField()
    event_name = serializers.CharField()
    title = serializers.CharField()
    body = serializers.CharField(allow_blank=True)
    created_at = serializers.DateTimeField()
    read_at = serializers.DateTimeField(allow_null=True)
    target = serializers.DictField(allow_null=True)
    target_accessible = serializers.BooleanField()
    conversation_id = serializers.UUIDField(allow_null=True, help_text="本来就是一段对话的，直接打开那一段")


class MessageListSerializer(serializers.Serializer):
    data = MessageSerializer(many=True)
    count = serializers.IntegerField(required=False)
    page = serializers.IntegerField(required=False)
    unread = serializers.IntegerField(required=False)


class OpenedMessageSerializer(MessageSerializer):
    link = serializers.DictField(allow_null=True, help_text="盯的那张单，或搜完、写完该看的那一页：{title, path, label}，label 是按钮上的字")


class ShortcutsSerializer(serializers.Serializer):
    do = serializers.ListField(child=serializers.DictField(), help_text="带着办的：{title, path, guide}")
    ask = serializers.ListField(child=serializers.CharField(), help_text="点了就替他问的")
    hints = serializers.ListField(child=serializers.DictField(), help_text="停在某一页时搭的话：{path, text, do, ask}")


class TodoNumbersSerializer(serializers.Serializer):
    count = serializers.IntegerField(help_text="各类加起来有几件；own=1 时不含用角标的")
    groups = serializers.ListField(child=serializers.DictField(), help_text="有事的几类：{label, count, path, guide}；own=1 时角标里有的没有 count，给 badge")
    unread = serializers.IntegerField(help_text="没看的消息有几条；切换身份时也给数字，内容不给看")


class PollQuerySerializer(serializers.Serializer):
    turn = serializers.UUIDField()


class StatusSerializer(serializers.Serializer):
    can_use = serializers.BooleanField()
    can_manage = serializers.BooleanField()
    enabled = serializers.BooleanField()
    testing = serializers.BooleanField(help_text="管理员正以员工身份测试")
    remembers = serializers.BooleanField(help_text="开放了“记住习惯和叫法”")
    reads_files = serializers.BooleanField(help_text="可以上传文件")
    reads_originals = serializers.BooleanField(help_text="可以上传 PDF 和图片")
    runs_tasks = serializers.BooleanField(help_text="可以转到后台慢慢查")
    reason = serializers.CharField(allow_blank=True)


class SettingsSerializer(serializers.ModelSerializer):
    enabled_actions = serializers.ListField(child=serializers.CharField(max_length=50), required=False)
    disabled_tools = serializers.ListField(child=serializers.CharField(max_length=50), required=False)
    daily_limit_cny = serializers.DecimalField(max_digits=7, decimal_places=2, min_value=0, max_value=10_000, required=False)
    monthly_limit_cny = serializers.DecimalField(max_digits=9, decimal_places=2, min_value=0, max_value=1_000_000, required=False)

    class Meta:
        model = AssistantSettings
        fields = ["enabled", "model_name", "reasoning_effort", "disabled_tools", "raw_files_enabled", "role_notes_enabled", "enabled_actions", "daily_limit_cny", "monthly_limit_cny"]

    def validate(self, attrs):
        return {name.replace("_cny", "_usd"): dollars(value) if name.endswith("_cny") else value for name, value in attrs.items()}


class RoleSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    name = serializers.CharField(source="display_name")


class IssueSerializer(serializers.ModelSerializer):
    employee = serializers.CharField(source="conversation.employee.display_name", read_only=True)
    roles = serializers.SerializerMethodField(help_text="提问人现在的岗位，加岗位说明时预选")
    steps = StepSerializer(many=True, read_only=True)
    closed = serializers.SerializerMethodField()
    issue_kind_label = serializers.CharField(source="get_issue_kind_display", read_only=True)

    class Meta:
        model = Turn
        fields = ["id", "employee", "question", "answer", "error", "steps", "unverified", "model_name", "prompt_version", "created_at",
                  "reported_at", "report_note", "issue_kind", "issue_kind_label", "issue_note", "closed", "roles"]
        read_only_fields = fields

    @extend_schema_field(RoleSerializer(many=True))
    def get_roles(self, obj):
        known = self.context.setdefault("roles", {})  # 错题多半是那几个人的，每人只查一次
        person = obj.conversation.employee
        if person.pk not in known:
            known[person.pk] = RoleSerializer(role_notes.current_roles(person), many=True).data
        return known[person.pk]

    def get_closed(self, obj) -> bool:
        return obj.issue_closed_at is not None


class IssueUpdateSerializer(serializers.Serializer):
    issue_kind = serializers.ChoiceField(choices=IssueKind.choices, required=False, allow_blank=True, default="")
    issue_note = serializers.CharField(max_length=500, required=False, allow_blank=True, default="")
    closed = serializers.BooleanField(default=False)


def role_status(obj) -> str:
    note = getattr(obj, "role_note", None)
    return note.status if note else ""


class MemorySerializer(serializers.ModelSerializer):
    role_status = serializers.SerializerMethodField(help_text="提议给本岗位后到哪一步了；空是没有提议")

    class Meta:
        model = Memory
        fields = ["id", "text", "created_at", "last_used_at", "role_status"]
        read_only_fields = fields

    def get_role_status(self, obj) -> str:
        return role_status(obj)


class AliasSerializer(serializers.ModelSerializer):
    status_label = serializers.CharField(source="get_status_display", read_only=True)

    class Meta:
        model = Alias
        fields = ["id", "phrase", "meaning", "status", "status_label", "created_at", "last_used_at"]
        read_only_fields = fields


class OwnAliasSerializer(AliasSerializer):
    role_status = serializers.SerializerMethodField(help_text="提议给本岗位后到哪一步了；空是没有提议")

    class Meta(AliasSerializer.Meta):
        fields = [*AliasSerializer.Meta.fields, "role_status"]
        read_only_fields = fields

    def get_role_status(self, obj) -> str:
        return role_status(obj)


class RoleRuleSerializer(serializers.ModelSerializer):
    """员工看到的：只有内容，不写是谁提的。"""

    class Meta:
        model = RoleNote
        fields = ["id", "kind", "phrase", "text"]
        read_only_fields = fields


class MineSerializer(serializers.Serializer):
    habits = MemorySerializer(many=True)
    aliases = OwnAliasSerializer(many=True)
    limit = serializers.IntegerField(help_text="习惯加叫法最多多少条")
    role_notes_enabled = serializers.BooleanField(help_text="开放了岗位知识")
    roles = RoleSerializer(many=True, help_text="我现在的岗位")
    role_notes = RoleRuleSerializer(many=True, help_text="本岗位的约定")


class ProposeSerializer(serializers.Serializer):
    proposed = serializers.BooleanField()
    to_role = serializers.BooleanField(default=False, help_text="真：提议给本岗位；假：提议全厂用")


class RoleNoteSerializer(serializers.ModelSerializer):
    roles = RoleSerializer(many=True)
    kind_label = serializers.CharField(source="get_kind_display")
    status_label = serializers.CharField(source="get_status_display")
    proposer = serializers.CharField(source="employee.display_name", default="")
    reviewer = serializers.CharField(source="reviewed_by.display_name", default="")
    hint = serializers.SerializerMethodField(help_text="保存和审核时要管理员留意的")
    seen = serializers.SerializerMethodField(help_text="做法才有：最近出现了几次、几个人")
    examples = serializers.SerializerMethodField(help_text="做法待审核时才有：员工点过“有用”的问法，去掉了名字和单号")

    class Meta:
        model = RoleNote
        fields = ["id", "kind", "kind_label", "phrase", "text", "roles", "everyone", "status", "status_label", "proposer", "reviewer",
                  "reviewed_at", "created_at", "hint", "seen", "examples"]
        read_only_fields = fields

    def get_hint(self, obj) -> str:
        return role_notes.hint(obj)

    def get_seen(self, obj) -> str:
        return ways.seen(obj)

    def get_examples(self, obj) -> list[str]:
        return ways.examples(obj) if obj.status == RoleNoteStatus.PROPOSED else []


class RoleNoteListSerializer(serializers.Serializer):
    rows = RoleNoteSerializer(many=True)
    roles = RoleSerializer(many=True, help_text="可以选的岗位")


class RoleNoteInputSerializer(serializers.Serializer):
    kind = serializers.ChoiceField(choices=RoleNoteKind.choices, default=RoleNoteKind.NOTE)
    phrase = serializers.CharField(max_length=30, required=False, allow_blank=True, default="")
    text = serializers.CharField(max_length=200)
    role_ids = serializers.ListField(child=serializers.UUIDField(), required=False, default=list, max_length=100)
    everyone = serializers.BooleanField(default=False, help_text="说明：对所有岗位生效；叫法：变成公司叫法")

    def validate(self, attrs):
        if attrs["kind"] == RoleNoteKind.ALIAS and len(attrs["text"]) > 60:
            raise serializers.ValidationError({"text": "ERP 里的名称最多 60 个字。"})
        return attrs


class RoleNoteCreateSerializer(RoleNoteInputSerializer):
    issue_id = serializers.UUIDField(required=False, allow_null=True, default=None, help_text="从哪条错题来的")


class CompanyAliasSerializer(AliasSerializer):
    proposer = serializers.CharField(source="employee.display_name", default="", read_only=True)
    reviewer = serializers.CharField(source="reviewed_by.display_name", default="", read_only=True)

    class Meta(AliasSerializer.Meta):
        fields = [*AliasSerializer.Meta.fields, "proposer", "reviewer", "reviewed_at"]
        read_only_fields = fields


class CompanyAliasInputSerializer(serializers.Serializer):
    phrase = serializers.CharField(max_length=30)
    meaning = serializers.CharField(max_length=60)


class CompanyAliasUpdateSerializer(serializers.Serializer):
    approve = serializers.BooleanField(help_text="真：通过，或修改已通过的；假：不通过")
    phrase = serializers.CharField(max_length=30, required=False)
    meaning = serializers.CharField(max_length=60, required=False)

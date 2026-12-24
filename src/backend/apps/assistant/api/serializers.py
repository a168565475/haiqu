import json

from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from ..forms import draft_state
from ..models import (
    Alias, AliasStatus, AssistantFile, AssistantSettings, Conversation, Draft, FileKind, IssueKind, Memory, Step, Turn, TurnStatus,
)
from ..services import QUESTION_CHARS
from ..tools import TOOLS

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
    group_id = serializers.UUIDField(allow_null=True, help_text="这些行在哪张采购需求里；空是还没建")
    bom_ids = serializers.ListField(child=serializers.UUIDField())
    path = serializers.CharField(allow_blank=True, help_text="现在应该在哪个页面填")
    lines = DraftLineSerializer(many=True)
    skipped = DraftSkippedSerializer(many=True)
    notes = serializers.ListField(child=serializers.CharField())
    problem = serializers.CharField(allow_blank=True, help_text="整份都没填的原因")


class TurnSerializer(serializers.ModelSerializer):
    drafts = DraftSerializer(many=True, read_only=True)
    uploads = serializers.SerializerMethodField(help_text="跟着这一问发来的文件")
    exports = serializers.SerializerMethodField(help_text="这一问导出的文件")
    memories = serializers.SerializerMethodField(help_text="这一问记下、还没撤销的")
    status_label = serializers.CharField(source="get_status_display", read_only=True)
    steps = StepSerializer(many=True, read_only=True)
    active = serializers.SerializerMethodField(help_text="还在排队或回答")
    reported = serializers.SerializerMethodField(help_text="本人点过“答得不对”")
    queue_ahead = serializers.SerializerMethodField(help_text="排队时前面还有几个")

    class Meta:
        model = Turn
        fields = ["id", "conversation_id", "number", "question", "status", "status_label", "active", "queue_ahead", "answer", "error",
                  "links", "actions", "warnings", "steps", "memories", "uploads", "exports", "drafts", "reported", "report_note", "created_at", "finished_at"]
        read_only_fields = fields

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

    def get_reported(self, obj) -> bool:
        return obj.reported_at is not None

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


class ReportSerializer(serializers.Serializer):
    wrong = serializers.BooleanField()
    note = serializers.CharField(max_length=500, required=False, allow_blank=True, default="")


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
    reason = serializers.CharField(allow_blank=True)


class SettingsSerializer(serializers.ModelSerializer):
    disabled_tools = serializers.ListField(child=serializers.CharField(max_length=50), required=False)
    daily_limit_usd = serializers.DecimalField(max_digits=8, decimal_places=2, min_value=0, max_value=1000, required=False)
    monthly_limit_usd = serializers.DecimalField(max_digits=8, decimal_places=2, min_value=0, max_value=100000, required=False)

    class Meta:
        model = AssistantSettings
        fields = ["enabled", "model_name", "reasoning_effort", "disabled_tools", "raw_files_enabled", "daily_limit_usd", "monthly_limit_usd"]


class IssueSerializer(serializers.ModelSerializer):
    employee = serializers.CharField(source="conversation.employee.display_name", read_only=True)
    steps = StepSerializer(many=True, read_only=True)
    closed = serializers.SerializerMethodField()
    issue_kind_label = serializers.CharField(source="get_issue_kind_display", read_only=True)

    class Meta:
        model = Turn
        fields = ["id", "employee", "question", "answer", "error", "steps", "unverified", "model_name", "prompt_version", "created_at",
                  "reported_at", "report_note", "issue_kind", "issue_kind_label", "issue_note", "closed"]
        read_only_fields = fields

    def get_closed(self, obj) -> bool:
        return obj.issue_closed_at is not None


class IssueUpdateSerializer(serializers.Serializer):
    issue_kind = serializers.ChoiceField(choices=IssueKind.choices, required=False, allow_blank=True, default="")
    issue_note = serializers.CharField(max_length=500, required=False, allow_blank=True, default="")
    closed = serializers.BooleanField(default=False)


class MemorySerializer(serializers.ModelSerializer):
    class Meta:
        model = Memory
        fields = ["id", "text", "created_at", "last_used_at"]
        read_only_fields = fields


class AliasSerializer(serializers.ModelSerializer):
    status_label = serializers.CharField(source="get_status_display", read_only=True)

    class Meta:
        model = Alias
        fields = ["id", "phrase", "meaning", "status", "status_label", "created_at", "last_used_at"]
        read_only_fields = fields


class MineSerializer(serializers.Serializer):
    habits = MemorySerializer(many=True)
    aliases = AliasSerializer(many=True)
    limit = serializers.IntegerField(help_text="习惯加叫法最多多少条")


class ProposeSerializer(serializers.Serializer):
    proposed = serializers.BooleanField()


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

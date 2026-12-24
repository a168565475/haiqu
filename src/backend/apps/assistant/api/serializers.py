import json

from rest_framework import serializers

from ..models import AssistantSettings, Conversation, IssueKind, Step, Turn, TurnStatus
from ..services import QUESTION_CHARS
from ..tools import TOOLS

_DETAILS = ("task_numbers", "keyword", "factory", "supplier", "page", "number", "search")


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


class TurnSerializer(serializers.ModelSerializer):
    status_label = serializers.CharField(source="get_status_display", read_only=True)
    steps = StepSerializer(many=True, read_only=True)
    active = serializers.SerializerMethodField(help_text="还在排队或回答")
    reported = serializers.SerializerMethodField(help_text="本人点过“答得不对”")
    queue_ahead = serializers.SerializerMethodField(help_text="排队时前面还有几个")

    class Meta:
        model = Turn
        fields = ["id", "conversation_id", "number", "question", "status", "status_label", "active", "queue_ahead", "answer", "error",
                  "links", "actions", "warnings", "steps", "reported", "report_note", "created_at", "finished_at"]
        read_only_fields = fields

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
    reason = serializers.CharField(allow_blank=True)


class SettingsSerializer(serializers.ModelSerializer):
    disabled_tools = serializers.ListField(child=serializers.CharField(max_length=50), required=False)
    daily_limit_usd = serializers.DecimalField(max_digits=8, decimal_places=2, min_value=0, max_value=1000, required=False)
    monthly_limit_usd = serializers.DecimalField(max_digits=8, decimal_places=2, min_value=0, max_value=100000, required=False)

    class Meta:
        model = AssistantSettings
        fields = ["enabled", "model_name", "reasoning_effort", "disabled_tools", "daily_limit_usd", "monthly_limit_usd"]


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

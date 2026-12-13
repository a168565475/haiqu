import re

from rest_framework import serializers

from apps.wecom.directory_serializers import StrictSerializer
from apps.wecom.journal_serializers import JournalDateQuery, JournalFieldSerializer


class ManagerJournalQuery(JournalDateQuery):
    def validate_date(self, value):
        raw = self.initial_data.get("date")
        if (not isinstance(raw, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", raw)
                or (hasattr(self.initial_data, "getlist") and len(self.initial_data.getlist("date")) != 1)):
            raise serializers.ValidationError("请提供唯一的日报日期，格式为 YYYY-MM-DD。")
        return super().validate_date(value)


class JournalTemplatePolicy(StrictSerializer):
    template_id = serializers.CharField(max_length=256)
    name = serializers.CharField(max_length=1024)
    start_hour = serializers.IntegerField(min_value=0, max_value=23)
    allow_stat_denied = serializers.BooleanField(default=False)


class PeopleSerializer(serializers.Serializer):
    count = serializers.IntegerField(allow_null=True)
    names = serializers.ListField(child=serializers.CharField(), allow_null=True)
    known_count = serializers.IntegerField(required=False)
    known_names = serializers.ListField(child=serializers.CharField(), required=False)


class JournalSummarySerializer(serializers.Serializer):
    submitted = PeopleSerializer()
    missing = PeopleSerializer()
    late = PeopleSerializer()


class ManagerJournalRecord(serializers.Serializer):
    id = serializers.CharField()
    author = serializers.CharField()
    departments = serializers.ListField(child=serializers.CharField())
    submitted_at = serializers.DateTimeField()
    template = serializers.CharField()
    fields = JournalFieldSerializer(many=True)
    content_hash = serializers.CharField(max_length=64)
    is_late = serializers.BooleanField(allow_null=True)
    is_makeup = serializers.BooleanField()


class ManagerJournalGroup(serializers.Serializer):
    template_id = serializers.CharField()
    template_name = serializers.CharField()
    cycle_start = serializers.DateTimeField()
    cycle_end = serializers.DateTimeField()
    statistics_status = serializers.ChoiceField(choices=["available", "no_cycle", "denied"])
    summary = JournalSummarySerializer()
    records = ManagerJournalRecord(many=True)


class ManagerJournalData(serializers.Serializer):
    date = serializers.DateField()
    saved_at = serializers.DateTimeField()
    stale = serializers.BooleanField()
    summary = JournalSummarySerializer()
    templates = ManagerJournalGroup(many=True)


class ManagerJournalResponse(serializers.Serializer):
    generated_at = serializers.DateTimeField()
    timezone = serializers.CharField()
    data = ManagerJournalData()
    warnings = serializers.ListField(child=serializers.CharField())
    links = serializers.DictField()

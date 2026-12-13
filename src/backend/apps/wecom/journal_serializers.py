from datetime import date

from django.utils import timezone
from rest_framework import serializers

from .directory_serializers import StrictSerializer


class JournalDateQuery(StrictSerializer):
    date = serializers.DateField()

    def validate_date(self, value):
        # 北京时间 1970-01-01 的零点是负时间戳，企微查询只接受非负秒数。
        if value <= date(1970, 1, 1) or value > timezone.localdate():
            raise serializers.ValidationError("请选择有效的提交日期，不能晚于今天。")
        return value


class JournalQuery(JournalDateQuery):
    cursor = serializers.IntegerField(min_value=0, max_value=2 ** 32 - 1, default=0)


class JournalStatisticsQuery(JournalDateQuery):
    template_id = serializers.CharField(max_length=256)

    def validate_template_id(self, value):
        if len(value.encode()) > 256:
            raise serializers.ValidationError("汇报模板标识过长。")
        return value


class JournalFieldSerializer(serializers.Serializer):
    title = serializers.CharField()
    text = serializers.CharField(allow_blank=True)


class JournalSerializer(serializers.Serializer):
    id = serializers.CharField()
    template_id = serializers.CharField(allow_blank=True)
    template = serializers.CharField()
    submitted_at = serializers.IntegerField()
    author = serializers.CharField()
    departments = serializers.ListField(child=serializers.CharField())
    fields = JournalFieldSerializer(many=True)


class JournalPage(serializers.Serializer):
    data = JournalSerializer(many=True)
    next_cursor = serializers.IntegerField(allow_null=True)


class JournalDayResponse(serializers.Serializer):
    data = JournalSerializer(many=True)
    saved_at = serializers.DateTimeField(allow_null=True)


class JournalCycleSerializer(serializers.Serializer):
    start = serializers.IntegerField()
    end = serializers.IntegerField()
    submitted = serializers.ListField(child=serializers.CharField())
    missing = serializers.ListField(child=serializers.CharField())
    late = serializers.ListField(child=serializers.CharField())


class JournalStatisticsResponse(serializers.Serializer):
    data = JournalCycleSerializer(many=True)

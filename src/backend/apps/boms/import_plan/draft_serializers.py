from rest_framework import serializers

from .check_serializers import ImportCheckResultSerializer, ImportPlanCheckRequestSerializer
from .serializers import StrictSerializer


class ImportDraftRequestSerializer(ImportPlanCheckRequestSerializer):
    plan_token = serializers.CharField(max_length=1024, trim_whitespace=False)


class ImportDraftKeySerializer(StrictSerializer):
    idempotency_key = serializers.RegexField(r"\A[!-~]{1,128}\Z", trim_whitespace=False)


class BuiltImportPlanSerializer(serializers.Serializer):
    plan = serializers.DictField()
    plan_token = serializers.CharField()
    checks = ImportCheckResultSerializer()


class BuiltImportResponseSerializer(serializers.Serializer):
    data = BuiltImportPlanSerializer()


class SavedImportBomSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    product_id = serializers.UUIDField()
    bom_number = serializers.CharField()
    version_number = serializers.IntegerField()
    status = serializers.CharField()
    etag = serializers.CharField()
    line_count = serializers.IntegerField()
    pending_new_count = serializers.IntegerField()
    product_confirmed = serializers.BooleanField()


class ImportReadbackSerializer(serializers.Serializer):
    matched = serializers.BooleanField()
    checked_boms = serializers.IntegerField()
    checked_lines = serializers.IntegerField()
    differences = serializers.ListField(child=serializers.DictField())


class ImportDraftResultSerializer(serializers.Serializer):
    production_task_id = serializers.UUIDField()
    drafts = SavedImportBomSerializer(many=True)
    readback_diff = ImportReadbackSerializer()
    check_exit_code = serializers.IntegerField()
    check_counts = serializers.DictField(child=serializers.IntegerField())


class ImportDraftResponseSerializer(serializers.Serializer):
    data = ImportDraftResultSerializer()

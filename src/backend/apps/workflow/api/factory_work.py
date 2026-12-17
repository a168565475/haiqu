"""员工个人工作入口，仅接受 ERP Session，厂长写操作仍走 MCP。"""
from django.conf import settings
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import serializers
from rest_framework.exceptions import NotFound
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.api.concurrency import etag_for_instance
from ..factory_selectors import get_work, personal_list, present
from ..factory_services import feedback


class FeedbackInput(serializers.Serializer):
    action = serializers.ChoiceField(choices=['accept', 'progress', 'blocked', 'submit'])
    note = serializers.CharField(max_length=1000, required=False, allow_blank=True, default='')

    def validate(self, attrs):
        if set(self.initial_data) - set(self.fields):
            raise serializers.ValidationError('只能填写反馈类型和内容。')
        if attrs['action'] != 'accept' and not attrs['note']:
            raise serializers.ValidationError({'note': '请填写实际进度、阻碍或完成结果。'})
        return attrs


class FactoryWorkEventSerializer(serializers.Serializer):
    action = serializers.CharField()
    label = serializers.CharField()
    actor = serializers.CharField()
    note = serializers.CharField()
    at = serializers.DateTimeField()


class FactoryWorkRowSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    number = serializers.CharField()
    production_task_id = serializers.UUIDField(allow_null=True)
    task_number = serializers.CharField()
    title = serializers.CharField()
    description = serializers.CharField()
    criteria = serializers.CharField()
    manager = serializers.CharField()
    assignee = serializers.CharField()
    assignee_id = serializers.UUIDField()
    priority = serializers.CharField()
    status = serializers.CharField()
    due_at = serializers.DateTimeField()
    overdue = serializers.BooleanField()
    version = serializers.IntegerField()
    result = serializers.CharField()
    blocker = serializers.CharField()
    created_at = serializers.DateTimeField()
    submitted_at = serializers.DateTimeField(allow_null=True)
    completed_at = serializers.DateTimeField(allow_null=True)
    can_feedback = serializers.BooleanField()


class FactoryWorkDetailSerializer(FactoryWorkRowSerializer):
    events = FactoryWorkEventSerializer(many=True)


class FactoryWorkListSerializer(serializers.Serializer):
    items = FactoryWorkRowSerializer(many=True)


class FactoryWorkView(APIView):
    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        if not settings.FACTORY_WORK_ENABLED:
            raise NotFound()

    def detail_response(self, request, work):
        return Response(present(work, viewer=request.employee, detail=True),
                        headers={'ETag': etag_for_instance(work.task), 'Cache-Control': 'no-store'})


class MyWorkListView(FactoryWorkView):
    @extend_schema(operation_id='factory_work_list', responses=FactoryWorkListSerializer)
    def get(self, request):
        return Response(personal_list(request), headers={'Cache-Control': 'no-store'})


class MyWorkDetailView(FactoryWorkView):
    @extend_schema(operation_id='factory_work_retrieve', responses=FactoryWorkDetailSerializer)
    def get(self, request, pk):
        return self.detail_response(request, get_work(request, pk, personal=True))


class MyWorkFeedbackView(FactoryWorkView):
    @extend_schema(operation_id='factory_work_feedback', request=FeedbackInput, responses=FactoryWorkDetailSerializer, parameters=[
        OpenApiParameter('If-Match', str, OpenApiParameter.HEADER, required=True),
        OpenApiParameter('Idempotency-Key', str, OpenApiParameter.HEADER, required=True),
    ])
    def post(self, request, pk):
        form = FeedbackInput(data=request.data)
        form.is_valid(raise_exception=True)
        key = serializers.CharField(max_length=128).run_validation(request.headers.get('Idempotency-Key'))
        return self.detail_response(request, feedback(request, pk, key=key, **form.validated_data))

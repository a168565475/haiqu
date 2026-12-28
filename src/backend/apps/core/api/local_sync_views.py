from django.conf import settings
from django.http import Http404
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from ..local_sync import state
from .permissions import HasActiveEmployee


class LocalSyncResult(serializers.Serializer):
    tasks = serializers.IntegerField()
    boms = serializers.IntegerField()
    rows = serializers.IntegerField()
    files = serializers.IntegerField()
    seconds = serializers.IntegerField()


class LocalSyncState(serializers.Serializer):
    id = serializers.CharField(required=False)
    state = serializers.ChoiceField(choices=["idle", "running", "done", "failed"])
    step = serializers.CharField(required=False)
    message = serializers.CharField(required=False)
    result = LocalSyncResult(required=False)


class LocalSyncResponse(serializers.Serializer):
    data = LocalSyncState()


class LocalProductionSyncView(APIView):
    """本机“同步正式站数据”。只在本机打开；正式站上当作没有这个接口。"""

    permission_classes = [IsAuthenticated, HasActiveEmployee]

    def initial(self, request, *args, **kwargs):
        if not settings.LOCAL_PRODUCTION_SYNC_ROOT:
            raise Http404
        super().initial(request, *args, **kwargs)
        if not request.user.is_superuser:
            raise PermissionDenied("只有超级管理员能同步正式站数据。")

    @extend_schema(responses=LocalSyncResponse)
    def get(self, request):
        return Response({"data": state.current()})

    @extend_schema(request=None, responses={202: LocalSyncResponse, 409: LocalSyncResponse})
    def post(self, request):
        try:
            return Response({"data": state.start()}, status=202)
        except state.AlreadyRunning:
            return Response({"data": state.current()}, status=409)

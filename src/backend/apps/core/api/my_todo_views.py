from drf_spectacular.utils import OpenApiParameter, extend_schema, extend_schema_serializer
from rest_framework import serializers
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .permissions import HasActiveEmployee


class MyTodos(serializers.Serializer):
    groups = serializers.ListField(child=serializers.DictField(), help_text="有事的几类：{label, count, path, late, rows}；own=1 时没有 rows，角标里有的没有 count，给 badge")
    failed = serializers.ListField(child=serializers.CharField(), help_text="没算出来的几类；own=1 时不给")


@extend_schema_serializer(many=False)
class MyTodosResponse(serializers.Serializer):
    data = MyTodos()


class MyTodosView(APIView):
    """我的待办：等着当前账号办的事。用不用得了智能体都给，每一类照对应页面的权限算。"""

    permission_classes = [IsAuthenticated, HasActiveEmployee]

    @extend_schema(parameters=[OpenApiParameter("own", bool, description="只要数字，给右上角用；菜单角标已经算过的不再算，写明用哪个角标")], responses=MyTodosResponse)
    def get(self, request):
        from apps.assistant import todos
        from apps.assistant.actor import ActorContext

        actor = ActorContext(request.user, request.employee)
        if request.query_params.get("own") == "1":
            return Response({"data": {"groups": todos.numbers(actor, own=True), "failed": []}})
        groups, failed = todos.page(actor)
        return Response({"data": {"groups": groups, "failed": failed}})

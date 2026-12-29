from drf_spectacular.utils import extend_schema, extend_schema_serializer
from rest_framework import serializers
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from ..menu_todos import menu_todos
from .permissions import HasActiveEmployee


class MenuTodos(serializers.Serializer):
    counts = serializers.DictField(child=serializers.IntegerField())
    plans = serializers.DictField(child=serializers.IntegerField())
    outsourcing = serializers.DictField(child=serializers.IntegerField())


@extend_schema_serializer(many=False)
class MenuTodosResponse(serializers.Serializer):
    data = MenuTodos()


class MenuTodosView(APIView):
    """菜单角标的数字。只返回当前账号有权限办理的菜单。"""

    permission_classes = [IsAuthenticated, HasActiveEmployee]

    @extend_schema(responses=MenuTodosResponse)
    def get(self, request):
        return Response({'data': menu_todos(request)})

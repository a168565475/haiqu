from math import isfinite

from django.http import HttpResponseRedirect
from django.shortcuts import render
from django.utils.decorators import method_decorator
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_protect
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import serializers
from rest_framework.exceptions import NotFound, PermissionDenied
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .training import (
    REQUIRES, delete_campaign, progress, read_campaign, required_member, save_lesson, training_member,
)
from .training_launch import training_available_on_host, start_real_pages
from .training_database import management_revision
from .training_snapshot import DIRECTORS


class LessonSerializer(serializers.Serializer):
    lessonId = serializers.ChoiceField(choices=list(REQUIRES))
    answers = serializers.DictField(allow_empty=False)
    rev = serializers.CharField(max_length=100, required=False)

    def validate_answers(self, answers):
        if len(answers) > 64:
            raise serializers.ValidationError("练习步骤数过多。")
        for key, value in answers.items():
            if not key.isascii() or not key.replace("-", "").replace("_", "").isalnum() or len(key) > 60:
                raise serializers.ValidationError("练习步骤名无效。")
            if isinstance(value, str) and len(value) <= 512:
                continue
            if type(value) in (int, float) and abs(value) <= 10**12 and isfinite(value):
                continue
            if isinstance(value, list) and len(value) <= 32 and all(isinstance(s, str) and len(s) <= 200 for s in value):
                continue
            raise serializers.ValidationError("练习答案格式无效。")
        return answers


def identity_header(request):
    ctx = getattr(request, "_identity_context", None)
    return ctx.control["version"] if ctx and ctx.control else ""


def may_preview(request):
    if not (request.user.is_active and request.user.is_superuser and training_available_on_host(request)):
        return False
    ctx = getattr(request, "_identity_context", None)
    return not (ctx and ctx.control and ctx.control.get("active"))


def plan_training_available(request, campaign, workshop):
    if not campaign:
        return False
    if request.user.is_superuser:
        return may_preview(request) and any(
            member["training"]["workshop"] == workshop for member in campaign["members"].values()
        )
    if not training_available_on_host(request):
        return False
    member = training_member(request, campaign)
    return member is not None and member["training"]["workshop"] == workshop


@method_decorator(never_cache, name="dispatch")
class TrainingView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(parameters=[OpenApiParameter("availability", str),
                               OpenApiParameter("workshop", str, enum=list(DIRECTORS))], responses=OpenApiTypes.OBJECT)
    def get(self, request):
        campaign = read_campaign()
        if request.query_params.get("availability") == "1":
            if "workshop" in request.query_params:
                workshop = serializers.ChoiceField(choices=DIRECTORS).run_validation(request.query_params["workshop"])
                return Response({"available": plan_training_available(request, campaign, workshop)})
            return Response({"available": training_available_on_host(request) and training_member(request, campaign) is not None})
        return Response(required_member(request, campaign)["training"])


@method_decorator(never_cache, name="dispatch")
class OpenTrainingView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(parameters=[OpenApiParameter("device", str, enum=["mobile", "desktop"])], responses=OpenApiTypes.STR)
    def get(self, request):
        campaign = read_campaign()
        member = required_member(request, campaign)
        device = serializers.ChoiceField(choices=["mobile", "desktop"]).run_validation(request.query_params.get("device", "desktop"))
        return start_real_pages(request, campaign, member, device, preview=False)


@method_decorator(never_cache, name="dispatch")
class PreviewTrainingView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(parameters=[OpenApiParameter("device", str, enum=["mobile", "desktop"]),
                               OpenApiParameter("workshop", str, enum=list(DIRECTORS))], responses=OpenApiTypes.STR)
    def get(self, request):
        if not may_preview(request):
            raise NotFound()
        category = serializers.ChoiceField(choices=DIRECTORS.keys()).run_validation(request.query_params.get("workshop"))
        device = serializers.ChoiceField(choices=["desktop", "mobile"]).run_validation(request.query_params.get("device", "desktop"))
        campaign = read_campaign()
        if campaign is None:
            raise NotFound("尚未准备训练副本。")
        member = next(m for m in campaign["members"].values() if m["training"]["workshop"] == category)
        return start_real_pages(request, campaign, member, device, preview=True)


@method_decorator(never_cache, name="dispatch")
class TrainingProgressView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(responses=OpenApiTypes.OBJECT)
    def get(self, request):
        result = progress(required_member(request, read_campaign()))
        return Response(result, headers={"ETag": result["rev"]})

    @extend_schema(request=LessonSerializer, responses=OpenApiTypes.OBJECT)
    def post(self, request):
        serializer = LessonSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        result = save_lesson(request, data["lessonId"], data["answers"], request.headers.get("If-Match") or data.get("rev"))
        return Response(result, headers={"ETag": result["rev"]})


@method_decorator(never_cache, name="dispatch")
@method_decorator(csrf_protect, name="dispatch")
class TrainingManageView(APIView):
    permission_classes = [IsAuthenticated]

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        if not request.user.is_active or not request.user.is_superuser:
            raise PermissionDenied("仅管理员可以管理训练副本。")

    @extend_schema(responses=OpenApiTypes.STR)
    def get(self, request):
        campaign = read_campaign()
        return render(request, "workshop_training/manage.html", {
            "available": campaign is not None, "etag": management_revision(campaign) if campaign else "",
            "identity_version": identity_header(request), "can_preview": may_preview(request),
        })

    @extend_schema(request=OpenApiTypes.OBJECT, responses=OpenApiTypes.OBJECT)
    def post(self, request):
        if request.data.get("confirm") != "delete":
            raise serializers.ValidationError("请先确认删除训练副本和学习记录。")
        delete_campaign(request.headers.get("If-Match") or request.data.get("etag"))
        if "application/json" in request.headers.get("Accept", ""):
            return Response({"deleted": True})
        return HttpResponseRedirect(request.path)

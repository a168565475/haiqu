"""业务助手（M7-T1）：场景、方法库、外贸网址、对话。对话只能看自己的。"""
from django.db.models import Max, Prefetch
from django.http import HttpResponse
from drf_spectacular.utils import extend_schema
from rest_framework import serializers, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.parsers import MultiPartParser
from rest_framework.response import Response

from .. import visibility
from ..assistant import files, library, reactivation, service
from ..assistant.scenarios import BY_ID, CARDS, SITUATIONS
from ..models import AssistantFile, AssistantMessage, AssistantThread, LeadCompany
from .views import PERMISSIONS


class AssistantMessageSerializer(serializers.ModelSerializer):
    status_label = serializers.CharField(source="get_status_display", read_only=True)

    class Meta:
        model = AssistantMessage
        fields = ["id", "question", "attachment", "use_web", "status", "status_label", "result", "methods", "kb_refs",
                  "sources", "model_name", "cost_usd", "error", "created_at", "finished_at", "files"]

    files = serializers.SerializerMethodField()

    def get_files(self, obj) -> list[dict]:
        return [{"id": str(f.pk), "filename": f.filename, "size": f.size} for f in obj.files.all()]


class AssistantThreadSerializer(serializers.ModelSerializer):
    company_id = serializers.UUIDField(allow_null=True, read_only=True)
    company_name = serializers.CharField(source="company.name", default="", read_only=True)
    last_status = serializers.CharField(read_only=True, default="")

    class Meta:
        model = AssistantThread
        fields = ["id", "scenario", "title", "company_id", "company_name", "last_status", "created_at", "updated_at"]


class AssistantThreadDetailSerializer(AssistantThreadSerializer):
    messages = AssistantMessageSerializer(many=True, read_only=True)

    class Meta(AssistantThreadSerializer.Meta):
        fields = AssistantThreadSerializer.Meta.fields + ["messages"]


class AskSerializer(serializers.Serializer):
    scenario = serializers.CharField(max_length=30, required=False)
    question = serializers.CharField(max_length=service.QUESTION_CHARS, required=False, allow_blank=True, trim_whitespace=False)
    attachment = serializers.CharField(max_length=service.ATTACHMENT_CHARS, required=False, allow_blank=True, trim_whitespace=False)
    company_id = serializers.UUIDField(required=False, allow_null=True)
    use_web = serializers.BooleanField(required=False, default=False)
    file_id = serializers.UUIDField(required=False, allow_null=True)
    file_ids = serializers.ListField(child=serializers.UUIDField(), required=False, max_length=service.MAX_FILES)
    details = serializers.JSONField(required=False)  # 点选式场景填的内容（激活沉睡客户）


class AssistantViewSet(viewsets.GenericViewSet):
    """业务助手：GET meta（场景、方法类别）、methods、methods/<id>、websites；threads 列表 / 新建 / 详情 / 追问。"""

    permission_classes = PERMISSIONS
    action_permission_map = {
        "meta": "outreach.view_assistantthread",
        "methods": "outreach.view_assistantthread",
        "method_detail": "outreach.view_assistantthread",
        "websites": "outreach.view_assistantthread",
        "list": "outreach.view_assistantthread",
        "retrieve": "outreach.view_assistantthread",
        "create": "outreach.add_assistantthread",
        "upload": "outreach.add_assistantthread",
        "follow_up": "outreach.add_assistantthread",
        "poster": "outreach.view_assistantthread",
    }
    queryset = AssistantThread.objects.none()
    serializer_class = AssistantThreadSerializer

    def _mine(self):
        return AssistantThread.objects.filter(employee=self.request.employee)

    def _thread(self, pk) -> AssistantThread:
        thread = self._mine().select_related("company").filter(pk=pk).first()
        if thread is None:
            raise NotFound()
        return thread

    def _detail(self, thread, code=status.HTTP_200_OK):
        thread = AssistantThread.objects.select_related("company").prefetch_related(
            "messages", Prefetch("messages__files", queryset=AssistantFile.objects.defer("content"))).get(pk=thread.pk)
        return Response({"data": AssistantThreadDetailSerializer(thread).data}, status=code)

    @action(detail=False, methods=["get"])
    def meta(self, request):
        groups = {}
        for row in library.all_methods():
            groups[row["group"]] = groups.get(row["group"], 0) + 1
        return Response({"data": {
            "scenarios": [{"id": card.id, "title": card.label, "group": card.situation, "give": card.give, "get": card.get, "need": card.need,
                           "hint": card.hint, "web": BY_ID[card.id].web} for card in CARDS],
            "scenario_groups": SITUATIONS,
            "method_groups": [{"code": code, "name": name, "count": groups.get(code, 0)} for code, name in library.GROUPS.items()],
            "method_total": len(library.all_methods()),
            "reactivation": reactivation.options(),
        }})

    @action(detail=False, methods=["get"])
    def methods(self, request):
        group, query = request.query_params.get("group", ""), request.query_params.get("q", "").strip().lower()
        rows = [{"id": row["id"], "title": row["title"], "group": row["group"], "group_name": library.GROUPS.get(row["group"], ""),
                 "characters": row.get("characters", 0)}
                for row in library.all_methods()
                if (not group or row["group"] == group) and (not query or query in row["title"].lower() or query in row["id"].lower())]
        return Response({"data": rows})

    @action(detail=False, methods=["get"], url_path=r"methods/(?P<method_id>[A-Z]{4}-\d{2})")
    def method_detail(self, request, method_id=None):
        try:
            row = library.method(method_id)
        except KeyError:
            raise NotFound() from None
        return Response({"data": {"id": row["id"], "title": row["title"], "group": row["group"],
                                  "group_name": row["group_name"], "content": library.clean(row["content"])}})

    @action(detail=False, methods=["get"])
    def websites(self, request):
        return Response({"data": [{"title": library.hunter_sources()[key]["title"], "content": library.hunter_text(key)}
                                  for key in ("websites", "regional")]})

    def list(self, request):
        threads = self._mine().select_related("company").annotate(last=Max("messages__created_at"))
        company = request.query_params.get("company_id")
        if company:
            threads = threads.filter(company_id=company)
        threads = list(threads.order_by("-updated_at")[:100])
        last = {item.thread_id: item.status for item in
                AssistantMessage.objects.filter(thread__in=threads).order_by("thread_id", "-created_at").distinct("thread_id")}
        for thread in threads:
            thread.last_status = last.get(thread.pk, "")
        return Response({"data": AssistantThreadSerializer(threads, many=True).data})

    def retrieve(self, request, pk=None):
        return self._detail(self._thread(pk))

    @extend_schema(request=AskSerializer)
    def create(self, request):
        serializer = AskSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        company = None
        if data.get("company_id"):
            company = visibility.companies(LeadCompany.objects.filter(pk=data["company_id"], archived_at__isnull=True),
                                           request).first()
            if company is None:
                raise NotFound("没有这家公司。")
        message = service.ask(employee=request.employee, scenario_id=data.get("scenario", ""), question=data.get("question", ""),
                              attachment=data.get("attachment", ""), company=company, use_web=data.get("use_web", False),
                              file_id=data.get("file_id"), file_ids=data.get("file_ids") or (), details=data.get("details"))
        return self._detail(message.thread, status.HTTP_201_CREATED)

    @extend_schema(request=None)
    @action(detail=True, methods=["get"], url_path=r"messages/(?P<message_id>[0-9a-fA-F-]{36})/poster")
    def poster(self, request, pk=None, message_id=None):
        """激活沉睡客户的海报。?shape=tall 竖版；?download=1 下载。"""
        message = self._thread(pk).messages.filter(pk=message_id).first()
        tall = request.query_params.get("shape") == "tall"
        image = reactivation.poster_image(message.result, tall=tall) if message else None
        if image is None:
            raise NotFound()
        response = HttpResponse(image, content_type="image/jpeg")
        response["Cache-Control"] = "private, max-age=300"
        if request.query_params.get("download") == "1":
            response["Content-Disposition"] = f'attachment; filename="hitree-poster{"-tall" if tall else ""}.jpg"'
        return response

    @extend_schema(request=AskSerializer)
    @action(detail=True, methods=["post"])
    def follow_up(self, request, pk=None):
        thread = self._thread(pk)
        serializer = AskSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        service.ask(employee=request.employee, scenario_id=thread.scenario, question=data.get("question", ""),
                    attachment=data.get("attachment", ""), use_web=data.get("use_web", False), thread=thread,
                    file_id=data.get("file_id"), file_ids=data.get("file_ids") or ())
        return self._detail(thread, status.HTTP_201_CREATED)

    @extend_schema(request=None)
    @action(detail=False, methods=["post"], url_path="files", parser_classes=[MultiPartParser])
    def upload(self, request):
        """上传文件：PDF 和图片（聊天截图）存下等提问时交给模型读；Word / Excel / 文本转成文字返回，放进资料框。"""
        upload = request.FILES.get("file")
        if upload is None:
            raise ValidationError({"file": ["请选文件。"]})
        if upload.size > files.MAX_BYTES:
            raise ValidationError({"file": ["文件不能超过 10 MB。"]})
        name, data = upload.name or "file", upload.read()
        try:
            kind = files.suffix(name)
            if kind == "pdf" or kind in files.IMAGE_TYPES:
                saved = service.save_upload(employee=request.employee, filename=name, data=data)
                return Response({"data": {"kind": "pdf" if kind == "pdf" else "image", "id": str(saved.pk),
                                          "filename": saved.filename, "size": saved.size}},
                                status=status.HTTP_201_CREATED)
            result = files.read_text(name, data)
        except files.FileReadError as exc:
            raise ValidationError({"file": [str(exc)]}) from None
        return Response({"data": {"kind": "text", "filename": name, "text": result.text, "characters": len(result.text),
                                  "truncated": result.truncated}})


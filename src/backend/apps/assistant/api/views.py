"""企业智能体接口。对话只有本人能看；点过“答得不对”的那一问才给管理员看。"""
from datetime import timedelta

from django.contrib.auth import SESSION_KEY
from django.contrib.auth import get_user_model
from django.db import DatabaseError, transaction
from django.db.models import Exists, OuterRef, Prefetch, Sum
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404
from django.utils import timezone
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.access_control.module_policy import has_permission
from apps.ai_gateway.money import yuan
from apps.ai_gateway.services import MODELS, REASONING_EFFORTS
from apps.core import identity_switch_services as identity
from apps.core.api.exceptions import Conflict
from apps.core.api.permissions import BusinessActionPermission, HasActiveEmployee
from apps.organizations.models import RoleProfile

from .. import asks, features, files, followups, forms, messages, proposals, role_notes, schedules, services, shortcuts, tasks, todos, watches
from ..actions import supported_actions
from ..actor import ActorContext, ActorDenied, actor_for
from ..features import FEATURES
from ..memory import MAX_ITEMS
from ..models import ACTIVE_STATUSES, Alias, AliasStatus, AssistantFile, AssistantSettings, BackgroundTask, Conversation, DailyUsage, Draft, FileKind, Memory, Pick, Proposal, RoleNote, RoleNoteStatus, Schedule, Turn, Watch
from ..permissions import MANAGE, USE
from ..tools import TOOLS, available_tools
from .serializers import (
    AskSerializer, CompanyAliasInputSerializer, CompanyAliasSerializer, CompanyAliasUpdateSerializer, ConfirmSerializer, DecisionSerializer,
    ConversationDetailSerializer, ConversationSerializer, DraftContentSerializer, DraftSerializer, FileSerializer, FileUploadSerializer, FollowupSerializer, IssueSerializer,
    IssueUpdateSerializer, MemorySerializer, MessageListSerializer, MessageQuerySerializer, MineSerializer, OpenedMessageSerializer, OwnAliasSerializer, PickInputSerializer, PickSerializer, PollQuerySerializer, ProposalSerializer, RoleNoteCreateSerializer, RoleNoteInputSerializer,
    RoleNoteListSerializer, RoleNoteSerializer, ScheduleSerializer,
    ProposeSerializer, ReportSerializer, SettingsSerializer, ShortcutsSerializer, StatusSerializer, TaskSerializer, TodoNumbersSerializer, TurnSerializer, UsefulSerializer, WatchSerializer,
)

TESTING = "现在是管理员在用这位员工的身份测试，不能动他的消息。"
PERMISSIONS = [IsAuthenticated, HasActiveEmployee, BusinessActionPermission]
TURN_PARTS = ("steps", "memories", "aliases", "files", "drafts", "tasks", "watches", "schedules", "proposals__items", "proposals__reversals", "picks__proposal", "picks__later")


def acting_admin(request):
    """管理员切换成某员工时，返回这位管理员；平时返回 None。查不出是谁就拒绝，不能当成员工本人。"""
    ctx = getattr(request._request, "_identity_context", None)
    if not ctx or not ctx.control or not ctx.control.get("active"):
        return None
    row = identity.session_row(ctx.root)
    user_id = row.get_decoded().get(SESSION_KEY) if row else None
    admin = get_user_model().objects.filter(pk=user_id, is_active=True).first() if user_id else None
    if admin is None:
        raise PermissionDenied("身份会话已变化，请重新登录。")
    return admin


class AssistantStatusView(APIView):
    """要不要显示入口。没有权限的人也能问，只回答能不能用。"""

    permission_classes = [IsAuthenticated, HasActiveEmployee]

    @extend_schema(responses=StatusSerializer)
    def get(self, request):
        config = AssistantSettings.load()
        can_use = has_permission(request, USE)
        reason = "" if config.enabled and can_use else ("" if not can_use else services.CLOSED)
        return Response({"data": StatusSerializer({
            "can_use": can_use, "can_manage": has_permission(request, MANAGE), "enabled": config.enabled,
            "testing": acting_admin(request) is not None, "reason": reason,
            "remembers": can_use and "remember" not in config.disabled_tools, "reads_files": can_use and "read_file" not in config.disabled_tools,
            "reads_originals": can_use and "read_file" not in config.disabled_tools and files.reads_originals(config),
            "runs_tasks": can_use and "start_task" not in config.disabled_tools}).data})


class ConversationViewSet(viewsets.GenericViewSet):
    permission_classes = PERMISSIONS
    action_permission_map = dict.fromkeys(("list", "retrieve", "partial_update", "destroy"), USE)
    serializer_class = ConversationSerializer
    queryset = Conversation.objects.none()
    lookup_value_converter = "uuid"

    def get_queryset(self):
        active = Turn.objects.filter(conversation=OuterRef("pk"), status__in=ACTIVE_STATUSES)
        return services.own_conversations(self.request.employee, acting_admin(self.request)).annotate(active=Exists(active))

    @extend_schema(responses=ConversationSerializer(many=True))
    def list(self, request):
        # 到点报的、他没接着问过的，在“消息”里看，不和他自己问的混在一起
        asked = Exists(Turn.objects.filter(conversation=OuterRef("pk")).exclude(stop_reason=services.SCHEDULED))
        return Response({"data": ConversationSerializer(self.get_queryset().filter(asked)[:100], many=True).data})

    @extend_schema(responses=ConversationDetailSerializer)
    def retrieve(self, request, pk=None):
        rows = self.get_queryset().prefetch_related(Prefetch("turns", queryset=Turn.objects.order_by("number").prefetch_related(*TURN_PARTS)))
        return Response({"data": ConversationDetailSerializer(get_object_or_404(rows, pk=pk)).data})

    @extend_schema(request=ConversationSerializer, responses=ConversationSerializer)
    def partial_update(self, request, pk=None):
        conversation = get_object_or_404(self.get_queryset(), pk=pk)
        form = ConversationSerializer(conversation, data=request.data, partial=True)
        form.is_valid(raise_exception=True)
        return Response({"data": ConversationSerializer(form.save()).data})

    @extend_schema(responses={204: None})
    def destroy(self, request, pk=None):
        services.delete_conversation(get_object_or_404(self.get_queryset(), pk=pk))
        return Response(status=status.HTTP_204_NO_CONTENT)


def own_turn(request, pk) -> Turn:
    rows = Turn.objects.filter(conversation__in=services.own_conversations(request.employee, acting_admin(request)))
    return get_object_or_404(rows.prefetch_related(*TURN_PARTS), pk=pk)


class TurnViewSet(viewsets.GenericViewSet):
    permission_classes = PERMISSIONS
    action_permission_map = dict.fromkeys(("create", "stop", "feedback", "useful", "followup"), USE)
    serializer_class = TurnSerializer
    queryset = Turn.objects.none()
    lookup_value_converter = "uuid"

    @extend_schema(request=AskSerializer, responses={201: TurnSerializer})
    def create(self, request):
        form = AskSerializer(data=request.data)
        form.is_valid(raise_exception=True)
        tester, message = acting_admin(request), form.validated_data.get("message_id")
        if message and tester:
            raise PermissionDenied(TESTING)
        turn = services.ask(employee=request.employee, question=form.validated_data["question"], tester=tester,
                            about=messages.quoted(messages.find(request.employee, message), request.user) if message else None,
                            conversation_id=form.validated_data.get("conversation_id"), page_path=form.validated_data.get("page", ""),
                            file_ids=form.validated_data.get("file_ids", ()))
        return Response({"data": TurnSerializer(turn).data}, status=status.HTTP_201_CREATED)

    @extend_schema(request=None, responses=TurnSerializer)
    @action(detail=True, methods=["post"])
    def stop(self, request, pk=None):
        services.stop(own_turn(request, pk))
        return Response({"data": TurnSerializer(own_turn(request, pk)).data})

    @extend_schema(request=FollowupSerializer, responses=OpenApiTypes.OBJECT)
    @action(detail=True, methods=["post"])
    def followup(self, request, pk=None):
        """点了下一步按钮。只收是哪一个：替他问什么、打开哪一页，都以服务器存的为准，权限按现在的算。"""
        form = FollowupSerializer(data=request.data)
        form.is_valid(raise_exception=True)
        turn, tester = own_turn(request, pk), acting_admin(request)
        if not features.is_on(features.NEXT_STEPS, AssistantSettings.load().disabled_tools):
            raise PermissionDenied("管理员关掉了这些按钮，请直接打字问。")
        button = followups.find(turn, form.validated_data["key"])
        done = {"turn": None, "action": None}
        if button["ask"]:
            asked = services.ask(employee=request.employee, question=button["ask"], tester=tester, conversation_id=turn.conversation_id, page_path=turn.page_path)
            done["turn"] = TurnSerializer(asked).data
        else:
            done["action"] = followups.opened(ActorContext(request.user, request.employee), button)
        services.pressed(turn, button["key"])
        return Response({"data": done})

    @extend_schema(request=ReportSerializer, responses=TurnSerializer)
    @action(detail=True, methods=["post"])
    def feedback(self, request, pk=None):
        form = ReportSerializer(data=request.data)
        form.is_valid(raise_exception=True)
        services.report(own_turn(request, pk), **form.validated_data)
        return Response({"data": TurnSerializer(own_turn(request, pk)).data})

    @extend_schema(request=UsefulSerializer, responses=TurnSerializer)
    @action(detail=True, methods=["post"])
    def useful(self, request, pk=None):
        form = UsefulSerializer(data=request.data)
        form.is_valid(raise_exception=True)
        services.mark_useful(own_turn(request, pk), **form.validated_data)
        return Response({"data": TurnSerializer(own_turn(request, pk)).data})


class PollView(APIView):
    """取一问的进度和答案。路径固定，列入 IDENTITY_SHARED_READ_ENDPOINTS；只读，不能保存会话。"""

    permission_classes = PERMISSIONS
    action_permission_map = {"poll": USE}
    action = "poll"

    @extend_schema(parameters=[PollQuerySerializer], responses=TurnSerializer)
    def get(self, request):
        form = PollQuerySerializer(data=request.query_params)
        form.is_valid(raise_exception=True)
        turn = own_turn(request, form.validated_data["turn"])
        if services.settle(turn):
            turn = own_turn(request, turn.pk)
        return Response({"data": TurnSerializer(turn).data})


class MessageViewSet(viewsets.GenericViewSet):
    """本人的消息。管理员切换成某员工时看不到，也不能替他标成已读。"""

    permission_classes = PERMISSIONS
    action_permission_map = dict.fromkeys(("list", "open", "read_all"), USE)
    serializer_class = OpenedMessageSerializer
    lookup_value_converter = "uuid"

    @extend_schema(parameters=[MessageQuerySerializer], responses=MessageListSerializer)
    def list(self, request):
        form = MessageQuerySerializer(data=request.query_params)
        form.is_valid(raise_exception=True)
        if acting_admin(request):
            return Response({"data": [], "count": 0, "page": 1, "unread": 0})
        after = form.validated_data.get("after")
        found = messages.since(request.employee, request.user, after) if after else messages.page(request.employee, request.user, form.validated_data["page"])
        return Response(MessageListSerializer(found).data)

    @extend_schema(request=None, responses=OpenedMessageSerializer)
    @action(detail=True, methods=["post"])
    def open(self, request, pk=None):
        """点开一条：标成已读，给出能去的地方。"""
        self._check(request)
        messages.mark_read(request.employee, messages.find(request.employee, pk).pk)
        row = messages.find(request.employee, pk)
        shown = messages.payload(row, request.user)
        shown["conversation_id"] = shown["conversation_id"] or messages.still_watching(row)
        return Response({"data": OpenedMessageSerializer({**shown, "link": messages.link(row, ActorContext(request.user, request.employee))}).data})

    @extend_schema(request=None, responses={204: None})
    @action(detail=False, methods=["post"], url_path="read-all")
    def read_all(self, request):
        self._check(request)
        messages.mark_read(request.employee)
        return Response(status=status.HTTP_204_NO_CONTENT)

    @staticmethod
    def _check(request):
        if acting_admin(request):
            raise PermissionDenied(TESTING)


class ShortcutsView(APIView):
    """打开时的快捷指令，和停在某一页时搭的话。"""

    permission_classes = PERMISSIONS
    action_permission_map = {"shortcuts": USE}
    action = "shortcuts"

    @extend_schema(responses=ShortcutsSerializer)
    def get(self, request):
        config = AssistantSettings.load()
        found = shortcuts.for_person(ActorContext(request.user, request.employee), tuple(config.disabled_tools)) if config.enabled else {"do": [], "ask": [], "hints": []}
        return Response({"data": ShortcutsSerializer(found).data})


class TodosView(APIView):
    """小助手上的数字：有几件事等着本人办、几条消息没看。"""

    permission_classes = PERMISSIONS
    action_permission_map = {"todos": USE}
    action = "todos"

    @extend_schema(parameters=[OpenApiParameter("own", bool, description="只算菜单角标没有的几类，别的给出用哪个角标"),
                               OpenApiParameter("unread", bool, description="只要没看的消息几条；待办的数字网页从 /my-todos/ 取")], responses=TodoNumbersSerializer)
    def get(self, request):
        config, groups, unread, listed = AssistantSettings.load(), [], 0, False
        if config.enabled:
            actor = ActorContext(request.user, request.employee)
            listed = "my_todos" in available_tools(actor, tuple(config.disabled_tools))
            if listed and request.query_params.get("unread") != "1":
                groups = todos.numbers(actor, request.query_params.get("own") == "1")
            unread = messages.unread(request.employee).count()
        return Response({"data": TodoNumbersSerializer({"count": sum(group.get("count", 0) for group in groups), "groups": groups, "unread": unread, "listed": listed}).data})


class MineViewSet(viewsets.GenericViewSet):
    """记住了什么。只有本人能看能删；管理员切换成某员工时看不到，也不能动。"""

    permission_classes = PERMISSIONS
    action_permission_map = dict.fromkeys(("mine", "delete_habit", "delete_alias", "propose", "propose_habit"), USE)
    serializer_class = MineSerializer
    queryset = Memory.objects.none()

    def _rows(self, model):
        return model.objects.none() if acting_admin(self.request) else model.objects.filter(employee=self.request.employee)

    @extend_schema(responses=MineSerializer)
    def mine(self, request):
        enabled = AssistantSettings.load().role_notes_enabled
        return Response({"data": MineSerializer({
            "habits": self._rows(Memory).select_related("role_note"), "aliases": self._rows(Alias).select_related("role_note"), "limit": MAX_ITEMS,
            "role_notes_enabled": enabled, "roles": role_notes.current_roles(request.employee) if enabled else [],
            "role_notes": role_notes.for_employee(request.employee) if enabled else []}).data})

    @extend_schema(responses={204: None})
    def delete_habit(self, request, pk=None):
        self._delete(get_object_or_404(self._rows(Memory), pk=pk))
        return Response(status=status.HTTP_204_NO_CONTENT)

    @extend_schema(responses={204: None})
    def delete_alias(self, request, pk=None):
        self._delete(get_object_or_404(self._rows(Alias).exclude(status=AliasStatus.APPROVED), pk=pk))
        return Response(status=status.HTTP_204_NO_CONTENT)

    @staticmethod
    @transaction.atomic
    def _delete(row):
        role_notes.forget_source(row)
        row.delete()

    @extend_schema(request=ProposeSerializer, responses=OwnAliasSerializer)
    def propose(self, request, pk=None):
        form = ProposeSerializer(data=request.data)
        form.is_valid(raise_exception=True)
        alias = get_object_or_404(self._rows(Alias), pk=pk)
        if form.validated_data["to_role"]:
            if alias.status == AliasStatus.APPROVED:
                raise Conflict("这条已经全厂可用了。")
            role_notes.propose(alias, on=form.validated_data["proposed"])
        else:
            services.propose_alias(alias, on=form.validated_data["proposed"])
        return Response({"data": OwnAliasSerializer(get_object_or_404(self._rows(Alias), pk=pk)).data})

    @extend_schema(request=ProposeSerializer, responses=MemorySerializer)
    def propose_habit(self, request, pk=None):
        """习惯只能提议给本岗位。"""
        form = ProposeSerializer(data=request.data)
        form.is_valid(raise_exception=True)
        role_notes.propose(get_object_or_404(self._rows(Memory), pk=pk), on=form.validated_data["proposed"])
        return Response({"data": MemorySerializer(get_object_or_404(self._rows(Memory), pk=pk)).data})


class DraftViewSet(viewsets.GenericViewSet):
    """替他备好的表。只有本人能取；管理员切换成某员工时没有草稿。单据仍由页面自己的接口保存。"""

    permission_classes = PERMISSIONS
    action_permission_map = dict.fromkeys(("retrieve", "saved"), USE)
    serializer_class = DraftContentSerializer
    queryset = Draft.objects.none()
    lookup_value_converter = "uuid"

    def _own(self, pk) -> Draft:
        rows = Draft.objects.none() if acting_admin(self.request) else Draft.objects.filter(employee=self.request.employee)
        return get_object_or_404(rows, pk=pk)

    def _actor(self):
        config = AssistantSettings.load()
        if not config.enabled or "prepare_form" in config.disabled_tools:
            raise PermissionDenied("管理员已经关掉“帮着填表”，没有填。")
        try:
            return actor_for(self.request.employee.pk)
        except ActorDenied as exc:
            raise PermissionDenied(str(exc)) from None

    @extend_schema(responses=DraftContentSerializer)
    def retrieve(self, request, pk=None):
        draft = self._own(pk)
        return Response({"data": DraftContentSerializer(forms.open_draft(self._actor(), draft)).data})

    @extend_schema(request=None, responses=DraftSerializer)
    @action(detail=True, methods=["post"])
    def saved(self, request, pk=None):
        """页面保存成功后来报一声，单号由服务器自己查。"""
        draft = self._own(pk)
        forms.mark_saved(self._actor(), draft)
        return Response({"data": DraftSerializer(draft).data})


class TaskViewSet(viewsets.GenericViewSet):
    """后台任务只能停。进度和结果跟着那一问一起取。"""

    permission_classes = PERMISSIONS
    action_permission_map = {"stop": USE}
    serializer_class = TaskSerializer
    queryset = BackgroundTask.objects.none()
    lookup_value_converter = "uuid"

    @extend_schema(request=None, responses=TaskSerializer)
    @action(detail=True, methods=["post"])
    def stop(self, request, pk=None):
        rows = BackgroundTask.objects.filter(turn__conversation__in=services.own_conversations(request.employee, acting_admin(request)))
        task = get_object_or_404(rows, pk=pk)
        tasks.stop(task)
        task.refresh_from_db()
        return Response({"data": TaskSerializer(task).data})


class WatchViewSet(viewsets.GenericViewSet):
    """替他盯着的事：看、取消、再盯 30 天。只有本人；管理员用他的身份测试时看不到。"""

    permission_classes = PERMISSIONS
    action_permission_map = {"list": USE, "stop": USE, "renew": USE}
    serializer_class = WatchSerializer
    queryset = Watch.objects.none()
    lookup_value_converter = "uuid"

    def _own(self):
        return Watch.objects.none() if acting_admin(self.request) else watches.his_own(Watch.objects.filter(employee=self.request.employee))

    @extend_schema(responses=WatchSerializer(many=True))
    def list(self, request):
        """在盯的全列，加上最近结束的 20 件。"""
        rows = [*self._own().filter(status="ACTIVE"), *self._own().exclude(status="ACTIVE").order_by("-finished_at")[:20]]
        return Response({"data": WatchSerializer(rows, many=True).data})

    def _changed(self, pk, change):
        row = get_object_or_404(self._own(), pk=pk)
        change(row)
        row.refresh_from_db()
        return Response({"data": WatchSerializer(row).data})

    @extend_schema(request=None, responses=WatchSerializer)
    @action(detail=True, methods=["post"])
    def stop(self, request, pk=None):
        return self._changed(pk, watches.stop)

    @extend_schema(request=None, responses=WatchSerializer)
    @action(detail=True, methods=["post"])
    def renew(self, request, pk=None):
        return self._changed(pk, watches.renew)


class ScheduleViewSet(viewsets.GenericViewSet):
    """他定的每日简报和定时检查：看、取消。改时间在对话里说。"""

    permission_classes = PERMISSIONS
    action_permission_map = {"list": USE, "stop": USE}
    serializer_class = ScheduleSerializer
    queryset = Schedule.objects.none()
    lookup_value_converter = "uuid"

    def _own(self):
        return Schedule.objects.none() if acting_admin(self.request) else Schedule.objects.filter(employee=self.request.employee)

    @extend_schema(responses=ScheduleSerializer(many=True))
    def list(self, request):
        """正在用的，和被系统停掉的（写明原因）；他自己取消的不列。"""
        rows = self._own().exclude(active=False, stopped_why="你取消了")
        return Response({"data": ScheduleSerializer(rows, many=True).data})

    @extend_schema(request=None, responses=ScheduleSerializer)
    @action(detail=True, methods=["post"])
    def stop(self, request, pk=None):
        row = get_object_or_404(self._own(), pk=pk)
        schedules.stop(row)
        row.refresh_from_db()
        return Response({"data": ScheduleSerializer(row).data})


class ProposalViewSet(viewsets.GenericViewSet):
    """确认卡上的按钮。只收卡的编号，不收参数；例外只有三样：勾了哪几条的序号，卡上留下的那几样（排产的工艺），和看过就办的点了哪个按钮。执行用本人现在的权限重查一遍。管理员切换成某员工时不能点。"""

    permission_classes = PERMISSIONS
    action_permission_map = dict.fromkeys(("decide", "confirm", "cancel", "refresh", "undo"), USE)
    serializer_class = ProposalSerializer
    queryset = Proposal.objects.none()
    lookup_value_converter = "uuid"

    def _run(self, request, pk, action):
        if acting_admin(request) is not None:
            raise PermissionDenied(proposals.TESTING)
        if not AssistantSettings.load().enabled:
            raise PermissionDenied(services.CLOSED)
        get_object_or_404(Proposal, pk=pk, employee=request.employee)
        try:
            actor = actor_for(request.employee.pk)
        except ActorDenied as exc:
            raise PermissionDenied(str(exc)) from None
        actor.META, actor.request_id = request.META, getattr(request, "request_id", None)
        try:
            proposal = action(actor, pk)
        except DatabaseError:
            raise Conflict(proposals.BUSY) from None
        proposal = Proposal.objects.prefetch_related("items", "reversals").get(pk=proposal.pk)
        return Response({"data": ProposalSerializer(proposal).data})

    @extend_schema(request=DecisionSerializer, responses=ProposalSerializer)
    @action(detail=True, methods=["post"])
    def decide(self, request, pk=None):
        """看过就办的卡：点了卡上的一个按钮。"""
        form = DecisionSerializer(data=request.data)
        form.is_valid(raise_exception=True)
        return self._run(request, pk, lambda actor, pk: proposals.decide(actor, pk, dict(form.validated_data)))

    @extend_schema(request=ConfirmSerializer, responses=ProposalSerializer)
    @action(detail=True, methods=["post"])
    def confirm(self, request, pk=None):
        """本人点了确认：执行勾选的几条。重复点返回同一个结果。"""
        form = ConfirmSerializer(data=request.data)
        form.is_valid(raise_exception=True)
        return self._run(request, pk, lambda actor, pk: proposals.confirm(actor, pk, form.validated_data.get("items"), form.validated_data.get("picks")))

    @extend_schema(request=None, responses=ProposalSerializer)
    @action(detail=True, methods=["post"])
    def cancel(self, request, pk=None):
        return self._run(request, pk, proposals.cancel)

    @extend_schema(request=None, responses=ProposalSerializer)
    @action(detail=True, methods=["post"])
    def refresh(self, request, pk=None):
        """过期了或单据变了，按原来的参数重新准备。"""
        return self._run(request, pk, proposals.refresh)

    @extend_schema(request=None, responses=ProposalSerializer)
    @action(detail=True, methods=["post"])
    def undo(self, request, pk=None):
        """返回一张反向的确认卡，仍要本人确认。"""
        return self._run(request, pk, proposals.undo)


class PickViewSet(viewsets.GenericViewSet):
    """选项卡：点了哪几个。提交时重新查一遍能选的，选好由程序接着办；管理员用别人的身份测试时能选，办不成。"""

    permission_classes = PERMISSIONS
    action_permission_map = dict.fromkeys(("choose", "next"), USE)
    serializer_class = PickSerializer
    queryset = Pick.objects.none()
    lookup_value_converter = "uuid"

    def _run(self, request, pk, work):
        try:
            pick, action_ = work({"employee": request.employee, "tester": acting_admin(request), "pk": pk})
        except Pick.DoesNotExist:
            raise Http404 from None
        except ActorDenied as exc:
            raise PermissionDenied(str(exc)) from None
        return Response({"data": {"turn": TurnSerializer(own_turn(request, pick.turn_id)).data, "action": action_}})

    @extend_schema(request=PickInputSerializer, responses=OpenApiTypes.OBJECT)
    @action(detail=True, methods=["post"])
    def choose(self, request, pk=None):
        form = PickInputSerializer(data=request.data)
        form.is_valid(raise_exception=True)
        return self._run(request, pk, lambda who: asks.choose(**who, values=form.validated_data["values"]))

    @extend_schema(request=None, responses=OpenApiTypes.OBJECT)
    @action(detail=True, methods=["post"])
    def next(self, request, pk=None):
        """这一批办完了，接着下一批。"""
        return self._run(request, pk, lambda who: (asks.next_batch(**who), None))


class FileViewSet(viewsets.GenericViewSet):
    """本人上传和导出的文件。"""

    permission_classes = PERMISSIONS
    action_permission_map = dict.fromkeys(("list", "create", "destroy", "download"), USE)
    serializer_class = FileSerializer
    queryset = AssistantFile.objects.none()
    lookup_value_converter = "uuid"

    def get_queryset(self):
        return AssistantFile.objects.filter(employee=self.request.employee, tested_by=acting_admin(self.request), expires_at__gt=timezone.now())

    @extend_schema(responses=FileSerializer(many=True))
    def list(self, request):
        return Response({"data": FileSerializer(self.get_queryset().order_by("-created_at")[:200], many=True).data})

    @extend_schema(request=FileUploadSerializer, responses={201: FileSerializer})
    def create(self, request):
        config = AssistantSettings.load()
        if not config.enabled or "read_file" in config.disabled_tools:
            raise PermissionDenied("现在不能上传文件，请联系管理员。")
        form = FileUploadSerializer(data=request.data)
        form.is_valid(raise_exception=True)
        file = files.save_upload(form.validated_data["file"], employee=request.employee, tester=acting_admin(request),
                                 consent=form.validated_data["consent"])
        return Response({"data": FileSerializer(file).data}, status=status.HTTP_201_CREATED)

    @extend_schema(responses={204: None})
    def destroy(self, request, pk=None):
        file = get_object_or_404(self.get_queryset(), pk=pk)
        if file.turn_id and file.turn.status in ACTIVE_STATUSES:
            raise Conflict("正在回答，请等它答完再删。")
        files.remove([file])
        return Response(status=status.HTTP_204_NO_CONTENT)

    @extend_schema(responses={(200, files.XLSX): OpenApiTypes.BINARY})
    @action(detail=True, methods=["get"])
    def download(self, request, pk=None):
        file = get_object_or_404(self.get_queryset(), pk=pk)
        path = files.source(file)
        if not path.is_file():
            raise Http404
        kind = files.XLSX if file.kind == FileKind.EXPORT else "application/octet-stream"
        response = FileResponse(path.open("rb"), as_attachment=True, filename=file.name, content_type=kind)
        response["X-Content-Type-Options"], response["Cache-Control"] = "nosniff", "private, no-store"
        return response


class CompanyAliasViewSet(viewsets.GenericViewSet):
    """公司叫法。员工没有提议的，管理员看不到。"""

    permission_classes = PERMISSIONS
    action_permission_map = dict.fromkeys(("list", "create", "partial_update", "destroy"), MANAGE)
    serializer_class = CompanyAliasSerializer
    queryset = Alias.objects.none()
    lookup_value_converter = "uuid"

    def get_queryset(self):
        return Alias.objects.filter(status__in=[AliasStatus.PROPOSED, AliasStatus.APPROVED]).select_related("employee", "reviewed_by")

    @extend_schema(responses=CompanyAliasSerializer(many=True))
    def list(self, request):
        rows = sorted(self.get_queryset(), key=lambda row: (row.status != AliasStatus.PROPOSED, row.phrase))
        return Response({"data": CompanyAliasSerializer(rows, many=True).data})

    @extend_schema(request=CompanyAliasInputSerializer, responses={201: CompanyAliasSerializer})
    def create(self, request):
        form = CompanyAliasInputSerializer(data=request.data)
        form.is_valid(raise_exception=True)
        alias = services.save_company_alias(**form.validated_data, employee=request.employee, request=request)
        return Response({"data": CompanyAliasSerializer(alias).data}, status=status.HTTP_201_CREATED)

    @extend_schema(request=CompanyAliasUpdateSerializer, responses=CompanyAliasSerializer)
    def partial_update(self, request, pk=None):
        alias = get_object_or_404(self.get_queryset(), pk=pk)
        form = CompanyAliasUpdateSerializer(data=request.data)
        form.is_valid(raise_exception=True)
        data = form.validated_data
        if data["approve"]:
            alias = services.save_company_alias(alias=alias, phrase=data.get("phrase", alias.phrase), meaning=data.get("meaning", alias.meaning),
                                                employee=request.employee, request=request)
        else:
            alias = services.reject_alias(alias, employee=request.employee, request=request)
        return Response({"data": CompanyAliasSerializer(alias).data})

    @extend_schema(responses={204: None})
    def destroy(self, request, pk=None):
        alias = get_object_or_404(self.get_queryset().filter(status=AliasStatus.APPROVED), pk=pk)
        services.delete_company_alias(alias, employee=request.employee, request=request)
        return Response(status=status.HTTP_204_NO_CONTENT)


class RoleNoteViewSet(viewsets.GenericViewSet):
    """岗位知识的审核和维护。员工没有提议的，管理员看不到。"""

    permission_classes = PERMISSIONS
    action_permission_map = dict.fromkeys(("list", "create", "partial_update", "turn_down"), MANAGE)
    serializer_class = RoleNoteSerializer
    queryset = RoleNote.objects.none()
    lookup_value_converter = "uuid"

    def get_queryset(self):
        return RoleNote.objects.select_related("employee", "reviewed_by").prefetch_related("roles")

    def _saved(self, note, code=status.HTTP_200_OK):
        """叫法选了“全厂”就变成公司叫法，这里不再有它。"""
        return Response({"data": RoleNoteSerializer(self.get_queryset().get(pk=note.pk)).data if note else None}, status=code)

    @extend_schema(responses=RoleNoteListSerializer)
    def list(self, request):
        order = {RoleNoteStatus.PROPOSED: 0, RoleNoteStatus.APPROVED: 1}
        rows = sorted(self.get_queryset(), key=lambda row: order.get(row.status, 2))
        roles = RoleProfile.objects.filter(archived_at__isnull=True).order_by("display_name", "role_code")
        return Response({"data": RoleNoteListSerializer({"rows": rows, "roles": roles}).data})

    @extend_schema(request=RoleNoteCreateSerializer, responses={201: RoleNoteSerializer})
    def create(self, request):
        form = RoleNoteCreateSerializer(data=request.data)
        form.is_valid(raise_exception=True)
        data = dict(form.validated_data)
        issue_id = data.pop("issue_id")
        turn = get_object_or_404(Turn, pk=issue_id, reported_at__isnull=False) if issue_id else None
        return self._saved(role_notes.save(**data, turn=turn, employee=request.employee, request=request), status.HTTP_201_CREATED)

    @extend_schema(request=RoleNoteInputSerializer, responses=RoleNoteSerializer)
    def partial_update(self, request, pk=None):
        """改字、通过提议、重新启用：存下来就生效。"""
        note = get_object_or_404(self.get_queryset(), pk=pk)
        form = RoleNoteInputSerializer(data={**request.data, "kind": note.kind})
        form.is_valid(raise_exception=True)
        return self._saved(role_notes.save(**form.validated_data, note=note, employee=request.employee, request=request))

    @extend_schema(request=None, responses=RoleNoteSerializer)
    @action(detail=True, methods=["post"], url_path="turn-down")
    def turn_down(self, request, pk=None):
        """待审核的不通过，生效的停用。"""
        return self._saved(role_notes.turn_down(get_object_or_404(self.get_queryset(), pk=pk), employee=request.employee, request=request))


def _cost(dollars) -> str:
    return f"{yuan(dollars):.4f}"


class ManageViewSet(viewsets.GenericViewSet):
    """设置、用量、错题。用量只有次数和花费，不含问了什么。"""

    permission_classes = PERMISSIONS
    action_permission_map = dict.fromkeys(("show_settings", "change_settings", "usage", "issues", "issue"), MANAGE)
    serializer_class = SettingsSerializer
    queryset = Turn.objects.none()

    def _settings(self):
        config = AssistantSettings.load()
        return {
            **SettingsSerializer(config).data, "month_cost_cny": _cost(services.spending()), "updated_at": config.updated_at,
            "updated_by": config.updated_by_employee.display_name if config.updated_by_employee_id else "",
            "models": [{"value": key, "label": price.name} for key, price in MODELS.items()], "efforts": REASONING_EFFORTS,
            "tools": [{"name": name, "label": tool.label} for name, tool in TOOLS.items() if tool.topic and not tool.actions]
            + [{"name": name, "label": label} for name, label in FEATURES.items()],
            "actions": [{"name": action.name, "label": action.label, "impact": action.impact} for action in supported_actions().values() if not action.follows],
        }

    @extend_schema(responses=OpenApiTypes.OBJECT)
    def show_settings(self, request):
        return Response({"data": self._settings()})

    @extend_schema(request=SettingsSerializer, responses=OpenApiTypes.OBJECT)
    def change_settings(self, request):
        form = SettingsSerializer(data=request.data, partial=True)
        form.is_valid(raise_exception=True)
        services.update_settings(data=form.validated_data, employee=request.employee, request=request)
        return Response({"data": self._settings()})

    @extend_schema(responses=OpenApiTypes.OBJECT)
    def usage(self, request):
        since = timezone.localdate() - timedelta(days=29)
        rows = DailyUsage.objects.filter(day__gte=since)
        days = rows.order_by("day").values("day").annotate(total=Sum("questions"), cost=Sum("cost_usd"))
        people = rows.order_by().values("employee_id", "employee__display_name").annotate(total=Sum("questions"), cost=Sum("cost_usd")).order_by("-total")
        return Response({"data": {
            "month_cost_cny": _cost(services.spending()),
            "days": [{"day": row["day"], "questions": row["total"], "cost_cny": _cost(row["cost"])} for row in days],
            "people": [{"id": row["employee_id"], "name": row["employee__display_name"], "questions": row["total"],
                        "cost_cny": _cost(row["cost"])} for row in people],
        }})

    @extend_schema(responses=IssueSerializer(many=True))
    def issues(self, request):
        rows = Turn.objects.filter(reported_at__isnull=False).select_related("conversation__employee").prefetch_related("steps")
        return Response({"data": IssueSerializer(rows.order_by("issue_closed_at", "-reported_at")[:200], many=True).data})

    @extend_schema(request=IssueUpdateSerializer, responses=IssueSerializer)
    def issue(self, request, pk=None):
        turn = get_object_or_404(Turn, pk=pk, reported_at__isnull=False)
        form = IssueUpdateSerializer(data=request.data)
        form.is_valid(raise_exception=True)
        data = form.validated_data
        turn = services.classify_issue(turn, kind=data["issue_kind"], note=data["issue_note"], closed=data["closed"], employee=request.employee)
        return Response({"data": IssueSerializer(turn).data})

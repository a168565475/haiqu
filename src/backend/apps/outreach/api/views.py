from datetime import timedelta
from uuid import UUID

from django.conf import settings
from django.contrib.auth.models import Permission
from django.db.models import Exists, OuterRef, Q, Sum
from django.http import HttpResponse
from django.utils import timezone
from django.views.decorators.http import require_http_methods
from drf_spectacular.utils import extend_schema
from rest_framework import mixins, serializers, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.core.api.concurrency import etag_for_instance, require_matching_etag
from apps.core.api.permissions import BusinessActionPermission, HasActiveEmployee
from apps.ai_gateway import services as ai_services
from apps.ai_gateway.models import AIKey, AISettings, LLMCallLog
from apps.ai_gateway.registry import get_llm_client
from apps.mailer import changyou
from apps.mailer import queue as send_queue
from apps.mailer import services as mailer_services
from apps.mailer.inbound import service as inbound_service
from apps.mailer.credentials import CredentialError
from apps.mailer.models import InboundCategory
from apps.organizations.models import Employee, EmployeeStatus
from apps.mailer.models import ChangyouSettings, Mailbox, OutboundMessage, OutboundStatus, SendSettings, Suppression, SuppressionReason

from .. import selectors, services, visibility
from .. import finders, generation_queue, research_card, send_stats, super_letters, unfit, verification
from .. import imports as import_service
from .. import replies as reply_services
from .. import sequences as sequence_services
from .. import templates as template_rules
from ..generation import localize
from ..models import ChannelKind, CompanyType, ImportBatch, SearchChannel, SearchMethod, InboundLink, LeadCompany, VerifyStatus, LeadContact, LeadGrade, LeadStatus, LetterPoster, LetterStage, LetterVariant, Sequence, TemplateSet, UnfitReason
from .serializers import (
    ChangyouUpdateSerializer,
    ImportBatchDetailSerializer,
    ImportBatchListSerializer,
    ImportBatchResponseSerializer,
    ImportUpdateSerializer,
    ImportUploadSerializer,
    LeadBulkResultSerializer,
    SequenceQueueResultSerializer,
    LeadBulkSerializer,
    LeadGradeUpdateSerializer,
    LeadUnfitSerializer,
    InboundDetailSerializer,
    InboundHandleSerializer,
    InboundListSerializer,
    InboundReclassifySerializer,
    InboundReplySerializer,
    InboundResponseSerializer,
    InboundSummarySerializer,
    MailboxReceiveTestSerializer,
    SequenceDetailSerializer,
    SequenceGenerateSerializer,
    SequenceListSerializer,
    SequenceNoteSerializer,
    PosterEditSerializer,
    SuperOptionsSerializer,
    SuperSentenceSerializer,
    SequenceRegenerateSerializer,
    SequenceResponseSerializer,
    LetterEditSerializer, SendLanguageSerializer, SequenceValuesSerializer,
    TemplateCopySerializer,
    TemplateLetterWriteSerializer,
    TemplateOptionsResponseSerializer,
    TemplateSetDetailSerializer,
    TemplateSetListSerializer,
    TemplateSetResponseSerializer,
    TemplateSetUpdateSerializer,
    TemplateSetWriteSerializer,
    AIConnectionTestRequestSerializer,
    AIConnectionTestResponseSerializer,
    AIKeyCreateSerializer,
    AIKeyUpdateSerializer,
    AISettingsPageResponseSerializer,
    AISettingsPageSerializer,
    AISettingsUpdateSerializer,
    LeadCompanyCreateSerializer,
    LeadCompanyDetailSerializer,
    LeadCompanyListSerializer,
    MailboxSummarySerializer,
    MailboxCreateSerializer,
    MailboxUpdateSerializer,
    OutboundMessageDetailSerializer,
    OutboundMessageSerializer,
    SendSettingsPageResponseSerializer,
    SendSettingsPageSerializer,
    SendSettingsSerializer,
    SuppressionCreateSerializer,
    SuppressionSerializer,
)

UUID_URL_REGEX = r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}"
PERMISSIONS = [IsAuthenticated, HasActiveEmployee, BusinessActionPermission]
INBOUND_ERRORS = {
    "AUTH_FAILED": "用户名或密码（授权码）不对",
    "CONNECTION_FAILED": "连不上收信服务器，请检查地址和端口",
    "TLS_FAILED": "加密连接失败，请检查加密方式和端口",
    "SELECT_FAILED": "打不开收件箱",
    "SEARCH_FAILED": "读取邮件列表失败",
    "FETCH_FAILED": "读取邮件内容失败",
    "IMAP_ERROR": "收信服务器返回错误",
    "DEV_IMAP_HOST_NOT_ALLOWED": "开发 / 测试环境只能连本机测试收信服务器",
    "INSECURE_IMAP": "正式环境不能用不加密的收信连接",
    "PASSWORD_DECRYPT_FAILED": "邮箱密码解不开",
}


def _uuid(value):
    """地址栏里的编号；不是编号就当没有。"""
    try:
        return UUID(str(value))
    except ValueError:
        return None


@require_http_methods(["GET"])
def poster_view(request, token):
    """邮件里的海报图：对外公开，地址里的随机编号猜不到；没通过审核的打不开。"""
    image = LetterPoster.objects.filter(token=token).values_list("image", flat=True).first()
    if not image:
        return HttpResponse(status=404)
    response = HttpResponse(bytes(image), content_type="image/jpeg")
    response["Cache-Control"] = "public, max-age=31536000, immutable"
    response["X-Robots-Tag"] = "noindex"
    return response


def choices(enum):
    return [{"value": value, "label": label} for value, label in enum.choices]


class LeadCompanyViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, mixins.CreateModelMixin, viewsets.GenericViewSet):
    permission_classes = PERMISSIONS
    action_permission_map = {
        "list": "outreach.view_leadcompany",
        "retrieve": "outreach.view_leadcompany",
        "options": "outreach.view_leadcompany",
        "create": "outreach.add_leadcompany",
        "verify": "outreach.change_leadcompany",
        "grade": "outreach.change_leadcompany",
        "unfit": "outreach.change_leadcompany",
        "restore": "outreach.change_leadcompany",
        "bulk": "outreach.view_leadcompany",  # 按具体操作再查权限
        "resend": "outreach.add_sequence",
        "super_letter": "outreach.add_sequence",
        "super_pains": "outreach.add_sequence",
        "super_sentence": "outreach.add_sequence",
        "super_start": "outreach.add_sequence",
        "contact_lookup": "outreach.view_leadcompany",
        "research": "outreach.view_leadcompany",
        "start_research": "outreach.change_leadcompany",
        "find_contacts": "outreach.change_leadcompany",
        "add_found_contacts": "outreach.change_leadcompany",
        "find_person_email": "outreach.change_leadcompany",
    }
    lookup_value_regex = UUID_URL_REGEX
    queryset = LeadCompany.objects.none()
    http_method_names = ["get", "post", "head", "options"]

    def get_queryset(self):
        query = self.request.query_params
        owner = query.get("owner", "")
        if owner == "me":
            owner = str(getattr(self.request.employee, "pk", ""))
        return visibility.companies(selectors.lead_companies(
            keyword=query.get("q", ""), grade=query.get("grade", ""),
            status=query.get("status", ""), country_code=query.get("country_code", ""),
            verify_status=query.get("verify_status", ""), import_batch=query.get("import_batch", ""),
            owner=owner, company_type=query.get("company_type", ""), source_channel=query.get("source_channel", ""),
            developed=query.get("developed", ""), ordering=query.get("ordering", ""), letter_stage=query.get("letter_stage", ""),
            search_method=query.get("search_method", ""),
        ), self.request)

    def _company_detail(self, company):
        company = visibility.companies(selectors.lead_companies(), self.request).get(pk=company.pk)
        return Response({"data": LeadCompanyDetailSerializer(company).data})

    @extend_schema(request=None, responses=LeadCompanyDetailSerializer)
    @action(detail=True, methods=["post"])
    def verify(self, request, pk=None):
        """重新核验官网和邮箱（后台排队）。"""
        company = self.get_object()
        if not verification.request_verification(company_ids=[company.pk]):
            raise ValidationError({"detail": ["这家公司正在核验，请稍后再看。"]})
        return self._company_detail(company)

    @extend_schema(request=LeadGradeUpdateSerializer, responses=LeadCompanyDetailSerializer)
    @action(detail=True, methods=["post"])
    def grade(self, request, pk=None):
        """人工定分级（以后重新核验不覆盖）；grade 为空 = 交回系统按核验建议。"""
        company = self.get_object()
        serializer = LeadGradeUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        grade, reason = serializer.validated_data["grade"], serializer.validated_data["reason"]
        if grade and not reason.strip():
            raise ValidationError({"reason": ["人工定分级请写一句理由。"]})
        verification.set_grade(company=company, grade=grade, reason=reason)
        return self._company_detail(company)

    @extend_schema(request=LeadUnfitSerializer, responses=LeadCompanyDetailSerializer)
    @action(detail=True, methods=["post"])
    def unfit(self, request, pk=None):
        """标「不合适」：不再写开发信，指令搜索下次避开同类。"""
        company = self.get_object()
        serializer = LeadUnfitSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        unfit.mark(company=company, employee=request.employee, **serializer.validated_data)
        return self._company_detail(company)

    @extend_schema(request=None, responses=LeadCompanyDetailSerializer)
    @action(detail=True, methods=["post"])
    def restore(self, request, pk=None):
        """取消「不合适」。"""
        company = unfit.restore(company=self.get_object())
        return self._company_detail(company)

    def _lookup_payload(self, company, lookup):
        have = finders.existing_emails(company)
        phones = finders.existing_phones(company)
        data = None
        if lookup is not None:
            data = {
                "id": str(lookup.pk), "status": lookup.status, "status_label": lookup.get_status_display(),
                "channel": "AI 找关键人" if lookup.channel.code == finders.ai_channel_code() else lookup.channel.name,
                "channel_code": finders.AI_PEOPLE if lookup.channel.code == finders.ai_channel_code() else lookup.channel.code,
                "domain": lookup.domain, "created_at": lookup.created_at,
                "finished_at": lookup.finished_at, "credits_used": lookup.credits_used, "error": lookup.error,
                "people": [{**person, "added": person.get("email") in have if person.get("email")
                            else finders.phone_digits(person.get("phone")) in phones} for person in lookup.people],
                "extra": lookup.extra or None, "auto": lookup.auto,
            }
        return Response({"data": {
            "lookup": data, "domain": company.website_domain,
            "finders": finders.available(),
            "email_finder": getattr(finders.email_finder(), "name", ""),
        }})

    @extend_schema(request=None)
    @action(detail=True, methods=["get"], url_path="research-card")
    def research(self, request, pk=None):
        """背调卡：最近一张、正在查的进度、以前查到的资料。"""
        return Response({"data": research_card.payload(self.get_object(), request.employee)})

    @extend_schema(request=None)
    @action(detail=True, methods=["post"], url_path="research-card/start")
    def start_research(self, request, pk=None):
        """开始背调（后台排队）。30 天内查过的直接给上次的，force=true 才重新查。"""
        company = self.get_object()
        research_card.start(company=company, employee=request.employee, force=request.data.get("force") is True)
        return Response({"data": research_card.payload(company, request.employee)})

    @extend_schema(request=None)
    @action(detail=True, methods=["get"], url_path="contact-lookup")
    def contact_lookup(self, request, pk=None):
        """最近一次查联系人的结果，和现在能用的查询渠道。"""
        company = self.get_object()
        return self._lookup_payload(company, company.contact_lookups.filter(by_name=False).select_related("channel").first())

    @extend_schema(request=None)
    @action(detail=True, methods=["post"], url_path="find-contacts")
    def find_contacts(self, request, pk=None):
        """用 Hunter.io / Snov.io 查联系人（后台排队）。30 天内查过的直接给上次结果，force=true 才重新查。"""
        company = self.get_object()
        lookup = finders.request_lookup(company=company, employee=request.employee,
                                        channel_code=str(request.data.get("channel") or ""),
                                        force=bool(request.data.get("force")))
        return self._lookup_payload(company, lookup)

    @extend_schema(request=None)
    @action(detail=True, methods=["post"], url_path=r"contact-lookup/(?P<lookup_id>[0-9a-fA-F-]{36})/add")
    def add_found_contacts(self, request, pk=None, lookup_id=None):
        company = self.get_object()
        lookup = company.contact_lookups.select_related("channel", "company").filter(pk=lookup_id).first()
        if lookup is None:
            raise NotFound()
        emails = request.data.get("emails")
        if not isinstance(emails, list) or not emails or len(emails) > 50:
            raise ValidationError({"emails": ["请选要加的人。"]})
        added = finders.add_people(lookup=lookup, emails=[str(e) for e in emails])
        response = self._lookup_payload(company, lookup)
        response.data["data"]["added"] = added
        return response

    @extend_schema(request=None)
    @action(detail=True, methods=["post"], url_path=r"contact-lookup/(?P<lookup_id>[0-9a-fA-F-]{36})/find-email")
    def find_person_email(self, request, pk=None, lookup_id=None):
        """AI 找到的人：用 Hunter 按名字查邮箱（查到扣 1 点）。"""
        company = self.get_object()
        lookup = company.contact_lookups.select_related("channel", "company").filter(pk=lookup_id).first()
        if lookup is None:
            raise NotFound()
        try:
            index = int(request.data.get("index"))
        except (TypeError, ValueError):
            raise ValidationError({"index": ["请选要查的人。"]}) from None
        lookup = finders.find_email(lookup=lookup, index=index)
        return self._lookup_payload(company, lookup)

    @extend_schema(request=None, responses=SequenceQueueResultSerializer)
    @action(detail=True, methods=["post"])
    def resend(self, request, pk=None):
        """没发成：换这家别的联系人重新写一组，照样要审核。"""
        contact = generation_queue.request_resend(company=self.get_object(), employee=request.employee)
        return Response({"message": f"已排队，改写给 {contact.full_name or contact.email}，生成后在「开发信审核」里审核。"},
                        status=status.HTTP_202_ACCEPTED)

    @extend_schema(request=None)
    @action(detail=True, methods=["get"], url_path="super-letter")
    def super_letter(self, request, pk=None):
        """超级开发信的指令窗口：能选的产品、卖法、吸引点、语气，和这家的痛点。?contact=联系人"""
        company = self.get_object()
        contact = company.contacts.filter(pk=_uuid(request.query_params.get("contact")), archived_at__isnull=True).first()
        if contact is None:
            raise NotFound()
        return Response({"data": super_letters.page(company, contact, request.employee)})

    @extend_schema(request=None)
    @action(detail=True, methods=["post"], url_path="super-letter/pains")
    def super_pains(self, request, pk=None):
        """后台找这家的痛点；已经找过的直接返回，force=true 才重新找。"""
        company = self.get_object()
        if reason := super_letters.blocked_reason(company):
            raise ValidationError({"detail": [reason]})
        row = super_letters.request_pains(company, request.employee, force=request.data.get("force") is True)
        return Response({"data": super_letters.pains_payload(row)})

    @extend_schema(request=SuperSentenceSerializer)
    @action(detail=True, methods=["post"], url_path="super-letter/sentence")
    def super_sentence(self, request, pk=None):
        """「自己写一句」：认成表单上的选项。"""
        serializer = SuperSentenceSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        return Response({"data": super_letters.parse_sentence(serializer.validated_data["text"], self.get_object())})

    @extend_schema(request=SuperOptionsSerializer, responses=SequenceQueueResultSerializer)
    @action(detail=True, methods=["post"], url_path="super-letter/start")
    def super_start(self, request, pk=None):
        """按指令写两封信（后台排队），生成后在「开发信审核」里审核。"""
        company = self.get_object()
        serializer = SuperOptionsSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        contact = company.contacts.select_related("company").filter(pk=serializer.validated_data["contact_id"], archived_at__isnull=True).first()
        if contact is None:
            raise NotFound()
        if contact.generate_status in (VerifyStatus.PENDING, VerifyStatus.RUNNING):
            raise ValidationError({"detail": ["这个联系人已经在排队或正在生成。"]})
        super_letters.check_can_write(contact, request.employee)
        options = super_letters.clean_options(serializer.validated_data, company)
        generation_queue.request_generation(contacts=[contact], employee=request.employee, first=True, options=options)
        return Response({"message": "已排队，写好后在「开发信审核」里审核。"}, status=status.HTTP_202_ACCEPTED)

    @extend_schema(request=LeadBulkSerializer, responses=LeadBulkResultSerializer)
    @action(detail=False, methods=["post"])
    def bulk(self, request):
        """批量：重新核验、改负责人、生成开发信（每家挑一个人，后台排队，生成后进「开发信审核」）。"""
        serializer = LeadBulkSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        user = request.user
        companies = list(visibility.companies(selectors.lead_companies(), request).filter(pk__in=data["ids"]))
        if data["action"] in ("verify", "assign") and not user.has_perm("outreach.change_leadcompany"):
            raise PermissionDenied("没有修改客户的权限。")
        if data["action"] == "verify":
            count = verification.request_verification(company_ids=[c.pk for c in companies])
            return Response({"action": "verify", "count": count, "skipped": len(data["ids"]) - count,
                             "message": f"已排队核验 {count} 家，结果几分钟内陆续出来。"})
        if data["action"] == "assign":
            owner = None
            if data.get("owner_id"):
                owner = Employee.objects.filter(pk=data["owner_id"], status=EmployeeStatus.ACTIVE).first()
                if owner is None:
                    raise ValidationError({"owner_id": ["找不到这个员工，或已停用。"]})
            count = LeadCompany.objects.filter(pk__in=[c.pk for c in companies]).update(owner_employee=owner, updated_at=timezone.now())
            name = owner.display_name if owner else "没有负责人"
            return Response({"action": "assign", "count": count, "skipped": len(data["ids"]) - count,
                             "message": f"已把 {count} 家改为「{name}」负责。"})
        if not user.has_perm("outreach.add_sequence"):
            raise PermissionDenied("没有生成开发信的权限。")
        sequence_services.active_template()  # 没有启用的模板就当场说，不排队
        fresh = [c.pk for c in companies if c.letter_stage not in generation_queue.DONE_STAGES
                 and not (c.letter_stage == LetterStage.UNDELIVERED and c.undelivered_code in sequence_services.REFUSED_US)]
        contacts = generation_queue.best_contact_per_company(generation_queue.eligible_contacts(fresh))
        count = generation_queue.request_generation(contacts=contacts, employee=request.employee)
        done = len(companies) - len(fresh)
        no_email, blocked = generation_queue.skipped_reasons(fresh, contacts)
        message = f"已排队生成 {count} 组开发信" + ("，生成后在「开发信审核」里审核。" if count else "。") \
            + (f"{done} 家已经生成过或正在生成，没有再生成。" if done else "") \
            + (f"{no_email} 家没有邮箱，先补联系人邮箱。" if no_email else "") \
            + (f"{blocked} 家的邮箱这次不能发（退订、已有进行中的开发信、排除级或不合适）。" if blocked else "")
        return Response({"action": "generate", "count": count, "skipped": len(data["ids"]) - len(fresh), "message": message})

    def get_serializer_class(self):
        if self.action == "create":
            return LeadCompanyCreateSerializer
        if self.action == "retrieve":
            return LeadCompanyDetailSerializer
        return LeadCompanyListSerializer

    def retrieve(self, request, *args, **kwargs):
        return Response({"data": LeadCompanyDetailSerializer(self.get_object()).data})

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        company = services.create_lead_company(data=serializer.validated_data, actor_employee=request.employee)
        company = selectors.lead_companies().get(pk=company.pk)
        return Response({"data": LeadCompanyDetailSerializer(company).data}, status=status.HTTP_201_CREATED)

    @action(detail=False, methods=["get"])
    def options(self, request):
        return Response({"data": {
            "company_types": choices(CompanyType),
            "grades": choices(LeadGrade),
            "statuses": choices(LeadStatus),
            "unfit_reasons": choices(UnfitReason),
            "letter_stages": [{"value": "NONE", "label": "未生成"}, *choices(LetterStage)],
            "verify_statuses": choices(VerifyStatus),
            "search_methods": choices(SearchMethod),
            "owners": outreach_owner_options(),
            "contact_finders": finders.available(),
            "source_channels": [{"value": str(pk), "label": name} for pk, name in
                                SearchChannel.objects.filter(kind__in=[ChannelKind.AUTO_SEARCH, ChannelKind.IMPORT])
                                .values_list("pk", "name")],
        }})


def outreach_owner_options():
    """能当线索负责人的员工：在职、有账号、能看线索公司。

    一条查询算完，结果和逐个 user.has_perm("outreach.view_leadcompany") 一样：
    超级管理员直接算；其他人要员工没归档，并且权限来自直接授权、所在用户组或在任岗位（同 ErpModelBackend）。
    """
    now = timezone.now()
    perm = Permission.objects.filter(content_type__app_label="outreach", codename="view_leadcompany")
    by_role = perm.filter(
        Q(group__role_profile__employee_assignments__effective_to__isnull=True)
        | Q(group__role_profile__employee_assignments__effective_to__gt=now),
        group__role_profile__archived_at__isnull=True,
        group__role_profile__employee_assignments__employee__user=OuterRef("user_id"),
        group__role_profile__employee_assignments__effective_from__lte=now,
    )
    granted = Q(user__is_superuser=True) | (Q(archived_at__isnull=True) & (
        Exists(perm.filter(user=OuterRef("user_id"))) | Exists(perm.filter(group__user=OuterRef("user_id")))
        | Exists(by_role)))
    employees = Employee.objects.filter(granted, status=EmployeeStatus.ACTIVE, user__isnull=False, user__is_active=True)
    return [{"value": str(pk), "label": name}
            for pk, name in employees.order_by("display_name").values_list("pk", "display_name")]


class ImportViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet):
    """名单导入：上传 → 认列 → 预览（新增 / 重复 / 疑似重复 / 问题行）→ 确认导入。"""

    permission_classes = PERMISSIONS
    action_permission_map = {
        "list": "outreach.add_leadcompany",
        "retrieve": "outreach.add_leadcompany",
        "create": "outreach.add_leadcompany",
        "partial_update": "outreach.add_leadcompany",
        "confirm": "outreach.add_leadcompany",
        "cancel": "outreach.add_leadcompany",
        "template": "outreach.add_leadcompany",
    }
    lookup_value_regex = UUID_URL_REGEX
    queryset = ImportBatch.objects.none()
    http_method_names = ["get", "post", "patch", "head", "options"]
    parser_classes = [JSONParser, MultiPartParser, FormParser]

    def get_queryset(self):
        return visibility.import_batches(
            ImportBatch.objects.select_related("uploaded_by_employee", "owner_employee").order_by("-created_at"), self.request)

    def get_serializer_class(self):
        return ImportBatchListSerializer if self.action == "list" else ImportBatchDetailSerializer

    def _detail(self, batch, response_status=status.HTTP_200_OK):
        batch = self.get_queryset().get(pk=batch.pk)
        return _versioned(ImportBatchDetailSerializer(batch).data, batch, response_status)

    def _owner(self, owner_id):
        if not owner_id:
            return None
        owner = Employee.objects.filter(pk=owner_id, status=EmployeeStatus.ACTIVE).first()
        if owner is None:
            raise ValidationError({"owner_id": ["找不到这个员工，或已停用。"]})
        return owner

    @extend_schema(responses=ImportBatchResponseSerializer)
    def retrieve(self, request, *args, **kwargs):
        return self._detail(self.get_object())

    @extend_schema(request=ImportUploadSerializer, responses=ImportBatchResponseSerializer)
    def create(self, request, *args, **kwargs):
        serializer = ImportUploadSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        upload = serializer.validated_data["file"]
        if upload.size > import_service.MAX_BYTES:
            raise ValidationError({"file": ["文件不能超过 5 MB。"]})
        batch = import_service.create_batch(
            file_name=upload.name, data=upload.read(), actor_employee=request.employee,
            owner_employee=self._owner(serializer.validated_data.get("owner_id")))
        return self._detail(batch, status.HTTP_201_CREATED)

    @extend_schema(request=ImportUpdateSerializer, responses=ImportBatchResponseSerializer)
    def partial_update(self, request, *args, **kwargs):
        batch = self.get_object()
        require_matching_etag(request, batch)
        serializer = ImportUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        extra = {}
        if "source_channel_id" in data:
            channel_id = data["source_channel_id"]
            extra["source_channel"] = SearchChannel.objects.filter(pk=channel_id).first() if channel_id else None
            if channel_id and extra["source_channel"] is None:
                raise ValidationError({"source_channel_id": ["找不到这个来源。"]})
        batch = import_service.update_batch(
            batch=batch, mapping=data.get("mapping"), decisions=data.get("decisions"),
            owner_employee=self._owner(data.get("owner_id")) if data.get("owner_id") else None, **extra)
        return self._detail(batch)

    @extend_schema(request=None, responses=ImportBatchResponseSerializer)
    @action(detail=True, methods=["post"])
    def confirm(self, request, pk=None):
        batch = self.get_object()
        require_matching_etag(request, batch)
        return self._detail(import_service.confirm_batch(batch=batch))

    @extend_schema(request=None, responses=ImportBatchResponseSerializer)
    @action(detail=True, methods=["post"])
    def cancel(self, request, pk=None):
        batch = self.get_object()
        require_matching_etag(request, batch)
        return self._detail(import_service.cancel_batch(batch=batch))

    @extend_schema(responses={(200, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"): bytes})
    @action(detail=False, methods=["get"])
    def template(self, request):
        response = HttpResponse(import_service.template_bytes(),
                                content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        response["Content-Disposition"] = "attachment; filename*=UTF-8''%E5%90%8D%E5%8D%95%E5%AF%BC%E5%85%A5%E6%A8%A1%E6%9D%BF.xlsx"
        return response


class SuppressionViewSet(mixins.ListModelMixin, mixins.CreateModelMixin, viewsets.GenericViewSet):
    """禁止发送名单：只能新增，不能修改和删除。"""

    permission_classes = PERMISSIONS
    action_permission_map = {
        "list": "mailer.view_suppression",
        "options": "mailer.view_suppression",
        "create": "mailer.add_suppression",
    }
    queryset = Suppression.objects.none()
    serializer_class = SuppressionSerializer
    http_method_names = ["get", "post", "head", "options"]

    def get_queryset(self):
        query = self.request.query_params
        return selectors.suppressions(keyword=query.get("q", ""), reason=query.get("reason", ""))

    def create(self, request, *args, **kwargs):
        serializer = SuppressionCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        row = services.add_suppression(**serializer.validated_data)
        return Response({"data": SuppressionSerializer(row).data}, status=status.HTTP_201_CREATED)

    @action(detail=False, methods=["get"])
    def options(self, request):
        return Response({"data": {"reasons": choices(SuppressionReason)}})


def _versioned(data, instance, response_status=status.HTTP_200_OK):
    response = Response({"data": data}, status=response_status)
    response["ETag"] = etag_for_instance(instance)
    return response


class OutboundMessageViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet):
    permission_classes = PERMISSIONS
    action_permission_map = {
        "list": "mailer.view_outboundmessage",
        "retrieve": "mailer.view_outboundmessage",
        "options": "mailer.view_outboundmessage",
        "cancel": "mailer.change_outboundmessage",
    }
    lookup_value_regex = UUID_URL_REGEX
    queryset = OutboundMessage.objects.none()
    serializer_class = OutboundMessageSerializer
    http_method_names = ["get", "post", "head", "options"]

    def retrieve(self, request, *args, **kwargs):
        message = self.get_object()
        return _versioned(OutboundMessageDetailSerializer(message).data, message)

    @action(detail=True, methods=["post"])
    def cancel(self, request, pk=None):
        message = self.get_object()
        require_matching_etag(request, message)
        try:
            message = send_queue.cancel_message(message.pk)
        except ValueError as exc:
            raise ValidationError({"detail": [str(exc)]}) from None
        return _versioned(OutboundMessageDetailSerializer(message).data, message)

    def get_queryset(self):
        query = self.request.query_params
        owner = query.get("owner", "") if visibility.sees_all_outbound(self.request.user) else ""
        return visibility.outbound_messages(selectors.outbound_messages(
            keyword=query.get("q", ""), status=query.get("status", ""), owner=owner), self.request)

    @action(detail=False, methods=["get"])
    def options(self, request):
        owners = []
        if visibility.sees_all_outbound(request.user):
            ids = selectors.outbound_messages().exclude(owner_pk=None).order_by().values("owner_pk").distinct()
            owners = [{"value": str(pk), "label": name} for pk, name in
                      Employee.objects.filter(pk__in=ids).order_by("display_name").values_list("pk", "display_name")]
        return Response({"data": {"statuses": choices(OutboundStatus), "owners": owners}})


class MailboxTestSendSerializer(serializers.Serializer):
    to = serializers.EmailField(max_length=254)


class SendSettingsViewSet(viewsets.GenericViewSet):
    """发信设置：全系统每日上限、发送时间、间隔；今日用量；各发件地址的启用和上限。"""

    permission_classes = PERMISSIONS
    action_permission_map = {
        "list": "mailer.view_sendsettings",
        "update_settings": "mailer.change_sendsettings",
        "update_mailbox": "mailer.change_mailbox",
        "create_mailbox": "mailer.add_mailbox",
        "test_receive": "mailer.change_mailbox",
        "test_send": "mailer.change_mailbox",
        "update_changyou": "mailer.change_sendsettings",
        "test_changyou": "mailer.change_sendsettings",
    }
    serializer_class = SendSettingsPageSerializer
    queryset = SendSettings.objects.none()

    def _is_admin(self):
        return self.request.user.has_perm("mailer.change_sendsettings")

    def _mailboxes(self):
        """管理员看全部发件地址；业务员只看、只改自己的。"""
        rows = Mailbox.objects.select_related("owner_employee").order_by("email_address")
        return rows if self._is_admin() else rows.filter(owner_employee=self.request.employee)

    def _payload(self):
        config = SendSettings.load()
        now = timezone.now()
        sent = send_queue.sent_today(now)
        mailboxes = list(self._mailboxes())
        for mailbox in mailboxes:
            mailbox.sent_today = send_queue.sent_today(now, mailbox)
        return config, {
            "settings": SendSettingsSerializer(config).data,
            "today": {"sent": sent, "limit": config.daily_limit, "remaining": max(config.daily_limit - sent, 0)},
            "queued": OutboundMessage.objects.filter(status=OutboundStatus.QUEUED).count(),
            "mailboxes": MailboxSummarySerializer(mailboxes, many=True, context={"employee": self.request.employee}).data,
            "is_admin": self._is_admin(),
            "changyou": self._changyou() if self._is_admin() else None,
            "stats": [row for row in send_stats.daily_stats()
                      if self._is_admin() or str(row.get("mailbox_id")) in {str(m.pk) for m in mailboxes}],
        }

    @staticmethod
    def _changyou():
        config = ChangyouSettings.load()
        urls = changyou.callback_urls(config)
        return {
            "user_id": config.user_id, "key_hint": config.key_hint, "configured": config.configured,
            "from_mailbox": config.from_mailbox, "summary": config.summary or None, "checked_at": config.checked_at,
            "check_error": config.check_error,
            "callback_urls": [{"kind": kind, "label": label, "url": urls[kind]} for kind, label in changyou.CALLBACK_KINDS.items()],
        }

    @extend_schema(responses=SendSettingsPageResponseSerializer)
    def list(self, request):
        config, data = self._payload()
        return _versioned(data, config)

    @extend_schema(request=ChangyouUpdateSerializer, responses=SendSettingsPageResponseSerializer)
    @action(detail=False, methods=["patch"], url_path="changyou")
    def update_changyou(self, request):
        serializer = ChangyouUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            changyou.update_settings(**serializer.validated_data)
        except CredentialError as exc:
            raise ValidationError({"key": [f"Token Key 没法加密保存：{exc}"]}) from exc
        config, data = self._payload()
        return _versioned(data, config)

    @extend_schema(request=None, responses=SendSettingsPageResponseSerializer)
    @action(detail=False, methods=["post"], url_path="changyou/test")
    def test_changyou(self, request):
        """「测试连接」：查一次畅邮账号（余额、白名单 IP 等），结果在返回的 changyou 里。"""
        changyou.check_account()
        config, data = self._payload()
        return _versioned(data, config)

    @extend_schema(request=SendSettingsSerializer, responses=SendSettingsPageResponseSerializer)
    @action(detail=False, methods=["patch"], url_path="settings")
    def update_settings(self, request):
        config = SendSettings.load()
        require_matching_etag(request, config)
        serializer = SendSettingsSerializer(config, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        if not serializer.validated_data:
            raise ValidationError({"detail": ["请至少提交一个需要修改的字段。"]})
        mailer_services.update_send_settings(data=serializer.validated_data)
        config, data = self._payload()
        return _versioned(data, config)

    @extend_schema(request=MailboxCreateSerializer, responses=SendSettingsPageResponseSerializer)
    @action(detail=False, methods=["post"], url_path="mailboxes")
    def create_mailbox(self, request):
        serializer = MailboxCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            mailer_services.create_mailbox(data=serializer.validated_data, owner_employee=request.employee)
        except CredentialError as exc:
            raise ValidationError({"password": [f"密码没法加密保存：{exc}"]}) from exc
        config, data = self._payload()
        return _versioned(data, config, status.HTTP_201_CREATED)

    @extend_schema(request=MailboxUpdateSerializer, responses=SendSettingsPageResponseSerializer)
    @action(detail=False, methods=["patch"], url_path=r"mailboxes/(?P<mailbox_id>[0-9a-fA-F-]{36})")
    def update_mailbox(self, request, mailbox_id=None):
        mailbox = self._mailboxes().filter(pk=mailbox_id).first()
        if mailbox is None:
            raise NotFound()
        require_matching_etag(request, mailbox)
        serializer = MailboxUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        allowed = serializer.validated_data
        if not allowed:
            raise ValidationError({"detail": ["请至少提交一个需要修改的字段。"]})
        if "send_channel" in allowed and not self._is_admin():
            raise PermissionDenied("只有管理员能改发信方式。")
        try:
            mailer_services.update_mailbox(mailbox=mailbox, data=allowed)
        except CredentialError as exc:
            raise ValidationError({"password": [f"密码没法加密保存：{exc}"]}) from exc
        config, data = self._payload()
        return _versioned(data, config)

    @extend_schema(request=None, responses=MailboxReceiveTestSerializer)
    @action(detail=False, methods=["post"], url_path=r"mailboxes/(?P<mailbox_id>[0-9a-fA-F-]{36})/test-receive")
    def test_receive(self, request, mailbox_id=None):
        """「测试收信」：马上读一次这个邮箱（和定时读信一样会处理新邮件），返回结果。"""
        mailbox = self._mailboxes().filter(pk=mailbox_id).first()
        if mailbox is None:
            raise NotFound()
        if not mailbox.imap_host:
            raise ValidationError({"imap_host": ["请先填收信服务器（IMAP）地址并保存。"]})
        result = inbound_service.check_mailbox(mailbox)
        if result.error_code:
            message = INBOUND_ERRORS.get(result.error_code, "收信失败") + (f"：{result.error_detail}" if result.error_detail else "")
        else:
            message = f"连接成功，读到 {result.new_messages} 封新邮件。" if result.new_messages else "连接成功，没有新邮件。"
        return Response({"ok": not result.error_code, "error_code": result.error_code, "message": message[:500],
                         "new_messages": result.new_messages})

    @extend_schema(request=MailboxTestSendSerializer)
    @action(detail=False, methods=["post"], url_path=r"mailboxes/(?P<mailbox_id>[0-9a-fA-F-]{36})/test-send")
    def test_send(self, request, mailbox_id=None):
        """「测试发信」：按这个邮箱现在的发信方式（畅邮 / 邮箱直发）发一封测试信给填的地址。"""
        mailbox = self._mailboxes().filter(pk=mailbox_id).first()
        if mailbox is None:
            raise NotFound()
        serializer = MailboxTestSendSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        ok, message = send_queue.send_test(mailbox, serializer.validated_data["to"])
        return Response({"ok": ok, "message": message[:500]})


class AISettingsViewSet(viewsets.GenericViewSet):
    """AI 模型设置：供应商、型号、推理强度、单价；多个 API Key（只写不读，加密保存）及各自用量、余额估算；测试连接。"""

    permission_classes = PERMISSIONS
    action_permission_map = {
        "list": "ai_gateway.view_aisettings",
        "update_settings": "ai_gateway.change_aisettings",
        "create_key": "ai_gateway.change_aisettings",
        "update_key": "ai_gateway.change_aisettings",
        "delete_key": "ai_gateway.change_aisettings",
        "test_connection": "ai_gateway.change_aisettings",
    }
    serializer_class = AISettingsPageSerializer
    queryset = AISettings.objects.none()

    @staticmethod
    def _usage(since):
        rows = LLMCallLog.objects.filter(created_at__gte=since)
        totals = rows.aggregate(i=Sum("input_tokens"), o=Sum("output_tokens"), c=Sum("cost_usd"))
        return {"calls": rows.count(), "failed": rows.filter(succeeded=False).count(),
                "input_tokens": totals["i"] or 0, "output_tokens": totals["o"] or 0, "cost_usd": totals["c"]}

    def _payload(self, config):
        resolved = ai_services.current_config(config)
        employee = config.updated_by_employee
        now = timezone.now()
        today = timezone.localtime(now).replace(hour=0, minute=0, second=0, microsecond=0)
        keys = []
        for key in AIKey.objects.all():
            keys.append({
                "id": key.pk, "name": key.name, "hint": key.api_key_hint, "is_active": key.is_active,
                "priority": key.priority, "last_used_at": key.last_used_at, "last_error_code": key.last_error_code,
                "last_error_at": key.last_error_at, "balance_usd": key.balance_usd,
                "balance_recorded_at": key.balance_recorded_at, "version": etag_for_instance(key),
                **ai_services.key_usage(key),
            })
        return {
            "settings": {
                "provider": resolved.provider,
                "provider_source": "page" if config.provider else "env",
                "openai_model": resolved.model,
                "openai_base_url": resolved.base_url,
                "reasoning_effort": config.reasoning_effort,
                "classify_replies": config.classify_replies,
                "grading_rules": config.grading_rules,
                "default_grading_rules": verification.DEFAULT_GRADING_RULES,
                "input_price_per_m": resolved.input_price_per_m,
                "output_price_per_m": resolved.output_price_per_m,
                "cached_price_per_m": resolved.cached_price_per_m,
                "env_key_available": bool(settings.OUTREACH_OPENAI_API_KEY),
                "updated_at": config.updated_at if config.updated_by_employee_id else None,
                "updated_by_name": getattr(employee, "display_name", "") or "",
            },
            "keys": keys,
            "reasoning_choices": ai_services.REASONING_EFFORTS,
            "models": [{"id": key, "name": row.name, "input_price_per_m": row.input, "cached_price_per_m": row.cached_input,
                        "output_price_per_m": row.output} for key, row in ai_services.MODELS.items()],
            "usage_today": self._usage(today),
            "usage_30d": self._usage(now - timedelta(days=30)),
        }

    def _respond(self, response_status=status.HTTP_200_OK):
        config = AISettings.load()
        return _versioned(self._payload(config), config, response_status)

    def _key(self, request, key_id):
        key = AIKey.objects.filter(pk=key_id).first()
        if key is None:
            raise NotFound()
        require_matching_etag(request, key)
        return key

    @extend_schema(responses=AISettingsPageResponseSerializer)
    def list(self, request):
        return self._respond()

    @extend_schema(request=AISettingsUpdateSerializer, responses=AISettingsPageResponseSerializer)
    @action(detail=False, methods=["patch"], url_path="settings")
    def update_settings(self, request):
        config = AISettings.load()
        require_matching_etag(request, config)
        serializer = AISettingsUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        if not serializer.validated_data:
            raise ValidationError({"detail": ["请至少提交一个需要修改的字段。"]})
        ai_services.update_ai_settings(data=serializer.validated_data, employee=request.employee)
        return self._respond()

    @extend_schema(request=AIKeyCreateSerializer, responses=AISettingsPageResponseSerializer)
    @action(detail=False, methods=["post"], url_path="keys")
    def create_key(self, request):
        serializer = AIKeyCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        ai_services.create_key(**serializer.validated_data, employee=request.employee)
        return self._respond(status.HTTP_201_CREATED)

    @extend_schema(request=AIKeyUpdateSerializer, responses=AISettingsPageResponseSerializer)
    @action(detail=False, methods=["patch"], url_path=r"keys/(?P<key_id>[0-9a-fA-F-]{36})")
    def update_key(self, request, key_id=None):
        key = self._key(request, key_id)
        serializer = AIKeyUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        if not serializer.validated_data:
            raise ValidationError({"detail": ["请至少提交一个需要修改的字段。"]})
        ai_services.update_key(key=key, data=serializer.validated_data)
        return self._respond()

    @extend_schema(request=None, responses=AISettingsPageResponseSerializer)
    @update_key.mapping.delete
    def delete_key(self, request, key_id=None):
        ai_services.delete_key(key=self._key(request, key_id))
        return self._respond()

    @extend_schema(request=AIConnectionTestRequestSerializer, responses=AIConnectionTestResponseSerializer)
    @action(detail=False, methods=["post"], url_path="test")
    def test_connection(self, request):
        serializer = AIConnectionTestRequestSerializer(data=request.data or {})
        serializer.is_valid(raise_exception=True)
        key = None
        if serializer.validated_data.get("key_id"):
            key = AIKey.objects.filter(pk=serializer.validated_data["key_id"]).first()
            if key is None:
                raise NotFound()
        return Response({"data": ai_services.test_connection(only_key=key)})


class TemplateTranslateSerializer(serializers.Serializer):
    language = serializers.ChoiceField(choices=list(localize.LANGUAGES))
    step_number = serializers.IntegerField(min_value=1, max_value=template_rules.MAX_STEPS)
    variant = serializers.ChoiceField(choices=LetterVariant.values)


class TemplateSetViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet):
    """开发信模板：版本列表、编辑（未审定时）、审定、启用、复制为新版本。"""

    permission_classes = PERMISSIONS
    action_permission_map = {
        "list": "outreach.view_templateset",
        "retrieve": "outreach.view_templateset",
        "options": "outreach.view_templateset",
        "create": "outreach.add_templateset",
        "partial_update": "outreach.change_templateset",
        "save_letter": "outreach.change_templateset",
        "delete_letter": "outreach.change_templateset",
        "translate": "outreach.change_templateset",
        "copy": "outreach.add_templateset",
        "approve": "outreach.approve_templateset",
        "activate": "outreach.approve_templateset",
        "deactivate": "outreach.approve_templateset",
    }
    lookup_value_regex = UUID_URL_REGEX
    queryset = TemplateSet.objects.none()
    http_method_names = ["get", "post", "patch", "delete", "head", "options"]

    def get_queryset(self):
        return (TemplateSet.objects.select_related("approved_by_employee").prefetch_related("letters")
                .order_by("-is_active", "-created_at"))

    def get_serializer_class(self):
        return TemplateSetListSerializer if self.action == "list" else TemplateSetDetailSerializer

    def _detail(self, pk, response_status=status.HTTP_200_OK):
        template_set = self.get_queryset().get(pk=pk)
        return _versioned(TemplateSetDetailSerializer(template_set).data, template_set, response_status)

    def _locked_target(self, request):
        template_set = self.get_object()
        require_matching_etag(request, template_set)
        return template_set

    @extend_schema(responses=TemplateSetResponseSerializer)
    def retrieve(self, request, *args, **kwargs):
        return self._detail(self.get_object().pk)

    @extend_schema(responses=TemplateOptionsResponseSerializer)
    @action(detail=False, methods=["get"])
    def options(self, request):
        return Response({"data": {
            "placeholders": [vars(item) for item in template_rules.PLACEHOLDERS],
            "required_language": template_rules.REQUIRED_LANGUAGE,
            "max_steps": template_rules.MAX_STEPS,
            "translatable_languages": list(localize.LANGUAGES),
        }})

    @extend_schema(request=TemplateSetWriteSerializer, responses=TemplateSetResponseSerializer)
    def create(self, request):
        serializer = TemplateSetWriteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        template_set = services.create_template_set(data=serializer.validated_data)
        return self._detail(template_set.pk, status.HTTP_201_CREATED)

    @extend_schema(request=TemplateSetUpdateSerializer, responses=TemplateSetResponseSerializer)
    def partial_update(self, request, *args, **kwargs):
        template_set = self._locked_target(request)
        serializer = TemplateSetUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        if not serializer.validated_data:
            raise ValidationError({"detail": ["请至少提交一个需要修改的字段。"]})
        services.update_template_set(template_set=template_set, data=serializer.validated_data)
        return self._detail(template_set.pk)

    @extend_schema(request=TemplateLetterWriteSerializer, responses=TemplateSetResponseSerializer)
    @action(detail=True, methods=["post"], url_path="letters")
    def save_letter(self, request, pk=None):
        template_set = self._locked_target(request)
        serializer = TemplateLetterWriteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        services.save_template_letter(template_set=template_set, data=serializer.validated_data)
        return self._detail(template_set.pk)

    @extend_schema(request=TemplateTranslateSerializer, responses=TemplateSetResponseSerializer)
    @action(detail=True, methods=["post"])
    def translate(self, request, pk=None):
        """把一封英文模板信用 AI 翻成别的语言，存成这套模板（未审定）里的一封；审定前要人看。"""
        template_set = self._locked_target(request)
        serializer = TemplateTranslateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        if template_set.approved_at:
            raise ValidationError({"detail": ["已审定的模板不能改，请先复制为新版本。"]})
        source = template_set.letters.filter(language_code=template_rules.REQUIRED_LANGUAGE, step_number=data["step_number"],
                                             variant=data["variant"]).first()
        if source is None:
            raise ValidationError({"detail": [f"第 {data['step_number']} 封没有英文原文。"]})
        try:
            translated = localize.translate_letter(source, data["language"], get_llm_client())
        except localize.LocalizeError as exc:
            raise ValidationError({"detail": [str(exc)]}) from None
        services.save_template_letter(template_set=template_set, data={
            "step_number": source.step_number, "language_code": data["language"], "variant": source.variant, **translated})
        return self._detail(template_set.pk)

    @extend_schema(request=None, responses=TemplateSetResponseSerializer)
    @action(detail=True, methods=["delete"], url_path=r"letters/(?P<letter_id>[0-9a-fA-F-]{36})")
    def delete_letter(self, request, pk=None, letter_id=None):
        template_set = self._locked_target(request)
        services.delete_template_letter(template_set=template_set, letter_id=letter_id)
        return self._detail(template_set.pk)

    @extend_schema(request=TemplateCopySerializer, responses=TemplateSetResponseSerializer)
    @action(detail=True, methods=["post"])
    def copy(self, request, pk=None):
        source = self.get_object()
        serializer = TemplateCopySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        copy = services.copy_template_set(template_set=source, **serializer.validated_data)
        return self._detail(copy.pk, status.HTTP_201_CREATED)

    @extend_schema(request=None, responses=TemplateSetResponseSerializer)
    @action(detail=True, methods=["post"])
    def approve(self, request, pk=None):
        template_set = self._locked_target(request)
        services.approve_template_set(template_set=template_set, actor_employee=request.employee)
        return self._detail(template_set.pk)

    @extend_schema(request=None, responses=TemplateSetResponseSerializer)
    @action(detail=True, methods=["post"])
    def activate(self, request, pk=None):
        template_set = self._locked_target(request)
        services.activate_template_set(template_set=template_set)
        return self._detail(template_set.pk)

    @extend_schema(request=None, responses=TemplateSetResponseSerializer)
    @action(detail=True, methods=["post"])
    def deactivate(self, request, pk=None):
        template_set = self._locked_target(request)
        services.deactivate_template_set(template_set=template_set)
        return self._detail(template_set.pk)


class SequenceViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet):
    """开发信审核：生成、查看、改填空、退回重写、放弃、通过（排进发送队列）、停止。

    业务员只能看和审核自己的；有「查看和审核所有业务员的开发信」权限的人（主管）能看所有人的。
    """

    permission_classes = PERMISSIONS
    action_permission_map = {
        "list": "outreach.view_sequence",
        "retrieve": "outreach.view_sequence",
        "generate": "outreach.add_sequence",
        "queue": "outreach.add_sequence",
        "update_values": "outreach.change_sequence",
        "edit_letter": "outreach.change_sequence",
        "send_language": "outreach.change_sequence",
        "retranslate": "outreach.change_sequence",
        "regenerate": "outreach.change_sequence",
        "approve": "outreach.change_sequence",
        "discard": "outreach.change_sequence",
        "stop": "outreach.change_sequence",
        "ai_check": "outreach.change_sequence",
        "results": "outreach.view_sequence",
        "poster": "outreach.view_sequence",
        "edit_poster": "outreach.change_sequence",
    }
    lookup_value_regex = UUID_URL_REGEX
    queryset = Sequence.objects.none()
    http_method_names = ["get", "post", "patch", "head", "options"]

    def get_queryset(self):
        queryset = (Sequence.objects.select_related("contact__company", "owner_employee", "mailbox", "template_set",
                                                    "reviewed_by_employee", "poster").defer("poster__image")
                    .prefetch_related("drafts__outbound_message", "drafts__research").order_by("-created_at"))
        if not self.request.user.has_perm("outreach.review_all_sequences"):
            queryset = queryset.filter(owner_employee=self.request.employee)
        status_filter = self.request.query_params.get("status", "")
        if self.action == "list" and status_filter:
            queryset = queryset.filter(status__in=status_filter.split(","))
        kind = self.request.query_params.get("kind", "")
        if self.action == "list" and kind:
            queryset = queryset.filter(kind=kind)
        keyword = self.request.query_params.get("q", "").strip()
        if self.action == "list" and keyword:
            queryset = queryset.filter(Q(to_email__icontains=keyword) | Q(contact__company__name__icontains=keyword)
                                       | Q(contact__full_name__icontains=keyword))
        return queryset

    def get_serializer_class(self):
        return SequenceListSerializer if self.action == "list" else SequenceDetailSerializer

    def _detail(self, pk, response_status=status.HTTP_200_OK):
        sequence = self.get_queryset().get(pk=pk)
        return _versioned(SequenceDetailSerializer(sequence).data, sequence, response_status)

    def _target(self, request):
        sequence = self.get_object()
        require_matching_etag(request, sequence)
        return sequence

    @extend_schema(responses=SequenceResponseSerializer)
    def retrieve(self, request, *args, **kwargs):
        return self._detail(self.get_object().pk)

    @extend_schema(request=SequenceGenerateSerializer, responses=SequenceResponseSerializer)
    @action(detail=False, methods=["post"])
    def generate(self, request):
        """当场生成（不做网上背调）。页面上的按钮用下面的 queue。"""
        sequence = sequence_services.generate_sequence(contact=self._contact(request), actor_employee=request.employee)
        return self._detail(sequence.pk, status.HTTP_201_CREATED)

    @extend_schema(request=SequenceGenerateSerializer, responses=SequenceQueueResultSerializer)
    @action(detail=False, methods=["post"])
    def queue(self, request):
        """单个「生成开发信」：排到后台（排在批量前面），先网上背调再写信。"""
        contact = self._contact(request)
        if contact.generate_status in (VerifyStatus.PENDING, VerifyStatus.RUNNING):
            raise ValidationError({"detail": ["这个联系人已经在排队或正在生成。"]})
        sequence_services.check_can_generate(contact, request.employee)
        generation_queue.request_generation(contacts=[contact], employee=request.employee, first=True)
        return Response({"message": "已排队，生成后在「开发信审核」里审核。"}, status=status.HTTP_202_ACCEPTED)

    def _contact(self, request) -> LeadContact:
        serializer = SequenceGenerateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        contact = LeadContact.objects.select_related("company").filter(pk=serializer.validated_data["contact_id"]).first()
        if contact is None or contact.company_id not in visibility.visible_company_ids(request, [contact.company_id]):
            raise NotFound()
        return contact

    @extend_schema(request=SequenceValuesSerializer, responses=SequenceResponseSerializer)
    @action(detail=True, methods=["patch"], url_path="values")
    def update_values(self, request, pk=None):
        sequence = self._target(request)
        serializer = SequenceValuesSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        if not serializer.validated_data:
            raise ValidationError({"detail": ["请至少提交一个需要修改的字段。"]})
        sequence_services.update_values(sequence=sequence, data=serializer.validated_data, actor_employee=request.employee)
        return self._detail(sequence.pk)

    @extend_schema(request=LetterEditSerializer, responses=SequenceResponseSerializer)
    @action(detail=True, methods=["patch"], url_path=r"letters/(?P<step>[1-5])")
    def edit_letter(self, request, pk=None, step=None):
        """审核时直接改某一封信的标题和正文。"""
        sequence = self._target(request)
        serializer = LetterEditSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        sequence_services.edit_letter(sequence=sequence, step_number=int(step), **serializer.validated_data)
        return self._detail(sequence.pk)

    @extend_schema(request=SendLanguageSerializer, responses=SequenceResponseSerializer)
    @action(detail=True, methods=["post"], url_path="send-language")
    def send_language(self, request, pk=None):
        """发对方语言的译文（默认）还是英文。"""
        sequence = self._target(request)
        serializer = SendLanguageSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        sequence_services.set_send_english(sequence=sequence, english=serializer.validated_data["english"])
        return self._detail(sequence.pk)

    @extend_schema(request=None)
    @action(detail=False, methods=["get"])
    def results(self, request):
        """标准开发信和超级开发信各发成几家、几家真人回信、几家有兴趣。"""
        return Response({"data": super_letters.results(self.get_queryset().order_by())})

    @extend_schema(request=None)
    @action(detail=True, methods=["get"])
    def poster(self, request, pk=None):
        """海报图片。?local=1 对方语言；?shape=tall 竖版（发 WhatsApp）；?download=1 下载。"""
        poster = LetterPoster.objects.filter(sequence=self.get_object()).first()
        if poster is None:
            raise NotFound()
        tall = request.query_params.get("shape") == "tall"
        image = super_letters.poster_image(poster, local=request.query_params.get("local") == "1", tall=tall)
        response = HttpResponse(image, content_type="image/jpeg")
        response["Cache-Control"] = "private, max-age=300"
        if request.query_params.get("download") == "1":
            response["Content-Disposition"] = f'attachment; filename="hitree-poster{"-tall" if tall else ""}.jpg"'
        return response

    @extend_schema(request=PosterEditSerializer, responses=SequenceResponseSerializer)
    @poster.mapping.patch
    def edit_poster(self, request, pk=None):
        """换照片、改海报上的字。"""
        sequence = self._target(request)
        serializer = PosterEditSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        super_letters.update_poster(sequence=sequence, data=serializer.validated_data)
        return self._detail(sequence.pk)

    @extend_schema(request=None, responses=SequenceResponseSerializer)
    @action(detail=True, methods=["post"])
    def retranslate(self, request, pk=None):
        sequence = self._target(request)
        sequence_services.retranslate(sequence=sequence)
        return self._detail(sequence.pk)

    @extend_schema(request=SequenceRegenerateSerializer, responses=SequenceResponseSerializer)
    @action(detail=True, methods=["post"])
    def regenerate(self, request, pk=None):
        sequence = self._target(request)
        serializer = SequenceRegenerateSerializer(data=request.data or {})
        serializer.is_valid(raise_exception=True)
        sequence_services.regenerate(sequence=sequence, actor_employee=request.employee, **serializer.validated_data)
        return self._detail(sequence.pk)

    @extend_schema(request=None, responses=SequenceResponseSerializer)
    @action(detail=True, methods=["post"])
    def approve(self, request, pk=None):
        sequence = self._target(request)
        sequence_services.approve(sequence=sequence, actor_employee=request.employee)
        return self._detail(sequence.pk)

    @extend_schema(request=SequenceNoteSerializer, responses=SequenceResponseSerializer)
    @action(detail=True, methods=["post"])
    def discard(self, request, pk=None):
        sequence = self._target(request)
        serializer = SequenceNoteSerializer(data=request.data or {})
        serializer.is_valid(raise_exception=True)
        sequence_services.discard(sequence=sequence, actor_employee=request.employee, note=serializer.validated_data["note"])
        return self._detail(sequence.pk)

    @extend_schema(request=None, responses=SequenceResponseSerializer)
    @action(detail=True, methods=["post"], url_path="ai-check")
    def ai_check(self, request, pk=None):
        """发信前 AI 检查：对着知识库查事实、对方公司、垃圾邮件风险。只提醒，不改信。"""
        from ..letter_check import check

        check(self._target(request))
        return self._detail(pk)

    @extend_schema(request=SequenceNoteSerializer, responses=SequenceResponseSerializer)
    @action(detail=True, methods=["post"])
    def stop(self, request, pk=None):
        sequence = self._target(request)
        serializer = SequenceNoteSerializer(data=request.data or {})
        serializer.is_valid(raise_exception=True)
        note = serializer.validated_data["note"]
        sequence_services.stop(sequence=sequence, reason=f"人工停止{('：' + note) if note else ''}")
        return self._detail(sequence.pk)


class InboundViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet):
    """收到的邮件：客户回信、自动回复、退信、退订、投诉、其他。可人工改分类、标为已处理。

    业务员只看分给自己的；有「查看和审核所有业务员的开发信」权限的人（主管）看所有的，包括没对上人的。
    """

    permission_classes = PERMISSIONS
    action_permission_map = {
        "list": "outreach.view_inboundlink",
        "retrieve": "outreach.view_inboundlink",
        "summary": "outreach.view_inboundlink",
        "handle": "outreach.change_inboundlink",
        "reclassify": "outreach.change_inboundlink",
        "draft_reply": "outreach.change_inboundlink",
        "send_reply": "outreach.change_inboundlink",
    }
    lookup_value_regex = UUID_URL_REGEX
    queryset = InboundLink.objects.none()
    http_method_names = ["get", "post", "head", "options"]

    def _visible(self):
        queryset = InboundLink.objects.select_related(
            "inbound__mailbox", "inbound__outbound_message", "company", "contact", "owner_employee", "handled_by_employee",
            "reply_message")
        if not self.request.user.has_perm("outreach.review_all_sequences"):
            queryset = queryset.filter(owner_employee=self.request.employee)
        return queryset

    def get_queryset(self):
        queryset = self._visible().order_by("-inbound__received_at")
        if self.action != "list":
            return queryset
        params = self.request.query_params
        handled = params.get("handled", "")
        if handled in ("true", "false"):
            queryset = queryset.filter(handled_at__isnull=handled == "false")
        if params.get("category"):
            queryset = queryset.filter(inbound__category__in=params["category"].split(","))
        if params.get("ai_label"):
            queryset = queryset.filter(ai_label__in=params["ai_label"].split(","))
        for name in ("contact_id", "company_id", "sequence_id"):
            if params.get(name):
                queryset = queryset.filter(**{name: params[name]})
        keyword = params.get("q", "").strip()
        if keyword:
            queryset = queryset.filter(Q(inbound__from_address__icontains=keyword) | Q(inbound__subject__icontains=keyword)
                                       | Q(company__name__icontains=keyword) | Q(contact__full_name__icontains=keyword))
        return queryset

    def get_serializer_class(self):
        return InboundListSerializer if self.action == "list" else InboundDetailSerializer

    def _detail(self, pk):
        link = self._visible().get(pk=pk)
        return _versioned(InboundDetailSerializer(link).data, link)

    def _target(self, request):
        link = self.get_object()
        require_matching_etag(request, link)
        return link

    @extend_schema(responses=InboundResponseSerializer)
    def retrieve(self, request, *args, **kwargs):
        return self._detail(self.get_object().pk)

    @extend_schema(responses=InboundSummarySerializer)
    @action(detail=False, methods=["get"])
    def summary(self, request):
        visible = self._visible()
        return Response({"data": {
            "unhandled": visible.filter(handled_at__isnull=True).count(),
            "categories": choices(InboundCategory),
        }})

    @extend_schema(request=InboundHandleSerializer, responses=InboundResponseSerializer)
    @action(detail=True, methods=["post"])
    def handle(self, request, pk=None):
        link = self._target(request)
        serializer = InboundHandleSerializer(data=request.data or {})
        serializer.is_valid(raise_exception=True)
        reply_services.mark_handled(link=link, employee=request.employee, handled=serializer.validated_data["handled"])
        return self._detail(link.pk)

    @extend_schema(request=None, responses=InboundResponseSerializer)
    @action(detail=True, methods=["post"], url_path="draft-reply")
    def draft_reply(self, request, pk=None):
        from ..reply_drafts import ReplyDraftError, draft

        link = self.get_object()
        try:
            draft(link)
        except ReplyDraftError as exc:
            raise ValidationError({"detail": [str(exc)]}) from exc
        return self._detail(link.pk)

    @extend_schema(request=InboundReplySerializer, responses=InboundResponseSerializer)
    @action(detail=True, methods=["post"], url_path="send-reply")
    def send_reply(self, request, pk=None):
        from ..reply_drafts import send

        link = self.get_object()
        serializer = InboundReplySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        send(link, subject=serializer.validated_data["subject"], body=serializer.validated_data["body"],
             employee=request.employee)
        return self._detail(link.pk)

    @extend_schema(request=InboundReclassifySerializer, responses=InboundResponseSerializer)
    @action(detail=True, methods=["post"])
    def reclassify(self, request, pk=None):
        link = self._target(request)
        serializer = InboundReclassifySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        category = serializer.validated_data["category"]
        if category == link.inbound.category:
            raise ValidationError({"category": ["分类没有变化。"]})
        inbound_service.reclassify(link.inbound, category)
        return self._detail(link.pk)

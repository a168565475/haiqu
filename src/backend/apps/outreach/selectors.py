"""获客模块查询。"""
from uuid import UUID

from django.db.models import Case, CharField, Count, Exists, F, OuterRef, Q, Subquery, Value, When
from django.db.models.functions import Coalesce

from apps.mailer.models import InboundCategory, OutboundMessage, OutboundStatus, Suppression

from .models import (OPEN_SEQUENCE_STATUSES, CandidateResult, Draft, EmailStatus, GenerateStep, InboundLink, LeadCompany,
                     LeadContact, LeadStatus, LetterStage, SearchCandidate, SearchKind, SearchMethod, SearchTrigger, Sequence,
                     SequenceStatus, VerifyStatus)


def has_letter(company_ref="pk"):
    """这家公司生成过开发信（不管后来审没审、发没发）。"""
    return Exists(Sequence.objects.filter(contact__company=OuterRef(company_ref)))


def _undelivered():
    """最近一组因为有一封没发成停掉了，而且这家没有别的还在发或待审核的。"""
    from .sequences import undelivered_letters

    letters = Sequence.objects.filter(contact__company=OuterRef("pk")).order_by("-created_at")
    failed = undelivered_letters().filter(sequence=OuterRef("latest_sequence"), sequence__status=SequenceStatus.STOPPED) \
        .order_by("step_number")
    still_open = Exists(letters.filter(status__in=OPEN_SEQUENCE_STATUSES))
    return letters, failed, Q(Exists(failed)) & ~Q(still_open)


def with_letter_stage(queryset):
    contacts = LeadContact.objects.filter(company=OuterRef("pk"), archived_at__isnull=True)
    failed = contacts.filter(generate_status=VerifyStatus.FAILED)
    letters, unsent, undelivered = _undelivered()
    running = contacts.filter(generate_status=VerifyStatus.RUNNING)
    return queryset.annotate(latest_sequence=Subquery(letters.values("pk")[:1])).annotate(
        undelivered_step=Subquery(unsent.values("step_number")[:1]),
        undelivered_code=Subquery(unsent.values("outbound_message__error_code")[:1]),
        undelivered_detail=Subquery(unsent.values("outbound_message__error_detail")[:1]),
        letter_stage=Case(
            When(Exists(InboundLink.objects.filter(company=OuterRef("pk"), inbound__category=InboundCategory.REPLY)),
                 then=Value(LetterStage.REPLIED)),
            # 没发成、正在给别人重写：显示重写的进度
            When(undelivered & Q(Exists(running.filter(generate_step=GenerateStep.RESEARCH))), then=Value(LetterStage.RESEARCHING)),
            When(undelivered & Q(Exists(running)), then=Value(LetterStage.GENERATING)),
            When(undelivered & Q(Exists(contacts.filter(generate_status=VerifyStatus.PENDING))), then=Value(LetterStage.QUEUED)),
            When(undelivered, then=Value(LetterStage.UNDELIVERED)),
            When(Exists(Draft.objects.filter(sequence__contact__company=OuterRef("pk"), outbound_message__status=OutboundStatus.SENT)),
                 then=Value(LetterStage.SENT)),
            When(has_letter(), then=Value(LetterStage.GENERATED)),
            When(Exists(running.filter(generate_step=GenerateStep.RESEARCH)), then=Value(LetterStage.RESEARCHING)),
            When(Exists(running), then=Value(LetterStage.GENERATING)),
            When(Exists(contacts.filter(generate_status=VerifyStatus.PENDING)), then=Value(LetterStage.QUEUED)),
            When(Exists(failed), then=Value(LetterStage.FAILED)),
            When(~Exists(contacts.exclude(email_normalized="").exclude(email_status=EmailStatus.INVALID)),
                 then=Value(LetterStage.NO_EMAIL)),
            default=Value(""), output_field=CharField()),
        letter_error=Subquery(failed.order_by("-generate_requested_at").values("generate_error")[:1]),
    )


def with_search_method(queryset):
    """怎么搜来的、用的哪个方向：看是哪次搜索把它加进来的。导入、手工新建的为空。"""
    found = SearchCandidate.objects.filter(company=OuterRef("pk"), result=CandidateResult.CREATED).order_by("created_at")
    method = Case(When(run__kind=SearchKind.GUIDED, then=Value(SearchMethod.GUIDED)),
                  When(run__kind=SearchKind.LOOKALIKE, then=Value(SearchMethod.LOOKALIKE)),
                  When(run__trigger=SearchTrigger.AUTO, then=Value(SearchMethod.AUTO)),
                  default=Value(SearchMethod.NORMAL), output_field=CharField())
    return queryset.annotate(
        search_method=Coalesce(Subquery(found.annotate(method=method).values("method")[:1]), Value("")),
        search_direction=Coalesce(Subquery(found.values("run__direction")[:1]), Value("")))


def lead_companies(*, keyword="", grade="", status="", country_code="", include_archived=False, verify_status="",
                   import_batch="", owner="", company_type="", source_channel="", developed="", ordering="",
                   letter_stage="", search_method=""):
    queryset = LeadCompany.objects.select_related("owner_employee", "import_batch", "source_channel", "unfit_by_employee").annotate(
        contact_count=Count("contacts", filter=Q(contacts__archived_at__isnull=True), distinct=True))
    if not include_archived:
        queryset = queryset.filter(archived_at__isnull=True)
    keyword = keyword.strip()
    if keyword:
        queryset = queryset.filter(
            Q(name__icontains=keyword) | Q(website_domain__icontains=keyword)
            | Q(contacts__email_normalized__icontains=keyword.lower())
        ).distinct()
    if grade and grade != "NONE":
        queryset = queryset.filter(grade__in=grade.split(","))
    if status:
        queryset = queryset.filter(status=status)
    if country_code:
        queryset = queryset.filter(country_code=country_code.upper())
    if verify_status:
        queryset = queryset.filter(verify_status__in=["" if item == "NONE" else item for item in verify_status.split(",")])
    if import_batch:
        queryset = queryset.filter(import_batch_id=import_batch)
    if source_channel:
        queryset = queryset.filter(source_channel_id=source_channel)
    if owner == "none":
        queryset = queryset.filter(owner_employee__isnull=True)
    elif owner:
        queryset = queryset.filter(owner_employee_id=owner)
    if company_type:
        queryset = queryset.filter(company_type=company_type)
    if grade == "NONE":
        queryset = queryset.filter(grade="")
    if developed == "true":
        queryset = queryset.filter(has_letter())
    elif developed == "false":  # 还没写、等着写的：标了不合适的不算，除非就是要看它们（和工作台的数一致）
        queryset = queryset.exclude(has_letter())
        if not status:
            queryset = queryset.exclude(status=LeadStatus.DISQUALIFIED)
    queryset = with_search_method(with_letter_stage(queryset))
    if search_method in SearchMethod.values:
        queryset = queryset.filter(search_method=search_method)
    if letter_stage == "NONE":
        queryset = queryset.filter(letter_stage="")
    elif letter_stage in LetterStage.values:
        queryset = queryset.filter(letter_stage=letter_stage)
    if ordering == "score":
        return queryset.order_by(F("score").desc(nulls_last=True), "-created_at")
    return queryset.order_by("-created_at")


def suppressions(*, keyword="", reason=""):
    queryset = Suppression.objects.all()
    keyword = keyword.strip().lower()
    if keyword:
        queryset = queryset.filter(Q(email__icontains=keyword) | Q(domain__icontains=keyword) | Q(detail__icontains=keyword))
    if reason:
        queryset = queryset.filter(reason=reason)
    return queryset.order_by("-created_at")


def outbound_messages(*, keyword="", status="", owner=""):
    """发送记录。业务员 = 这封开发信的负责人；不是开发信（或开发信没负责人）就算发件邮箱的负责人。"""
    queryset = OutboundMessage.objects.select_related("mailbox").annotate(
        owner_pk=Coalesce("draft__sequence__owner_employee_id", "mailbox__owner_employee_id"),
        owner_display_name=Coalesce("draft__sequence__owner_employee__display_name",
                                    "mailbox__owner_employee__display_name"),
    )
    if owner:
        try:
            queryset = queryset.filter(owner_pk=UUID(str(owner)))
        except ValueError:
            return queryset.none()
    keyword = keyword.strip()
    if keyword:
        queryset = queryset.filter(Q(to_address__icontains=keyword.lower()) | Q(subject__icontains=keyword))
    if status:
        queryset = queryset.filter(status=status)
    return queryset.order_by("-created_at")

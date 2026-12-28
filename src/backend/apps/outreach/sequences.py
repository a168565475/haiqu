"""开发信序列（T6/T7）：生成待审核草稿 → 审核时改填空 / 重新生成 / 放弃 → 通过后按间隔排进发送队列 → 退订或被拦截时停后面的。

一个收件邮箱同时只能有一条未结束的序列（数据库约束）。审核只能改填空和定制段落，不能改原文。
"""
import re
from dataclasses import replace
from datetime import timedelta

from django.db import IntegrityError, transaction
from django.db.models import Q
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.ai_gateway.llm.base import LLMClient
from apps.ai_gateway import writing
from apps.ai_gateway.registry import get_llm_client
from apps.mailer import queue as send_queue
from apps.mailer.changyou import SUBSTATS
from apps.mailer.models import Mailbox, OutboundMessage, OutboundStatus

from .generation.checks import LIMITS, PARAGRAPHS, banned_reasons
from . import templates as template_rules
from .generation import localize
from .generation.render import RenderError, render_sequence
from .generation.service import GenerationError, prepare_letter_values
from .models import (
    OPEN_SEQUENCE_STATUSES, Draft, EmailStatus, LeadContact, LeadGrade, LeadStatus, ReviewStatus, Sequence, SequenceKind, SequenceStatus,
    TemplateSet,
)

EDITABLE_VALUES = ("brand", "product_category", "buyer_need", "custom_paragraph", "review_paragraph")


def super_letters():
    """超级开发信（M10）用到这里的函数，反过来这里也要按类型转过去，所以用的时候再取。"""
    from . import super_letters as module

    return module


def _fail(message: str):
    raise ValidationError({"detail": [message]})


def active_template() -> TemplateSet:
    template_set = TemplateSet.objects.filter(is_active=True).prefetch_related("letters").first()
    if template_set is None:
        _fail("还没有启用的开发信模板：请先在「获客 → 开发信模板」里审定并启用一套。")
    return template_set


def pick_mailbox(owner) -> Mailbox:
    """先用业务员自己的发件地址，没有就用公共的（没有归属人的）。"""
    mailboxes = Mailbox.objects.filter(is_active=True, use_for_sending=True)
    mailbox = (mailboxes.filter(owner_employee=owner).order_by("email_address").first() if owner else None) \
        or mailboxes.filter(owner_employee__isnull=True).order_by("email_address").first()
    if mailbox is None:
        _fail("没有可用的发件地址：请在「发信设置」里启用一个发件地址，或给这个业务员配一个。")
    return mailbox


def _check_contact(contact: LeadContact):
    if contact.archived_at:
        _fail("这个联系人已归档。")
    if contact.company.status == LeadStatus.DISQUALIFIED:
        _fail(f"这家标了不合适（{contact.company.get_unfit_reason_display() or '不开发'}），不能生成开发信；要写先恢复。")
    if contact.company.grade == LeadGrade.EXCLUDE:
        _fail("这家公司分级为「排除」，不能生成开发信；确实要联系请先人工改分级。")
    if not contact.email_normalized:
        _fail("这个联系人没有邮箱。")
    if contact.email_status == EmailStatus.INVALID:
        _fail(f"这个联系人的邮箱已标记为无效{f'（{contact.email_check_detail}）' if contact.email_check_detail else ''}。")
    blocked = send_queue.is_suppressed(contact.email_normalized)
    if blocked:
        _fail(f"{contact.email_normalized} 在禁止发送名单里（{blocked.get_reason_display()}），不能生成开发信。")
    if Sequence.objects.filter(to_email=contact.email_normalized, status__in=OPEN_SEQUENCE_STATUSES).exists():
        _fail("这个邮箱已经有一组没结束的开发信（待审核或进行中），不能再生成。")


def check_can_generate(contact: LeadContact, actor_employee) -> None:
    """排队前先查一遍：没邮箱、禁止发送、没有启用的模板、没有发件地址这些，当场告诉业务员。"""
    _check_contact(contact)
    active_template()
    pick_mailbox(contact.company.owner_employee or actor_employee)


def _language_warnings(contact: LeadContact, language: str) -> list[str]:
    wanted = localize.wanted_language(contact)
    if wanted != language and wanted not in localize.LANGUAGES:
        return [f"对方语言是 {wanted}，暂不支持翻译，发英文。"]
    return []


TRANSLATE_WARNING = "翻译成"


def translate(sequence: Sequence, llm: LLMClient | None, steps: list[int] | None = None) -> Sequence:
    """把写好的信翻成对方国家的语言，存在 subject_local / body_local（英文原文不动）。
    steps 为空 = 整组重翻。翻不成就清掉译文、记一条提醒，这组（或这封）发英文。"""
    language = localize.sequence_language(sequence.contact, sequence.language_code)
    drafts = [draft for draft in sequence.drafts.order_by("step_number") if not steps or draft.step_number in steps]
    warnings = [line for line in sequence.generation.get("warnings", []) if not line.startswith(TRANSLATE_WARNING)]
    translated = {}
    if language:
        try:
            if llm is None:
                raise localize.LocalizeError("现在连不上 AI")
            translated = localize.translate_letters([(d.step_number, d.subject, d.body) for d in drafts], language, llm)
        except localize.LocalizeError as exc:
            which = f"第 {'、'.join(str(d.step_number) for d in drafts)} 封" if steps else "这组信"
            warnings.append(f"{TRANSLATE_WARNING}{localize.language_name(language)}没成功（{exc}），{which}会发英文；可以点「重新翻译」。")
    for draft in drafts:
        draft.subject_local, draft.body_local = translated.get(draft.step_number, ("", ""))
        if draft.body_local and sequence.kind == SequenceKind.SUPER:
            draft.body_local = super_letters().with_marker(draft.body, draft.body_local)
        draft.save(update_fields=["subject_local", "body_local", "updated_at"])
    if not steps:
        sequence.local_language = language if translated else ""
    cautions = dict(sequence.generation.get("cautions") or {})
    if language:  # 只重翻一封的，别的几封还是原来那家翻的，提醒留着
        cautions["TRANSLATE"] = (writing.caution("TRANSLATE") if translated else "") or (cautions.get("TRANSLATE", "") if steps else "")
    sequence.generation = {**sequence.generation, "warnings": warnings, "cautions": cautions}
    sequence.save(update_fields=["local_language", "generation", "updated_at"])
    if sequence.kind == SequenceKind.SUPER and not steps:
        super_letters().translate_poster(sequence, sequence.local_language, llm)
    return sequence


def sent_before(message: OutboundMessage) -> list[OutboundMessage]:
    """这封开发信之前、同一组里已经发出去的几封（发信时附在下面，见 apps.mailer.quoting）。"""
    draft = Draft.objects.filter(outbound_message=message).only("sequence_id", "step_number").first()
    if draft is None:
        return []
    return [d.outbound_message for d in Draft.objects.filter(
        sequence_id=draft.sequence_id, step_number__lt=draft.step_number, outbound_message__status=OutboundStatus.SENT,
    ).select_related("outbound_message")]


def letter_for_sending(sequence: Sequence, draft: Draft) -> tuple[str, str, str]:
    """（标题, 正文, 语言）：默认发对方语言的译文；业务员选了英文、或这封没有译文时发英文。"""
    if sequence.local_language and not sequence.send_english and draft.subject_local and draft.body_local:
        return draft.subject_local, draft.body_local, sequence.local_language
    return draft.subject, draft.body, sequence.language_code or "en"


@transaction.atomic
def set_send_english(*, sequence: Sequence, english: bool) -> Sequence:
    sequence = _locked(sequence, SequenceStatus.PENDING_REVIEW)
    sequence.send_english = english
    sequence.save(update_fields=["send_english", "updated_at"])
    return sequence


def retranslate(*, sequence: Sequence, llm: LLMClient | None = None) -> Sequence:
    with transaction.atomic():
        _locked(sequence, SequenceStatus.PENDING_REVIEW)
    llm = llm or get_llm_client()
    with transaction.atomic():
        sequence = _locked(sequence, SequenceStatus.PENDING_REVIEW)
        return translate(sequence, llm)


def _localized(result, template_set, contact, llm) -> tuple[str, list[str]]:
    """选语言（联系人语言 → 国家 → 英文），把 AI 填的空翻成这个语言。翻不好就退回英文，并提醒审核人。"""
    language = localize.pick_language(template_set, contact)
    if language == template_rules.REQUIRED_LANGUAGE:
        return language, []
    try:
        values = localize.localize_values(result.values, language, template_set, llm)
    except localize.LocalizeError as exc:
        return template_rules.REQUIRED_LANGUAGE, [f"{exc}，这组先用英文。"]
    result.values_en = dict(result.values)
    result.values = values
    return language, []


def _generation_payload(result, template_set, language, contact) -> dict:
    return {
        "values": result.values,
        "values_zh": result.fill.values_zh,
        "evidence_refs": result.fill.evidence,
        "variant": result.fill.variant,
        "issues": result.fill.issues,
        "warnings": result.warnings + _language_warnings(contact, language),
        "cautions": {"TRANSLATE": writing.caution("TRANSLATE") if language != template_rules.REQUIRED_LANGUAGE else ""},  # 填的空也是译过去的
        "needs_attention": result.fill.needs_attention,
        "notes_zh": result.notes_zh,
        "research_id": str(result.research.pk),
        "kb_refs": result.kb_refs,
        "template_version": template_set.version,
        "language": language,
        "values_en": getattr(result, "values_en", None) or result.values,
        "edited_by_reviewer": [],
    }


def _write_drafts(sequence: Sequence, rendered, research=None):
    existing = {draft.step_number: draft for draft in sequence.drafts.all()}
    for letter in rendered:
        draft = existing.pop(letter.step_number, None) or Draft(sequence=sequence, step_number=letter.step_number)
        draft.research = research or draft.research
        draft.fill_values = sequence.generation.get("values", {})
        draft.custom_paragraph = sequence.generation.get("values", {}).get("custom_paragraph", "")
        draft.kb_refs = sequence.generation.get("kb_refs", [])
        draft.subject, draft.body = letter.subject, letter.body
        draft.subject_zh, draft.body_zh = letter.subject_zh, letter.body_zh
        draft.review_status = ReviewStatus.PENDING
        draft.save()
    for leftover in existing.values():  # 模板封数变少时多出来的草稿
        leftover.delete()
    if sequence.generation.get("edited_letters"):  # 重新生成后，人工改的信已被覆盖
        sequence.generation = {key: value for key, value in sequence.generation.items() if key != "edited_letters"}
        sequence.save(update_fields=["generation", "updated_at"])


SUBJECT_MAX, BODY_MAX = 250, 6000


@transaction.atomic
def edit_letter(*, sequence: Sequence, step_number: int, subject: str, body: str, llm: LLMClient | None = None) -> Sequence:
    """审核时业务员直接改某一封信的标题和正文。改过的信没有中文对照；之后再改填空或重新生成会覆盖它。"""
    sequence = _locked(sequence, SequenceStatus.PENDING_REVIEW)
    draft = sequence.drafts.filter(step_number=step_number).first()
    if draft is None:
        _fail("没有这一封信。")
    subject = " ".join((subject or "").split())
    body = (body or "").replace("\r\n", "\n").strip()
    errors = {}
    if not subject:
        errors["subject"] = ["标题不能空着。"]
    elif len(subject) > SUBJECT_MAX:
        errors["subject"] = [f"太长了，最多 {SUBJECT_MAX} 个字符。"]
    if not body:
        errors["body"] = ["正文不能空着。"]
    elif len(body) > BODY_MAX:
        errors["body"] = [f"太长了，最多 {BODY_MAX} 个字符。"]
    for name, text in (("subject", subject), ("body", body)):
        if name in errors:
            continue
        if "{{" in text or "}}" in text:
            errors[name] = ["还有没填的 {{ }} 空。"]
            continue
        checked = super_letters()._without_name(text, sequence.contact.company) if sequence.kind == SequenceKind.SUPER else text
        reasons = banned_reasons(checked)
        if reasons:
            errors[name] = [f"不能写：{'、'.join(reasons)}。"]
    if errors:
        raise ValidationError(errors)
    if sequence.kind == SequenceKind.SUPER:
        body = super_letters().with_marker(draft.body, body)
    if (subject, body) == (draft.subject, draft.body):
        return sequence
    draft.subject, draft.body, draft.subject_zh, draft.body_zh = subject, body, "", ""
    draft.save(update_fields=["subject", "body", "subject_zh", "body_zh", "updated_at"])
    edited = sorted(set(sequence.generation.get("edited_letters", [])) | {step_number})
    sequence.generation = {**sequence.generation, "edited_letters": edited}
    sequence.save(update_fields=["generation", "updated_at"])
    if sequence.local_language:  # 改了英文，这封的译文跟着重翻
        translate(sequence, llm or _llm_or_none(), steps=[step_number])
    return sequence


def _render(sequence: Sequence, llm: LLMClient | None):
    generation = sequence.generation
    try:
        rendered = render_sequence(sequence.template_set, language=sequence.language_code, variant=generation["variant"],
                                   values=generation["values"], values_zh=generation.get("values_zh"), llm=llm)
    except RenderError as exc:
        _fail(f"生成信件失败：{exc}")
    rendered = with_signature(rendered, sequence.mailbox.signature if sequence.mailbox_id else "", generation["values"])
    sequence.generation = {**generation, "emphasis": {str(letter.step_number): list(letter.emphasis) for letter in rendered}}
    sequence.save(update_fields=["generation", "updated_at"])
    return rendered


def with_signature(rendered, signature: str, values: dict) -> list:
    """发件邮箱填了签名：把信末「名字 + 公司」两行换成签名（模板里落款就是这两行）。"""
    signature = (signature or "").strip()
    tail = f"{values.get('sender_name', '')}\n{values.get('sender_company', '')}"
    if not signature or not values.get("sender_name"):
        return list(rendered)
    if "sender_name" not in signature and values["sender_name"].lower() not in signature.lower():
        signature = "{{sender_name}}\n" + signature  # 签名里没写名字：名字放在签名上一行，落款不会只剩公司名
    signature = signature.replace("{{sender_name}}", values["sender_name"]).replace("{{ sender_name }}", values["sender_name"])

    def swap(text: str) -> str:
        return text[: -len(tail)] + signature if text.endswith(tail) else text

    return [replace(letter, body=swap(letter.body), body_zh=swap(letter.body_zh)) for letter in rendered]


def generate_sequence(*, contact: LeadContact, actor_employee, llm: LLMClient | None = None) -> Sequence:
    """调 AI 研究 + 填空（这一步较慢，不在数据库事务里），再一次性写入序列和草稿，状态「待审核」。"""
    _check_contact(contact)
    template_set = active_template()
    owner = contact.company.owner_employee or actor_employee
    mailbox = pick_mailbox(owner)
    llm = llm or get_llm_client()
    try:
        result = prepare_letter_values(contact, sender_name=mailbox.display_name, llm=llm)
    except GenerationError as exc:
        _fail(str(exc))
    language, notes = _localized(result, template_set, contact, llm)
    result.warnings.extend(notes)
    try:
        with transaction.atomic():
            sequence = Sequence.objects.create(
                contact=contact, owner_employee=owner, mailbox=mailbox, template_set=template_set,
                to_email=contact.email_normalized, language_code=language, status=SequenceStatus.PENDING_REVIEW,
                generation=_generation_payload(result, template_set, language, contact),
            )
            _write_drafts(sequence, _render(sequence, llm), research=result.research)
    except IntegrityError:
        _fail("这个邮箱已经有一组没结束的开发信（可能刚被别人生成），请刷新后查看。")
    with transaction.atomic():
        return translate(_locked(sequence, SequenceStatus.PENDING_REVIEW), llm)


def _locked(sequence: Sequence, *statuses) -> Sequence:
    sequence = Sequence.objects.select_for_update(of=("self",)).select_related("template_set", "mailbox", "contact__company").get(pk=sequence.pk)
    if statuses and sequence.status not in statuses:
        _fail(f"这组开发信现在是「{sequence.get_status_display()}」，不能这样操作。")
    return sequence


@transaction.atomic
def update_values(*, sequence: Sequence, data: dict, actor_employee, llm: LLMClient | None = None) -> Sequence:
    """审核时改填空或定制段落、切换标准版 / 询问版，然后重新渲染。改过的值同样要过禁用说法检查。"""
    sequence = _locked(sequence, SequenceStatus.PENDING_REVIEW)
    if sequence.kind == SequenceKind.SUPER:
        _fail("超级开发信没有填空，请直接改信。")
    generation = dict(sequence.generation)
    values, values_zh = dict(generation["values"]), dict(generation.get("values_zh", {}))
    refs = {key: list(value) for key, value in generation.get("evidence_refs", {}).items()}
    edited = set(generation.get("edited_by_reviewer", []))
    errors = {}
    for name in EDITABLE_VALUES:
        if name not in data:
            continue
        value = " ".join((data[name] or "").replace("{", "").replace("}", "").split()) if name not in PARAGRAPHS \
            else (data[name] or "").replace("{", "").replace("}", "").strip()
        if len(value) > LIMITS[name]:
            errors[name] = [f"太长了，最多 {LIMITS[name]} 个字符。"]
            continue
        reasons = banned_reasons(value)
        if reasons:
            errors[name] = [f"不能写：{'、'.join(reasons)}。"]
            continue
        if name == "brand" and not value:
            value = sequence.contact.company.name
        if value != values.get(name):
            values[name] = value
            values_zh[name] = ""  # 人改过的值没有中文对照，审核页面直接显示英文
            refs[name] = []  # 也不再是 AI 引用的证据
            edited.add(name)
    if errors:
        raise ValidationError(errors)
    variant = data.get("variant", generation["variant"])
    if variant == "STANDARD" and not (values.get("product_category") and values.get("buyer_need")):
        raise ValidationError({"variant": ["用标准版必须填写对方品类和需求。"]})
    generation.update(values=values, values_zh=values_zh, evidence_refs=refs, variant=variant, edited_by_reviewer=sorted(edited))
    sequence.generation = generation
    sequence.save(update_fields=["generation", "updated_at"])
    llm = llm or _llm_or_none()
    _write_drafts(sequence, _render(sequence, llm))
    return translate(sequence, llm)


def _llm_or_none():
    try:
        return get_llm_client()
    except Exception:  # noqa: BLE001 - 中文对照可有可无，取不到模型就不翻译
        return None


def regenerate(*, sequence: Sequence, actor_employee, force_research: bool = False, llm: LLMClient | None = None) -> Sequence:
    """退回重写：重新调 AI（可选重新研究），覆盖草稿，仍是「待审核」。"""
    if sequence.kind == SequenceKind.SUPER:
        return super_letters().rewrite(sequence=sequence, llm=llm)
    with transaction.atomic():
        _locked(sequence, SequenceStatus.PENDING_REVIEW)
    llm = llm or get_llm_client()
    try:
        result = prepare_letter_values(sequence.contact, sender_name=sequence.mailbox.display_name, llm=llm,
                                       force_research=force_research)
    except GenerationError as exc:
        _fail(str(exc))
    language, notes = _localized(result, sequence.template_set, sequence.contact, llm)
    result.warnings.extend(notes)
    with transaction.atomic():
        sequence = _locked(sequence, SequenceStatus.PENDING_REVIEW)
        sequence.language_code = language
        sequence.save(update_fields=["language_code", "updated_at"])
        sequence.generation = _generation_payload(result, sequence.template_set, language, sequence.contact)
        sequence.save(update_fields=["generation", "updated_at"])
        _write_drafts(sequence, _render(sequence, llm), research=result.research)
    with transaction.atomic():
        return translate(_locked(sequence, SequenceStatus.PENDING_REVIEW), llm)


def check_can_approve(sequence: Sequence) -> None:
    """通过之前的检查；只看不改。"""
    if sequence.status != SequenceStatus.PENDING_REVIEW:
        _fail(f"这组开发信现在是「{sequence.get_status_display()}」，不能这样操作。")
    blocked = send_queue.is_suppressed(sequence.to_email)
    if blocked:
        _fail(f"{sequence.to_email} 已在禁止发送名单里（{blocked.get_reason_display()}），不能通过。请放弃这组。")
    if not sequence.mailbox.is_active:
        _fail("这组信用的发件地址已停用，请先在「发信设置」里启用。")


@transaction.atomic
def approve(*, sequence: Sequence, actor_employee, now=None) -> Sequence:
    """通过：5 封按「第几天」排进发送队列（第 1 封立即排队，实际发送时间仍受发信设置里的上限和对方工作时间约束）。"""
    sequence = _locked(sequence, SequenceStatus.PENDING_REVIEW)
    check_can_approve(sequence)
    now = now or timezone.now()
    owner_email = getattr(sequence.owner_employee, "email", "") or ""
    is_super = sequence.kind == SequenceKind.SUPER
    if is_super:
        if super_letters().is_active_customer(sequence.contact.company, sequence.to_email):
            _fail(super_letters().ACTIVE_CUSTOMER)
        super_letters().freeze_poster(sequence)
    days = [] if is_super else sequence.template_set.day_offsets
    for draft in sequence.drafts.order_by("step_number"):
        if is_super:
            scheduled = None if draft.step_number == 1 else super_letters().follow_up_at(sequence, now)
        else:
            day = days[draft.step_number - 1]
            scheduled = None if day == 0 else now + timedelta(days=day)
        subject, body, language = letter_for_sending(sequence, draft)
        body, html = super_letters().bodies(sequence, body) if is_super else (body, "")
        message = send_queue.enqueue_message(
            mailbox=sequence.mailbox, to_address=sequence.to_email, subject=subject, text_body=body, html_body=html, language_code=language,
            idempotency_key=f"outreach-draft:{draft.pk}", reply_to=owner_email,
            recipient_country=sequence.contact.company.country_code, scheduled_at=scheduled,
            source_system="outreach_draft", external_id=str(draft.pk),
        )
        draft.outbound_message, draft.scheduled_at = message, scheduled or now
        draft.review_status, draft.reviewed_by_employee, draft.reviewed_at = ReviewStatus.APPROVED, actor_employee, now
        draft.save(update_fields=["outbound_message", "scheduled_at", "review_status", "reviewed_by_employee", "reviewed_at", "updated_at"])
    sequence.status, sequence.started_at = SequenceStatus.ACTIVE, now
    sequence.reviewed_by_employee, sequence.reviewed_at = actor_employee, now
    sequence.save(update_fields=["status", "started_at", "reviewed_by_employee", "reviewed_at", "updated_at"])
    return sequence


@transaction.atomic
def discard(*, sequence: Sequence, actor_employee, note: str = "") -> Sequence:
    sequence = _locked(sequence, SequenceStatus.PENDING_REVIEW)
    now = timezone.now()
    sequence.drafts.update(review_status=ReviewStatus.REJECTED, reviewed_by_employee=actor_employee, reviewed_at=now,
                           review_note=note[:500])
    sequence.status, sequence.stop_reason = SequenceStatus.STOPPED, f"审核时放弃{('：' + note) if note else ''}"[:250]
    sequence.reviewed_by_employee, sequence.reviewed_at = actor_employee, now
    sequence.save(update_fields=["status", "stop_reason", "reviewed_by_employee", "reviewed_at", "updated_at"])
    return sequence


def _cancel_queued(sequence: Sequence) -> int:
    ids = [draft.outbound_message_id for draft in sequence.drafts.all() if draft.outbound_message_id]
    return OutboundMessage.objects.filter(pk__in=ids, status=OutboundStatus.QUEUED).update(
        status=OutboundStatus.CANCELLED, error_code="SEQUENCE_STOPPED", updated_at=timezone.now())


@transaction.atomic
def stop(*, sequence: Sequence, reason: str) -> Sequence:
    """停止进行中的序列：还没发的信全部取消。"""
    sequence = _locked(sequence, SequenceStatus.ACTIVE, SequenceStatus.PAUSED)
    _cancel_queued(sequence)
    sequence.status, sequence.stop_reason = SequenceStatus.STOPPED, reason[:250]
    sequence.save(update_fields=["status", "stop_reason", "updated_at"])
    return sequence


# ── 发信结果回来时 ──

FAILURE_TEXT = {"SUPPRESSED": "收件人在禁止发送名单里（退订或退信）", "RECIPIENT_REJECTED": "收件人邮箱被对方服务器拒收"}
# 对方拒收我们的域名、判成垃圾邮件：换这家别的人多半也一样，不提示换人重发
REFUSED_US = {"CHANGYOU_405", "CHANGYOU_407", "CHANGYOU_505", "CHANGYOU_507"}
ATTEMPTS_PREFIX = re.compile(r"^共尝试 \d+ 次：")


def undelivered_letters():
    """确定没发成的信。发送中断、不知道对方收没收到的不算。"""
    return Draft.objects.filter(outbound_message__status__in=[OutboundStatus.FAILED, OutboundStatus.BLOCKED]) \
        .exclude(outbound_message__error_code="RESULT_UNKNOWN")


def undelivered_text(step_number: int, code: str, detail: str) -> str:
    """「第 1 封没发成：邮箱地址不存在」"""
    known = SUBSTATS.get(code.removeprefix("CHANGYOU_"))
    reason = known[0].split("：", 1)[-1] if known else FAILURE_TEXT.get(code) or ATTEMPTS_PREFIX.sub("", detail).strip().rstrip("。")
    return f"第 {step_number} 封没发成" + (f"：{reason}" if reason else "")


def stop_undelivered(sequence: Sequence, draft: Draft) -> None:
    _cancel_queued(sequence)
    message = draft.outbound_message
    sequence.status = SequenceStatus.STOPPED
    sequence.stop_reason = undelivered_text(draft.step_number, message.error_code, message.error_detail)[:250]
    sequence.save(update_fields=["status", "stop_reason", "updated_at"])


def on_message_finished(*, message_id, status, error_code="", **_):
    draft = Draft.objects.filter(outbound_message_id=message_id).select_related("sequence", "outbound_message").first()
    if draft is None or draft.sequence.status != SequenceStatus.ACTIVE:
        return
    with transaction.atomic():
        sequence = Sequence.objects.select_for_update().get(pk=draft.sequence_id)
        if sequence.status != SequenceStatus.ACTIVE:
            return
        if status in (OutboundStatus.BLOCKED, OutboundStatus.FAILED):  # 有一封没发成，后面的都不发
            stop_undelivered(sequence, draft)
            return
        pending = OutboundMessage.objects.filter(
            pk__in=sequence.drafts.values("outbound_message_id"), status__in=[OutboundStatus.QUEUED, OutboundStatus.SENDING])
        if not pending.exists():
            sequence.status = SequenceStatus.COMPLETED
            sequence.save(update_fields=["status", "updated_at"])


def on_suppression_saved(*, instance, created, **_):
    """加入禁止发送名单（退订、退信、人工）时，立刻停止涉及这个邮箱 / 域名的进行中序列。"""
    if not created:
        return
    match = Q(to_email=instance.email) if instance.email else Q(to_email__iendswith=f"@{instance.domain}")
    for sequence in Sequence.objects.filter(match, status__in=[SequenceStatus.ACTIVE, SequenceStatus.PAUSED]):
        transaction.on_commit(lambda pk=sequence.pk, reason=instance.get_reason_display():
                              _stop_quietly(pk, f"收件人进入禁止发送名单（{reason}）"))


def _stop_quietly(pk, reason):
    sequence = Sequence.objects.filter(pk=pk).first()
    if sequence and sequence.status in (SequenceStatus.ACTIVE, SequenceStatus.PAUSED):
        stop(sequence=sequence, reason=reason)

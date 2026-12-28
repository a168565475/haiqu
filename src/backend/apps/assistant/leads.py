"""查线索公司、背调结论和来往邮件，只查不改。看得到哪些照获客页面：公司按公司负责人，来信、开发信各按自己的负责人，不跟着公司一起给。

邮箱、电话、社交账号、价格不给模型：要联系方式的，回答下面有按钮去客户页面看。
"""
import re

from django.db.models import Exists, OuterRef, Q
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied, ValidationError

from apps.access_control.module_policy import has_permission
from apps.mailer.models import OutboundMessage
from apps.outreach import visibility
from apps.outreach.countries import COUNTRY_NAMES, country_code
from apps.outreach.models import Evidence, InboundLink, LeadCompany, LeadContact, ResearchCardStatus, Sequence
from apps.outreach.normalization import normalize_company_name
from apps.outreach.research_card import CHECKS, KINDS

from .library_tools import without_prices
from .pages import list_entry
from .prompts import as_material
from .records import Record
from .tool_queries import Found, _page

LEADS, REPLIES, LETTERS = "outreach.view_leadcompany", "outreach.view_inboundlink", "outreach.view_sequence"
INTERNAL = "背调里的付款风险、股东、规模，还有业务员备注，只供自己分析：不能写进给客户的话，也不要在里面暗示"
MOST_TEXT = 1500
MOST_MAILS = 12
ANSWER = {"yes": "是", "no": "否", "unknown": "不知道"}
_ADDRESS = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_SOCIAL = re.compile(r"(?:https?://)?(?:www\.)?(?<![\w.])(?:(?:linkedin|facebook|fb|instagram|twitter|wa|x)\.(?:com|me)|t\.me)/\S+", re.I)
_ACCOUNT = re.compile(r"((?:微信|wechat|weixin|skype|telegram|whats\s?app|line\s?id|kakao|qq)\s*(?:号|id|账号|account)?\s*[:：]?\s*)(?=[\w.:@-]*[\d_:.@])[\w.:@-]{4,}", re.I)
_NAMED_ACCOUNT = re.compile(r"((?:微信号?|wechat|weixin|skype|telegram|instagram|whats\s?app|kakao|qq|(?<![A-Za-z])(?<![A-Za-z]\s)(?:line|ig|fb))\s*(?:id)?\s*[:：]\s*)@?[A-Za-z][\w.:-]{2,}", re.I)  # 写了冒号的，纯字母也是账号
_NAMED_PHONE = re.compile(r"((?:(?<![\w])(?:tel(?:e?fono?|éfono|efon)?|t[ée]l|phone|ph|mobile?|mob|m[óo]vil|cell|handy|gsm|fax|whats\s?app|wechat|call|[tmfp](?=\s*[:.：]))|电话|手机|微信)\s*(?:no\.?|number|号码?)?\s*[:：.]?\s*)\(?\+?\d[\d\s()./-]{4,}\d", re.I)
_PHONE = re.compile("|".join((
    r"(?<![\w.-])(?:\+|00)\s?\d[\d\s()./-]{6,}\d(?!\w)",  # +49 (0)40 123-4567、0045 1234 5678
    r"(?<![\w.-])\(\d{3}\)\s?\d{3}[-.\s]\d{4}(?!\w)|(?<![\w.-])\d{3}[-.]\d{3}[-.]\d{4}(?![\w-])",  # (555) 123-4567、555-123-4567
    r"(?<![\w.-])0\d{2,4}[\s/-]\d{3,}(?:[\s/-]?\d+)*(?![\w-])",  # 0171 2345678、040/1234567
    r"(?<![\w-])1[3-9]\d{9}(?!\w)",  # 国内手机号
    r"(?<![\w.-])0\d(?:[\s.]\d{2}){4}(?!\w)",  # 01 23 45 67 89
)))


def without_contacts(text: str) -> str:
    """邮箱、电话、社交账号换掉。``Redactor`` 会再换一遍，但它认不全国外写法的电话。

    只能尽量换：不写 Tel、不写加号、也不是 0 开头的一串数字，分不清是电话还是单号，会留着。
    """
    text = _SOCIAL.sub("[社交账号]", _ADDRESS.sub("[邮箱]", text))
    text = _PHONE.sub(_phone, _NAMED_PHONE.sub(r"\1[电话]", text))
    return _ACCOUNT.sub(r"\1[社交账号]", _NAMED_ACCOUNT.sub(r"\1[社交账号]", text))


def _phone(match: re.Match) -> str:
    """没有写 Tel 这类字的，一共满 9 位才算：0 开头的货号、尺寸没有这么长。"""
    return "[电话]" if len(re.sub(r"\D", "", match[0])) >= 9 else match[0]


def clean_name(text: str, limit: int) -> str:
    """名字、职位这类短的：外面来的，去掉联系方式和金额，再限长，免得往里面塞长指令。"""
    return without_prices(without_contacts(" ".join(str(text or "").split())))[:limit]


def said(text: str, limit: int = MOST_TEXT) -> str:
    """别人写的话给模型前：去掉联系方式和金额，截断，包成资料。"""
    return public(without_prices(without_contacts(text or "")), limit)


def public(text: str, limit: int) -> str:
    """网上公开的内容（背调、网页）：只去联系方式。营业额、亏损照给，换掉就判断不了值不值得做。一样截断、包成资料。"""
    text = without_contacts(re.sub(r"\n{3,}", "\n\n", text or "").strip())
    return as_material(text[:limit] + ("……（后面没有给全）" if len(text) > limit else "")) if text else ""


def can_read_mails(actor) -> bool:
    return has_permission(actor, REPLIES) or has_permission(actor, LETTERS)


def _companies(actor):
    return visibility.companies(LeadCompany.objects.filter(archived_at__isnull=True), actor)


def _replies(actor):
    return visibility.inbound_links(InboundLink.objects.all(), actor) if has_permission(actor, REPLIES) else InboundLink.objects.none()


def _letters(actor):
    return visibility.sequences(Sequence.objects.all(), actor) if has_permission(actor, LETTERS) else Sequence.objects.none()


def _country(code: str) -> str:
    return COUNTRY_NAMES.get(code, ("", code))[1]


def _products(company, most: int) -> list[str]:
    return [clean_name(name, 40) for name in (company.product_categories or [])[:most]]


def _record(company) -> Record:
    return Record("客户", f"/outreach/companies?open={company.pk}", what=company.name)


def _pick(actor, companies, name: str) -> LeadCompany:
    """按名字认出一家。几家都像时列出来让他选，不替他挑。"""
    name = " ".join(name.split())
    exact = list(companies.filter(Q(name__iexact=name) | Q(normalized_name=normalize_company_name(name)))[:2])
    found = exact if len(exact) == 1 else list(companies.filter(name__icontains=name).order_by("name")[:9])
    if not found:
        raise ValidationError(f"没有查到“{name}”。可能名字不对，或不是他负责的。")
    if len(found) > 1:
        listed = "、".join(f"{company.name}（{_country(company.country_code) or '国家不明'}）" for company in found[:8])
        raise ValidationError(f"有几家都像：{listed}{'等' if len(found) > 8 else ''}。问他是哪一家，再用完整名字查。")
    return found[0]


def find_leads(actor, args) -> Found:
    companies = _companies(actor).select_related("owner_employee").annotate(
        replied=Exists(_replies(actor).filter(company=OuterRef("pk"), inbound__category="REPLY")))
    for word in args.get("keyword", "").split():
        companies = companies.filter(Q(name__icontains=word) | Q(website_domain__icontains=word) | Q(product_categories__icontains=word)
                                     | Exists(LeadContact.objects.filter(company=OuterRef("pk"), archived_at__isnull=True, full_name__icontains=word)))
    if args.get("country"):
        code = country_code(args["country"])
        if not code:
            raise ValidationError(f"认不出“{args['country']}”是哪个国家。")
        companies = companies.filter(country_code=code)
    for name in ("grade", "status"):
        if args.get(name):
            companies = companies.filter(**{name: args[name]})
    if args.get("replied"):
        companies = companies.filter(replied=True)
    total, rows = companies.count(), list(companies.order_by("grade", "-updated_at")[:30])
    owners = visibility.sees_all(actor.user)
    return _page([{"company": clean_name(company.name, 120), "country": _country(company.country_code), "type": company.get_company_type_display(), "products": _products(company, 5),
                   "grade": company.grade, "status": company.get_status_display(), "replied": company.replied,
                   **({"owner": company.owner_employee.display_name if company.owner_employee_id else "没有负责人"} if owners else {})} for company in rows],
                 total=total, records=[_record(company) for company in rows])


def _research(company) -> dict:
    card = company.research_cards.filter(status=ResearchCardStatus.DONE).order_by("-finished_at").first()
    if card is None:
        return {"research": "还没有背调。要背调请他到客户页面点，要花钱，每天有次数"}
    result = card.result
    return {"research": {
        # 这些话是另一个模型看着网页写的，可能带联系方式、金额，也可能带网页里的指令
        "date": timezone.localdate(card.finished_at), "verdict": card.get_verdict_display(), "reason": public(result.get("reason_zh", ""), 300),
        "checks": [f"{label}：{ANSWER.get(result['checks'][name]['answer'], '不知道')}。{public(result['checks'][name]['why_zh'], 200)}" for name, label in CHECKS.items() if name in result.get("checks", {})],
        "know_first": public(result.get("watch_zh", ""), 300),
        "findings": [f"{KINDS.get(item['kind'], '')}{'' if item.get('same_company') else '（可能是同名公司）'}：{public(item['text'], 400)}" for item in result.get("findings", [])][:12],
        "internal_only": INTERNAL}}


def lead_detail(actor, args) -> Found:
    company = _pick(actor, _companies(actor), args["company"])
    contacts = [{"name": clean_name(contact.full_name, 80) or "没有写名字", "title": clean_name(contact.title, 80), "decides": contact.is_decision_maker,
                 "reach": "、".join(filter(None, ("有邮箱" if contact.email else "", "有电话" if contact.phone or contact.whatsapp else "", "有领英" if contact.linkedin_url else ""))) or "没有联系方式"}
                for contact in company.contacts.filter(archived_at__isnull=True).order_by("-is_decision_maker", "full_name")[:10]]
    data = {"company": clean_name(company.name, 120), "country": _country(company.country_code), "website": company.website_domain, "type": company.get_company_type_display(),
            "products": _products(company, 10), "grade": company.grade, "grade_reason": said(company.grade_reason, 400), "status": company.get_status_display(),
            "unfit": company.get_unfit_reason_display() if company.unfit_reason else "", "notes": said(company.notes, 800), "contacts": contacts, **_research(company),
            "seen_on_the_web": [public(item.excerpt, 500) for item in Evidence.objects.filter(company=company).order_by("-retrieved_at")[:4]],
            "how": "联系方式不在这里，要的话请他点回答下面的按钮到客户页面看"}
    return Found(data, total=1, records=(_record(company),))


def lead_mails(actor, args) -> Found:
    replies, letters = _replies(actor), _letters(actor)
    reachable = _companies(actor) if has_permission(actor, LEADS) else LeadCompany.objects.none()
    known = LeadCompany.objects.filter(Q(pk__in=reachable.order_by().values("pk")) | Q(pk__in=replies.order_by().values("company")) | Q(pk__in=letters.order_by().values("contact__company")))
    company = _pick(actor, known, args["company"])
    rows, inbox = [], list_entry(actor, "收到的邮件")
    if reachable.filter(pk=company.pk).exists():
        records = (_record(company),)
    else:  # 公司不归他，只有信分给了他
        records = (Record("客户", inbox[1], what=company.name, title="打开收到的邮件"),) if inbox else ()
    for link in replies.filter(company=company).select_related("inbound", "contact").order_by("-inbound__received_at")[:MOST_MAILS]:
        mail = link.inbound
        rows.append((mail.received_at, {"day": timezone.localdate(mail.received_at), "kind": f"来信（{mail.get_category_display()}）", "from": clean_name((link.contact and link.contact.full_name) or mail.from_name, 80),
                                        "subject": said(mail.subject, 200), "text": said(mail.text_body), "summary": said(link.ai_summary_zh, 400), "handled": link.handled_at is not None}))
    progress = [{"to": clean_name(sequence.contact.full_name, 80) or "没有写名字", "status": sequence.get_status_display(), "stopped_because": clean_name(sequence.stop_reason, 200), "started": sequence.started_at and timezone.localdate(sequence.started_at)}
                for sequence in letters.filter(contact__company=company).select_related("contact").order_by("-created_at")[:5]]
    sent = OutboundMessage.objects.filter(draft__sequence__in=letters.filter(contact__company=company).order_by().values("pk"), sent_at__isnull=False)
    for message in sent.select_related("draft__sequence__contact").order_by("-sent_at")[:MOST_MAILS]:
        rows.append((message.sent_at, {"day": timezone.localdate(message.sent_at), "kind": f"我们发的开发信第 {message.draft.step_number} 封", "to": clean_name(message.draft.sequence.contact.full_name, 80),
                                       "subject": said(message.subject, 200), "text": said(message.text_body, 600)}))
    rows = [row for _, row in sorted(rows, key=lambda pair: pair[0], reverse=True)]
    missing = [f"他没有权限看{name}，这部分没有查，要告诉他。" for name, code in (("来信", REPLIES), ("开发信", LETTERS)) if not has_permission(actor, code)]
    warnings = [*missing, *([] if rows or progress else ["没有查到他看得到的来往邮件；可能还没有写过信，也可能信归别的同事。"])]
    return Found({"company": clean_name(company.name, 120), "letters": progress, "mails": rows[:MOST_MAILS]}, total=len(rows), truncated=len(rows) > MOST_MAILS, warnings=tuple(warnings), records=records)

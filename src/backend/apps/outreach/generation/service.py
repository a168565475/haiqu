"""研究摘要（可缓存 30 天）+ 填空 + 程序检查。每家公司最多 2 次模型调用。"""
import logging
from dataclasses import dataclass, field
from datetime import timedelta

from django.conf import settings
from django.utils import timezone

from apps.ai_gateway.llm.base import LLMClient, LLMError, LLMRequest
from apps.ai_gateway.kb.base import KnowledgeBaseError
from apps.ai_gateway.registry import get_kb_client, get_llm_client

from ..models import CompanyResearch, LeadCompany, LeadContact, NeedStatus
from .. import site_reading
from . import evidence as evidence_mod
from . import prompts
from .checks import CheckedFill, check_fill, first_name

logger = logging.getLogger(__name__)
RESEARCH_TTL = timedelta(days=30)
KB_PAGE_CHARS = 6000


class GenerationError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


@dataclass
class GenerationResult:
    company: LeadCompany
    contact: LeadContact | None
    research: CompanyResearch
    research_reused: bool
    evidence: list[evidence_mod.EvidenceItem]
    fill: CheckedFill
    values: dict[str, str]  # 8 个空的最终值（系统 + AI）
    notes_zh: str = ""
    model_calls: int = 0
    warnings: list[str] = field(default_factory=list)
    kb_refs: list[dict] = field(default_factory=list)


def letter_kb() -> tuple[str, list[dict], list[str]]:
    """写开发信时给模型看的知识库页面（OUTREACH_KB_LETTER_PAGES）。返回 (正文, 引用, 提醒)。"""
    return kb_pages(list(getattr(settings, "OUTREACH_KB_LETTER_PAGES", [])))


LETTER_METHOD = "MAIL-01"


def letter_method() -> tuple[str, list[dict]]:
    """写开发信参考的销售方法：MAIL-01 的判断规则和常见错误。方法库读不到不影响写信。"""
    from apps.outreach.assistant import library
    try:
        text = library.method_sections(LETTER_METHOD, ("判断规则", "常见错误"))
        title = library.method(LETTER_METHOD)["title"]
    except (library.LibraryError, KeyError, OSError):
        return "", []
    return text, [{"id": LETTER_METHOD, "title": f"{LETTER_METHOD} {title}"}]


def kb_pages(titles: list[str]) -> tuple[str, list[dict], list[str]]:
    """按标题取知识库页面。返回 (正文, 引用, 提醒)；知识库读不了只提醒、不报错。"""
    if not titles:
        return "", [], []
    try:
        by_title = {item.title: item for item in get_kb_client().list_items([])}
    except (KnowledgeBaseError, OSError) as exc:
        return "", [], [f"知识库读不了，这次没参考知识库：{exc}"]
    chosen = [by_title[title] for title in titles if title in by_title]
    text = "\n\n".join(f"[{item.title}]\n{item.content[:KB_PAGE_CHARS]}" for item in chosen)
    refs = [{"id": item.id, "title": item.title, "updated_at": item.updated_at.date().isoformat()} for item in chosen]
    return text, refs, []


def _call(llm: LLMClient, *, task, system, user, schema, version, max_tokens):
    try:
        return llm.complete_json(LLMRequest(task=task, system=system, user=user, schema=schema,
                                            prompt_version=version, max_tokens=max_tokens))
    except LLMError as exc:
        raise GenerationError(exc.code, f"AI 调用失败：{exc}") from exc


def research_company(company: LeadCompany, *, llm: LLMClient | None = None, force: bool = False,
                     items: list | None = None) -> tuple[CompanyResearch, bool]:
    """有未过期、证据没变的研究就复用，否则调一次模型。返回 (研究, 是否复用)。"""
    items = evidence_mod.collect(company) if items is None else items
    print_ = evidence_mod.fingerprint(items)
    now = timezone.now()
    if not force:
        cached = (CompanyResearch.objects.filter(company=company, expires_at__gt=now, prompt_version=prompts.RESEARCH_VERSION)
                  .order_by("-created_at").first())
        if cached and cached.summary.get("fingerprint") == print_:
            return cached, True
    llm = llm or get_llm_client()
    response = _call(llm, task="outreach.research", system=prompts.RESEARCH_SYSTEM,
                     user=prompts.research_user(company.name, company.country_code, evidence_mod.as_prompt(items)),
                     schema=prompts.RESEARCH_SCHEMA, version=prompts.RESEARCH_VERSION, max_tokens=3000)
    refs = {item.ref for item in items}
    data = response.data
    summary = {
        "summary_zh": str(data.get("summary_zh", ""))[:1000],
        "business_type": data.get("business_type", "UNKNOWN"),
        "products": [p for p in data.get("products", []) if p.get("name")][:8],
        "buyer_needs": [n for n in data.get("buyer_needs", []) if n.get("need")][:5],
        "brand": data.get("brand") or {"value": "", "evidence_ids": []},
        "notes_zh": str(data.get("notes_zh", ""))[:1000],
        "fingerprint": print_,
        "evidence_refs": {item.ref: {"source": item.source, "url": item.url, "evidence_pk": item.evidence_pk} for item in items},
    }
    for entry in summary["products"] + summary["buyer_needs"] + [summary["brand"]]:
        entry["evidence_ids"] = [ref for ref in entry.get("evidence_ids", []) if ref in refs]
    research = CompanyResearch.objects.create(
        company=company, summary=summary, need_status=NeedStatus.INFERRED,
        evidence_ids=[item.evidence_pk for item in items if item.evidence_pk],
        model_name=response.model[:100], prompt_version=prompts.RESEARCH_VERSION, expires_at=now + RESEARCH_TTL,
    )
    return research, False


def prepare_letter_values(contact: LeadContact, *, sender_name: str, sender_company: str | None = None,
                          llm: LLMClient | None = None, force_research: bool = False, fetcher=None) -> GenerationResult:
    """给一个联系人准备 8 个空的值（还不渲染成信，T5 做）。"""
    company = contact.company
    try:
        site_reading.deepen(company, fetcher=fetcher)
    except Exception:  # noqa: BLE001 - 补读官网只是锦上添花，出错照常生成
        logger.warning("补读官网出错：%s", company.pk, exc_info=True)
    items = evidence_mod.collect(company)
    llm = llm or get_llm_client()
    research, reused = research_company(company, llm=llm, force=force_research, items=items)
    kb_text, kb_refs, kb_warnings = letter_kb()
    method_text, method_refs = letter_method()
    kb_refs = kb_refs + method_refs
    response = _call(llm, task="outreach.fill", system=prompts.FILL_SYSTEM,
                     user=prompts.fill_user(company.name, research.summary, evidence_mod.as_prompt(items), kb_text, method_text),
                     schema=prompts.FILL_SCHEMA, version=prompts.FILL_VERSION, max_tokens=2000)
    checked = check_fill(response.data, items, company_name=company.name)
    warnings = list(kb_warnings)
    sender_name = (sender_name or "").strip()
    if not sender_name or not sender_name.isascii():
        warnings.append("发件人名字为空或不是英文，落款会不好看；请在发件地址里填英文显示名。")
    if not items:
        warnings.append("这家公司还没有任何资料，AI 只能写询问版。")
    values = {
        "contact_name": first_name(contact.full_name),
        "company_name": company.name,
        "sender_name": sender_name,
        "sender_company": sender_company or settings.OUTREACH_SENDER_COMPANY,
        **checked.values,
    }
    return GenerationResult(
        company=company, contact=contact, research=research, research_reused=reused, evidence=items, fill=checked,
        values=values, notes_zh=str(response.data.get("notes_zh", ""))[:1000],
        model_calls=1 if reused else 2, warnings=warnings, kb_refs=kb_refs,
    )

"""多语言开发信（M7-T3，D24）：模板信 AI 翻译（人审定后才用）、按国家选语言、把 AI 填的空翻成客户语言。"""
import re

from apps.ai_gateway.llm.base import LLMClient, LLMError, LLMRequest

from .. import templates as template_rules
from ..models import LeadContact, TemplateLetter, TemplateSet
from .checks import LIMITS, banned_reasons

# 支持的语言：代码 → (英文名, 写信时的称呼要求)
LANGUAGES = {
    "de": ("German", "formal 'Sie'"),
    "fr": ("French", "formal 'vous'"),
    "es": ("Spanish", "formal 'usted'"),
    "it": ("Italian", "formal 'Lei'"),
    "pt": ("Portuguese", "formal 'o senhor / a senhora' style, or neutral 'você' for Brazil"),
    "nl": ("Dutch", "polite 'u'"),
    "pl": ("Polish", "formal 'Pan/Pani'"),
    "ru": ("Russian", "formal 'Вы'"),
    "ja": ("Japanese", "polite business Japanese (です・ます)"),
}
# 国家 → 语言。没列的国家（北欧、比利时、瑞士法语区等）用英文。
COUNTRY_LANGUAGE = {
    "DE": "de", "AT": "de", "CH": "de", "LI": "de",
    "FR": "fr", "LU": "fr", "MC": "fr",
    "ES": "es", "MX": "es", "AR": "es", "CL": "es", "CO": "es", "PE": "es", "UY": "es",
    "IT": "it", "SM": "it",
    "PT": "pt", "BR": "pt",
    "NL": "nl",
    "PL": "pl",
    "RU": "ru", "BY": "ru", "KZ": "ru",
    "JP": "ja",
}
AI_FIELDS = ("product_category", "buyer_need", "custom_paragraph")
# 填空译文的额外检查（banned_reasons 只认英文）：货币符号，和各语言的价格 / 折扣 / 认证 / 保证 / 交期说法。
FOREIGN_BANNED = re.compile(
    r"[$€£¥₽]|\b(preis|prix|precio|prezzo|preço|prijs|cen[aey]|цен|価格|値段|rabatt|remise|descuento|sconto|desconto|korting|"
    r"rabat|скидк|割引|zertifi|certifi|certyfik|сертифик|認証|garanti|garanzi|gwarancj|гарант|保証|lieferzeit|délai|"
    r"plazo de entrega|tempi di consegna|prazo de entrega|levertijd|termin dostawy|срок поставки|納期|billig|günstig|"
    r"pas cher|barato|economico|goedkoop|tani|дешев|格安|beste[nrs]?|meilleur|mejor|migliore|melhor|najlepsz|лучш|最高)",
    re.IGNORECASE,
)
TRANSLATE_TASK = "outreach.translate_letter"
VALUES_TASK = "outreach.localize_values"
PROMPT_VERSION = "localize-1"


class LocalizeError(Exception):
    pass


def wanted_language(contact: LeadContact) -> str:
    code = (contact.language_code or "").split("-")[0].lower()
    if code:
        return code
    return COUNTRY_LANGUAGE.get((contact.company.country_code or "").upper(), template_rules.REQUIRED_LANGUAGE)


def pick_language(template_set: TemplateSet, contact: LeadContact) -> str:
    wanted = wanted_language(contact)
    available = {letter.language_code for letter in template_set.letters.all()}
    return wanted if wanted in available else template_rules.REQUIRED_LANGUAGE


# ── 模板信翻译 ──

LETTER_SYSTEM = """You translate B2B cold emails written by an outdoor furniture manufacturer (Hitree, China) for European and other overseas buyers.
Translate into {language}, using {register}. Write like a native-speaking export salesperson: natural, concise, polite, not literal.
Rules:
- Keep every placeholder exactly as written, e.g. {{{{contact_name}}}}, {{{{product_category}}}}: same spelling, same double braces, same count. Do not translate placeholder names. Keep {{{{custom_paragraph}}}} alone on its own line.
- Placeholders will be filled with short phrases in {language}; build the sentence so a noun phrase fits where {{{{product_category}}}} and {{{{buyer_need}}}} stand.
- The greeting line may end up without a name (e.g. "Hallo," instead of "Hallo Anna,"), so write it so it also reads well when {{{{contact_name}}}} is empty.
- Keep line breaks and paragraph order. Do not add claims, prices, delivery times, certifications or links that are not in the original.
- Keep the signature lines ({{{{sender_name}}}}, {{{{sender_company}}}}) unchanged.
- emphasis: for each emphasised sentence of the original, give the corresponding sentence of YOUR translation, copied character for character from your body."""

LETTER_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["subject", "body", "emphasis"],
    "properties": {"subject": {"type": "string"}, "body": {"type": "string"},
                   "emphasis": {"type": "array", "items": {"type": "string"}}},
}


def translate_letter(letter: TemplateLetter, language: str, llm: LLMClient) -> dict:
    """把一封英文模板信翻成 language。返回 subject / body / emphasis（重点句对不上原文的去掉）；空对不上就报错。"""
    if language not in LANGUAGES:
        raise LocalizeError(f"暂不支持 {language}。")
    name, register = LANGUAGES[language]
    emphasis = "\n".join(f"- {item}" for item in letter.emphasis) or "(none)"
    try:
        response = llm.complete_json(LLMRequest(
            task=TRANSLATE_TASK, system=LETTER_SYSTEM.format(language=name, register=register),
            user=f"SUBJECT:\n{letter.subject}\n\nBODY:\n{letter.body}\n\nEMPHASISED SENTENCES:\n{emphasis}",
            schema=LETTER_SCHEMA, prompt_version=PROMPT_VERSION, max_tokens=3000,
        ))
    except LLMError as exc:
        raise LocalizeError(f"AI 翻译失败：{exc}") from exc
    subject, body = str(response.data.get("subject", "")).strip(), str(response.data.get("body", "")).strip("\n")
    original = sorted(template_rules.placeholders_in(letter.subject + letter.body))
    if sorted(template_rules.placeholders_in(subject + body)) != original:
        raise LocalizeError("AI 翻译把空（{{…}}）弄丢或改了，请再试一次。")
    flat = template_rules._flat(body)  # noqa: SLF001 - 与审定检查同一口径
    kept = [str(item).strip() for item in response.data.get("emphasis", []) if str(item).strip() and str(item).strip() in flat]
    return {"subject": subject[:250], "body": body, "emphasis": kept[:template_rules.MAX_EMPHASIS]}


# ── AI 填的空翻成客户语言 ──

VALUES_SYSTEM = """You localise short phrases that will be inserted into a {language} B2B cold email from an outdoor furniture manufacturer.
For each field, give the {language} text that fits grammatically into the sentence shown (the sentence uses {{{{field}}}} where it goes).
Keep the meaning; do not add facts, prices, delivery times, guarantees, certifications, superlatives, links or contact details.
product_category and buyer_need: short noun phrases that sit in the middle of a sentence, so capitalise only what the language requires there (German nouns yes; French, Spanish, Italian etc. lowercase). custom_paragraph: one natural paragraph. Return an empty string for an empty input."""

VALUES_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": list(AI_FIELDS),
    "properties": {name: {"type": "string"} for name in AI_FIELDS},
}


def _context(letters, name: str) -> str:
    for letter in letters:
        for line in (letter.subject + "\n" + letter.body).split("\n"):
            if f"{{{{{name}}}}}" in line.replace(" ", ""):
                return line.strip()
    return ""


def localize_values(values: dict, language: str, template_set: TemplateSet, llm: LLMClient) -> dict:
    """values 里 AI 填的空（英文）翻成 language；系统填的空不动。没有称呼时称呼留空（非英文模板不用 there）。"""
    if language == template_rules.REQUIRED_LANGUAGE:
        return dict(values)
    letters = list(template_set.letters.filter(language_code=language))
    localized = dict(values)
    if values.get("contact_name") == "there":
        localized["contact_name"] = ""
    todo = {name: values.get(name, "") for name in AI_FIELDS if values.get(name)}
    if not todo:
        return localized
    lines = [f"{name}: {text}\n  sentence: {_context(letters, name) or '(standalone paragraph)'}" for name, text in todo.items()]
    name, _ = LANGUAGES.get(language, (language, ""))
    try:
        response = llm.complete_json(LLMRequest(
            task=VALUES_TASK, system=VALUES_SYSTEM.format(language=name), user="\n".join(lines),
            schema=VALUES_SCHEMA, prompt_version=PROMPT_VERSION, max_tokens=1500,
        ))
    except LLMError as exc:
        raise LocalizeError(f"AI 没把填空译成{name}：{exc}") from exc
    for field_name in todo:
        text = re.sub(r"\s+", " ", str(response.data.get(field_name, ""))).strip() if field_name != "custom_paragraph" \
            else str(response.data.get(field_name, "")).strip()
        if not text:
            raise LocalizeError(f"AI 没给出 {field_name} 的{name}。")
        if len(text) > LIMITS[field_name] * 1.6 or "{{" in text or banned_reasons(text) or FOREIGN_BANNED.search(text):
            raise LocalizeError(f"{field_name} 的{name}译文没通过检查。")
        localized[field_name] = text
    return localized

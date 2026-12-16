"""渲染（T5）：审定模板 + 填空值 → 每封信的标题和正文（客户语言）+ 中文对照。

原文一字不改，只替换 {{空}}。定制段落为空时，连同它所在的那一行一起去掉。
"""
import hashlib
import re
from dataclasses import dataclass

from apps.ai_gateway.llm.base import LLMClient, LLMError, LLMRequest

from .. import templates as template_rules
from ..models import TemplateLetter, TemplateSet
from . import prompts


PARAGRAPH_LINE_RE = re.compile(r"\{\{\s*(" + "|".join(template_rules.PARAGRAPH_PLACEHOLDERS) + r")\s*\}\}")


class RenderError(Exception):
    pass


@dataclass(frozen=True)
class RenderedLetter:
    step_number: int
    day_offset: int
    variant: str
    subject: str
    body: str
    subject_zh: str
    body_zh: str
    emphasis: tuple[str, ...] = ()  # 重点句（填好空后的样子，一定在正文里）


def available_languages(template_set: TemplateSet) -> list[str]:
    return sorted({letter.language_code for letter in template_set.letters.all()})


def pick_language(template_set: TemplateSet, wanted: str) -> str:
    wanted = (wanted or "").split("-")[0].lower()
    return wanted if wanted in available_languages(template_set) else template_rules.REQUIRED_LANGUAGE


def fill_text(text: str, values: dict[str, str]) -> str:
    def replace(match):
        return values.get(match.group(1), match.group(0))

    if values.get("contact_name") == "":
        text = re.sub(r"[ \t]*\{\{\s*contact_name\s*\}\}", "", text or "")  # 没有称呼（非英文信）：「Hallo {{contact_name}},」→「Hallo,」
    lines = []
    for line in (text or "").split("\n"):
        paragraph = PARAGRAPH_LINE_RE.fullmatch(line.strip())
        if paragraph and not values.get(paragraph.group(1)):
            continue  # 定制段落、差评段落为空：整行去掉
        lines.append(template_rules.PLACEHOLDER_RE.sub(replace, line))
    rendered = "\n".join(lines)
    rendered = re.sub(r"\n{3,}", "\n\n", rendered)  # 去掉空段落留下的多余空行
    return re.sub(r"[ \t]+\n", "\n", rendered).strip("\n")


def _capitalize(subject: str) -> str:
    """标题以填空开头时（如「{{product_category}} for …」）首字母大写。"""
    return subject[:1].upper() + subject[1:] if subject[:1].islower() else subject


def _source_hash(letter: TemplateLetter) -> str:
    return hashlib.sha256(f"{letter.subject}\x1f{letter.body}".encode()).hexdigest()[:32]


def ensure_chinese(letter: TemplateLetter, llm: LLMClient | None) -> None:
    """模板信的中文对照：缓存在模板信上，原文没变就不再翻译。翻译失败不影响发信，只是审核时没有对照。"""
    if letter.language_code.startswith("zh") or llm is None or letter.zh_source_hash == _source_hash(letter):
        return
    try:
        response = llm.complete_json(LLMRequest(
            task="outreach.translate_template", system=prompts.TRANSLATE_SYSTEM,
            user=f"SUBJECT:\n{letter.subject}\n\nBODY:\n{letter.body}", schema=prompts.TRANSLATE_SCHEMA,
            prompt_version=prompts.TRANSLATE_VERSION, max_tokens=3000,
        ))
    except LLMError:
        return
    subject_zh, body_zh = str(response.data.get("subject_zh", "")), str(response.data.get("body_zh", ""))
    original = sorted(template_rules.placeholders_in(letter.subject + letter.body))
    if sorted(template_rules.placeholders_in(subject_zh + body_zh)) != original:
        return  # 翻译把空弄丢或改了，不用
    letter.subject_zh, letter.body_zh, letter.zh_source_hash = subject_zh[:250], body_zh, _source_hash(letter)
    letter.save(update_fields=["subject_zh", "body_zh", "zh_source_hash", "updated_at"])


def render_sequence(template_set: TemplateSet, *, language: str, variant: str, values: dict[str, str],
                    values_zh: dict[str, str] | None = None, llm: LLMClient | None = None) -> list[RenderedLetter]:
    letters = {(l.step_number, l.variant): l for l in template_set.letters.filter(language_code=language)}
    zh_values = {**values, **{k: v for k, v in (values_zh or {}).items() if v}}
    rendered = []
    for index, day in enumerate(template_set.day_offsets, start=1):
        letter = letters.get((index, variant)) or letters.get((index, "STANDARD"))
        if letter is None:
            raise RenderError(f"模板缺少第 {index} 封（{language}）。")
        used = set(template_rules.placeholders_in(letter.subject + letter.body))
        if letter.variant == "STANDARD" and used & template_rules.EVIDENCE_PLACEHOLDERS and not all(values.get(n) for n in used & template_rules.EVIDENCE_PLACEHOLDERS):
            raise RenderError(f"第 {index} 封需要对方品类和需求，但没有可用的值；模板缺少询问版。")
        ensure_chinese(letter, llm)
        subject, body = _capitalize(fill_text(letter.subject, values)), fill_text(letter.body, values)
        leftover = template_rules.placeholders_in(subject + body)
        if leftover or "{{" in subject + body:
            raise RenderError(f"第 {index} 封还有没填的空：{', '.join(leftover) or '{{'}。")
        rendered.append(RenderedLetter(
            step_number=index, day_offset=day, variant=letter.variant, subject=subject, body=body,
            subject_zh=fill_text(letter.subject_zh, zh_values) if letter.subject_zh else "",
            body_zh=fill_text(letter.body_zh, zh_values) if letter.body_zh else "",
            emphasis=tuple(s for s in (fill_text(e, values) for e in template_rules.clean_emphasis(letter.emphasis))
                           if s and s in " ".join(body.split())),
        ))
    return rendered

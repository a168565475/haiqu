"""开发信模板规则（D3）：原文固定，只能留下面这些空，写成 {{名字}}。

谁来填：
- 系统（照资料原样填，不经过 AI）：contact_name、company_name、sender_name（发件地址的显示名）、sender_company
- AI（每个值都要指向证据，程序再检查）：brand、product_category、buyer_need、custom_paragraph、review_paragraph

「询问版」（找不到对方在卖什么时用）不能出现 product_category、buyer_need。
"""
import re
from dataclasses import asdict, dataclass

PLACEHOLDER_RE = re.compile(r"\{\{\s*([A-Za-z0-9_]+)\s*\}\}")
LEGACY_BRACKET_RE = re.compile(r"\[[^\[\]\n]{1,60}\]")
LANGUAGE_RE = re.compile(r"^[a-z]{2}(-[A-Z]{2})?$")


@dataclass(frozen=True)
class Placeholder:
    name: str
    label: str
    filled_by: str  # ai / system
    example: str
    evidence_required: bool = False


PLACEHOLDERS = [
    Placeholder("contact_name", "对方称呼（联系人的名，没有就用 there）", "system", "Anna"),
    Placeholder("company_name", "对方公司名", "system", "Acme Garden GmbH"),
    Placeholder("brand", "对方品牌", "ai", "Acme Living"),
    Placeholder("product_category", "对方在卖的品类（必须有证据）", "ai", "aluminium garden lounge sets", True),
    Placeholder("buyer_need", "对方的需求或卖点方向（必须有证据）", "ai", "weather-resistant furniture for small balconies", True),
    Placeholder("custom_paragraph", "定制段落（可选，整段，只能放正文）", "ai", "I noticed your new balcony collection…"),
    Placeholder("review_paragraph", "差评段落（可选，整段，只能放正文；按对方产品差评写）", "ai",
                "I noticed a few reviews of your Trek chair mention the armrest joints working loose after a season."),
    Placeholder("sender_name", "发件人名字（发件地址的显示名）", "system", "Lily Chen"),
    Placeholder("sender_company", "我方公司名", "system", "Zhejiang Hitree Leisure Products Co., Ltd."),
]
PLACEHOLDER_NAMES = {item.name for item in PLACEHOLDERS}
# 整段的空：只能放正文、只能出现一次、单独一行；没有值时整行去掉
PARAGRAPH_PLACEHOLDERS = {"custom_paragraph": "定制段落", "review_paragraph": "差评段落"}
EVIDENCE_PLACEHOLDERS = {item.name for item in PLACEHOLDERS if item.evidence_required}
REQUIRED_LANGUAGE = "en"
MAX_STEPS = 5


def placeholders_in(text: str) -> list[str]:
    return PLACEHOLDER_RE.findall(text or "")


@dataclass(frozen=True)
class Issue:
    level: str  # error / warning
    message: str
    step_number: int | None = None
    language_code: str = ""
    variant: str = ""

    def as_dict(self):
        return asdict(self)


def check_day_offsets(day_offsets) -> list[str]:
    if not isinstance(day_offsets, list) or not 1 <= len(day_offsets) <= MAX_STEPS:
        return [f"发送间隔要填 1 到 {MAX_STEPS} 个天数。"]
    if not all(isinstance(day, int) and not isinstance(day, bool) for day in day_offsets):
        return ["发送间隔必须都是整数天。"]
    if day_offsets[0] != 0:
        return ["第 1 封必须是第 0 天。"]
    if any(later <= earlier for earlier, later in zip(day_offsets, day_offsets[1:])):
        return ["后一封的天数必须大于前一封。"]
    if day_offsets[-1] > 180:
        return ["最后一封不能晚于第 180 天。"]
    return []


MAX_EMPHASIS = 6  # 客户原文第 2 封有 6 句


def clean_emphasis(emphasis) -> list[str]:
    seen, result = set(), []
    for item in emphasis or []:
        text = " ".join(str(item).split())
        if text and text not in seen:
            seen.add(text)
            result.append(text)
    return result


def _flat(text: str) -> str:
    return " ".join((text or "").split())


def check_letter(*, subject: str, body: str, variant: str, emphasis=None) -> list[str]:
    """单封信的错误（error）。"""
    errors = []
    if not (subject or "").strip():
        errors.append("标题不能为空。")
    if not (body or "").strip():
        errors.append("正文不能为空。")
    used = placeholders_in(subject) + placeholders_in(body)
    unknown = sorted({name for name in used if name not in PLACEHOLDER_NAMES})
    if unknown:
        errors.append(f"不认识的空：{', '.join('{{' + n + '}}' for n in unknown)}。只能用：{', '.join(sorted(PLACEHOLDER_NAMES))}。")
    for name, label in PARAGRAPH_PLACEHOLDERS.items():
        if name in placeholders_in(subject):
            errors.append(f"{label} {{{{{name}}}}} 只能放在正文里。")
        if placeholders_in(body).count(name) > 1:
            errors.append(f"{label} {{{{{name}}}}} 只能出现一次。")
    if variant == "EXPLORATORY":
        bad = sorted(set(used) & EVIDENCE_PLACEHOLDERS)
        if bad:
            errors.append(f"询问版不能用需要证据的空：{', '.join('{{' + n + '}}' for n in bad)}。")
    emphasis = clean_emphasis(emphasis)
    if len(emphasis) > MAX_EMPHASIS:
        errors.append(f"重点句最多 {MAX_EMPHASIS} 句。")
    for sentence in emphasis:
        if len(sentence) > 300:
            errors.append(f"重点句太长（最多 300 个字符）：{sentence[:30]}…")
        elif sentence not in _flat(body):
            errors.append(f"重点句在正文里找不到（要一字不差）：{sentence[:60]}")
        elif set(placeholders_in(sentence)) & set(PARAGRAPH_PLACEHOLDERS):
            errors.append("重点句不能包含整段的空（定制段落、差评段落）。")
    stray = re.sub(PLACEHOLDER_RE, "", f"{subject}\n{body}")
    if "{{" in stray or "}}" in stray:
        errors.append("有没写完整的空（花括号不成对），格式是 {{名字}}。")
    return errors


def letter_warnings(*, subject: str, body: str) -> list[str]:
    warnings = []
    if LEGACY_BRACKET_RE.search(f"{subject}\n{body}"):
        warnings.append("有 [方括号] 内容，像旧格式的空；如果要填空请改成 {{名字}}，否则会原样发出去。")
    if "sender_name" not in placeholders_in(body):
        warnings.append("正文没有落款 {{sender_name}}。")
    return warnings


def check_template_set(template_set, letters=None) -> list[Issue]:
    """整套模板的问题。有 error 不能审定。"""
    letters = list(letters if letters is not None else template_set.letters.all())
    issues = [Issue("error", message) for message in check_day_offsets(template_set.day_offsets)]
    steps = len(template_set.day_offsets) if isinstance(template_set.day_offsets, list) else 0

    by_key = {}
    for letter in letters:
        key = (letter.step_number, letter.language_code, letter.variant)
        by_key[key] = letter
        where = {"step_number": letter.step_number, "language_code": letter.language_code, "variant": letter.variant}
        if steps and letter.step_number > steps:
            issues.append(Issue("error", f"第 {letter.step_number} 封超出了发送间隔里的封数（{steps} 封）。", **where))
        if not LANGUAGE_RE.match(letter.language_code):
            issues.append(Issue("error", f"语言代码 {letter.language_code!r} 不对，用 en、de、fr 这样的两位小写。", **where))
        for message in check_letter(subject=letter.subject, body=letter.body, variant=letter.variant, emphasis=letter.emphasis):
            issues.append(Issue("error", message, **where))
        for message in letter_warnings(subject=letter.subject, body=letter.body):
            issues.append(Issue("warning", message, **where))

    languages = sorted({letter.language_code for letter in letters} | {REQUIRED_LANGUAGE})
    for language in languages:
        for step in range(1, steps + 1):
            standard = by_key.get((step, language, "STANDARD"))
            if standard is None:
                issues.append(Issue("error", "缺少标准版。", step, language, "STANDARD"))
                continue
            needs_evidence = set(placeholders_in(standard.subject) + placeholders_in(standard.body)) & EVIDENCE_PLACEHOLDERS
            if needs_evidence and (step, language, "EXPLORATORY") not in by_key:
                issues.append(Issue("error", "标准版用了需要证据的空，必须再写一封询问版（找不到证据时发它）。", step, language, "EXPLORATORY"))
    return issues


def has_errors(issues) -> bool:
    return any(issue.level == "error" for issue in issues)

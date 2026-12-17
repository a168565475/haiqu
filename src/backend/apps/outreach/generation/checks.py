"""程序检查（T4）：AI 填的值必须有证据、读得通、不含禁用说法；不过关就换询问版或去掉定制段落。"""
import re
from dataclasses import dataclass, field

from .evidence import EvidenceItem

LIMITS = {"brand": 60, "product_category": 80, "buyer_need": 120, "custom_paragraph": 600, "review_paragraph": 400}
LABELS = {"brand": "对方品牌", "product_category": "对方在卖的品类", "buyer_need": "对方的需求", "custom_paragraph": "定制段落",
          "review_paragraph": "差评段落"}
PARAGRAPHS = ("custom_paragraph", "review_paragraph")  # 整段的空：可以多行，被拦下要提醒审核人
REVIEW_EVIDENCE = "[Customer reviews, web research]"  # 网上背调里差评那几条证据的开头（见 online_research.Finding.excerpt）
STOPWORDS = {
    "and", "the", "for", "with", "from", "that", "this", "your", "their", "into", "other", "products", "product",
    "range", "items", "outdoor", "furniture", "garden", "sets", "home", "living", "style", "high", "quality",
}
# 禁用说法：价格与折扣、交期承诺、保证、认证、夸大用语、联系方式。
BANNED_PATTERNS = [
    (r"[$€£¥]\s?\d|\b\d+(\.\d+)?\s?(usd|eur|gbp|rmb|dollars?|euros?)\b", "提到了金额"),
    (r"\b(price|prices|pricing|discount|cheap|cheapest|lowest cost|% off|free shipping)\b", "提到了价格或折扣"),
    (r"\b(deliver(y|ed)?|ship(ping|ped)?|lead time|turnaround)\b[^.]{0,40}\b\d+\s?(days?|weeks?)\b", "承诺了交期"),
    (r"\b(within|in)\s+\d+\s?(days?|weeks?)\b", "承诺了时间"),
    (r"\b(short|shorter|fast|faster|quick|quicker|rapid|express)\s+(lead[- ]?times?|delivery|deliveries|shipping|turnaround)\b", "承诺了交期"),
    (r"\b(guarantee[sd]?|warrant(y|ies|ed))\b", "做了保证"),
    (r"\b(iso\s?\d{3,5}|bsci|fsc|sgs|reach|rohs|en\s?\d{3,5}|ce mark|certified|certificate|certification)\b", "提到了认证或标准"),
    (r"\b(best(?!\s+(regards|wishes))|leading|no\.?\s?1|number one|world'?s|unbeatable|top[- ]rated|#1)\b", "用了夸大说法"),
    (r"https?://|www\.|\b[\w.+-]+@[\w-]+\.\w+|\+?\d[\d\s-]{7,}\d", "带了链接、邮箱或电话"),
]
COMPILED = [(re.compile(pattern, re.IGNORECASE), reason) for pattern, reason in BANNED_PATTERNS]


@dataclass
class CheckedFill:
    values: dict[str, str]
    values_zh: dict[str, str]  # 品类、需求、定制段落的中文（审核用，不发出去）
    evidence: dict[str, list[str]]  # 每个空引用的证据编号
    variant: str  # STANDARD / EXPLORATORY
    issues: list[str] = field(default_factory=list)  # 中文，给审核人看
    needs_attention: bool = False  # 有被拦下的内容，审核时要特别看


def banned_reasons(text: str) -> list[str]:
    return sorted({reason for pattern, reason in COMPILED if pattern.search(text or "")})


def content_words(text: str) -> set[str]:
    words = re.findall(r"[a-zà-ÿ]+", (text or "").lower())
    stems = set()
    for word in words:
        if len(word) < 4 or word in STOPWORDS:
            continue
        stems.add(word[:-1] if word.endswith("s") and len(word) > 4 else word)
    return stems


def grounded(value: str, refs: list[str], evidence: dict[str, EvidenceItem]) -> bool:
    """值里至少有一个实词出现在它引用的证据里（简单的防编造检查，不追求语义）。"""
    cited = " ".join(evidence[ref].text for ref in refs if ref in evidence).lower()
    if not cited:
        return False
    words = content_words(value)
    if not words:
        return False
    return any(word in cited for word in words)


def _clean(value: str) -> str:
    return re.sub(r"\s+", " ", (value or "").replace("{", "").replace("}", "")).strip()


def check_fill(raw: dict, evidence_items: list[EvidenceItem], *, company_name: str) -> CheckedFill:
    evidence = {item.ref: item for item in evidence_items}
    values, refs, issues = {}, {}, []
    needs_attention = False
    for name in ("brand", "product_category", "buyer_need", *PARAGRAPHS):
        entry = raw.get(name) or {}
        label = f"「{LABELS[name]}」"
        value = _clean(entry.get("value", ""))
        cited = [ref for ref in entry.get("evidence_ids", []) if ref in evidence]
        unknown = [ref for ref in entry.get("evidence_ids", []) if ref not in evidence]
        if unknown and value:
            issues.append(f"{label}引用了不存在的证据 {', '.join(unknown)}，已忽略这些引用。")
        if len(value) > LIMITS[name]:
            issues.append(f"{label}太长（{len(value)} 字符），已去掉。")
            needs_attention = needs_attention or name in PARAGRAPHS
            value = ""
        reasons = banned_reasons(value)
        if value and reasons:
            issues.append(f"{label}被拦下（{'、'.join(reasons)}）：{value}")
            needs_attention = True
            value = ""
        if value and name != "brand" and not cited:
            issues.append(f"{label}没有引用证据，已去掉：{value}")
            needs_attention = needs_attention or name in PARAGRAPHS
            value = ""
        if value and name == "review_paragraph" and not any(evidence[ref].text.startswith(REVIEW_EVIDENCE) for ref in cited):
            issues.append(f"{label}引用的不是差评证据，已去掉：{value}")
            needs_attention = True
            value = ""
        if value and name in ("product_category", "buyer_need") and not grounded(value, cited, evidence):
            issues.append(f"{label}在引用的证据里找不到依据，已去掉：{value}")
            value = ""
        if value and "\n" in (entry.get("value") or "") and name not in PARAGRAPHS:
            value = value.splitlines()[0]
        values[name], refs[name] = value, cited if value else []

    if not values["brand"]:
        values["brand"] = company_name
        issues.append("没有可靠的品牌名，用公司名代替。")
    elif values["brand"].lower() not in " ".join(item.text for item in evidence_items).lower() + " " + company_name.lower():
        issues.append(f"品牌「{values['brand']}」在证据里找不到原文，用公司名代替。")
        values["brand"], refs["brand"] = company_name, []

    values_zh = {name: (_clean(raw.get(f"{name}_zh", "")) if values[name] else "")
                 for name in ("product_category", "buyer_need", *PARAGRAPHS)}
    variant = "STANDARD"
    if not values["product_category"] or not values["buyer_need"]:
        variant = "EXPLORATORY"
        issues.append("对方在卖什么或需求没有足够证据，用询问版。")
        values["product_category"], values["buyer_need"] = "", ""
        values_zh["product_category"], values_zh["buyer_need"] = "", ""
        refs["product_category"], refs["buyer_need"] = [], []
    return CheckedFill(values=values, values_zh=values_zh, evidence=refs, variant=variant, issues=issues, needs_attention=needs_attention)


def first_name(full_name: str) -> str:
    parts = [part for part in re.split(r"\s+", (full_name or "").strip()) if part]
    if not parts:
        return "there"
    titles = {"mr", "mrs", "ms", "miss", "dr", "herr", "frau", "mme", "m", "sig", "sra", "sr"}
    while len(parts) > 1 and parts[0].lower().rstrip(".") in titles:
        parts.pop(0)
    name = parts[0]
    return name if re.fullmatch(r"[^\W\d_](?:[^\W\d_]|['’-])*", name) else "there"

"""收集一家公司的证据，编号 E1、E2…，给模型看，也给程序核对。"""
import hashlib
from dataclasses import dataclass

from ..models import Evidence, LeadCompany

MAX_ITEMS = 30
MAX_EXCERPT = 1500


@dataclass(frozen=True)
class EvidenceItem:
    ref: str  # E1、E2…
    source: str  # 官网 / 人工 / 公司资料 …
    text: str
    url: str = ""
    evidence_pk: str = ""  # 来自 Evidence 表时的主键


def collect(company: LeadCompany) -> list[EvidenceItem]:
    items: list[tuple[str, str, str, str]] = []
    if company.website_url:
        items.append(("公司资料", f"Company website: {company.website_url}", company.website_url, ""))
    if company.product_categories:
        items.append(("公司资料", "Product categories recorded by our sales team: " + ", ".join(map(str, company.product_categories)), "", ""))
    if company.notes.strip():
        items.append(("业务员备注", company.notes.strip(), "", ""))
    for row in Evidence.objects.filter(company=company).order_by("-retrieved_at")[:MAX_ITEMS]:
        items.append((row.get_source_type_display(), row.excerpt.strip(), row.url, str(row.pk)))
    return [
        EvidenceItem(ref=f"E{index}", source=source, text=text[:MAX_EXCERPT], url=url, evidence_pk=pk)
        for index, (source, text, url, pk) in enumerate(items, start=1) if text
    ]


def fingerprint(items: list[EvidenceItem]) -> str:
    digest = hashlib.sha256()
    for item in items:
        digest.update(f"{item.source}\x1f{item.url}\x1f{item.text}\x1e".encode("utf-8"))
    return digest.hexdigest()[:32]


def as_prompt(items: list[EvidenceItem]) -> str:
    lines = []
    for item in items:
        header = f"[{item.ref}] ({item.source}{', ' + item.url if item.url else ''})"
        lines.append(f"{header}\n{item.text}")
    return "\n\n".join(lines)

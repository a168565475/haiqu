"""旧 CRM（SQLite）数据导入。

旧系统的同一家公司常被重复录入、分给多个业务员（例如同一邮箱出现 14 次）。
导入时按「官网域名 → 规范化公司名」合并为一家公司，联系人按「邮箱 → 姓名」在公司内合并。
每条旧记录的原始值都保留在 legacy_source_data 里，可追溯、可重复导入。
"""
import json
import re
import sqlite3
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path

from django.db import transaction
from django.utils import timezone

from .models import EmailStatus, LeadCompany, LeadContact, LeadGrade, LeadStatus
from .normalization import normalize_company_name, normalize_domain, normalize_email

SOURCE = "legacy_crm"

COUNTRY_PREFIXES = {
    "US": ["美国", "us", "usa", "united states", "纽约", "西雅图"],
    "DE": ["德国", "de", "germany", "deutschland", "汉堡", "杜塞尔多夫"],
    "GB": ["英国", "gb", "uk", "united kingdom", "伦敦"],
    "JP": ["日本", "jp", "japan", "大阪"],
    "CN": ["中国", "cn", "china", "宁波", "杭州", "上海", "常州", "合肥", "深圳", "广州", "义乌", "金华"],
    "HK": ["香港", "九龙", "hk", "hong kong"],
    "AU": ["澳大利亚", "au", "australia"],
    "IT": ["意大利", "it", "italy"],
    "FR": ["法国", "fr", "france"],
    "NL": ["荷兰", "nl", "netherlands"],
    "DK": ["丹麦", "dk", "denmark"],
    "SE": ["瑞典", "se", "sweden"],
    "KR": ["韩国", "kr", "korea", "south korea"],
    "NZ": ["新西兰", "nz", "new zealand"],
    "PL": ["波兰", "pl", "poland"],
    "IE": ["爱尔兰", "ie", "ireland"],
    "AR": ["阿根廷", "ar", "argentina"],
    "CA": ["加拿大", "ca", "canada"],
    "ES": ["西班牙", "es", "spain"],
    "BR": ["巴西", "br", "brazil"],
    "RU": ["俄罗斯", "ru", "russia"],
    "BE": ["比利时", "be", "belgium"],
    "CH": ["瑞士", "ch", "switzerland"],
    "AT": ["奥地利", "at", "austria"],
    "NO": ["挪威", "no", "norway"],
    "FI": ["芬兰", "fi", "finland"],
    "MX": ["墨西哥", "mx", "mexico"],
    "SG": ["新加坡", "sg", "singapore"],
    "MY": ["马来西亚", "my", "malaysia"],
}
_COUNTRY_LOOKUP = {alias: code for code, aliases in COUNTRY_PREFIXES.items() for alias in aliases}


def country_code_from(raw: str) -> str:
    """只认可明确的单一国家；「美国/中国」这类多国说法和城市英文名留空，原文保留在旧数据里。"""
    text = (raw or "").strip()
    if not text or "/" in text:
        return ""
    head = re.split(r"[·（(，,]", text, maxsplit=1)[0].strip().lower()
    if head in _COUNTRY_LOOKUP:
        return _COUNTRY_LOOKUP[head]
    for alias, code in _COUNTRY_LOOKUP.items():
        if len(alias) > 1 and not alias.isascii() and head.startswith(alias):
            return code
    return ""


def _clean(value) -> str:
    return "" if value is None else str(value).strip()


def _cut(value: str, limit: int) -> str:
    return value[:limit]


def read_prospects(path: Path) -> list[dict]:
    """只读打开旧库，不改原文件。"""
    conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    try:
        rows = conn.execute(
            "SELECT p.*, u.name AS owner_name FROM prospects p "
            "LEFT JOIN users u ON u.id = p.owner_user_id ORDER BY p.id"
        ).fetchall()
    finally:
        conn.close()
    return [dict(row) for row in rows]


def legacy_record(row: dict) -> dict:
    """单条旧记录中需要保留的原文（排除空值）。"""
    keep = [
        "id", "owner_name", "company", "website", "country", "contact", "title", "email", "phone", "linkedin",
        "whatsapp", "note", "source", "source_channel", "development_batch", "profile_type", "industry", "size",
        "timezone", "email_status", "is_deleted", "created_at",
    ]
    record = {key: row.get(key) for key in keep if _clean(row.get(key)) not in ("", "0") or key == "id"}
    raw_import = _clean(row.get("import_data"))
    if raw_import:
        try:
            record["import_data"] = json.loads(raw_import)
        except ValueError:
            record["import_data"] = raw_import
    return record


@dataclass
class ImportStats:
    prospects: int = 0
    companies_created: int = 0
    companies_updated: int = 0
    contacts_created: int = 0
    contacts_updated: int = 0
    prospects_without_contact: int = 0
    invalid_emails: int = 0
    unmapped_countries: Counter = field(default_factory=Counter)

    def lines(self) -> list[str]:
        return [
            f"旧记录 {self.prospects} 条",
            f"公司：新建 {self.companies_created}，更新 {self.companies_updated}",
            f"联系人：新建 {self.contacts_created}，更新 {self.contacts_updated}",
            f"无姓名也无有效邮箱、只记入公司的旧记录 {self.prospects_without_contact} 条",
            f"邮箱栏不是有效邮箱（原文已保留） {self.invalid_emails} 条",
            f"未能识别国家的写法 {len(self.unmapped_countries)} 种，共 {sum(self.unmapped_countries.values())} 条",
        ]


def company_key(row: dict) -> tuple[str, str]:
    domain = normalize_domain(_clean(row.get("website")))
    if domain:
        return ("domain", domain)
    return ("name", normalize_company_name(_clean(row.get("company"))) or f"prospect-{row['id']}")


def _pick_country(rows: list[dict], stats: ImportStats) -> str:
    codes = Counter()
    for row in rows:
        raw = _clean(row.get("country"))
        code = country_code_from(raw)
        if code:
            codes[code] += 1
        elif raw:
            stats.unmapped_countries[raw] += 1
    return codes.most_common(1)[0][0] if codes else ""


def _pick_grade(rows: list[dict]) -> str:
    types = {_clean(row.get("profile_type")).upper() for row in rows}
    for grade in (LeadGrade.A, LeadGrade.B):
        if grade.value in types:
            return grade.value
    return ""


def _find_company(kind: str, key: str, external_id: str):
    active = LeadCompany.objects.filter(archived_at__isnull=True)
    if kind == "domain":
        found = active.filter(website_domain=key).first()
        if found:
            return found
    found = LeadCompany.objects.filter(source_system=SOURCE, external_id=external_id).first()
    if found:
        return found
    if kind == "name":
        return active.filter(normalized_name=key, website_domain="").first()
    return None


def _merge_legacy(existing: dict, records: list[dict]) -> dict:
    merged = dict(existing or {})
    by_id = {record["id"]: record for record in merged.get("records", [])}
    for record in records:
        by_id[record["id"]] = record
    merged["records"] = [by_id[key] for key in sorted(by_id)]
    merged["prospect_ids"] = sorted(by_id)
    merged["owners"] = sorted({r["owner_name"] for r in merged["records"] if r.get("owner_name")})
    return merged


def _import_company(rows: list[dict], kind: str, key: str, stats: ImportStats) -> LeadCompany:
    first = rows[0]
    external_id = f"prospect:{first['id']}"
    records = [legacy_record(row) for row in rows]
    all_deleted = all(int(row.get("is_deleted") or 0) for row in rows)
    names = Counter(_clean(r.get("company")) for r in rows if _clean(r.get("company")))
    name = names.most_common(1)[0][0] if names else (key if kind == "domain" else f"旧CRM记录 {first['id']}")

    company = _find_company(kind, key, external_id)
    created = company is None
    if created:
        company = LeadCompany(source_system=SOURCE, external_id=external_id, status=LeadStatus.NEW)
        company.name = _cut(name, 250)
        company.website_url = _cut(_clean(first.get("website")), 500) if kind == "domain" else ""
        company.country_code = _pick_country(rows, stats)
        grade = _pick_grade(rows)
        if grade:
            company.grade = grade
            company.grade_reason = "旧系统人工分级"
    else:
        # 只补空字段，不覆盖新系统里已经人工修改过的内容。
        if not company.country_code:
            company.country_code = _pick_country(rows, stats)
        if not company.grade:
            grade = _pick_grade(rows)
            if grade:
                company.grade, company.grade_reason = grade, "旧系统人工分级"
    if created and all_deleted:
        company.archived_at = timezone.now()
        company.archive_reason = "旧系统中已删除"
    company.legacy_source_data = _merge_legacy(company.legacy_source_data, records)
    company.save()
    if created:
        stats.companies_created += 1
    else:
        stats.companies_updated += 1
    return company


def _contact_key(row: dict) -> tuple[str, str] | None:
    email = normalize_email(_clean(row.get("email")))
    if email:
        return ("email", email)
    name = _clean(row.get("contact"))
    if name:
        return ("name", name.lower())
    return None


def _import_contacts(company: LeadCompany, rows: list[dict], stats: ImportStats) -> None:
    groups: dict[tuple, list[dict]] = defaultdict(list)
    for row in rows:
        raw_email = _clean(row.get("email"))
        if raw_email and not normalize_email(raw_email):
            stats.invalid_emails += 1
        key = _contact_key(row)
        if key is None:
            stats.prospects_without_contact += 1
            continue
        groups[key].append(row)

    for (kind, value), group in groups.items():
        first = group[0]
        external_id = f"prospect:{first['id']}"
        contact = LeadContact.objects.filter(source_system=SOURCE, external_id=external_id).first()
        if contact is None:
            existing = LeadContact.objects.filter(company=company, archived_at__isnull=True)
            if kind == "email":
                contact = existing.filter(email_normalized=value).first()
            else:
                contact = existing.filter(email_normalized="", full_name__iexact=_clean(first.get("contact"))).first()
        created = contact is None
        if created:
            contact = LeadContact(company=company, source_system=SOURCE, external_id=external_id)

        def fill(attr, raw_key, limit):
            if not getattr(contact, attr):
                value_found = next((_clean(r.get(raw_key)) for r in group if _clean(r.get(raw_key))), "")
                setattr(contact, attr, _cut(value_found, limit))

        if kind == "email" and not contact.email:
            contact.email = value
        fill("full_name", "contact", 150)
        fill("title", "title", 150)
        fill("phone", "phone", 80)
        fill("whatsapp", "whatsapp", 80)
        fill("linkedin_url", "linkedin", 500)
        fill("timezone_name", "timezone", 64)
        if any(_clean(r.get("email_status")) == "bounced" for r in group):
            contact.email_status = EmailStatus.INVALID
        if created and company.archived_at:
            contact.archived_at = company.archived_at
            contact.archive_reason = company.archive_reason
        contact.legacy_source_data = _merge_legacy(contact.legacy_source_data, [{"id": r["id"], "owner_name": r.get("owner_name")} for r in group])
        contact.save()
        if created:
            stats.contacts_created += 1
        else:
            stats.contacts_updated += 1


class DryRunRollback(Exception):
    pass


def import_companies_and_contacts(path: Path, *, dry_run: bool = False) -> ImportStats:
    rows = read_prospects(path)
    stats = ImportStats(prospects=len(rows))
    groups: dict[tuple, list[dict]] = defaultdict(list)
    for row in rows:
        groups[company_key(row)].append(row)
    try:
        with transaction.atomic():
            for (kind, key), group in groups.items():
                company = _import_company(group, kind, key, stats)
                _import_contacts(company, group, stats)
            if dry_run:
                raise DryRunRollback
    except DryRunRollback:
        pass
    return stats

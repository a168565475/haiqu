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

from datetime import datetime
from datetime import timezone as dt_timezone

from django.db import transaction
from django.utils import timezone

from apps.mailer.models import OutboundMessage, OutboundStatus, Suppression, SuppressionReason
from apps.organizations.models import Employee

from .models import (
    OPEN_SEQUENCE_STATUSES, EmailStatus, LeadCompany, LeadContact, LeadGrade, LeadStatus, Sequence, SequenceStatus,
)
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


# ---------------------------------------------------------------- 退订、已发送、旧系统进行中的序列

OPEN_QUEUE_STATUSES = ("pending", "draft")


def parse_legacy_time(value):
    """旧库时间为无时区的字符串，按 UTC 处理（旧系统服务端用 UTC 记录）。"""
    text = _clean(value)
    if not text:
        return None
    parsed = datetime.fromisoformat(text.replace("T", " "))
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=dt_timezone.utc)


def _query(path: Path, sql: str) -> list[dict]:
    conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    try:
        return [dict(row) for row in conn.execute(sql).fetchall()]
    finally:
        conn.close()


@dataclass
class SendHistoryStats:
    suppressions_created: int = 0
    suppressions_existing: int = 0
    suppressions_invalid: int = 0
    sent_created: int = 0
    sent_existing: int = 0
    sent_recipients: int = 0
    legacy_sequences_created: int = 0
    legacy_sequences_existing: int = 0
    legacy_sequences_closed: int = 0
    legacy_sequences_conflict: list = field(default_factory=list)
    legacy_sequences_no_company: list = field(default_factory=list)
    contacts_created_for_sequences: int = 0
    legacy_sequences_invalid_email: int = 0
    companies_with_first_sender: int = 0
    owners_assigned: int = 0
    owner_kept: int = 0
    first_senders: Counter = field(default_factory=Counter)
    unmapped_senders: set = field(default_factory=set)

    def lines(self) -> list[str]:
        return [
            f"禁止发送名单：新增 {self.suppressions_created}，已存在或旧表重复 {self.suppressions_existing}，旧表中不是邮箱（如退信通知标题）{self.suppressions_invalid}",
            f"已发送记录：新增 {self.sent_created}，已存在 {self.sent_existing}（收件邮箱 {self.sent_recipients} 个）",
            f"旧系统进行中的序列：新建 {self.legacy_sequences_created}，已存在 {self.legacy_sequences_existing}，"
            f"旧系统已结束而关闭 {self.legacy_sequences_closed}",
            f"  为此补建联系人 {self.contacts_created_for_sequences}；收件栏不是有效邮箱、跳过 {self.legacy_sequences_invalid_email}",
            f"  新系统已有进行中序列、未覆盖 {len(self.legacy_sequences_conflict)}：{', '.join(self.legacy_sequences_conflict[:10])}",
            f"  找不到所属公司、未建序列 {len(self.legacy_sequences_no_company)}：{', '.join(self.legacy_sequences_no_company[:10])}",
            f"负责人（谁先发信归谁）：有发信记录的公司 {self.companies_with_first_sender}，"
            f"本次分配 {self.owners_assigned}，已有负责人保持不变 {self.owner_kept}",
            "  首位发信人：" + "，".join(f"{name} {n}" for name, n in self.first_senders.most_common()),
            f"  对应表里没有的旧业务员：{'、'.join(sorted(self.unmapped_senders)) or '无'}",
        ]


def _import_suppressions(path: Path, stats: SendHistoryStats) -> None:
    for row in _query(path, "SELECT id, email_normalized, reason, source FROM email_suppressions ORDER BY id"):
        email = normalize_email(_clean(row["email_normalized"]))
        if not email:
            stats.suppressions_invalid += 1
            continue
        if Suppression.objects.filter(email=email).exists():
            stats.suppressions_existing += 1
            continue
        reason = SuppressionReason.HARD_BOUNCE if _clean(row["source"]) == "bounce" else SuppressionReason.LEGACY
        Suppression.objects.create(
            email=email, reason=reason, detail=_cut(f"旧系统：{_clean(row['reason'])}", 500),
            source_system=SOURCE, external_id=f"suppression:{row['id']}",
        )
        stats.suppressions_created += 1


def _import_sent(path: Path, stats: SendHistoryStats) -> None:
    senders = {r["key"]: _clean(r["smtp_user"]) for r in _query(path, "SELECT key, smtp_user FROM email_accounts")}
    rows = _query(
        path,
        "SELECT id, to_email, subject, body, scheduled_at, sent_at, message_id, sender_key "
        "FROM email_queue WHERE status = 'sent' ORDER BY id",
    )
    stats.sent_recipients = len({normalize_email(_clean(r["to_email"])) for r in rows})
    existing = set(
        OutboundMessage.objects.filter(source_system=SOURCE).values_list("external_id", flat=True)
    )
    new = []
    for row in rows:
        external_id = f"queue:{row['id']}"
        if external_id in existing:
            stats.sent_existing += 1
            continue
        new.append(OutboundMessage(
            idempotency_key=f"{SOURCE}:{external_id}",
            message_id=_cut(_clean(row["message_id"]), 300),
            from_address=senders.get(_clean(row["sender_key"]), "") or _clean(row["sender_key"]),
            to_address=normalize_email(_clean(row["to_email"])) or _clean(row["to_email"]).lower(),
            subject=_cut(_clean(row["subject"]), 250),
            text_body=_clean(row["body"]),
            status=OutboundStatus.SENT,
            scheduled_at=parse_legacy_time(row["scheduled_at"]),
            sent_at=parse_legacy_time(row["sent_at"]),
            source_system=SOURCE,
            external_id=external_id,
        ))
    OutboundMessage.objects.bulk_create(new, batch_size=500)
    stats.sent_created += len(new)


def _company_for_prospect(prospect_id) -> LeadCompany | None:
    if prospect_id is None:
        return None
    return LeadCompany.objects.filter(legacy_source_data__prospect_ids__contains=[int(prospect_id)]).first()


def _contact_for(email: str, prospect_ids: list, stats: SendHistoryStats) -> LeadContact | None:
    contacts = LeadContact.objects.filter(email_normalized=email).select_related("company")
    for prospect_id in prospect_ids:
        for contact in contacts:
            if int(prospect_id) in contact.company.legacy_source_data.get("prospect_ids", []):
                return contact
    if contacts:
        return contacts[0]
    company = next((c for c in (_company_for_prospect(pid) for pid in prospect_ids) if c), None)
    if company is None:
        return None
    contact = LeadContact.objects.create(
        company=company, email=email, source_system=SOURCE, external_id=f"queue-recipient:{email}",
        archived_at=company.archived_at, archive_reason=company.archive_reason,
    )
    stats.contacts_created_for_sequences += 1
    return contact


def _import_legacy_sequences(path: Path, stats: SendHistoryStats) -> None:
    rows = _query(
        path,
        "SELECT to_email, prospect_id, created_at FROM email_queue WHERE status IN ('pending', 'draft') "
        "UNION ALL SELECT to_email, prospect_id, created_at FROM sequences WHERE status = 'pending'",
    )
    sent_first = {}
    for row in _query(path, "SELECT to_email, MIN(sent_at) AS first_sent FROM email_queue WHERE status = 'sent' GROUP BY lower(trim(to_email))"):
        sent_first[normalize_email(_clean(row["to_email"]))] = parse_legacy_time(row["first_sent"])

    open_by_email: dict[str, list] = defaultdict(list)
    invalid: set[str] = set()
    for row in rows:
        email = normalize_email(_clean(row["to_email"]))
        if email:
            open_by_email[email].append(row["prospect_id"])
        else:
            invalid.add(_clean(row["to_email"]))

    stats.legacy_sequences_invalid_email = len(invalid)
    for email, prospect_ids in sorted(open_by_email.items()):
        external_id = f"open:{email}"
        previous = Sequence.objects.filter(source_system=SOURCE, external_id=external_id).first()
        if previous and previous.status == SequenceStatus.LEGACY_ACTIVE:
            stats.legacy_sequences_existing += 1
            continue
        if Sequence.objects.filter(to_email=email, status__in=OPEN_SEQUENCE_STATUSES).exists():
            stats.legacy_sequences_conflict.append(email)
            continue
        contact = _contact_for(email, [pid for pid in prospect_ids if pid is not None], stats)
        if contact is None:
            stats.legacy_sequences_no_company.append(email)
            continue
        sequence = previous or Sequence(source_system=SOURCE, external_id=external_id)
        sequence.contact, sequence.to_email = contact, email
        sequence.status = SequenceStatus.LEGACY_ACTIVE
        sequence.stop_reason = "旧系统中仍有待发邮件，新系统不得对其发信"
        sequence.started_at = sent_first.get(email)
        sequence.save()
        LeadCompany.objects.filter(pk=contact.company_id, status=LeadStatus.NEW).update(status=LeadStatus.IN_SEQUENCE)
        stats.legacy_sequences_created += 1

    # 新副本里已不再进行中的旧序列：关闭，释放该邮箱。
    stale = Sequence.objects.filter(source_system=SOURCE, status=SequenceStatus.LEGACY_ACTIVE).exclude(
        to_email__in=list(open_by_email)
    )
    stats.legacy_sequences_closed = stale.update(status=SequenceStatus.STOPPED, stop_reason="旧系统中该序列已结束")


def load_owner_map(path: Path | None) -> dict[str, Employee]:
    """旧业务员名 → ERP 员工。文件为 JSON：{"Jason": "员工编号", ...}。"""
    if path is None:
        return {}
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    employees = {e.employee_code: e for e in Employee.objects.filter(employee_code__in=list(raw.values()))}
    missing = sorted({code for code in raw.values() if code not in employees})
    if missing:
        raise ValueError(f"对应表中的员工编号在 ERP 中不存在：{'、'.join(missing)}")
    return {name.strip().lower(): employees[code] for name, code in raw.items()}


def _assign_first_senders(path: Path, stats: SendHistoryStats, owner_map: dict[str, Employee]) -> None:
    """负责人规则：旧系统中谁最先给这家公司发出开发信，公司就归谁。没发过信的公司不分配。"""
    company_by_prospect = {}
    for company in LeadCompany.objects.filter(source_system=SOURCE).only("id", "legacy_source_data"):
        for prospect_id in company.legacy_source_data.get("prospect_ids", []):
            company_by_prospect[prospect_id] = company.id
    first: dict = {}
    rows = _query(
        path,
        "SELECT q.prospect_id, q.sent_at, u.name AS owner_name FROM email_queue q "
        "LEFT JOIN users u ON u.id = q.owner_user_id WHERE q.status = 'sent' ORDER BY q.sent_at, q.id",
    )
    for row in rows:
        company_id = company_by_prospect.get(row["prospect_id"])
        if company_id and company_id not in first and _clean(row["owner_name"]):
            first[company_id] = (_clean(row["owner_name"]), _clean(row["sent_at"]))
    stats.companies_with_first_sender = len(first)
    for company in LeadCompany.objects.filter(id__in=list(first)):
        name, sent_at = first[company.id]
        stats.first_senders[name] += 1
        company.legacy_source_data = {**company.legacy_source_data, "first_sender": {"name": name, "sent_at": sent_at}}
        fields = ["legacy_source_data", "updated_at"]
        employee = owner_map.get(name.lower())
        if owner_map and employee is None:
            stats.unmapped_senders.add(name)
        if employee is not None:
            if company.owner_employee_id is None:
                company.owner_employee = employee
                fields.append("owner_employee")
                stats.owners_assigned += 1
            elif company.owner_employee_id != employee.id:
                stats.owner_kept += 1
        company.save(update_fields=fields)
        if company.owner_employee_id:
            Sequence.objects.filter(
                contact__company=company, source_system=SOURCE, owner_employee__isnull=True,
            ).update(owner_employee_id=company.owner_employee_id)


class DryRunRollback(Exception):
    pass


def run_import(
    path: Path, *, dry_run: bool = False, include_history: bool = True, owner_map: dict | None = None,
) -> tuple[ImportStats, SendHistoryStats]:
    """完整导入：公司与联系人 → 禁止发送名单 → 已发送记录 → 旧系统进行中的序列。全部在一个事务里。"""
    rows = read_prospects(path)
    stats = ImportStats(prospects=len(rows))
    history = SendHistoryStats()
    groups: dict[tuple, list[dict]] = defaultdict(list)
    for row in rows:
        groups[company_key(row)].append(row)
    try:
        with transaction.atomic():
            for (kind, key), group in groups.items():
                company = _import_company(group, kind, key, stats)
                _import_contacts(company, group, stats)
            if include_history:
                _import_suppressions(path, history)
                _import_sent(path, history)
                _import_legacy_sequences(path, history)
                _assign_first_senders(path, history, owner_map or {})
            if dry_run:
                raise DryRunRollback
    except DryRunRollback:
        pass
    return stats, history


def import_companies_and_contacts(path: Path, *, dry_run: bool = False) -> ImportStats:
    return run_import(path, dry_run=dry_run, include_history=False)[0]

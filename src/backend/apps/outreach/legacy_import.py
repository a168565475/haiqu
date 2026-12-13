"""从旧 CRM（SQLite）导入拦截名单（D14）。

新系统不沿用旧 CRM 的客户数据，只取两类邮箱写入禁止发送名单：
1. 旧系统的退信/停发名单；
2. 旧系统发过开发信的收件邮箱，避免新系统再对同一人重复开发。
旧库只读打开，可重复执行。
"""
import sqlite3
from dataclasses import dataclass, field
from pathlib import Path

from django.db import transaction

from apps.mailer.models import Suppression, SuppressionReason

from .normalization import normalize_email

SOURCE = "legacy_crm"


def _query(path: Path, sql: str) -> list[dict]:
    conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    try:
        return [dict(row) for row in conn.execute(sql).fetchall()]
    finally:
        conn.close()


@dataclass
class BlocklistStats:
    bounced_rows: int = 0
    contacted_rows: int = 0
    created: int = 0
    existing: int = 0
    invalid: list = field(default_factory=list)

    def lines(self) -> list[str]:
        return [
            f"旧系统退信/停发名单 {self.bounced_rows} 行；旧系统已发信 {self.contacted_rows} 封",
            f"禁止发送名单：新增 {self.created}，已存在 {self.existing}",
            f"不是有效邮箱、跳过 {len(self.invalid)}：{'；'.join(self.invalid[:5])}",
        ]


def _collect(path: Path, stats: BlocklistStats) -> dict[str, tuple[str, str]]:
    """邮箱 → (原因, 说明)。退信优先于「已发过信」。"""
    found: dict[str, tuple[str, str]] = {}
    contacted = _query(
        path,
        "SELECT to_email AS email, COUNT(*) AS n, MAX(sent_at) AS last_sent FROM email_queue "
        "WHERE status = 'sent' GROUP BY lower(trim(to_email))",
    )
    stats.contacted_rows = sum(row["n"] for row in contacted)
    for row in contacted:
        email = normalize_email(row["email"] or "")
        if not email:
            stats.invalid.append(str(row["email"]))
            continue
        found[email] = (SuppressionReason.LEGACY, f"旧 CRM 已发过开发信 {row['n']} 封，最后一封 {str(row['last_sent'])[:10]}")
    bounced = _query(path, "SELECT email_normalized AS email, reason FROM email_suppressions ORDER BY id")
    stats.bounced_rows = len(bounced)
    for row in bounced:
        email = normalize_email(row["email"] or "")
        if not email:
            stats.invalid.append(str(row["email"]))
            continue
        found[email] = (SuppressionReason.HARD_BOUNCE, f"旧 CRM：{row['reason'] or '退信'}")
    return found


class DryRunRollback(Exception):
    pass


def import_blocklist(path: Path, *, dry_run: bool = False) -> BlocklistStats:
    stats = BlocklistStats()
    found = _collect(path, stats)
    try:
        with transaction.atomic():
            existing = set(Suppression.objects.filter(email__in=list(found)).values_list("email", flat=True))
            stats.existing = len(existing)
            new = [
                Suppression(email=email, reason=reason, detail=detail[:500], source_system=SOURCE, external_id=f"email:{email}")
                for email, (reason, detail) in sorted(found.items())
                if email not in existing
            ]
            Suppression.objects.bulk_create(new)
            stats.created = len(new)
            if dry_run:
                raise DryRunRollback
    except DryRunRollback:
        pass
    return stats

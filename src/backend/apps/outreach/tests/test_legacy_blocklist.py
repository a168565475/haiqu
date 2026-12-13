import hashlib
import sqlite3
import tempfile
from io import StringIO
from pathlib import Path

from django.core.management import call_command
from django.test import TestCase

from apps.mailer.models import Suppression
from apps.outreach.legacy_import import import_blocklist
from apps.outreach.models import LeadCompany, LeadContact


def make_legacy_db(path: Path, queue, suppressions):
    conn = sqlite3.connect(path)
    conn.execute("CREATE TABLE email_queue (id, to_email, status, sent_at)")
    conn.executemany("INSERT INTO email_queue VALUES (?, ?, ?, ?)", queue)
    conn.execute("CREATE TABLE email_suppressions (id, email_normalized, reason, source)")
    conn.executemany("INSERT INTO email_suppressions VALUES (?, ?, ?, ?)", suppressions)
    conn.commit()
    conn.close()


QUEUE = [
    (1, "info@uquip.com", "sent", "2026-11-25 07:03:20"),
    (2, "INFO@uquip.com ", "sent", "2026-11-28 07:00:00"),
    (3, "anna@uquip.com", "pending", None),
    (4, "bob@acme.com", "cancelled", None),
    (5, "bounced@acme.com", "sent", "2026-11-20 01:00:00"),
    (6, "+45 89 39 75 00；https://www.jysk.com", "sent", "2026-11-21 01:00:00"),
]
SUPPRESSIONS = [
    (1, "bounced@acme.com", "硬退信：地址永久停发", "bounce"),
    (2, "bounced@acme.com", "硬退信：地址永久停发", "bounce"),
    (3, "来自no-reply@mailsupport.aliyun.com的退信", "硬退信：地址永久停发", "bounce"),
]


class LegacyBlocklistTests(TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "legacy.db"
        make_legacy_db(self.path, QUEUE, SUPPRESSIONS)

    def tearDown(self):
        self.tmp.cleanup()

    def test_imports_bounced_and_contacted_addresses_only(self):
        stats = import_blocklist(self.path)
        rows = {s.email: s for s in Suppression.objects.all()}
        # 只有真正发出去的邮箱进名单；排队中、已取消的不算
        self.assertEqual(sorted(rows), ["bounced@acme.com", "info@uquip.com"])
        self.assertEqual(rows["info@uquip.com"].reason, "LEGACY")
        self.assertIn("2 封", rows["info@uquip.com"].detail)
        # 既发过信又退信的，按退信记
        self.assertEqual(rows["bounced@acme.com"].reason, "HARD_BOUNCE")
        self.assertEqual(len(stats.invalid), 2)
        # 不导入任何客户数据
        self.assertEqual((LeadCompany.objects.count(), LeadContact.objects.count()), (0, 0))

    def test_rerun_and_dry_run(self):
        before = hashlib.sha256(self.path.read_bytes()).hexdigest()
        out = StringIO()
        call_command("import_legacy_blocklist", "--source", str(self.path), "--dry-run", stdout=out)
        self.assertIn("新增 2", out.getvalue())
        self.assertEqual(Suppression.objects.count(), 0)
        import_blocklist(self.path)
        stats = import_blocklist(self.path)
        self.assertEqual((stats.created, stats.existing), (0, 2))
        self.assertEqual(Suppression.objects.count(), 2)
        self.assertEqual(hashlib.sha256(self.path.read_bytes()).hexdigest(), before)

    def test_manual_entry_is_kept(self):
        Suppression.objects.create(email="info@uquip.com", reason="UNSUBSCRIBE", detail="客户回信退订")
        stats = import_blocklist(self.path)
        self.assertEqual(stats.existing, 1)
        self.assertEqual(Suppression.objects.get(email="info@uquip.com").reason, "UNSUBSCRIBE")

import hashlib
import sqlite3
import tempfile
from io import StringIO
from pathlib import Path

from django.core.management import call_command
from django.test import SimpleTestCase, TestCase

from apps.mailer.models import OutboundMessage, Suppression
from apps.organizations.models import Employee
from apps.outreach.legacy_import import country_code_from, import_companies_and_contacts, load_owner_map, run_import
from apps.outreach.models import EmailStatus, LeadCompany, LeadContact, Sequence, SequenceStatus

COLUMNS = [
    "id", "owner_user_id", "company", "website", "country", "contact", "title", "email", "phone", "linkedin",
    "whatsapp", "note", "source", "source_channel", "development_batch", "profile_type", "industry", "size",
    "timezone", "email_status", "is_deleted", "created_at", "import_data",
]


def make_legacy_db(path: Path, rows: list[dict], queue=(), sequences=(), suppressions=()):
    conn = sqlite3.connect(path)
    conn.execute(f"CREATE TABLE prospects ({', '.join(COLUMNS)})")
    conn.execute("CREATE TABLE email_accounts (key TEXT, smtp_user TEXT, smtp_pass TEXT)")
    conn.execute("INSERT INTO email_accounts VALUES ('primary', 'jason@cnhitree.com', 'not-read')")
    conn.execute("CREATE TABLE email_suppressions (id, email_normalized, reason, source)")
    conn.executemany("INSERT INTO email_suppressions VALUES (?, ?, ?, ?)", suppressions)
    conn.execute("CREATE TABLE email_queue (id, prospect_id, to_email, subject, body, status, scheduled_at, sent_at, message_id, sender_key, created_at, owner_user_id)")
    conn.executemany("INSERT INTO email_queue VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", queue)
    conn.execute("CREATE TABLE sequences (id, prospect_id, to_email, status, created_at)")
    conn.executemany("INSERT INTO sequences VALUES (?, ?, ?, ?, ?)", sequences)
    conn.execute("CREATE TABLE users (id INTEGER, name TEXT)")
    conn.executemany("INSERT INTO users VALUES (?, ?)", [(1, "Jason"), (2, "Betty"), (3, "Alex")])
    for row in rows:
        values = {"owner_user_id": 1, "is_deleted": 0, "created_at": "2026-10-24 00:00:00", **row}
        conn.execute(
            f"INSERT INTO prospects ({', '.join(values)}) VALUES ({', '.join('?' * len(values))})",
            list(values.values()),
        )
    conn.commit()
    conn.close()


ROWS = [
    # 同一家公司被三个业务员各录一次，官网写法不同
    {"id": 1, "owner_user_id": 1, "company": "Uquip", "website": "https://www.uquip.com", "country": "德国（按经营主体所在地）", "email": "info@uquip.com", "profile_type": "A"},
    {"id": 2, "owner_user_id": 2, "company": "Uquip", "website": "uquip.com/", "country": "DE", "email": "INFO@uquip.com", "email_status": "bounced"},
    {"id": 3, "owner_user_id": 3, "company": "uquip", "website": "http://uquip.com", "country": "德国", "contact": "Anna", "email": "anna@uquip.com", "title": "Buyer"},
    # 没有官网，按公司名合并；邮箱栏是备注文字
    {"id": 4, "company": "宁波某某电商", "website": "未找到可核实官网", "country": "中国·浙江宁波", "email": "官网电话：0571-88007777"},
    {"id": 5, "company": "宁波某某电商 ", "website": "", "country": "美国/中国", "contact": "王经理"},
    # 只在旧系统中被删除的公司
    {"id": 6, "company": "Gone Ltd", "website": "gone.co.uk", "country": "Higganum", "email": "a@gone.co.uk", "is_deleted": 1},
]


class CountryMappingTests(SimpleTestCase):
    def test_clear_single_countries(self):
        for raw, code in [("US", "US"), ("美国·华盛顿州", "US"), ("德国（按经营主体所在地）", "DE"), ("UK", "GB"),
                          ("日本·新潟三条", "JP"), ("中国·浙江宁波", "CN"), ("宁波", "CN"), ("United States", "US")]:
            self.assertEqual(country_code_from(raw), code, raw)

    def test_ambiguous_or_unknown_left_blank(self):
        for raw in ["美国/中国", "德国/美国/全球", "Higganum", "", "美国市场/中国供应链概率高"]:
            self.assertEqual(country_code_from(raw), "", raw)


class LegacyImportTests(TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "legacy.db"
        make_legacy_db(self.path, ROWS)

    def tearDown(self):
        self.tmp.cleanup()

    def test_merges_duplicates_and_keeps_raw_values(self):
        stats = import_companies_and_contacts(self.path)
        self.assertEqual(stats.prospects, 6)
        self.assertEqual(stats.companies_created, 3)

        uquip = LeadCompany.objects.get(website_domain="uquip.com")
        self.assertEqual(uquip.country_code, "DE")
        self.assertEqual(uquip.grade, "A")
        self.assertEqual(uquip.legacy_source_data["prospect_ids"], [1, 2, 3])
        self.assertEqual(uquip.legacy_source_data["owners"], ["Alex", "Betty", "Jason"])
        self.assertEqual(sorted(uquip.contacts.values_list("email_normalized", flat=True)), ["anna@uquip.com", "info@uquip.com"])
        info = uquip.contacts.get(email_normalized="info@uquip.com")
        self.assertEqual(info.email_status, EmailStatus.INVALID)
        self.assertEqual(uquip.contacts.get(email_normalized="anna@uquip.com").title, "Buyer")

        ningbo = LeadCompany.objects.get(website_domain="", archived_at__isnull=True)
        self.assertEqual(ningbo.country_code, "CN")
        self.assertEqual(ningbo.website_url, "")
        self.assertEqual(ningbo.contacts.get().full_name, "王经理")
        raw = {r["id"]: r for r in ningbo.legacy_source_data["records"]}
        self.assertEqual(raw[4]["email"], "官网电话：0571-88007777")
        self.assertEqual(raw[4]["website"], "未找到可核实官网")
        self.assertEqual(stats.invalid_emails, 1)
        self.assertEqual(stats.prospects_without_contact, 1)

        gone = LeadCompany.objects.get(website_domain="gone.co.uk")
        self.assertIsNotNone(gone.archived_at)
        self.assertIsNotNone(gone.contacts.get().archived_at)
        self.assertEqual(gone.country_code, "")
        self.assertEqual(stats.unmapped_countries["Higganum"], 1)

    def test_rerun_does_not_duplicate(self):
        import_companies_and_contacts(self.path)
        counts = (LeadCompany.objects.count(), LeadContact.objects.count())
        stats = import_companies_and_contacts(self.path)
        self.assertEqual((LeadCompany.objects.count(), LeadContact.objects.count()), counts)
        self.assertEqual(stats.companies_created, 0)
        self.assertEqual(stats.contacts_created, 0)

    def test_rerun_keeps_manual_edits_and_adds_new_records(self):
        import_companies_and_contacts(self.path)
        uquip = LeadCompany.objects.get(website_domain="uquip.com")
        uquip.name, uquip.grade = "Skanfriends GmbH", "B"
        uquip.save()
        conn = sqlite3.connect(self.path)
        conn.execute("INSERT INTO prospects (id, owner_user_id, company, website, email, is_deleted) VALUES (7, 2, 'Uquip', 'www.uquip.com', 'sales@uquip.com', 0)")
        conn.commit()
        conn.close()

        import_companies_and_contacts(self.path)
        uquip.refresh_from_db()
        self.assertEqual((uquip.name, uquip.grade), ("Skanfriends GmbH", "B"))
        self.assertEqual(uquip.legacy_source_data["prospect_ids"], [1, 2, 3, 7])
        self.assertTrue(uquip.contacts.filter(email_normalized="sales@uquip.com").exists())

    def test_dry_run_writes_nothing_and_source_is_untouched(self):
        before = hashlib.sha256(self.path.read_bytes()).hexdigest()
        out = StringIO()
        call_command("import_legacy_crm", "--source", str(self.path), "--dry-run", stdout=out)
        self.assertIn("试运行", out.getvalue())
        self.assertIn("公司：新建 3", out.getvalue())
        self.assertEqual(LeadCompany.objects.count(), 0)
        call_command("import_legacy_crm", "--source", str(self.path), stdout=StringIO())
        self.assertEqual(LeadCompany.objects.count(), 3)
        self.assertEqual(hashlib.sha256(self.path.read_bytes()).hexdigest(), before)


QUEUE = [
    (1, 1, "info@uquip.com", "Hello", "body 1", "sent", "2026-11-25 07:00:00", "2026-11-25 07:03:20.219081", "<m1@x>", "primary", "2026-11-20", 2),
    (2, 2, "INFO@uquip.com", "Hello again", "body 2", "sent", "", "2026-11-28 07:00:00", "<m2@x>", "primary", "2026-11-20", 1),
    (3, 3, "anna@uquip.com", "Step 2", "body 3", "pending", "2026-12-20 14:00:00", None, "", "primary", "2026-11-20", 3),
    (4, 1, "info@uquip.com", "Old", "body 4", "cancelled", None, None, "", "primary", "2026-11-20", 1),
    (5, 4, "boss@ningbo-shop.cn", "Draft", "body 5", "draft", None, None, "", "primary", "2026-11-20", 1),
]
SUPPRESSIONS = [(1, "bounced@uquip.com", "硬退信：地址永久停发", "bounce")]


class SendHistoryImportTests(TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "legacy.db"
        make_legacy_db(self.path, ROWS, queue=QUEUE, sequences=[(1, 6, "a@gone.co.uk", "pending", "2026-11-20")], suppressions=SUPPRESSIONS)

    def tearDown(self):
        self.tmp.cleanup()

    def test_imports_suppressions_sent_and_locks_open_sequences(self):
        _, history = run_import(self.path)
        self.assertEqual(Suppression.objects.get().email, "bounced@uquip.com")
        self.assertEqual(Suppression.objects.get().reason, "HARD_BOUNCE")

        sent = OutboundMessage.objects.order_by("sent_at")
        self.assertEqual([m.to_address for m in sent], ["info@uquip.com", "info@uquip.com"])
        self.assertEqual(sent[0].from_address, "jason@cnhitree.com")
        self.assertEqual(sent[0].sent_at.isoformat(), "2026-11-25T07:03:20.219081+00:00")
        self.assertEqual(history.sent_recipients, 1)

        locked = Sequence.objects.filter(status=SequenceStatus.LEGACY_ACTIVE)
        self.assertEqual(sorted(locked.values_list("to_email", flat=True)), ["a@gone.co.uk", "anna@uquip.com", "boss@ningbo-shop.cn"])
        anna = locked.get(to_email="anna@uquip.com")
        self.assertEqual(anna.contact.company.website_domain, "uquip.com")
        self.assertEqual(anna.contact.company.status, "IN_SEQUENCE")
        # 旧系统只在发件队列里出现过的收件人，在其所属公司下补建联系人
        boss = locked.get(to_email="boss@ningbo-shop.cn").contact
        self.assertEqual(boss.company.contacts.count(), 2)
        self.assertEqual(history.contacts_created_for_sequences, 1)

    def test_rerun_is_idempotent_and_closes_finished_sequences(self):
        run_import(self.path)
        _, history = run_import(self.path)
        self.assertEqual((history.sent_created, history.sent_existing), (0, 2))
        self.assertEqual(history.legacy_sequences_existing, 3)
        self.assertEqual(Suppression.objects.count(), 1)

        conn = sqlite3.connect(self.path)
        conn.execute("UPDATE email_queue SET status = 'sent', sent_at = '2026-12-20 14:00:01' WHERE id = 3")
        conn.commit()
        conn.close()
        _, history = run_import(self.path)
        self.assertEqual(history.legacy_sequences_closed, 1)
        self.assertEqual(Sequence.objects.get(to_email="anna@uquip.com").status, SequenceStatus.STOPPED)
        self.assertEqual(OutboundMessage.objects.count(), 3)

    def test_existing_open_sequence_in_new_system_is_not_overwritten(self):
        import_companies_and_contacts(self.path)
        anna = LeadContact.objects.get(email_normalized="anna@uquip.com")
        Sequence.objects.create(contact=anna, to_email="anna@uquip.com", status=SequenceStatus.ACTIVE)
        _, history = run_import(self.path)
        self.assertEqual(history.legacy_sequences_conflict, ["anna@uquip.com"])
        self.assertEqual(Sequence.objects.get(to_email="anna@uquip.com").status, SequenceStatus.ACTIVE)

    def write_owner_map(self, mapping):
        path = Path(self.tmp.name) / "owners.json"
        path.write_text(__import__("json").dumps(mapping), encoding="utf-8")
        return path

    def test_first_sender_owns_company(self):
        jason = Employee.objects.create(employee_code="E001", display_name="Jason")
        betty = Employee.objects.create(employee_code="E002", display_name="Betty")
        owner_map = load_owner_map(self.write_owner_map({"Jason": "E001", "Betty": "E002"}))
        _, history = run_import(self.path, owner_map=owner_map)

        uquip = LeadCompany.objects.get(website_domain="uquip.com")
        # Betty 11-25 先发，Jason 11-28 后发
        self.assertEqual(uquip.owner_employee, betty)
        self.assertEqual(uquip.legacy_source_data["first_sender"]["name"], "Betty")
        self.assertEqual(Sequence.objects.get(to_email="anna@uquip.com").owner_employee, betty)
        # 没发过信的公司不分配
        self.assertIsNone(LeadCompany.objects.get(website_domain="", archived_at__isnull=True).owner_employee)
        self.assertEqual((history.companies_with_first_sender, history.owners_assigned), (1, 1))

        # 人工改过的负责人，重导不覆盖
        uquip.owner_employee = jason
        uquip.save()
        _, history = run_import(self.path, owner_map=owner_map)
        uquip.refresh_from_db()
        self.assertEqual(uquip.owner_employee, jason)
        self.assertEqual(history.owner_kept, 1)

    def test_without_owner_map_only_records_first_sender(self):
        _, history = run_import(self.path)
        uquip = LeadCompany.objects.get(website_domain="uquip.com")
        self.assertIsNone(uquip.owner_employee)
        self.assertEqual(uquip.legacy_source_data["first_sender"]["name"], "Betty")
        self.assertEqual(history.unmapped_senders, set())

    def test_owner_map_problems_are_reported(self):
        Employee.objects.create(employee_code="E001", display_name="Jason")
        with self.assertRaisesMessage(ValueError, "E999"):
            load_owner_map(self.write_owner_map({"Jason": "E001", "Betty": "E999"}))
        _, history = run_import(self.path, owner_map=load_owner_map(self.write_owner_map({"Jason": "E001"})))
        self.assertEqual(history.unmapped_senders, {"Betty"})
        self.assertIsNone(LeadCompany.objects.get(website_domain="uquip.com").owner_employee)

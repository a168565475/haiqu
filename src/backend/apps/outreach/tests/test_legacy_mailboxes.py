"""从旧 CRM 搬发件邮箱（D26）：用假旧库和假密钥测，授权码不出现在输出里。"""
import sqlite3
import tempfile
from io import StringIO
from pathlib import Path
from uuid import uuid4

from cryptography.fernet import Fernet
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase, override_settings

from apps.mailer.credentials import decrypt_password
from apps.mailer.models import Mailbox, SecurityMode
from apps.organizations.models import Employee

ERP_KEY = Fernet.generate_key().decode()
SECRET = "AUTHcode-9f3k"


def make_old_db(folder: Path, key: bytes) -> Path:
    old = Fernet(key)
    path = folder / "company_crm.db"
    conn = sqlite3.connect(path)
    conn.executescript("""
        CREATE TABLE users (id INTEGER PRIMARY KEY, name TEXT, email TEXT);
        CREATE TABLE email_accounts (id INTEGER PRIMARY KEY, key TEXT, name TEXT, smtp_host TEXT, smtp_port INTEGER,
            smtp_user TEXT, smtp_pass TEXT, smtp_name TEXT, imap_host TEXT, imap_port INTEGER, imap_user TEXT,
            imap_pass TEXT, bound_user_id INTEGER, is_active INTEGER, sort_order INTEGER);
    """)
    conn.executemany("INSERT INTO users VALUES (?,?,?)", [(1, "张三", "zhang@old.example"), (2, "李四", "li@old.example"),
                                                          (3, "王五", "wang@old.example")])
    token = "fernet:v1:" + old.encrypt(SECRET.encode()).decode()
    rows = [
        (1, "acc_1", "工作邮箱", "smtp.qiye.aliyun.com", 465, "zhang@cnhitree.com", token, "Zhang San",
         "imap.qiye.aliyun.com", 993, "zhang@cnhitree.com", token, 1, 1, 0),
        (2, "acc_2", "", "smtp.qiye.aliyun.com", 587, "li@cnhitree.com", token, "", "", 993, "", "", 2, 1, 1),
        (3, "acc_3", "", "smtp.qiye.aliyun.com", 465, "wang@cnhitree.com", token, "", "", 993, "", "", 3, 1, 2),
        (4, "acc_4", "", "smtp.qiye.aliyun.com", 465, "win@cnhitree.com", "dpapi:v1:AAAA", "", "", 993, "", "", 1, 1, 3),
        (5, "acc_5", "", "smtp.qiye.aliyun.com", 465, "bad@cnhitree.com", "fernet:v1:garbage", "", "", 993, "", "", 1, 1, 4),
        (6, "acc_6", "", "smtp.qiye.aliyun.com", 465, "off@cnhitree.com", token, "", "", 993, "", "", 1, 0, 5),
        (7, "acc_7", "", "smtp.qiye.aliyun.com", 465, "exists@cnhitree.com", token, "", "", 993, "", "", 1, 1, 6),
    ]
    conn.executemany("INSERT INTO email_accounts VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", rows)
    conn.commit()
    conn.close()
    return path


@override_settings(OUTREACH_MAILBOX_FERNET_KEYS=[ERP_KEY])
class LegacyMailboxTests(TestCase):
    def setUp(self):
        self.folder = Path(tempfile.mkdtemp())
        key = Fernet.generate_key()
        self.key_file = self.folder / ".mail_credentials.key"
        self.key_file.write_bytes(key)
        self.db = make_old_db(self.folder, key)
        user = get_user_model().objects.create_user(username=f"zs_{uuid4().hex[:6]}", email="zhang@old.example")
        self.zhang = Employee.objects.create(user=user, employee_code="E9001", display_name="张三")
        self.li = Employee.objects.create(user=get_user_model().objects.create_user(username=f"ls_{uuid4().hex[:6]}"),
                                          employee_code="E9002", display_name="李四")
        self.other = Employee.objects.create(user=get_user_model().objects.create_user(username=f"o_{uuid4().hex[:6]}"),
                                             employee_code="E9003", display_name="赵六")
        Mailbox.objects.create(email_address="exists@cnhitree.com", display_name="x", username="x", smtp_host="h")

    def run_command(self, *extra):
        out = StringIO()
        call_command("import_legacy_mailboxes", "--source", str(self.db), "--key-file", str(self.key_file), *extra, stdout=out)
        return out.getvalue()

    def test_preview_then_apply(self):
        preview = self.run_command()
        self.assertNotIn(SECRET, preview)
        self.assertIn("预览", preview)
        self.assertIn("zhang@cnhitree.com | 旧系统归 张三 → 张三（E9001） | 可以导入", preview)  # 按登录邮箱对上
        self.assertIn("li@cnhitree.com | 旧系统归 李四 → 李四（E9002） | 可以导入", preview)  # 按姓名对上
        self.assertIn("wang@cnhitree.com | 旧系统归 王五 → — | 对不上 ERP 员工", preview)
        self.assertIn("Windows 加密", preview)
        self.assertIn("密钥文件对不上", preview)
        self.assertIn("旧系统里已停用", preview)
        self.assertIn("新系统里已有，不动", preview)
        self.assertEqual(Mailbox.objects.count(), 1)

        applied = self.run_command("--map", "wang@cnhitree.com=E9003", "--apply")
        self.assertNotIn(SECRET, applied)
        self.assertIn("已导入 3 个", applied)
        zhang = Mailbox.objects.get(email_address="zhang@cnhitree.com")
        self.assertEqual(decrypt_password(zhang.password_ciphertext), SECRET)  # 用 ERP 的密钥重新加密
        self.assertNotIn(SECRET, zhang.password_ciphertext)
        self.assertEqual((zhang.owner_employee, zhang.display_name, zhang.imap_host), (self.zhang, "Zhang San", "imap.qiye.aliyun.com"))
        self.assertFalse(zhang.is_active)  # 发信、收信都关着
        self.assertFalse(zhang.imap_enabled)
        self.assertEqual((zhang.daily_limit, zhang.source_system, zhang.external_id), (20, "legacy_crm", "email_account:1"))
        li = Mailbox.objects.get(email_address="li@cnhitree.com")
        self.assertEqual((li.smtp_security, li.display_name), (SecurityMode.STARTTLS, "李四"))
        self.assertEqual(Mailbox.objects.get(email_address="wang@cnhitree.com").owner_employee, self.other)
        # 再跑一次不重复
        self.assertIn("已导入 0 个", self.run_command("--map", "wang@cnhitree.com=E9003", "--apply"))

    def test_check_login_reports_without_secret(self):
        from apps.outreach import legacy_mailboxes

        seen = []
        rows = legacy_mailboxes.read_rows(self.db, self.key_file, {})
        legacy_mailboxes.check_logins(rows, lambda box, pw: seen.append(pw) or "", lambda box, pw: "AUTH failed")
        self.assertEqual(seen, [SECRET, SECRET])
        lines = "\n".join(legacy_mailboxes.report(rows))
        self.assertIn("可以导入，收信登录失败 AUTH failed", lines)
        self.assertIn("li@cnhitree.com | 旧系统归 李四 → 李四（E9002） | 可以导入，能登录", lines)
        self.assertNotIn(SECRET, lines)

    def test_without_key_file(self):
        out = StringIO()
        call_command("import_legacy_mailboxes", "--source", str(self.db), stdout=out)
        self.assertIn("没给密钥文件", out.getvalue())

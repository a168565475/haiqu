"""M6-T2 上线检查。"""
import struct
from io import StringIO

from cryptography.fernet import Fernet
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase, override_settings

from apps.mailer.credentials import encrypt_password
from apps.mailer.models import Mailbox, SecurityMode
from apps.outreach.management.commands.outreach_preflight import parse_txt


def name(text: str) -> bytes:
    return b"".join(bytes([len(part)]) + part.encode() for part in text.split(".")) + b"\x00"


def txt_answer(*chunks: str) -> bytes:
    rdata = b"".join(bytes([len(c)]) + c.encode() for c in chunks)
    return b"\xc0\x0c" + struct.pack(">HHIH", 16, 1, 300, len(rdata)) + rdata


class ParseTxtTests(TestCase):
    def test_reads_split_strings_and_skips_cname(self):
        header = struct.pack(">HHHHHH", 1, 0x8180, 1, 3, 0, 0)
        question = name("_dmarc.example.com") + struct.pack(">HH", 16, 1)
        cname = b"\xc0\x0c" + struct.pack(">HHIH", 5, 1, 300, 2) + b"\xc0\x0c"
        data = header + question + cname + txt_answer("v=DMARC1; p=", "quarantine") + txt_answer("other")
        self.assertEqual(parse_txt(data, 3), ["v=DMARC1; p=quarantine", "other"])


@override_settings(OUTREACH_ENVIRONMENT="development", OUTREACH_KB_PROVIDER="fake",
                   OUTREACH_PUBLIC_BASE_URL="http://localhost:8090",
                   OUTREACH_MAILBOX_FERNET_KEYS=[Fernet.generate_key().decode()])
class PreflightCommandTests(TestCase):
    def run_command(self):
        out = StringIO()
        try:
            call_command("outreach_preflight", "--skip-network", stdout=out)
            failed = None
        except CommandError as exc:
            failed = str(exc)
        return out.getvalue(), failed

    def test_empty_system_fails_with_reasons(self):
        out, failed = self.run_command()
        self.assertIn("[不通过] 发件地址：启用 0 个", out)
        self.assertIn("开发信模板", failed)
        self.assertIn("后台任务", failed)
        self.assertIn("[提醒] 旧 CRM 名单：没导入过", out)

    def test_bad_ciphertext_reported_without_secret(self):
        Mailbox.objects.create(email_address="a@hitree.test", display_name="A", username="a", smtp_host="mailpit",
                               smtp_security=SecurityMode.NONE, is_active=True, password_ciphertext="not-a-token")
        Mailbox.objects.create(email_address="b@hitree.test", display_name="B", username="b", smtp_host="mailpit",
                               smtp_security=SecurityMode.NONE, is_active=True,
                               password_ciphertext=encrypt_password("secret-value-123"))
        out, failed = self.run_command()
        self.assertIn("[不通过] 密码解密 a@hitree.test", out)
        self.assertNotIn("密码解密 b@hitree.test", out)
        self.assertNotIn("secret-value-123", out)
        self.assertIn("[通过] 发件地址：启用 2 个", out)

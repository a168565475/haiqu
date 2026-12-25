"""开发机 → 正式服务器搬获客设置：密钥换一把加密，不打印。"""
import os
import tempfile
from io import StringIO

from django.core.management import call_command
from django.test import TestCase, override_settings

from apps.ai_gateway.models import AIKey, AIModule, AISettings
from apps.mailer.credentials import decrypt_password, encrypt_password
from apps.mailer.models import Mailbox, SendSettings
from apps.organizations.models import Employee
from apps.outreach import config_transfer, finders
from apps.outreach.models import SearchChannel, SearchSettings
from django.contrib.auth import get_user_model

DEV_KEY = "x8hS3vYc7Kq0d2eWm4pT9bN1uZ6aL5rJ0oQyE3iVfGk="
PROD_KEY = "q3VxQ0xHc1d0Z3RqZ0xHc1d0Z3RqZ0xHc1d0Z3RqZ0w="
SECRETS = ("sk-test-openai-secret", "hunter-secret", "mail-auth-code")


class ConfigTransferTests(TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.file, self.key = os.path.join(self.dir, "c.json"), os.path.join(self.dir, "k.key")
        user = get_user_model().objects.create_user(username="jack")
        self.jack = Employee.objects.create(user=user, employee_code="JACK", display_name="Jack")
        with override_settings(OUTREACH_MAILBOX_FERNET_KEYS=[DEV_KEY]):
            settings = AISettings.load()
            settings.openai_model, settings.classify_replies = "gpt-6.2-sol", True
            settings.save()
            AIKey.objects.create(name="主 Key", api_key_encrypted=encrypt_password(SECRETS[0]), api_key_hint="cret", priority=1)
            hunter = SearchChannel.objects.get(code="hunter")
            finders.set_credentials(hunter, {"api_key": SECRETS[1]})
            hunter.daily_limit = 7
            hunter.save()
            search = SearchSettings.load()
            search.markets, search.owner_employee = ["US", "DE"], self.jack
            search.save()
            send = SendSettings.load()
            send.daily_limit = 123
            send.save()
            Mailbox.objects.create(email_address="jack@163.com", display_name="Jack", username="jack@163.com",
                                   password_ciphertext=encrypt_password(SECRETS[2]), smtp_host="smtp.163.com",
                                   imap_host="imap.163.com", is_active=True, imap_enabled=True, imap_last_uid="99",
                                   owner_employee=self.jack, signature="Jack\nHitree")
            Mailbox.objects.create(email_address="dev@hitree.test", display_name="Dev", username="", smtp_host="mailpit")
            self.summary = config_transfer.export(self.file, self.key)

    def wipe(self):
        """模拟一台全新的服务器。"""
        AIKey.objects.all().delete()
        Mailbox.objects.all().delete()
        SearchChannel.objects.filter(code="hunter").update(api_credentials="", daily_limit=0)
        AISettings.objects.update(openai_model="", classify_replies=False)
        SearchSettings.objects.update(markets=[], owner_employee=None)
        SendSettings.objects.update(daily_limit=200)

    def test_files_have_no_plain_secrets_and_are_private(self):
        for path in (self.file, self.key):
            self.assertEqual(os.stat(path).st_mode & 0o777, 0o600)
        text = open(self.file, encoding="utf-8").read()
        for secret in SECRETS:
            self.assertNotIn(secret, text)
        self.assertNotIn("hitree.test", text)  # 测试邮箱不搬
        self.assertNotIn("imap_last_uid", text)
        self.assertEqual(self.summary["channels_with_key"], ["hunter"])
        with self.assertRaises(config_transfer.TransferError):  # 不覆盖已有文件
            config_transfer.export(self.file, self.key + "2")

    @override_settings(OUTREACH_MAILBOX_FERNET_KEYS=[PROD_KEY])
    def test_import_reencrypts_with_server_key(self):
        self.wipe()
        preview = config_transfer.import_config(self.file, self.key)
        self.assertFalse(AIKey.objects.exists())  # 预览不写
        self.assertTrue(any("jack@163.com：新建" in line for line in preview))
        out = StringIO()
        call_command("import_outreach_config", "--input", self.file, "--key-file", self.key, "--apply", stdout=out)
        for secret in SECRETS:
            self.assertNotIn(secret, out.getvalue())
        key = AIKey.objects.get()
        self.assertEqual((key.name, decrypt_password(key.api_key_encrypted)), ("主 Key", SECRETS[0]))
        hunter = SearchChannel.objects.get(code="hunter")
        self.assertEqual((finders.credentials(hunter), hunter.daily_limit), ({"api_key": SECRETS[1]}, 7))
        box = Mailbox.objects.get()
        self.assertEqual((decrypt_password(box.password_ciphertext), box.owner_employee, box.signature),
                         (SECRETS[2], self.jack, "Jack\nHitree"))
        self.assertEqual((box.is_active, box.imap_enabled, box.imap_last_uid), (False, False, ""))
        self.assertEqual((AISettings.load().openai_model, AISettings.load().classify_replies), ("gpt-6.2-sol", True))
        self.assertEqual((SearchSettings.load().markets, SearchSettings.load().owner_employee), (["US", "DE"], self.jack))
        self.assertEqual(SendSettings.load().daily_limit, 123)
        # 再导一次：Key 按名称更新不重复，邮箱已有不动
        lines = config_transfer.import_config(self.file, self.key, apply=True)
        self.assertEqual(AIKey.objects.count(), 1)
        self.assertIn("jack@163.com：服务器上已有，不动", "\n".join(lines))

    @override_settings(OUTREACH_MAILBOX_FERNET_KEYS=[DEV_KEY])
    def test_the_assistants_own_keys_stay_put(self):
        """企业智能体自己的 Key 不搬走；同名的也不会被覆盖。"""
        own = AIKey.objects.create(module=AIModule.ASSISTANT, name="主 Key", api_key_encrypted=encrypt_password("assistant-own"), api_key_hint="-own")
        file, key = self.file + "2", self.key + "2"
        self.assertEqual(config_transfer.export(file, key)["ai_keys"], ["主 Key（…cret）"])
        AIKey.objects.filter(module=AIModule.OUTREACH).delete()
        config_transfer.import_config(file, key, apply=True)
        self.assertEqual(AIKey.objects.get(module=AIModule.OUTREACH).api_key_hint, "cret")
        own.refresh_from_db()
        self.assertEqual((own.api_key_hint, decrypt_password(own.api_key_encrypted)), ("-own", "assistant-own"))

    @override_settings(OUTREACH_MAILBOX_FERNET_KEYS=[PROD_KEY])
    def test_owner_map_and_wrong_key(self):
        self.wipe()
        Employee.objects.filter(pk=self.jack.pk).update(employee_code="J001")
        lines = config_transfer.import_config(self.file, self.key, apply=True)
        self.assertIn("对不上（JACK）", "\n".join(lines))
        Mailbox.objects.all().delete()
        config_transfer.import_config(self.file, self.key, mapping={"Jack@163.com": "J001"}, apply=True)
        self.assertEqual(Mailbox.objects.get().owner_employee.employee_code, "J001")
        other = os.path.join(self.dir, "other.key")
        with open(other, "w") as handle:
            handle.write(PROD_KEY)
        Mailbox.objects.all().delete()
        with self.assertRaises(config_transfer.TransferError):
            config_transfer.import_config(self.file, other, apply=True)

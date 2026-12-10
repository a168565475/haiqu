from io import StringIO
from unittest.mock import patch
from uuid import uuid4

from django.core.exceptions import ImproperlyConfigured
from django.core.management import call_command
from django.test import SimpleTestCase, override_settings

from apps.mailer import worker
from apps.mailer.checks import outreach_settings_check
from apps.mailer.safety import OutboundBlocked, check_outbound_allowed
from apps.mailer.transport.base import GuardedSender, OutboundEmail, SmtpEndpoint
from apps.mailer.transport.fake import FakeMailSender
from apps.mailer.transport.registry import get_mail_sender


def _endpoint(host):
    return SmtpEndpoint(host=host, port=465, username="u", password="p", security="SSL")


MESSAGE = OutboundEmail(from_address="a@hitree.test", from_name="A", to_address="b@example.com",
                        subject="Hi", text_body="Hello")


@override_settings(OUTREACH_ENVIRONMENT="development", OUTREACH_DEV_SMTP_HOSTS=["mailpit"])
class DevelopmentSafetyTests(SimpleTestCase):
    def test_dev_host_is_allowed(self):
        check_outbound_allowed("Mailpit")

    def test_real_smtp_host_is_blocked(self):
        with self.assertRaises(OutboundBlocked) as ctx:
            check_outbound_allowed("smtp.qiye.aliyun.com")
        self.assertEqual(ctx.exception.code, "DEV_SMTP_HOST_NOT_ALLOWED")

    @override_settings(OUTREACH_SEND_ENABLED=True)
    def test_send_switch_does_not_open_real_hosts_outside_production(self):
        with self.assertRaises(OutboundBlocked):
            check_outbound_allowed("smtp.qiye.aliyun.com")

    @override_settings(OUTREACH_DEV_REAL_SMTP_HOSTS=["smtp.qiye.aliyun.com"], OUTREACH_TEST_RECIPIENTS=["Jack.Test@Gmail.com"])
    def test_real_host_only_to_test_recipients(self):
        check_outbound_allowed("smtp.qiye.aliyun.com", "SSL", "jack.test@gmail.com")
        for recipient in ["buyer@example.com", "other@gmail.com", ""]:
            with self.subTest(recipient=recipient), self.assertRaises(OutboundBlocked) as ctx:
                check_outbound_allowed("smtp.qiye.aliyun.com", "SSL", recipient)
            self.assertEqual(ctx.exception.code, "TEST_RECIPIENT_NOT_ALLOWED")
        with self.assertRaises(OutboundBlocked):
            check_outbound_allowed("smtp.qiye.aliyun.com", "NONE", "jack.test@gmail.com")
        with self.assertRaises(OutboundBlocked):  # 不在真实主机名单里的照样拦
            check_outbound_allowed("smtp.gmail.com", "SSL", "jack.test@gmail.com")
        inner = FakeMailSender()
        with self.assertRaises(OutboundBlocked):
            GuardedSender(inner).send(_endpoint("smtp.qiye.aliyun.com"), MESSAGE)  # MESSAGE 收件人不在白名单
        self.assertEqual(inner.outbox, [])

    def test_guarded_sender_blocks_before_inner_sender_runs(self):
        inner = FakeMailSender()
        with self.assertRaises(OutboundBlocked):
            GuardedSender(inner).send(_endpoint("smtp.gmail.com"), MESSAGE)
        self.assertEqual(inner.outbox, [])

    def test_guarded_sender_passes_allowed_host(self):
        inner = FakeMailSender()
        result = GuardedSender(inner).send(_endpoint("mailpit"), MESSAGE)
        self.assertTrue(result.accepted)
        self.assertEqual(len(inner.outbox), 1)

    def test_registry_always_returns_guarded_sender(self):
        for transport in ("fake", "smtp"):
            with self.subTest(transport=transport), override_settings(OUTREACH_MAIL_TRANSPORT=transport):
                self.assertIsInstance(get_mail_sender(), GuardedSender)


@override_settings(OUTREACH_ENVIRONMENT="production", OUTREACH_DEV_SMTP_HOSTS=["mailpit"])
class ProductionSafetyTests(SimpleTestCase):
    @override_settings(OUTREACH_SEND_ENABLED=False)
    def test_switch_off_blocks_everything(self):
        with self.assertRaises(OutboundBlocked) as ctx:
            check_outbound_allowed("smtp.qiye.aliyun.com")
        self.assertEqual(ctx.exception.code, "SEND_DISABLED")

    @override_settings(OUTREACH_SEND_ENABLED=True)
    def test_switch_on_allows_real_host(self):
        check_outbound_allowed("smtp.qiye.aliyun.com")


class ConfigurationTests(SimpleTestCase):
    @override_settings(OUTREACH_ENVIRONMENT="prod")
    def test_unknown_environment_is_rejected(self):
        with self.assertRaises(ImproperlyConfigured):
            check_outbound_allowed("mailpit")
        self.assertEqual([m.id for m in outreach_settings_check(None)], ["outreach.E001"])

    @override_settings(OUTREACH_ENVIRONMENT="development", OUTREACH_SEND_ENABLED=True)
    def test_switch_on_outside_production_warns(self):
        self.assertEqual([m.id for m in outreach_settings_check(None)], ["outreach.W001"])

    @override_settings(OUTREACH_ENVIRONMENT="production", OUTREACH_LLM_PROVIDER="fake")
    def test_production_with_fake_services_warns(self):
        self.assertIn("outreach.W002", [m.id for m in outreach_settings_check(None)])

    @override_settings(OUTREACH_ENVIRONMENT="development", OUTREACH_SEND_ENABLED=False)
    def test_default_development_configuration_is_clean(self):
        self.assertEqual(outreach_settings_check(None), [])


class WorkerTests(SimpleTestCase):
    def setUp(self):
        self._saved = list(worker._handlers)
        worker._handlers.clear()

    def tearDown(self):
        worker._handlers[:] = self._saved

    def test_single_run_reports_idle_without_handlers(self):
        out = StringIO()
        call_command("run_outreach_worker", stdout=out)
        self.assertEqual(out.getvalue().strip(), "IDLE")

    def test_registered_handler_is_called_with_owner(self):
        seen = []
        worker.register_handler("demo", lambda owner: seen.append(owner) or True)
        owner = uuid4()
        self.assertTrue(worker.process_tick(owner))
        self.assertEqual(seen, [owner])

    def test_duplicate_handler_name_is_rejected(self):
        worker.register_handler("demo", lambda owner: False)
        with self.assertRaises(ValueError):
            worker.register_handler("demo", lambda owner: False)

    @patch("apps.mailer.management.commands.run_outreach_worker.process_tick", return_value=True)
    def test_single_run_reports_processed(self, _):
        out = StringIO()
        call_command("run_outreach_worker", stdout=out)
        self.assertEqual(out.getvalue().strip(), "PROCESSED")

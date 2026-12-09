from django.db import IntegrityError, transaction
from django.test import TestCase, override_settings
from django.utils import timezone
from cryptography.fernet import Fernet

from apps.mailer.credentials import CredentialError, decrypt_password, encrypt_password
from apps.mailer.models import Mailbox, OutboundMessage, OutboundStatus, Suppression

KEY = Fernet.generate_key().decode()


class CredentialTests(TestCase):
    @override_settings(OUTREACH_MAILBOX_FERNET_KEYS=[KEY])
    def test_round_trip_and_ciphertext_hides_password(self):
        token = encrypt_password("s3cret-pass")
        self.assertNotIn("s3cret", token)
        self.assertEqual(decrypt_password(token), "s3cret-pass")

    @override_settings(OUTREACH_MAILBOX_FERNET_KEYS=[])
    def test_missing_key_refuses(self):
        with self.assertRaises(CredentialError):
            encrypt_password("x")

    def test_rotated_key_still_decrypts(self):
        old = Fernet.generate_key().decode()
        with override_settings(OUTREACH_MAILBOX_FERNET_KEYS=[old]):
            token = encrypt_password("p")
        with override_settings(OUTREACH_MAILBOX_FERNET_KEYS=[KEY, old]):
            self.assertEqual(decrypt_password(token), "p")


class MailerModelTests(TestCase):
    def test_mailbox_address_normalized_and_unique(self):
        Mailbox.objects.create(email_address="Sales@Hitree.test", display_name="S", username="u", smtp_host="mailpit")
        with self.assertRaises(IntegrityError), transaction.atomic():
            Mailbox.objects.create(email_address="sales@hitree.test", display_name="S", username="u", smtp_host="mailpit")

    def test_outbound_idempotency_key_unique(self):
        OutboundMessage.objects.create(idempotency_key="draft:1", from_address="a@x.test", to_address="b@y.test", subject="s")
        with self.assertRaises(IntegrityError), transaction.atomic():
            OutboundMessage.objects.create(idempotency_key="draft:1", from_address="a@x.test", to_address="b@y.test", subject="s")

    def test_sent_requires_sent_at(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            OutboundMessage.objects.create(idempotency_key="k", from_address="a@x.test", to_address="b@y.test",
                                           subject="s", status=OutboundStatus.SENT)
        OutboundMessage.objects.create(idempotency_key="k2", from_address="a@x.test", to_address="b@y.test",
                                       subject="s", status=OutboundStatus.SENT, sent_at=timezone.now())

    def test_suppression_email_xor_domain_and_unique(self):
        Suppression.objects.create(email=" Bounce@Y.test", reason="HARD_BOUNCE")
        Suppression.objects.create(domain="@Spam.test", reason="MANUAL")
        self.assertTrue(Suppression.objects.filter(email="bounce@y.test").exists())
        self.assertTrue(Suppression.objects.filter(domain="spam.test").exists())
        with self.assertRaises(IntegrityError), transaction.atomic():
            Suppression.objects.create(email="bounce@y.test", reason="LEGACY")
        with self.assertRaises(IntegrityError), transaction.atomic():
            Suppression.objects.create(reason="MANUAL")
        with self.assertRaises(IntegrityError), transaction.atomic():
            Suppression.objects.create(email="a@b.test", domain="b.test", reason="MANUAL")

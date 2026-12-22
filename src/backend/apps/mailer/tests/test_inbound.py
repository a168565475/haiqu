import asyncio
import imaplib
import tempfile
import threading
from datetime import date, datetime, timedelta, timezone as dt_timezone
from email.message import EmailMessage
from pathlib import Path
from unittest.mock import patch

from cryptography.fernet import Fernet
from django.test import SimpleTestCase, TestCase, override_settings
from django.utils import timezone

from apps.mailer.credentials import encrypt_password
from apps.mailer.devtools import imap_server, samples
from apps.mailer.inbound.classify import classify
from apps.mailer.inbound.parse import parse_email
from apps.mailer.inbound.service import check_mailbox, claim_next_mailbox, reclassify, store_message
from apps.mailer.models import InboundMessage, Mailbox, OutboundMessage, SecurityMode, Suppression
from apps.mailer.transport.base import FetchError, ImapEndpoint, InboundRaw
from apps.mailer.transport.fake import FakeMailFetcher
from apps.mailer.transport.imap import ImapMailFetcher

MB = "lily@hitree.test"
OID = "<orig-1@hitree.test>"
TEST_KEY = Fernet.generate_key().decode()


def kind(raw):
    found = classify(parse_email(raw))
    return found.category, found.counterpart, found.bounce_permanent


class ClassifyTests(SimpleTestCase):
    def test_categories(self):
        self.assertEqual(kind(samples.reply(sender="Anna <anna@x.example>", to=MB, original_id=OID)), ("REPLY", "anna@x.example", None))
        # 引用的我们原信里有 unsubscribe 链接，不能因此当成退订
        self.assertEqual(kind(samples.reply(sender="anna@x.example", to=MB, original_id=OID))[0], "REPLY")
        self.assertEqual(kind(samples.unsubscribe_request(sender="anna@x.example", to=MB, original_id=OID))[0], "UNSUBSCRIBE")
        self.assertEqual(kind(samples.auto_reply(sender="anna@x.example", to=MB))[0], "AUTO_REPLY")
        self.assertEqual(kind(samples.auto_reply(sender="anna@x.example", to=MB, headers=False))[0], "AUTO_REPLY")
        self.assertEqual(kind(samples.complaint(mailbox=MB, complainer="c@x.example", original_id=OID))[:2], ("COMPLAINT", "c@x.example"))

    def test_bounces(self):
        self.assertEqual(kind(samples.dsn_bounce(mailbox=MB, failed="no@x.example", original_id=OID)), ("BOUNCE", "no@x.example", True))
        full = samples.dsn_bounce(mailbox=MB, failed="full@x.example", original_id=OID, status="5.2.2", diagnostic="smtp; 552 mailbox full")
        self.assertEqual(kind(full), ("BOUNCE", "full@x.example", False))
        delayed = samples.dsn_bounce(mailbox=MB, failed="slow@x.example", original_id=OID, status="4.4.1", diagnostic="451 later")
        self.assertEqual(kind(delayed), ("BOUNCE", "slow@x.example", False))
        self.assertEqual(kind(samples.plain_bounce(mailbox=MB, failed="gone@x.example")), ("BOUNCE", "gone@x.example", True))
        parsed = parse_email(samples.dsn_bounce(mailbox=MB, failed="no@x.example", original_id=OID))
        self.assertEqual((parsed.original_message_id, parsed.reports[0].status), (OID, "5.1.1"))


class DevImapServer:
    """在后台线程里起一个本机测试 IMAP 服务器（随机端口）。"""

    def __enter__(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.loop = asyncio.new_event_loop()
        started = threading.Event()

        def run():
            asyncio.set_event_loop(self.loop)

            async def on_client(reader, writer):
                try:
                    await imap_server.Session(self.root, reader, writer).run()
                finally:
                    writer.close()

            self.server = self.loop.run_until_complete(asyncio.start_server(on_client, "127.0.0.1", 0))
            self.port = self.server.sockets[0].getsockname()[1]
            started.set()
            self.loop.run_forever()

        self.thread = threading.Thread(target=run, daemon=True)
        self.thread.start()
        started.wait(5)
        return self

    def __exit__(self, *exc):
        self.loop.call_soon_threadsafe(self.server.close)
        self.loop.call_soon_threadsafe(self.loop.stop)
        self.thread.join(5)
        self.tmp.cleanup()


def fetch_all(fetcher, endpoint, **options):
    """读一轮，返回（结果，这一轮收到的信）。"""
    received = []
    result = fetcher.fetch(endpoint, on_message=lambda validity, raw: received.append(raw), **options)
    return result, received


def mail_with_attachments(size: int, count: int = 2) -> bytes:
    message = EmailMessage()
    message["From"], message["To"], message["Subject"] = "Anna <anna@x.example>", MB, "Drawings"
    message["Message-ID"], message["In-Reply-To"] = "<big-1@x.example>", OID
    message.set_content("Please quote the attached drawings.")
    for index in range(count):
        message.add_attachment(b"\0" * size, maintype="application", subtype="pdf", filename=f"drawing-{index + 1}.pdf")
    return message.as_bytes()


class ImapFetcherTests(SimpleTestCase):
    def test_client_id_sent_only_when_supported(self):
        from apps.mailer.transport.imap import CLIENT_ID, send_client_id

        class Conn:
            def __init__(self, caps, fail=False):
                self.capabilities, self.fail, self.sent = caps, fail, []

            def _simple_command(self, name, *args):
                if self.fail:
                    raise imaplib.IMAP4.error("BAD")
                self.sent.append((name, *args))
                return "OK", [b""]

        netease = Conn(("IMAP4REV1", "ID", "AUTH=PLAIN"))
        send_client_id(netease)
        self.assertEqual(netease.sent, [("ID", CLIENT_ID)])
        plain = Conn(("IMAP4REV1",))
        send_client_id(plain)
        self.assertEqual(plain.sent, [])
        send_client_id(Conn(("ID",), fail=True))  # 报错也不影响读信

    def test_reads_new_mail_without_changing_it(self):
        with DevImapServer() as server:
            old = datetime.now(dt_timezone.utc) - timedelta(days=30)
            imap_server.store(server.root, MB, samples.reply(sender="old@x.example", to=MB, original_id=OID), received=old)
            imap_server.store(server.root, MB, samples.reply(sender="a@x.example", to=MB, original_id=OID))
            imap_server.store(server.root, MB, samples.auto_reply(sender="b@x.example", to=MB))
            endpoint = ImapEndpoint(host="127.0.0.1", port=server.port, username=MB, password="pw", security="NONE")
            fetcher = ImapMailFetcher()
            since = date.today() - timedelta(days=7)
            first, messages = fetch_all(fetcher, endpoint, uidvalidity="", last_uid="", since=since)
            # 第一次只读最近 7 天的
            self.assertEqual([m.uid for m in messages], ["2", "3"])
            self.assertEqual((first.uidvalidity, first.last_uid), ("1", "3"))
            self.assertIn(b"a@x.example", messages[0].raw_bytes)
            self.assertIsNotNone(messages[0].received_at)
            again, messages = fetch_all(fetcher, endpoint, uidvalidity="1", last_uid="3", since=since)
            self.assertEqual((messages, again.last_uid), ([], "3"))
            imap_server.store(server.root, MB, samples.reply(sender="c@x.example", to=MB, original_id=OID))
            later, messages = fetch_all(fetcher, endpoint, uidvalidity="1", last_uid="3", since=since)
            self.assertEqual(([m.uid for m in messages], later.last_uid), (["4"], "4"))
            limited, messages = fetch_all(fetcher, endpoint, uidvalidity="", last_uid="", since=since, limit=1)
            self.assertEqual((limited.has_more, len(messages)), (True, 1))
            self.assertEqual(len(list((server.root / MB).glob("*.eml"))), 4)  # 一封没少

            with self.assertRaises(FetchError) as caught:
                fetch_all(fetcher, ImapEndpoint("127.0.0.1", server.port, MB, "wrong", "NONE"), uidvalidity="", last_uid="", since=since)
            self.assertEqual(caught.exception.code, "AUTH_FAILED")
        with self.assertRaises(FetchError) as caught:
            fetch_all(fetcher, endpoint, uidvalidity="", last_uid="", since=since)
        self.assertEqual(caught.exception.code, "CONNECTION_FAILED")

    def test_oversized_mail_reads_only_the_beginning(self):
        with DevImapServer() as server, patch("apps.mailer.transport.imap.MAX_READ_BYTES", 100_000):
            imap_server.store(server.root, MB, mail_with_attachments(300_000))
            imap_server.store(server.root, MB, mail_with_attachments(1_000))
            endpoint = ImapEndpoint(host="127.0.0.1", port=server.port, username=MB, password="pw", security="NONE")
            result, (big, small) = fetch_all(ImapMailFetcher(), endpoint, uidvalidity="", last_uid="",
                                             since=date.today() - timedelta(days=7))
        self.assertEqual((len(big.raw_bytes), big.truncated, small.truncated, result.last_uid), (100_000, True, False, "2"))
        self.assertIsNotNone(big.received_at)
        parsed = parse_email(big.raw_bytes)
        self.assertEqual((parsed.message_id, parsed.in_reply_to, parsed.from_address), ("<big-1@x.example>", OID, "anna@x.example"))
        self.assertEqual((parsed.text, parsed.attachment_names), ("Please quote the attached drawings.", ["drawing-1.pdf"]))
        self.assertEqual(parse_email(small.raw_bytes).attachment_names, ["drawing-1.pdf", "drawing-2.pdf"])


@override_settings(OUTREACH_ENVIRONMENT="development", OUTREACH_DEV_IMAP_HOSTS=["imap-dev"], OUTREACH_MAILBOX_FERNET_KEYS=[TEST_KEY])
class InboundServiceTests(TestCase):
    def setUp(self):
        self.mailbox = Mailbox.objects.create(
            email_address=MB, display_name="Lily", username=MB, password_ciphertext=encrypt_password("pw"),
            smtp_host="mailpit", imap_host="imap-dev", imap_port=1143, imap_security=SecurityMode.NONE, imap_enabled=True)
        self.sent = OutboundMessage.objects.create(
            idempotency_key="k1", mailbox=self.mailbox, from_address=MB, to_address="anna@x.example", subject="Hi",
            status="SENT", sent_at=timezone.now(), message_id=OID)

    def store(self, raw, uid="1"):
        return store_message(self.mailbox, InboundRaw(uid=uid, raw_bytes=raw))

    def test_reply_is_matched_and_stored_once(self):
        raw = samples.reply(sender="Anna <anna@x.example>", to=MB, original_id=OID)
        inbound = self.store(raw)
        self.assertEqual((inbound.category, inbound.outbound_message, inbound.counterpart_email, inbound.from_name),
                         ("REPLY", self.sent, "anna@x.example", "Anna"))
        self.assertIn("Could you send me your catalogue", inbound.text_body)
        self.assertIsNone(self.store(raw))
        self.assertEqual(InboundMessage.objects.count(), 1)

    def test_reply_without_headers_matches_by_address_and_unknown_is_other(self):
        inbound = self.store(samples.reply(sender="anna@x.example", to=MB, original_id=""))
        self.assertEqual((inbound.category, inbound.outbound_message), ("REPLY", self.sent))
        stranger = self.store(samples.reply(sender="who@y.example", to=MB, original_id=""))
        self.assertEqual(stranger.category, "OTHER")
        self.assertIn("对不上", stranger.classify_reason)
        own = self.store(samples.reply(sender=MB, to=MB, original_id=OID))
        self.assertEqual(own.category, "OTHER")

    def test_bounces_and_unsubscribe_go_to_suppression(self):
        hard = self.store(samples.dsn_bounce(mailbox=MB, failed="anna@x.example", original_id=OID))
        self.assertEqual(Suppression.objects.get(email="anna@x.example").reason, "HARD_BOUNCE")
        self.assertIn("禁止发送名单", hard.action_taken)
        OutboundMessage.objects.create(idempotency_key="k2", mailbox=self.mailbox, from_address=MB, to_address="bob@x.example",
                                       subject="Hi", status="SENT", sent_at=timezone.now(), message_id="<orig-2@hitree.test>")
        for n in range(3):
            soft = self.store(samples.dsn_bounce(mailbox=MB, failed="bob@x.example", original_id="<orig-2@hitree.test>",
                                                 status="4.2.2", diagnostic=f"452 full {n}"))
            self.assertEqual(Suppression.objects.filter(email="bob@x.example").exists(), n == 2)
        self.assertIn("临时退信已 3 次", Suppression.objects.get(email="bob@x.example").detail)
        OutboundMessage.objects.create(idempotency_key="k3", mailbox=self.mailbox, from_address=MB, to_address="carl@x.example",
                                       subject="Hi", status="SENT", sent_at=timezone.now(), message_id="<orig-3@hitree.test>")
        self.store(samples.unsubscribe_request(sender="carl@x.example", to=MB, original_id="<orig-3@hitree.test>"))
        self.assertEqual(Suppression.objects.get(email="carl@x.example").reason, "UNSUBSCRIBE")
        # 退给从没发过的地址：不进名单
        other = self.store(samples.dsn_bounce(mailbox=MB, failed="never@x.example", original_id="<unknown@z>"))
        self.assertEqual(other.category, "OTHER")
        self.assertFalse(Suppression.objects.filter(email="never@x.example").exists())

    def test_reclassify(self):
        inbound = self.store(samples.reply(sender="anna@x.example", to=MB, original_id=OID, text="ok"))
        reclassify(inbound, "UNSUBSCRIBE")
        inbound.refresh_from_db()
        self.assertEqual((inbound.category, inbound.classified_by), ("UNSUBSCRIBE", "MANUAL"))
        self.assertTrue(Suppression.objects.filter(email="anna@x.example", reason="UNSUBSCRIBE").exists())

    def test_check_mailbox_progress_and_errors(self):
        now = timezone.now()
        fetcher = FakeMailFetcher({MB: [InboundRaw(uid=str(i), raw_bytes=samples.reply(sender="anna@x.example", to=MB, original_id=OID))
                                        for i in range(1, 4)]})
        result = check_mailbox(self.mailbox, fetcher=fetcher, now=now)
        self.mailbox.refresh_from_db()
        self.assertEqual((result.new_messages, self.mailbox.imap_last_uid, self.mailbox.imap_error_code), (3, "3", ""))
        self.assertEqual(check_mailbox(self.mailbox, fetcher=fetcher, now=now).new_messages, 0)

        failing = FakeMailFetcher(fail={MB: "AUTH_FAILED"})
        result = check_mailbox(self.mailbox, fetcher=failing, now=now)
        self.mailbox.refresh_from_db()
        self.assertEqual((result.error_code, self.mailbox.imap_error_code, self.mailbox.imap_last_uid), ("AUTH_FAILED", "AUTH_FAILED", "3"))

        Mailbox.objects.filter(pk=self.mailbox.pk).update(imap_host="imap.gmail.com")
        self.mailbox.refresh_from_db()
        result = check_mailbox(self.mailbox, fetcher=fetcher, now=now)
        self.assertEqual(result.error_code, "DEV_IMAP_HOST_NOT_ALLOWED")
        self.assertEqual(fetcher.calls, [MB, MB])  # 被闸门拦住，没有去连

    def test_progress_is_kept_when_reading_stops_halfway(self):
        mails = [InboundRaw(uid=str(i), raw_bytes=samples.reply(sender=f"a{i}@x.example", to=MB, original_id=OID)) for i in range(1, 4)]

        class Interrupted:
            def fetch(self, endpoint, *, on_message, **options):
                for raw in mails[:2]:
                    on_message("7", raw)
                raise FetchError("CONNECTION_FAILED", "断开")

        result = check_mailbox(self.mailbox, fetcher=Interrupted())
        self.mailbox.refresh_from_db()
        self.assertEqual((result.new_messages, result.error_code), (2, "CONNECTION_FAILED"))
        self.assertEqual((self.mailbox.imap_uidvalidity, self.mailbox.imap_last_uid), ("7", "2"))

    def test_oversized_mail_is_stored_and_marked(self):
        inbound = store_message(self.mailbox, InboundRaw(uid="1", raw_bytes=mail_with_attachments(300_000)[:100_000], truncated=True))
        self.assertEqual((inbound.category, inbound.outbound_message, inbound.text_body),
                         ("REPLY", self.sent, "Please quote the attached drawings."))
        self.assertEqual(inbound.attachment_names, ["drawing-1.pdf", "（邮件太大，后面的附件名没有读取）"])

    def test_claim_spreads_mailboxes(self):
        now = timezone.now()
        other = Mailbox.objects.create(email_address="b@hitree.test", display_name="B", username="b", smtp_host="mailpit",
                                       imap_host="imap-dev", imap_enabled=True)
        Mailbox.objects.create(email_address="off@hitree.test", display_name="C", username="c", smtp_host="mailpit", imap_host="imap-dev")
        first, second = claim_next_mailbox(now), claim_next_mailbox(now)
        self.assertEqual({first.pk, second.pk}, {self.mailbox.pk, other.pk})
        self.assertIsNone(claim_next_mailbox(now))
        self.assertIsNotNone(claim_next_mailbox(now + timedelta(minutes=3)))

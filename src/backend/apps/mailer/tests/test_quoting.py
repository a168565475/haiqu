from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from django.test import TestCase, override_settings

from apps.mailer import quoting
from apps.mailer.models import Mailbox, OutboundMessage, OutboundStatus, SecurityMode
from apps.mailer.queue import build_email, enqueue_message

BERLIN = ZoneInfo("Europe/Berlin")
MONDAY = datetime(2026, 12, 7, 9, 30, tzinfo=BERLIN)


@override_settings(OUTREACH_PUBLIC_BASE_URL="https://erp.example.com")
class QuotingTests(TestCase):
    """跟进信下面附上之前已经发出去的几封：最新的在上面，每封带发件人、时间、收件人、主题。"""

    def setUp(self):
        self._saved = dict(quoting._sources)
        self.mailbox = Mailbox.objects.create(email_address="lily@hitree.test", display_name="Lily Chen", username="",
                                              smtp_host="mailpit", smtp_security=SecurityMode.NONE, is_active=True)
        self.thread = []
        quoting.register_source("demo", lambda message: list(self.thread))

    def tearDown(self):
        quoting._sources.clear()
        quoting._sources.update(self._saved)

    def letter(self, n, *, sent_at=None, status=OutboundStatus.SENT, to="anna@acme.de", language="de", source="demo"):
        message = enqueue_message(mailbox=self.mailbox, to_address=to, subject=f"Betreff {n}", text_body=f"Hallo Anna,\n\nBrief {n}.\n\nLily",
                                  language_code=language, recipient_country="DE", idempotency_key=f"demo-{n}-{to}",
                                  source_system=source)
        if sent_at:
            OutboundMessage.objects.filter(pk=message.pk).update(status=status, sent_at=sent_at)
            message.refresh_from_db()
        self.thread.append(message)
        return message

    def test_newest_first_with_full_headers_and_unsubscribe_last(self):
        self.letter(1, sent_at=MONDAY)
        self.letter(2, sent_at=MONDAY + timedelta(days=3, hours=1))
        third = self.letter(3)
        text = build_email(third).text_body
        self.assertTrue(text.startswith("Hallo Anna,\n\nBrief 3.\n\nLily\n\n\n" + quoting.SEPARATOR + "\n"))
        self.assertEqual(text.count(quoting.SEPARATOR), 2)
        second_block = ("Von: Lily Chen <lily@hitree.test>\nGesendet: 2026-12-10 10:30\nAn: anna@acme.de\nBetreff: Betreff 2"
                        "\n\nHallo Anna,\n\nBrief 2.\n\nLily")
        first_block = ("Von: Lily Chen <lily@hitree.test>\nGesendet: 2026-12-07 09:30\nAn: anna@acme.de\nBetreff: Betreff 1"
                       "\n\nHallo Anna,\n\nBrief 1.\n\nLily")
        self.assertIn(second_block, text)
        self.assertIn(first_block, text)
        self.assertLess(text.index(second_block), text.index(first_block))
        self.assertLess(text.index(first_block), text.index("\n--\n"))  # 退订那行只在最后出现一次
        self.assertEqual(text.count("abmelden"), 1)

    def test_html_has_one_block_per_letter(self):
        self.letter(1, sent_at=MONDAY)
        second = self.letter(2)
        html = build_email(second, force_html=True).html_body
        self.assertEqual(html.count("border-top:1px solid"), 1)
        self.assertIn("<b>Betreff:</b> Betreff 1", html)
        self.assertIn("<b>Von:</b> Lily Chen &lt;lily@hitree.test&gt;", html)
        self.assertLess(html.index("Brief 2."), html.index("Brief 1."))
        self.assertLess(html.index("Brief 1."), html.index("abmelden"))

    def test_only_letters_really_sent_to_the_same_person(self):
        self.letter(1, sent_at=MONDAY, status=OutboundStatus.FAILED)
        self.letter(2)  # 还没发
        self.letter(3, sent_at=MONDAY, to="other@acme.de")
        fourth = self.letter(4)
        self.assertEqual(quoting.previous_messages(fourth), [])
        self.assertNotIn(quoting.SEPARATOR, build_email(fourth).text_body)

    def test_english_labels_and_untouched_without_source(self):
        self.letter(1, sent_at=MONDAY, language="en")
        second = self.letter(2, language="sv")  # 没有对应写法的语言用英文
        self.assertIn("From: Lily Chen <lily@hitree.test>\nSent: 2026-12-07 09:30\nTo: anna@acme.de\nSubject: Betreff 1",
                      build_email(second).text_body)
        other = self.letter(3, source="test_message")
        self.assertNotIn(quoting.SEPARATOR, build_email(other).text_body)

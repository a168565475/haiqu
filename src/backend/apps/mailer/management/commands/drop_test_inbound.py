from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from apps.mailer.devtools import imap_server, samples
from apps.mailer.models import OutboundMessage
from apps.mailer.safety import outreach_environment

KINDS = ["reply", "auto", "bounce", "soft-bounce", "plain-bounce", "unsubscribe", "complaint", "stranger"]


class Command(BaseCommand):
    help = ("仅开发环境：往本机测试收信服务器（imap-dev）放一封模拟邮件——客户回信、自动回复、退信、退订、投诉、陌生人来信。"
            "默认回的是发给 --contact 的最近一封信。生产环境拒绝执行。")

    def add_arguments(self, parser):
        parser.add_argument("kind", choices=KINDS)
        parser.add_argument("--contact", required=True, help="对方邮箱（我们发过信的收件人；stranger 时为陌生发件人）")
        parser.add_argument("--mailbox", default="", help="收件邮箱；不填用发给对方那封信的发件地址")
        parser.add_argument("--text", default="", help="回信正文（reply 时可用）")

    def handle(self, *args, **options):
        if outreach_environment() == "production":
            raise CommandError("生产环境不能放模拟邮件。")
        contact = options["contact"].strip().lower()
        sent = OutboundMessage.objects.filter(to_address=contact, sent_at__isnull=False).order_by("-sent_at").first()
        kind = options["kind"]
        if sent is None and kind != "stranger":
            raise CommandError(f"没有发给 {contact} 的已发出邮件；先让开发信发出第 1 封（或用 stranger）。")
        mailbox = options["mailbox"] or (sent.from_address if sent else "")
        if not mailbox:
            raise CommandError("请用 --mailbox 指定收件邮箱。")
        original = sent.message_id if sent else ""
        builders = {
            "reply": lambda: samples.reply(sender=contact, to=mailbox, original_id=original,
                                           **({"text": options["text"]} if options["text"] else {})),
            "auto": lambda: samples.auto_reply(sender=contact, to=mailbox, original_id=original),
            "bounce": lambda: samples.dsn_bounce(mailbox=mailbox, failed=contact, original_id=original),
            "soft-bounce": lambda: samples.dsn_bounce(mailbox=mailbox, failed=contact, original_id=original, status="4.2.2",
                                                      diagnostic="smtp; 452 4.2.2 Mailbox full"),
            "plain-bounce": lambda: samples.plain_bounce(mailbox=mailbox, failed=contact),
            "unsubscribe": lambda: samples.unsubscribe_request(sender=contact, to=mailbox, original_id=original),
            "complaint": lambda: samples.complaint(mailbox=mailbox, complainer=contact, original_id=original),
            "stranger": lambda: samples.reply(sender=contact, to=mailbox, original_id="", subject="Question about your products",
                                              text="Hello, do you make teak furniture?", quote=False),
        }
        uid = imap_server.store(Path(settings.OUTREACH_DEV_IMAP_DIR), mailbox, builders[kind]())
        self.stdout.write(f"已放入 {mailbox} 的测试收件箱（第 {uid} 封，{kind}）。点「测试收信」或等 worker 读信。")

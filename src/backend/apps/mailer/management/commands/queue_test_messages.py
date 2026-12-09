from uuid import uuid4

from django.core.management.base import BaseCommand, CommandError

from apps.mailer.models import Mailbox, SecurityMode
from apps.mailer.queue import enqueue_message
from apps.mailer.safety import outreach_environment

DEV_MAILBOX = "outreach-dev@hitree.test"


class Command(BaseCommand):
    help = "仅开发环境：排几封测试信，发到本机 Mailpit 测试收件箱。生产环境拒绝执行。"

    def add_arguments(self, parser):
        parser.add_argument("--count", type=int, default=3)
        parser.add_argument("--to", default="", help="收件地址；不填则依次用 buyer1@example.com、buyer2@example.com…")
        parser.add_argument("--country", default="", help="收件人国家代码，如 DE；不填用默认时区")

    def handle(self, *args, **options):
        if outreach_environment() == "production":
            raise CommandError("生产环境不能排测试信。")
        if not 1 <= options["count"] <= 50:
            raise CommandError("--count 必须在 1..50 之间。")
        mailbox, created = Mailbox.objects.get_or_create(
            email_address=DEV_MAILBOX,
            defaults={
                "display_name": "Hitree Outreach (Dev)", "username": "", "smtp_host": "mailpit", "smtp_port": 1025,
                "smtp_security": SecurityMode.NONE, "is_active": True, "daily_limit": 40,
            },
        )
        if created:
            self.stdout.write(f"已创建本机测试发件地址 {DEV_MAILBOX}（发到 mailpit:1025）")
        batch = uuid4().hex[:8]
        for index in range(1, options["count"] + 1):
            to = options["to"] or f"buyer{index}@example.com"
            enqueue_message(
                mailbox=mailbox, to_address=to, recipient_country=options["country"],
                subject=f"[测试 {batch}-{index}] Outdoor furniture from Hitree",
                text_body=f"Hello,\n\nThis is test message {index} of batch {batch}.\n\nBest regards,\nHitree",
                reply_to="sales-dev@hitree.test", idempotency_key=f"dev-test:{batch}:{index}",
            )
        self.stdout.write(f"已排 {options['count']} 封测试信（批次 {batch}）。运行 run_outreach_worker 发送。")

import time

from django.core.management.base import BaseCommand, CommandError
from django.db import close_old_connections

from apps.workflow.factory_notifications import process_due_reminders


class Command(BaseCommand):
    help = "按截止时间检查厂长工作安排，登记到期催办。不会直接发送企业微信。"

    def add_arguments(self, parser):
        mode = parser.add_mutually_exclusive_group(required=True)
        mode.add_argument("--once", action="store_true", help="执行一次检查")
        mode.add_argument("--watch", action="store_true", help="常驻检查")
        parser.add_argument("--limit", type=int, default=100, help="每次最多检查 1 到 500 项")
        parser.add_argument("--interval", type=int, default=60, help="常驻检查间隔 1 到 3600 秒")

    def handle(self, *args, **options):
        if not 1 <= options["limit"] <= 500 or not 1 <= options["interval"] <= 3600:
            raise CommandError("--limit 必须在 1 到 500 之间，--interval 必须在 1 到 3600 之间。")
        try:
            while True:
                close_old_connections()
                count = process_due_reminders(limit=options["limit"])
                if count or options["once"]:
                    self.stdout.write(f"已登记 {count} 项厂长工作到期催办。")
                if options["once"]:
                    return
                time.sleep(options["interval"])
        except KeyboardInterrupt:
            self.stdout.write("已停止检查厂长工作安排。")
        finally:
            close_old_connections()

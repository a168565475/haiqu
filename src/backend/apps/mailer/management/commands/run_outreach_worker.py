import time
from uuid import uuid4

from django.core.management.base import BaseCommand, CommandError
from django.db import close_old_connections

from apps.mailer.safety import outreach_environment
from apps.mailer.worker import process_tick


class Command(BaseCommand):
    help = "处理获客模块的后台任务（发送、收信、生成草稿）；默认单轮，--watch 常驻。"

    def add_arguments(self, parser):
        parser.add_argument("--watch", action="store_true")
        parser.add_argument("--interval", type=int, default=5)

    def handle(self, *args, **options):
        if not 1 <= options["interval"] <= 60:
            raise CommandError("--interval 必须在 1..60 秒之间。")
        outreach_environment()  # 配置错误时立即失败
        owner_id = uuid4()
        try:
            while True:
                close_old_connections()
                processed = process_tick(owner_id)
                if not options["watch"]:
                    self.stdout.write("PROCESSED" if processed else "IDLE")
                    break
                time.sleep(options["interval"])
        except KeyboardInterrupt:
            self.stdout.write("STOPPED")
        finally:
            close_old_connections()

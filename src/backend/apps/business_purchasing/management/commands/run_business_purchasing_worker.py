"""业务采购的后台程序：每天早上九点以后发一次提醒。"""
import time

from django.core.management.base import BaseCommand
from django.db import DatabaseError, close_old_connections
from django.utils import timezone

from apps.business_purchasing.reminders import digests, rule, run_if_due, send_today


class Command(BaseCommand):
    help = "业务采购提醒：默认只列出今天会发给谁；--execute 马上发一次；--watch 常驻，每天早上九点以后发"

    def add_arguments(self, parser):
        parser.add_argument("--execute", action="store_true")
        parser.add_argument("--watch", action="store_true")
        parser.add_argument("--interval", type=int, default=60)

    def handle(self, *args, execute, watch, interval, **options):
        if watch:
            self._watch(max(interval, 5))
        elif execute:
            self.stdout.write(f"发了 {send_today()} 个人")
        else:
            setting = rule()
            for person, title, body in digests(timezone.localdate(), setting, last_run_on=setting.last_run_on):
                self.stdout.write(f"{person.display_name}\n  {title}\n  " + body.replace("\n", "\n  "))

    def _watch(self, interval):
        self.stdout.write("STARTED")
        while True:
            close_old_connections()
            try:
                if (sent := run_if_due()) is not None:
                    self.stdout.write(f"发了 {sent} 个人")
                    self.stdout.flush()
            except DatabaseError as error:  # 数据库重启时等下一轮，不退出
                self.stderr.write(f"这一轮没跑成：{error}")
            time.sleep(interval)

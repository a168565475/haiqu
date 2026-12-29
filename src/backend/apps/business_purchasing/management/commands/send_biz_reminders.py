"""业务采购提醒。每天自动发由通知后台（process_notification_deliveries --watch）负责，这里给人手动看、手动补发。"""
from django.core.management.base import BaseCommand
from django.utils import timezone

from apps.business_purchasing.reminders import digests, rule, send_today


class Command(BaseCommand):
    help = "业务采购提醒：默认只列出今天会发给谁；--execute 马上发一次（同一天不会重复发）"

    def add_arguments(self, parser):
        parser.add_argument("--execute", action="store_true")

    def handle(self, *args, execute, **options):
        if execute:
            self.stdout.write(f"发了 {send_today()} 个人")
            return
        setting = rule()
        for person, title, body in digests(timezone.localdate(), setting, last_run_on=setting.last_run_on):
            self.stdout.write(f"{person.display_name}\n  {title}\n  " + body.replace("\n", "\n  "))

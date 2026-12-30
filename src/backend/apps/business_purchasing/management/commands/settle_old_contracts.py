"""给导进来的旧合同按交期定真实状态：没到的是进行中，过了的算已完成。默认只看，加 --execute 才改。"""
from collections import Counter

from django.core.management.base import BaseCommand
from django.utils import timezone

from apps.business_purchasing.contract_import import due_date, real_status, settle
from apps.business_purchasing.models import BizOrder, OrderStatus


class Command(BaseCommand):
    help = "旧合同按交期定状态（默认只预览）"

    def add_arguments(self, parser):
        parser.add_argument("--execute", action="store_true")
        parser.add_argument("--list", action="store_true", help="逐张列出")

    def handle(self, *args, execute, **options):
        today = timezone.localdate()
        # 只动导入以后没人改过状态、没登记过东西的
        rows = BizOrder.objects.exclude(imported_from="").filter(status=OrderStatus.COMPLETED, payments=None, shipments=None, invoices=None).prefetch_related("batches").order_by("signed_on")
        counts, fixed = Counter(), []
        for order in rows:
            status, day = real_status(order, today)
            counts[OrderStatus(status).label] += 1
            if day:
                fixed.append(f"  {order.order_no} 签约 {order.signed_on}，交期 {order.delivery_on} 改成 {day}")
            if options["list"]:
                self.stdout.write(f"  {order.order_no} 签约 {order.signed_on} 交期 {due_date(order)}{'（按文字估的）' if not order.delivery_on else ''} {OrderStatus(status).label}")
            if execute:
                settle(order, today)
        self.stdout.write("，".join(f"{label} {count} 张" for label, count in counts.items()) or "没有要定的")
        if fixed:
            self.stdout.write("年份写错、一起改的：\n" + "\n".join(fixed))
        self.stdout.write("已写入。" if execute else "只是预览，没有写入。确认后加 --execute。")

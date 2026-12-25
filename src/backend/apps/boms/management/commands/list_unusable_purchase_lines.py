"""只读检查：已确认的 BOM 里，哪些行采购用不了、缺什么。不改任何数据。"""
from django.core.management.base import BaseCommand

from apps.boms.models import Bom
from apps.procurement.purchase_line_check import unusable_purchase_lines


class Command(BaseCommand):
    help = "列出已确认 BOM 中采购用不了的行（只读）"

    def handle(self, *args, **options):
        checked = Bom.objects.filter(status="VERIFIED", archived_at__isnull=True)
        found = unusable_purchase_lines(checked)
        for bom, lines in sorted(found.items(), key=lambda item: (item[0].production_task.task_number, item[0].bom_number)):
            for line in lines:
                self.stdout.write("\t".join((bom.production_task.task_number, bom.product_name_snapshot,
                                              bom.bom_number, line.message)))
        self.stdout.write(f"共检查 {checked.count()} 张已确认的 BOM，{len(found)} 张有问题，{sum(map(len, found.values()))} 行。")

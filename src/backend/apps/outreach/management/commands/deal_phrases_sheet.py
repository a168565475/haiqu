"""第八阶段话术审核表：--export 导出 Excel 给客户审；--apply 把审完的表写回 stage8_tags.json（开发机上用，改完走 PR）。"""
from django.core.management.base import BaseCommand, CommandError

from apps.outreach.assistant import phrase_sheet


class Command(BaseCommand):
    help = "第八阶段话术审核表：导出给客户审，或把审完的表写回资料文件。"

    def add_arguments(self, parser):
        group = parser.add_mutually_exclusive_group(required=True)
        group.add_argument("--export", metavar="XLSX", help="导出到这个文件")
        group.add_argument("--apply", metavar="XLSX", help="读这个审完的表，写回 stage8_tags.json")

    def handle(self, *args, **options):
        try:
            if options["export"]:
                count = phrase_sheet.export(options["export"])
                self.stdout.write(self.style.SUCCESS(f"已导出 {count} 条。"))
                return
            result = phrase_sheet.apply(options["apply"])
        except phrase_sheet.SheetError as exc:
            raise CommandError(str(exc)) from exc
        self.stdout.write(self.style.SUCCESS(f"已写回：改了决定 {result['decided']} 条，改了场合 {result['retagged']} 条。"))

import json

from django.core.management.base import BaseCommand, CommandError
from django.core.serializers.json import DjangoJSONEncoder

from apps.inventory.consumable_history import (
    ConsumableLedgerError,
    import_consumable_ledger,
    preview_consumable_ledger,
    process_counts,
    read_consumable_ledger,
    read_count_sheet,
)
from apps.inventory.ledger_xlsx import LedgerXlsxError
from apps.organizations.models import Employee


class Command(BaseCommand):
    help = "预检或导入工厂耗材台账。主导入与填回的盘点表分两次运行，默认只读。"

    def add_arguments(self, parser):
        parser.add_argument("workbook", nargs="?", help="含入库、出库表的 XLSX，盘点时不填")
        parser.add_argument("--outbound-workbook")
        parser.add_argument("--fixes", help="坏格子 JSON 数组，每项包含 row、field、from、to")
        parser.add_argument("--skip-rows", default="", help="仅跳过明确指定的行，例如 IN:2,OUT:3")
        parser.add_argument("--count-sheet", help="主台账预检时导出待填写的盘点清单 XLSX")
        parser.add_argument("--counts", help="单独预检或导入填好实际数量的盘点清单 XLSX")
        parser.add_argument("--apply", action="store_true")
        parser.add_argument("--expected-sha256", action="append", help="按预检 source_sha256 顺序逐个指定，含修正文件")
        parser.add_argument("--audit-employee-code")

    def handle(self, *args, **options):
        if options["counts"]:
            if any(options[key] for key in ("workbook", "outbound_workbook", "fixes", "skip_rows", "count_sheet")):
                raise CommandError("--counts 须单独运行，不可同时指定主台账参数。")
        elif not options["workbook"]:
            raise CommandError("请指定主台账 XLSX，或用 --counts 指定盘点清单。")
        if options["count_sheet"] and options["apply"]:
            raise CommandError("--count-sheet 仅用于预检。")

        try:
            if options["counts"]:
                counts, hashes = read_count_sheet(options["counts"])
            else:
                rows, hashes = read_consumable_ledger(
                    options["workbook"], options["outbound_workbook"], fixes=options["fixes"],
                )
            actor = None
            if options["apply"]:
                if options["expected_sha256"] != hashes or not options["audit_employee_code"]:
                    raise ConsumableLedgerError("正式导入须核对原文件指纹并指定审计员工。")
                actor = Employee.objects.get(
                    employee_code=options["audit_employee_code"], status="ACTIVE",
                    archived_at__isnull=True, user__is_active=True, user__is_superuser=True,
                )
            if options["counts"]:
                result = process_counts(counts, hashes[0], audit_actor=actor)
            elif options["apply"]:
                result = import_consumable_ledger(rows, skip_rows=options["skip_rows"], audit_actor=actor)
            else:
                result = preview_consumable_ledger(
                    rows, skip_rows=options["skip_rows"], count_sheet=options["count_sheet"],
                )
        except (ConsumableLedgerError, LedgerXlsxError, Employee.DoesNotExist, json.JSONDecodeError,
                UnicodeDecodeError, OSError) as exc:
            raise CommandError(str(exc)) from exc
        self.stdout.write(json.dumps({**result, "source_sha256": hashes}, cls=DjangoJSONEncoder, ensure_ascii=False))

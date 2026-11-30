import json
from zipfile import BadZipFile

from django.core.management.base import BaseCommand, CommandError
from openpyxl.utils.exceptions import InvalidFileException

from apps.inventory.consumable_history import (
    ConsumableLedgerError,
    import_consumable_ledger,
    preview_consumable_ledger,
    read_consumable_ledger,
)
from apps.organizations.models import Employee


class Command(BaseCommand):
    help = "预检或导入工厂耗材工具收发台账。默认只读，写入须核对原文件指纹和审计员工。"

    def add_arguments(self, parser):
        parser.add_argument("workbook")
        parser.add_argument("--outbound-workbook")
        parser.add_argument("--apply", action="store_true")
        parser.add_argument("--expected-sha256", action="append")
        parser.add_argument("--audit-employee-code")

    def handle(self, *args, **options):
        files = [options["workbook"]]
        if options["outbound_workbook"]:
            files.append(options["outbound_workbook"])
        try:
            rows, hashes = read_consumable_ledger(*files)
            if options["apply"]:
                if options["expected_sha256"] != hashes or not options["audit_employee_code"]:
                    raise ConsumableLedgerError("正式导入须核对原文件指纹并指定审计员工。")
                actor = Employee.objects.get(
                    employee_code=options["audit_employee_code"], status="ACTIVE",
                    archived_at__isnull=True, user__is_active=True, user__is_superuser=True,
                )
                result = import_consumable_ledger(rows, audit_actor=actor)
            else:
                result = preview_consumable_ledger(rows)
        except (ConsumableLedgerError, Employee.DoesNotExist, BadZipFile, InvalidFileException, OSError) as exc:
            raise CommandError(str(exc)) from exc
        self.stdout.write(json.dumps({**result, "source_sha256": hashes}, ensure_ascii=False))

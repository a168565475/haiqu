import json

from django.core.management.base import BaseCommand, CommandError
from rest_framework.exceptions import APIException

from apps.inventory.finished_history import fill_names, fill_produced, process_ledger, read_finished_ledger, read_options
from apps.organizations.models import Employee


class Command(BaseCommand):
    help = "成品历史台账，默认只读预检；正式导入须核对完整文件指纹并指定审计员工。"

    def add_arguments(self, parser):
        parser.add_argument("workbook")
        parser.add_argument("--fill-produced", action="store_true", help="只核对或补填原表已导旧单的已做完标记")
        parser.add_argument("--fill-names", action="store_true", help="只核对或补填原表已导旧单的空白品名")
        parser.add_argument("--report")
        parser.add_argument("--colors", help="按单号指定原表颜色到任务款颜色的 JSON 对照文件")
        parser.add_argument("--as-history", help="明确按旧货导入的在办单号，多个用英文逗号分隔")
        parser.add_argument("--apply", action="store_true")
        parser.add_argument("--expected-sha256")
        parser.add_argument("--expected-colors-sha256", help="使用 --colors 写入时须提供预检的 colors_sha256")
        parser.add_argument("--audit-employee-code")

    def handle(self, *args, **options):
        if options["fill_produced"] and options["fill_names"]:
            raise CommandError("--fill-names 不能与 --fill-produced 混用。")
        fill = options["fill_produced"] or options["fill_names"]
        if fill and any(options[name] is not None for name in (
            "report", "colors", "as_history", "expected_colors_sha256",
        )):
            raise CommandError("补填参数不能与核对清单、颜色对照或按旧货导参数混用。")
        try:
            choices = read_options(options["colors"], options["as_history"])
            ledger = read_finished_ledger(options["workbook"])
            actor = None
            if fill and options["expected_sha256"] not in (None, ledger.sha256):
                raise CommandError("补填原表与提供的 SHA-256 不符。")
            if options["apply"]:
                if options["report"]:
                    raise CommandError("请在只读预检时生成核对清单。")
                if options["expected_sha256"] != ledger.sha256 or not options["audit_employee_code"]:
                    raise CommandError("正式导入须核对原表完整 SHA-256 并指定审计员工。")
                if options["expected_colors_sha256"] != choices.colors_sha256:
                    raise CommandError("颜色对照文件与预检指纹不符，请核对 --colors 和 --expected-colors-sha256。")
                actor = Employee.objects.select_related("user").get(
                    employee_code=options["audit_employee_code"], status="ACTIVE", archived_at__isnull=True,
                    user__is_active=True, user__is_superuser=True,
                )
            if options["fill_names"]:
                result = fill_names(ledger, audit_actor=actor)
            elif options["fill_produced"]:
                result = fill_produced(ledger, audit_actor=actor)
            else:
                result = process_ledger(ledger, audit_actor=actor, report=options["report"], options=choices)
        except Employee.DoesNotExist as exc:
            raise CommandError("请指定绑定启用超级管理员账号的在职审计员工。") from exc
        except (ValueError, OSError, APIException) as exc:
            raise CommandError(str(exc)) from exc
        self.stdout.write(json.dumps(result, ensure_ascii=False, indent=2))

"""从本机整理好的 JSON 导入旧合同。客户资料不进代码库。默认只检查，加 --execute 才写。"""
import json
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.business_purchasing.contract_import import check, create


class Command(BaseCommand):
    help = "导入业务采购的旧合同，都算已完成（默认只预览；同一份文件重跑不会重复）"

    def add_arguments(self, parser):
        parser.add_argument("--file", required=True)
        parser.add_argument("--execute", action="store_true")

    @transaction.atomic
    def handle(self, *args, file, execute, **options):
        try:
            rows = json.loads(Path(file).read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise CommandError(f"文件读不了：{exc}") from exc
        ready, skipped, unknown = check(rows)
        self.stdout.write(f"共 {len(rows)} 份，能导 {len(ready)} 份，不导 {len(skipped)} 份")
        for name, reason in skipped:
            self.stdout.write(f"  不导：{name}（{reason}）")
        if unknown:
            self.stdout.write(f"  业务员对不上、会空着：{'、'.join(sorted(unknown))}")
        if not execute:
            self.stdout.write("只是预览，没有写入。确认后加 --execute。")
            return
        for item in ready:
            create(*item)
        self.stdout.write(f"已导入 {len(ready)} 份")

"""从旧 CRM 的 SQLite 副本导入线索。只读打开旧库；可重复执行。

用法：python manage.py import_legacy_crm --source /legacy-crm/development.db [--owner-map owners.json] [--dry-run]

owners.json 为旧业务员名到 ERP 员工编号的对应表，如 {"Jason": "E0001"}；不给则只记录首位发信人、不分配负责人。
"""
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from apps.outreach.legacy_import import load_owner_map, run_import


class Command(BaseCommand):
    help = "从旧 CRM 的 SQLite 副本导入公司、联系人、禁止发送名单、已发送记录和进行中的序列（只读旧库，可重复执行）"

    def add_arguments(self, parser):
        parser.add_argument("--source", required=True, help="旧 CRM 的 SQLite 文件路径")
        parser.add_argument("--dry-run", action="store_true", help="只统计，不写入数据库")
        parser.add_argument("--owner-map", help="旧业务员名 → ERP 员工编号的 JSON 文件")
        parser.add_argument("--show-unmapped-countries", action="store_true", help="列出未能识别的国家写法")

    def handle(self, *args, **options):
        path = Path(options["source"])
        if not path.is_file():
            raise CommandError(f"找不到旧库文件：{path}")
        try:
            owner_map = load_owner_map(options["owner_map"])
        except (OSError, ValueError) as exc:
            raise CommandError(str(exc)) from exc
        stats, history = run_import(path, dry_run=options["dry_run"], owner_map=owner_map)
        self.stdout.write("【试运行，未写入】" if options["dry_run"] else "【已写入】")
        for line in stats.lines() + history.lines():
            self.stdout.write(line)
        if options["show_unmapped_countries"]:
            for raw, count in stats.unmapped_countries.most_common():
                self.stdout.write(f"  {count:>4}  {raw}")

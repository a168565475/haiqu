"""从旧 CRM 的 SQLite 副本导入拦截名单（退信/停发 + 已发过开发信的邮箱）。只读旧库，可重复执行。

用法：python manage.py import_legacy_blocklist --source /legacy-crm/development.db [--dry-run]
"""
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from apps.outreach.legacy_import import import_blocklist


class Command(BaseCommand):
    help = "从旧 CRM 导入禁止发送名单：退信/停发邮箱与旧系统发过开发信的邮箱（D14）"

    def add_arguments(self, parser):
        parser.add_argument("--source", required=True, help="旧 CRM 的 SQLite 文件路径")
        parser.add_argument("--dry-run", action="store_true", help="只统计，不写入数据库")

    def handle(self, *args, **options):
        path = Path(options["source"])
        if not path.is_file():
            raise CommandError(f"找不到旧库文件：{path}")
        stats = import_blocklist(path, dry_run=options["dry_run"])
        self.stdout.write("【试运行，未写入】" if options["dry_run"] else "【已写入】")
        for line in stats.lines():
            self.stdout.write(line)

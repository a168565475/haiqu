"""从旧 CRM 搬发件邮箱和授权码（D26）。默认只出对照表，加 --apply 才写入。授权码不会显示。

用法（在能读到旧 CRM 数据库和密钥文件的机器上）：
  python manage.py import_legacy_mailboxes --source /legacy-crm/company_crm.db --key-file /legacy-crm/.mail_credentials.key
  python manage.py import_legacy_mailboxes ... --check-login                    # 顺便试登录（不发信）
  python manage.py import_legacy_mailboxes ... --map a@cnhitree.com=E0012 --apply
"""
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from apps.outreach import legacy_mailboxes


class Command(BaseCommand):
    help = "从旧 CRM 导入发件邮箱（含授权码），默认只预览"

    def add_arguments(self, parser):
        parser.add_argument("--source", required=True, help="旧 CRM 的 SQLite 数据库（data/company_crm.db）")
        parser.add_argument("--key-file", help="旧 CRM 的邮箱密钥文件（data/.mail_credentials.key）")
        parser.add_argument("--map", action="append", default=[], metavar="邮箱=员工编号",
                            help="手动指定邮箱归哪个 ERP 员工，可写多次")
        parser.add_argument("--check-login", action="store_true", help="试登录发信 / 收信服务器（不发信）")
        parser.add_argument("--apply", action="store_true", help="写入；不加只预览")

    def handle(self, *args, **options):
        source = Path(options["source"])
        if not source.is_file():
            raise CommandError(f"找不到旧库文件：{source}")
        key_file = Path(options["key_file"]) if options.get("key_file") else None
        if key_file and not key_file.is_file():
            raise CommandError(f"找不到密钥文件：{key_file}")
        mapping = {}
        for item in options["map"]:
            email, _, code = item.partition("=")
            if not email or not code:
                raise CommandError(f"--map 格式是 邮箱=员工编号：{item}")
            mapping[email.strip().lower()] = code.strip()
        try:
            rows = legacy_mailboxes.read_rows(source, key_file, mapping)
        except ValueError as exc:
            raise CommandError("密钥文件格式不对") from exc
        if options["check_login"]:
            from .outreach_preflight import imap_login, smtp_login

            legacy_mailboxes.check_logins(rows, smtp_login, imap_login)
        created = legacy_mailboxes.save(rows) if options["apply"] else 0
        self.stdout.write(f"【已导入 {created} 个，发信和收信都关着】" if options["apply"] else "【预览，未写入；确认后加 --apply】")
        for line in legacy_mailboxes.report(rows):
            self.stdout.write(line)

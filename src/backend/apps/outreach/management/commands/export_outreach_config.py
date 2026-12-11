"""把本机已配好的获客设置（含 OpenAI Key、Hunter / Snov 密钥、邮箱授权码）导出成文件，搬到正式服务器用。见 config_transfer。"""
from django.core.management.base import BaseCommand, CommandError

from apps.outreach import config_transfer


class Command(BaseCommand):
    help = "导出获客设置：一个设置文件 + 一个搬家密钥文件（都 600 权限，分开传、用完删）。不打印任何密钥。"

    def add_arguments(self, parser):
        parser.add_argument("--output", required=True, help="设置文件路径（不能已存在）")
        parser.add_argument("--key-output", required=True, help="搬家密钥文件路径（不能已存在）")

    def handle(self, *args, **options):
        try:
            result = config_transfer.export(options["output"], options["key_output"])
        except config_transfer.TransferError as exc:
            raise CommandError(str(exc)) from exc
        self.stdout.write(f"AI 型号：{result['ai_model'] or '—'}")
        self.stdout.write("OpenAI Key：" + ("、".join(result["ai_keys"]) or "无"))
        self.stdout.write("带密钥的渠道：" + ("、".join(result["channels_with_key"]) or "无"))
        self.stdout.write("启用的渠道：" + ("、".join(result["channels_enabled"]) or "无"))
        self.stdout.write("邮箱：" + ("；".join(result["mailboxes"]) or "无"))
        self.stdout.write(self.style.SUCCESS("已导出。两个文件分开传到服务器，导入后删掉。"))

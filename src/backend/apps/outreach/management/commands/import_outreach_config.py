"""在正式服务器上导入 export_outreach_config 导出的获客设置。默认只预览，加 --apply 才写入。见 config_transfer。"""
from django.core.management.base import BaseCommand, CommandError

from apps.outreach import config_transfer


class Command(BaseCommand):
    help = "导入获客设置（密钥用本机 OUTREACH_MAILBOX_FERNET_KEYS 重新加密）。不打印任何密钥。"

    def add_arguments(self, parser):
        parser.add_argument("--input", required=True, help="设置文件")
        parser.add_argument("--key-file", required=True, help="搬家密钥文件")
        parser.add_argument("--map", action="append", default=[], metavar="邮箱=员工编号",
                            help="指定邮箱的负责人（可重复）")
        parser.add_argument("--apply", action="store_true", help="写入；不加只预览")

    def handle(self, *args, **options):
        mapping = {}
        for item in options["map"]:
            email, sep, code = item.partition("=")
            if not sep or not email.strip() or not code.strip():
                raise CommandError(f"--map 写法是 邮箱=员工编号：{item}")
            mapping[email] = code
        try:
            lines = config_transfer.import_config(options["input"], options["key_file"], mapping=mapping,
                                                  apply=options["apply"])
        except (config_transfer.TransferError, OSError, ValueError) as exc:
            raise CommandError(str(exc)) from exc
        for line in lines:
            self.stdout.write(line)
        if options["apply"]:
            self.stdout.write(self.style.SUCCESS("已写入。现在可以删掉两个文件。"))
        else:
            self.stdout.write(self.style.WARNING("只是预览，没有写入。确认无误后加 --apply。"))

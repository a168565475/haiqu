from django.core.management.base import BaseCommand, CommandError
from rest_framework.exceptions import APIException

from apps.workshop_reporting.training import create_campaign, delete_campaign, read_campaign
from apps.workshop_reporting.training_database import management_revision
from apps.workshop_reporting.training_snapshot import DIRECTORS


class Command(BaseCommand):
    help = "准备、查看或精确删除独立的车间训练副本。"

    def add_arguments(self, parser):
        parser.add_argument("action", choices=["create", "status", "delete"])
        parser.add_argument("--task")
        for category in DIRECTORS:
            parser.add_argument("--" + category.lower(), help="本车间主管的 ERP 员工编号")
        parser.add_argument("--etag", help="要物理删除的副本版本，包含双引号")

    def handle(self, *args, **options):
        if options["action"] == "create":
            codes = {c: options[c.lower()] for c in DIRECTORS}
            if not options["task"] or not all(codes.values()):
                raise CommandError("请指定任务单和三个车间主管的员工编号。")
            campaign = create_campaign(options["task"], codes)
        elif options["action"] == "delete":
            try:
                delete_campaign(options["etag"])
            except APIException as exc:
                raise CommandError(str(exc.detail)) from exc
            self.stdout.write("已物理删除训练副本及三个账号的训练进度。")
            return
        else:
            campaign = read_campaign()
        if not campaign:
            self.stdout.write("未创建训练副本。")
            return
        self.stdout.write(f'训练副本 {management_revision(campaign)}，共有 {len(campaign["members"])} 个学员。')

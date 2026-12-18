"""每日定时/手工同步企业微信考勤（含自动同步员工档案）并可选推送企微日报。

推荐 cron 配置（宿主机或定时容器，北京时间）：
  55 20 * * * docker compose exec -T backend python manage.py sync_wecom_attendance --push
  30 23 * * * docker compose exec -T backend python manage.py sync_wecom_attendance
"""
import json

from django.core.management.base import BaseCommand
from django.utils import timezone

from apps.attendance.source import BEIJING
from apps.attendance.workbench_services import (
    build_nightly_report_text,
    run_quick_sync,
    send_nightly_attendance_push,
)


class Command(BaseCommand):
    help = "同步企业微信考勤（联动自动建档员工）并可选推送每晚考勤日报。"

    def add_arguments(self, parser):
        parser.add_argument("--month", default="", help="目标月份 YYYY-MM（默认当前北京时间月份）")
        parser.add_argument(
            "--no-sync-employees",
            action="store_true",
            help="跳过同步企业微信员工档案（默认会自动建档/更新员工）",
        )
        parser.add_argument(
            "--push",
            action="store_true",
            help="同步完成后推送企业微信当日考勤异常日报",
        )
        parser.add_argument(
            "--push-to",
            default="",
            help="指定接收推送的企业微信 userid（逗号分隔），不传则读取工作台配置",
        )
        parser.add_argument(
            "--dry-run-push",
            action="store_true",
            help="仅预览日报文本，不实际发送企微消息",
        )

    def handle(self, *args, **options):
        now = timezone.now().astimezone(BEIJING)
        month = (options["month"] or "").strip() or now.strftime("%Y-%m")
        sync_employees = not options["no_sync_employees"]

        result = run_quick_sync(month, sync_employees=sync_employees)
        self.stdout.write(self.style.SUCCESS(f"考勤同步完成：{json.dumps(result, ensure_ascii=False)}"))

        if options["dry_run_push"]:
            self.stdout.write("\n--- 考勤日报预览 ---\n" + build_nightly_report_text(month=month))
            return

        if options["push"]:
            raw_to = (options["push_to"] or "").strip()
            recipients = [u.strip() for u in raw_to.split(",") if u.strip()] if raw_to else None
            push_res = send_nightly_attendance_push(user_ids=recipients, month=month)
            self.stdout.write(self.style.SUCCESS(f"日报推送结果：{json.dumps(push_res, ensure_ascii=False)}"))

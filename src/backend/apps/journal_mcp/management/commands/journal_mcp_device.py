"""受信任运维会话使用，配对码只能经安全管道交给本人。"""
import json
import sys
from uuid import UUID

from django.core.management.base import BaseCommand, CommandError
from django.views.decorators.debug import sensitive_variables
from rest_framework.exceptions import PermissionDenied

from apps.organizations.models import Employee
from ...services import issue_invite, revoke_device


class Command(BaseCommand):
    help = "单独签发或吊销本人日报 MCP 设备，不修改已有日报 OAuth 授权。"

    def add_arguments(self, parser):
        parser.add_argument("operation", choices=("issue", "revoke"))
        parser.add_argument("employee_id", type=UUID)

    @sensitive_variables()
    def handle(self, operation, employee_id, **options):
        employee = Employee.objects.filter(pk=employee_id).first()
        if not employee:
            raise CommandError("找不到指定账号。")
        if operation == "revoke":
            self.stdout.write(str(revoke_device(employee)))
            return
        if self.stdout.isatty() or sys.stdout.isatty():
            raise CommandError("不得向终端打印一次性配对码，请连接本人安全交付管道。")
        try:
            code, deadline = issue_invite(employee)
        except PermissionDenied:
            raise CommandError("本人绑定无效或已有设备，未签发。") from None
        self.stdout.write(json.dumps({"code": code, "expires_at": deadline.isoformat()}))

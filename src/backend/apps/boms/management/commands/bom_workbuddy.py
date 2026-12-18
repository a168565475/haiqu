"""运维专用。通过私密管道交给本机打包器，终端和服务端不保留邀请原文。"""
import os
import stat

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone
from django.views.decorators.debug import sensitive_variables
from rest_framework.exceptions import APIException

from apps.access_control.selectors import current_assignments
from apps.assistant_api.models import AssistantToken
from apps.boms.mcp.pairing import issue_invitation, revoke_invitation
from apps.boms.models import BomPairingInvitation
from apps.organizations.models import Employee


class Command(BaseCommand):
    help = "查验、签发或撤回尚未使用的 WorkBuddy 专属邀请。已配对连接由 BOM 导入名单管理。"

    def add_arguments(self, parser):
        parser.add_argument("operation", choices=["status", "invite", "revoke"])
        parser.add_argument("employee_code", help="完整工号，不能只写前缀")
        parser.add_argument("--role", help="当前任职代码")
        parser.add_argument("--expect-name", help="签发时二次核对员工姓名")
        parser.add_argument("--replace", action="store_true", help="明确作废未使用的旧邀请")

    @sensitive_variables()
    @transaction.atomic
    def handle(self, operation, employee_code, role, expect_name, replace, **options):
        employee = Employee.objects.filter(employee_code=employee_code).first()
        if not employee or (expect_name and employee.display_name != expect_name):
            raise CommandError("找不到员工或姓名与工号不符。")
        if operation == "status":
            if AssistantToken.objects.filter(
                employee=employee, purpose=AssistantToken.BOM_IMPORT, revoked_at=None,
            ).exists():
                return "已有 BOM 凭据。实际可用性以本人的连接检查为准。"
            pending = BomPairingInvitation.objects.filter(employee=employee, used_at=None, revoked_at=None).first()
            if not pending:
                return "没有待配对邀请。"
            if pending.expires_at <= timezone.now():
                return "邀请已过期。"
            return f"待首次配对，有效期至 {timezone.localtime(pending.expires_at).isoformat()}。"
        if operation == "revoke":
            return "已撤回待用邀请。" if revoke_invitation(employee) else "没有待撤回邀请，已有连接未改变。"
        try:
            piped = stat.S_ISFIFO(os.fstat(self.stdout.fileno()).st_mode)
        except (AttributeError, ValueError, OSError):
            piped = False
        if not piped:
            raise CommandError("仅允许通过私密管道传入打包器，禁止打印或单独保存邀请。")
        assignment = current_assignments(employee).select_related("role_profile").filter(role_profile__role_code=role).first()
        if not expect_name or not assignment:
            raise CommandError("签发需要核对姓名、完整工号和有效任职。")
        try:
            code = issue_invitation(employee, assignment.role_profile, replace=replace)
        except APIException as exc:
            raise CommandError(str(exc.detail)) from None
        self.stdout.write(code)
        self.stdout.flush()

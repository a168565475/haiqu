import os
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from apps.access_control.selectors import current_assignments
from apps.assistant_api.models import AssistantToken
from apps.organizations.models import Employee


class Command(BaseCommand):
    help = '签发或吊销个人 Muse Token，签发时写入独占的新文件。'

    def add_arguments(self, parser):
        parser.add_argument('action', choices=['issue', 'revoke'])
        parser.add_argument('employee_code')
        parser.add_argument('--role', default='FACTORY_MANAGER')
        parser.add_argument('--owner', action='store_true', help='为已确认的老板本人绑定其现有 ERP 岗位')
        parser.add_argument('--can-act', action='store_true')
        parser.add_argument('--output')
        parser.add_argument('--rotate', action='store_true')

    def handle(self, action, employee_code, **options):
        with transaction.atomic():
            employee = Employee.objects.select_for_update().filter(employee_code=employee_code).first()
            if not employee:
                raise CommandError('没有找到指定员工。')
            tokens = AssistantToken.objects.filter(employee=employee, purpose=AssistantToken.FACTORY, revoked_at=None)
            if action == 'revoke':
                self.stdout.write(f'已吊销 {tokens.update(revoked_at=timezone.now())} 个 Token。')
                return
            if not options['output'] or not options['role']:
                raise CommandError('需提供 --role 及 --output 私密文件路径。')
            if options['role'] != 'FACTORY_MANAGER' and not options['owner']:
                raise CommandError('厂长凭据必须绑定厂长角色。')
            if tokens.exists() and not options['rotate']:
                raise CommandError('已有有效 Token。确认换发时请使用 --rotate。')
            assignment = current_assignments(employee).select_related('role_profile').filter(
                role_profile__role_code=options['role']).first()
            if not assignment or employee.archived_at or employee.status != 'ACTIVE' or not employee.user_id or not employee.user.is_active:
                raise CommandError('需要在职员工、有效账号及当前生效的角色。')
            path = Path(options['output'])
            fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
            try:
                with os.fdopen(fd, 'w') as output:
                    print(AssistantToken.issue(employee, assignment.role_profile, can_act=options['can_act']), file=output)
            except Exception:
                path.unlink()
                raise
        self.stdout.write('已签发，凭据只写入指定文件。')

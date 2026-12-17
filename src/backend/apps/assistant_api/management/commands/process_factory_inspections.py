import json
import time

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import close_old_connections

from apps.assistant_api.inspection import enabled, inspect_manager
from apps.organizations.selectors import active_role_employees
from apps.workflow.factory_access import manager_context


class Command(BaseCommand):
    help = '按在任厂长的实时 ERP 权限巡检，只维护巡检记录、异常、审计和厂长站内提醒，不发送企微。'

    def add_arguments(self, parser):
        mode = parser.add_mutually_exclusive_group(required=True)
        mode.add_argument('--once', action='store_true')
        mode.add_argument('--watch', action='store_true')
        parser.add_argument('--employee-code')
        parser.add_argument('--dry-run', action='store_true', help='只读试算，不保存巡检、异常和审计')

    def handle(self, *args, **options):
        if not settings.FACTORY_WORK_ENABLED or not settings.FACTORY_INSPECTION_ENABLED:
            raise CommandError('工作安排或厂长巡检开关未启用。')
        try:
            while True:
                if options['watch']:
                    close_old_connections()
                managers = active_role_employees('FACTORY_MANAGER').filter(user__is_active=True).select_related('user')
                code = options['employee_code']
                if code:
                    managers = managers.filter(employee_code=code)
                checked = 0
                for manager in managers:
                    request = manager_context(manager)
                    if enabled(request):
                        report = inspect_manager(request, dry_run=options['dry_run'])
                        self.stdout.write(json.dumps(report, ensure_ascii=False))
                        checked += 1
                if not checked:
                    self.stderr.write('没有符合权限范围的在任厂长，未巡检。')
                if options['once']:
                    return
                time.sleep(settings.FACTORY_INSPECTION_INTERVAL)
        except KeyboardInterrupt:
            self.stdout.write('已停止巡检。')

"""指定厂长批准以后由谁再批工价；不带参数时只查看。"""
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.organizations.models import Employee
from apps.workshop_reporting.models import WageFinalApprover, WageScheme, WageSchemeStatus


class Command(BaseCommand):
    help = __doc__

    def add_arguments(self, parser):
        parser.add_argument("employee", nargs="?", help="在职员工的姓名或员工编号")
        parser.add_argument("--clear", action="store_true", help="取消指定，厂长批准就生效")

    @transaction.atomic
    def handle(self, *args, employee=None, clear=False, **options):
        if clear:
            waiting = WageScheme.objects.filter(status=WageSchemeStatus.PENDING_FINAL).count()
            WageFinalApprover.objects.all().delete()
            self.stdout.write(f"已取消指定，厂长批准就生效。还有 {waiting} 份停在总经理这一步，由原来的审批人办完。")
            return
        if not employee:
            row = WageFinalApprover.objects.select_related("employee").first()
            self.stdout.write(f"现在由 {row.employee.display_name} 最后批准。" if row else "还没有指定，厂长批准就生效。")
            return
        active = Employee.objects.filter(status="ACTIVE", archived_at__isnull=True, user__is_active=True)
        found = list(active.filter(employee_code=employee) or active.filter(display_name=employee))
        if len(found) != 1:
            raise CommandError(f"“{employee}”对应 {len(found)} 位能登录的在职员工，要正好一位；重名时请用员工编号。")
        WageFinalApprover.objects.update_or_create(slot=1, defaults={"employee": found[0]})
        self.stdout.write(f"以后厂长批准的工价，由 {found[0].display_name} 最后批准。")

"""手机待办里的“交给我的事”：厂长派给本人、还等他办的。"""
from datetime import datetime, time, timedelta
from types import SimpleNamespace

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from django.core.cache import caches
from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APITestCase

from apps.access_control.models import RoleActionGrant
from apps.organizations.models import Employee, EmployeeRoleAssignment, RoleProfile
from apps.workflow.factory_services import plan_work
from apps.workflow.models import BusinessTask


@override_settings(MOBILE_APP_ENABLED=True, ACCESS_MANAGEMENT_ENABLED=True, MODULE_ACCESS_ENABLED=True,
                   ACCESS_RESOURCE_SCOPES_ENABLED=True, FACTORY_WORK_ENABLED=True, FACTORY_WORK_WECOM_ENABLED=False, CACHES={
    **settings.CACHES, "mobile_app": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache", "LOCATION": "app-work"}})
class MyWorkTests(APITestCase):
    def setUp(self):
        caches["mobile_app"].clear()
        self.addCleanup(caches["mobile_app"].clear)
        self.manager = self.employee("FACTORY_MANAGER", "王厂长", "production_tasks.view_productiontask",
                                     "production_tasks.change_productiontask", "workshop_reporting.view_workreport")
        self.worker = self.employee("OUTSOURCING", "李外协")
        self.client.force_authenticate(self.worker.user)

    def employee(self, role_code, name, *codes):
        user = get_user_model().objects.create_user(f"app-{role_code}")
        employee = Employee.objects.create(user=user, employee_code=f"APP-{role_code}", display_name=name)
        role = RoleProfile.objects.filter(role_code=role_code).first() or RoleProfile.objects.create(
            role_code=role_code, display_name=name, auth_group=Group.objects.create(name=f"app-{role_code}"))
        for code in codes:
            app_label, codename = code.split(".")
            permission = Permission.objects.get(content_type__app_label=app_label, codename=codename)
            RoleActionGrant.objects.update_or_create(role=role, permission=permission, defaults={"scope": "MODULE"})
        EmployeeRoleAssignment.objects.create(employee=employee, role_profile=role, effective_from=timezone.now() - timedelta(minutes=1))
        return employee

    def give(self, title, days=0, **changes):
        """厂长派一件给外协，截止那天是今天加几天。"""
        request = SimpleNamespace(user=self.manager.user, employee=self.manager, META={}, headers={}, method="POST", parser_context={})
        _, apply = plan_work(request, "create", None, {"title": title, "assignee_id": self.worker.pk, "criteria": "办完回一句", "task_number": "",
                                                       "due_at": timezone.now() + timedelta(days=1),
                                                       "description": "", "priority": "NORMAL"}, execute=True)
        apply()
        due = timezone.make_aware(datetime.combine(timezone.localdate() + timedelta(days=days), time(18)))
        BusinessTask.objects.filter(title=title).update(due_at=due, **changes)

    def todo(self):
        caches["mobile_app"].clear()
        response = self.client.get("/api/v1/app/todo/")
        self.assertEqual(response.status_code, 200, response.data)
        return response.data["data"]

    def test_work_given_to_me_is_listed_without_a_target(self):
        self.give("去丝印厂催货", 2)
        data = self.todo()
        self.assertIn({"title": "交给我的事", "value": 1, "target": None}, data["board"])
        section, = data["sections"]
        due = timezone.localdate() + timedelta(days=2)
        self.assertEqual(section["rows"], [{"title": "去丝印厂催货", "soft": "", "tail": "", "number": "", "sub": "王厂长 安排",
                                            "side": f"{due:%m-%d} 到期", "tone": "", "target": None}])

    def test_due_today_and_overdue_read_differently(self):
        self.give("今天的", 0)
        self.give("前天的", -2)
        rows = {row["title"]: (row["side"], row["tone"]) for row in self.todo()["sections"][0]["rows"]}
        self.assertEqual(rows, {"今天的": ("今天到期", ""), "前天的": ("超 2 天", "danger")})

    def test_what_is_handed_in_or_done_is_not_waiting_for_me(self):
        self.give("做完了的", 1, status="COMPLETED", completed_at=timezone.now())
        self.give("还没做的", 1)
        data = self.todo()
        self.assertEqual([row["title"] for row in data["sections"][0]["rows"]], ["还没做的"])

    def test_a_manager_does_not_see_what_he_gave_out(self):
        self.give("去丝印厂催货")
        self.client.force_authenticate(self.manager.user)
        self.assertEqual(self.todo()["sections"], [])

    def test_with_factory_work_off_the_row_is_gone(self):
        self.give("去丝印厂催货")
        with override_settings(FACTORY_WORK_ENABLED=False):
            data = self.todo()
        self.assertEqual((data["board"], data["sections"]), ([], []))

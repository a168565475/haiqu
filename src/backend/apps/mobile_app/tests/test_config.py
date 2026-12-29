from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APITestCase

from apps.mobile_app import workbench
from apps.organizations.models import Employee, EmployeeRoleAssignment, RoleProfile


URL = "/api/v1/app/config/"


@override_settings(MOBILE_APP_ENABLED=True, MOBILE_APP_MIN_VERSION="1.2.0",
                   MOBILE_APP_LATEST_VERSION="1.3.0", MOBILE_APP_DOWNLOAD_URL="https://example.test/app")
class MobileAppConfigTests(APITestCase):
    def login(self, *permissions, **extra):
        self.user = get_user_model().objects.create_user(username="app-config-test", **extra)
        self.employee = Employee.objects.create(user=self.user, employee_code="APP-CONFIG", display_name="测试员工")
        for code in permissions:
            app_label, codename = code.split(".")
            self.user.user_permissions.add(Permission.objects.get(content_type__app_label=app_label, codename=codename))
        self.client.force_authenticate(self.user)

    def get(self):
        response = self.client.get(URL)
        self.assertEqual(response.status_code, 200, response.data)
        return response.data["data"]

    @override_settings(MOBILE_APP_ENABLED=False)
    def test_switched_off_is_404(self):
        self.assertEqual(self.client.get(URL).status_code, 404)
        self.login()
        self.assertEqual(self.client.get(URL).status_code, 404)

    def test_anonymous_gets_only_version_info(self):
        self.assertEqual(self.get(), {
            "min_version": "1.2.0", "latest_version": "1.3.0", "download_url": "https://example.test/app"})

    def test_account_without_an_active_employee_gets_only_version_info(self):
        self.login()
        Employee.objects.filter(pk=self.employee.pk).update(status="INACTIVE")
        self.client.force_authenticate(get_user_model().objects.get(pk=self.user.pk))
        self.assertEqual(set(self.get()), {"min_version", "latest_version", "download_url"})

    def test_signed_in_without_grants(self):
        self.login()
        data = self.get()
        self.assertEqual(data["min_version"], "1.2.0")
        self.assertIs(data["assistant"], False)
        self.assertEqual(data["workbench"], [])
        self.assertEqual(data["profile"], {"display_name": "测试员工", "role_titles": []})

    def test_assistant_follows_its_permission(self):
        self.login("assistant.use_assistant")
        self.assertIs(self.get()["assistant"], True)

    def test_entries_follow_permission_and_group_order(self):
        self.login("outsourcing.view_outsourcingorder", "production_tasks.view_productiontask")
        entries = [
            workbench.Entry("outsourcing.printing", "outsourcing", "丝印", "outsourcing.view_outsourcingorder"),
            workbench.Entry("production.orders", "production", "生产订单", "production_tasks.view_productiontask"),
            workbench.Entry("warehouse.issues", "warehouse", "领料", "material_issues.view_materialissue"),
        ]
        with patch.object(workbench, "ENTRIES", entries):
            data = self.get()
        self.assertEqual(data["workbench"], [
            {"key": "production", "title": "生产", "entries": [{"key": "production.orders", "title": "生产订单"}]},
            {"key": "outsourcing", "title": "外发", "entries": [{"key": "outsourcing.printing", "title": "丝印"}]},
        ])

    def test_an_entry_hidden_by_visible_is_not_listed(self):
        self.login("outsourcing.view_outsourcingorder")

        def broken(request):
            raise ValueError("坏了")
        asked = [("甲", None), ("乙", lambda request: False), ("丙", lambda request: request.employee == self.employee), ("丁", broken)]
        entries = [workbench.Entry(title, "outsourcing", title, "outsourcing.view_outsourcingorder", visible=visible)
                   for title, visible in asked]
        with patch.object(workbench, "ENTRIES", entries), self.assertLogs("apps.mobile_app.workbench", level="ERROR") as logs:
            data = self.get()
        self.assertEqual([entry["title"] for entry in data["workbench"][0]["entries"]], ["甲", "丙"])
        self.assertEqual(len(logs.records), 1)

    def test_registered_entries_show_up_in_registration_order(self):
        self.login(is_superuser=True)
        with patch.object(workbench, "ENTRIES", []):
            workbench.register(workbench.Entry("workshop.b", "workshop", "乙", "outsourcing.view_outsourcingorder"))
            workbench.register(workbench.Entry("workshop.a", "workshop", "甲", "outsourcing.view_outsourcingorder"))
            data = self.get()
        self.assertEqual([entry["title"] for entry in data["workbench"][0]["entries"]], ["乙", "甲"])

    def test_role_titles_come_from_current_roles(self):
        self.login()
        role = RoleProfile.objects.create(
            role_code="APP_TEST_ROLE", display_name="测试岗位", auth_group=Group.objects.create(name="测试岗位"))
        EmployeeRoleAssignment.objects.create(
            employee=self.employee, role_profile=role, effective_from=timezone.now() - timedelta(minutes=1))
        with override_settings(ACCESS_MANAGEMENT_ENABLED=True):
            self.assertEqual(self.get()["profile"]["role_titles"], ["测试岗位"])
        with override_settings(ACCESS_MANAGEMENT_ENABLED=False):
            self.assertEqual(self.get()["profile"]["role_titles"], [])

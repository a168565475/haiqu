from django.test import override_settings
from rest_framework.test import APITestCase

from apps.access_control.tests.test_resource_scopes import ScopedActorMixin
from apps.audit.models import AuditLog
from apps.core.api.concurrency import etag_for_instance
from apps.organizations.models import Employee
from apps.organizations.selectors import without_workshop_local
from apps.workshop_config.models import Workshop, WorkshopRosterEntry
from apps.workshop_config.selectors import active_employees, roster_employees
from apps.workshop_config.tests.factories import production_employee


VIEW = "workshop_config.view_workshopemployee"
CHANGE = "workshop_config.change_workshopemployee"


@override_settings(DEV_AUTO_LOGIN_ENABLED=False, ACCESS_MANAGEMENT_ENABLED=True,
                   MODULE_ACCESS_ENABLED=True, SALES_ACCESS_ENABLED=True,
                   ACCESS_RESOURCE_SCOPES_ENABLED=True)
class WorkshopRosterTests(ScopedActorMixin, APITestCase):
    base = "/api/v1/workshop-config/employees/"

    def setUp(self):
        self.scoped_actor()
        self.metal = Workshop.objects.get(name="金工车间")
        self.sewing = Workshop.objects.get(name="车缝车间")
        self.worker = production_employee(workshop=self.metal, position="金工", name="金工员工")
        self.sewer = production_employee(workshop=self.sewing, position="缝纫", name="车缝员工")
        self.grant(VIEW, "WORKSHOP", [self.metal])
        self.grant(CHANGE, "WORKSHOP", [self.metal])

    def names(self, **params):
        response = self.client.get(self.base, {"workshop": str(self.metal.pk), "position_state": "ROLE_ALL", **params})
        self.assertEqual(response.status_code, 200, response.data)
        return [row["name"] for row in response.data["data"]]

    def roster(self, employee, hidden):
        return self.client.post(f"{self.base}{employee.pk}/roster/", {"hidden": hidden}, format="json")

    def add(self, name, workshop=None):
        return self.client.post(self.base, {"workshop": str((workshop or self.metal).pk), "name": name}, format="json")

    def picker(self):
        return set(roster_employees(Employee.objects.filter(workshop=self.metal)).values_list("display_name", flat=True))

    def test_removed_person_is_only_hidden_here_and_can_come_back(self):
        before = Employee.objects.filter(pk=self.worker.pk).values().get()
        response = self.roster(self.worker, True)
        self.assertEqual(response.status_code, 200, response.data)
        self.assertTrue(response.data["data"]["roster_hidden"])
        self.assertEqual((self.names(roster="SHOWN"), self.names(roster="REMOVED")), ([], ["金工员工"]))
        self.assertEqual(self.picker(), set())
        # 员工本身一项都没改，本人仍是有效的车间员工，旧页面不带参数时照常列出。
        self.assertEqual(Employee.objects.filter(pk=self.worker.pk).values().get(), before)
        self.assertTrue(active_employees(Employee.objects.filter(pk=self.worker.pk)).exists())
        self.assertEqual(self.names(), ["金工员工"])
        self.assertEqual(self.roster(self.worker, True).status_code, 200)
        self.assertEqual(self.roster(self.worker, False).status_code, 200)
        self.assertEqual((self.names(roster="SHOWN"), self.picker()), (["金工员工"], {"金工员工"}))
        self.assertEqual(list(AuditLog.objects.filter(object_id=str(self.worker.pk)).order_by("occurred_at", "id").values_list(
            "action", flat=True)), ["ROSTER_HIDDEN", "ROSTER_RESTORED"])

    def test_hiding_does_not_follow_the_person_to_another_workshop(self):
        self.roster(self.worker, True)
        Employee.objects.filter(pk=self.worker.pk).update(workshop=self.sewing)
        shown = roster_employees(Employee.objects.filter(workshop=self.sewing)).values_list("display_name", flat=True)
        self.assertEqual(set(shown), {"金工员工", "车缝员工"})

    def test_added_name_only_exists_in_this_workshop(self):
        response = self.add(" 临时工甲 ")
        self.assertEqual(response.status_code, 201, response.data)
        person = Employee.objects.get(pk=response.data["data"]["id"])
        self.assertEqual((person.display_name, person.workshop_id, person.workshop_position, person.user_id),
                         ("临时工甲", self.metal.pk, "金工", None))
        self.assertTrue(response.data["data"]["is_local"])
        self.assertFalse(person.organization_assignments.exists())
        self.assertEqual(self.picker(), {"金工员工", "临时工甲"})
        self.assertCountEqual(self.names(roster="SHOWN"), ["金工员工", "临时工甲"])
        self.assertFalse(without_workshop_local(Employee.objects.filter(pk=person.pk)).exists())
        # 可以改岗位、移除和恢复，但不能换到别的车间。
        self.grant(CHANGE, "WORKSHOP", [self.metal, self.sewing])
        url = f"{self.base}{person.pk}/"
        moved = self.client.patch(url, {"workshop": str(self.sewing.pk)}, format="json", HTTP_IF_MATCH=etag_for_instance(person))
        self.assertEqual(moved.status_code, 400, moved.data)
        changed = self.client.patch(url, {"position": "打磨"}, format="json", HTTP_IF_MATCH=etag_for_instance(person))
        self.assertEqual(changed.status_code, 200, changed.data)
        self.assertEqual(self.client.delete(url, HTTP_IF_MATCH=changed["ETag"]).status_code, 204)
        person.refresh_from_db()
        self.assertEqual((person.workshop_id, self.names(roster="REMOVED")), (self.metal.pk, ["临时工甲"]))

    def test_duplicate_or_removed_name_is_explained(self):
        self.assertIn("已经在本车间名单里", str(self.add("金工员工").data))
        self.roster(self.worker, True)
        response = self.add("金工员工")
        self.assertEqual(response.status_code, 400)
        self.assertIn("已移除", str(response.data))
        # 别的车间有同名的人不影响。
        self.assertEqual(self.add("车缝员工").status_code, 201)
        for bad in ("", "  ", "长" * 51):
            self.assertEqual(self.add(bad).status_code, 400)

    def test_other_workshops_and_view_only_accounts_are_refused(self):
        self.assertEqual(self.add("外人", self.sewing).status_code, 403)
        self.assertIn(self.roster(self.sewer, True).status_code, (403, 404))
        self.assertFalse(WorkshopRosterEntry.objects.exists())

    def test_company_employee_list_leaves_added_people_out(self):
        self.add("临时工甲")
        from apps.access_control.api.views import AccessEmployeeViewSet
        view = AccessEmployeeViewSet()
        view.action = "retrieve"
        names = set(view.get_queryset().values_list("display_name", flat=True))
        self.assertIn("金工员工", names)
        self.assertNotIn("临时工甲", names)

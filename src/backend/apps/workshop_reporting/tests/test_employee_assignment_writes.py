from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.test import override_settings
from django.utils import timezone
from uuid import uuid4
from rest_framework.test import APIClient, APITestCase

from apps.access_control.tests.test_resource_scopes import grant_workshop_role
from apps.organizations.models import Employee
from apps.production_scheduling.models import ProductionScheduleProductCraft
from apps.workshop_config.models import Craft, Operation, Workshop
from apps.workshop_config.tests.factories import production_employee
from ..models import EmployeeWorkAssignment, WorkshopPlanExecution, WorkReport
from . import test_workshop_reporting_api as fixtures


@override_settings(MODULE_ACCESS_ENABLED=False, SALES_ACCESS_ENABLED=False, ACCESS_RESOURCE_SCOPES_ENABLED=False)
class EmployeeAssignmentWriteTests(APITestCase):
    url = "/api/v1/workshop-reporting/employee-assignments/"
    create_approved_scheme = fixtures.WorkshopReportingApiTests.create_approved_scheme

    def test_report_selected_roster_is_shared_with_dispatch_even_for_unreported_worker(self):
        from ..models import WageSchemeLine

        line = WageSchemeLine.objects.get(work_item_id=self.item["work_item_id"])
        url = "/api/v1/workshop-reporting/work-reports/"
        roster = [{"workshop_employee_id": str(worker.pk), "production_line": idx}
                  for idx, worker in enumerate(self.people, 1)]
        change = {"scheme_line_id": str(line.pk), "previous": [], "selected": roster}
        payload = {"client_request_id": str(uuid4()), "production_date": str(timezone.localdate()),
                   "schedule_product_id": str(self.schedule_product.pk), "scheme_id": str(line.scheme_id),
                   "scheme_revision": line.scheme.revision, "assignment_changes": [change],
                   "lines": [{"scheme_line_id": str(line.pk), "quantity": "3", **roster[0]}]}
        saved = self.client.post(url, payload, format="json")
        self.assertEqual(saved.status_code, 201, saved.data)
        read = self.client.get(url + "price-context/", {
            "production_date": str(timezone.localdate()), "product_line_id": str(self.product_line.pk),
            "schedule_product_id": str(self.schedule_product.pk), "workshop_id": str(self.assembly.pk),
            "craft_id": str(self.assembly_craft.pk),
        })
        self.assertEqual(read.data["data"]["lines"][0]["assigned_employees"], roster)
        change["selected"] = [roster[1]]
        payload["client_request_id"] = str(uuid4())
        conflict = self.client.post(url, payload, format="json")
        self.assertEqual(conflict.status_code, 412, conflict.data)
        self.assertEqual(WorkReport.objects.count(), 1)
        change["previous"] = roster
        payload["lines"][0].update(roster[1])
        saved = self.client.post(url, payload, format="json")
        self.assertEqual(saved.status_code, 201, saved.data)
        self.assertEqual(EmployeeWorkAssignment.objects.get().employee_id, self.people[1].pk)

    def setUp(self):
        fixtures.WorkshopReportingApiTests.setUp(self)
        self.assembly, _ = Workshop.objects.get_or_create(name="装配车间")
        self.assembly_craft = Craft.objects.create(workshop=self.assembly, name="装配派工测试",
                                                  craft_type="INTERNAL", plan_category="ASSEMBLY")
        ProductionScheduleProductCraft.objects.create(
            schedule_product=self.schedule_product, craft=self.assembly_craft, craft_type_snapshot="INTERNAL",
            craft_name_snapshot=self.assembly_craft.name, plan_category="ASSEMBLY",
        )
        self.assembly_op = Operation.objects.create(craft=self.assembly_craft, product_name="组装方案",
                                                   name="装椅脚", operation_number="ASSIGN-OP")
        self.people = [production_employee(workshop=self.assembly, position="装配工", name=name)
                       for name in ("装配派工甲", "装配派工乙")]
        scheme = self.create_approved_scheme().data["data"]
        self.item = {"work_item_id": scheme["lines"][0]["work_item_id"],
                     "schedule_product_id": str(self.schedule_product.pk)}

    def scheme_payload(self):
        return {
            "product_line_id": str(self.product_line.pk), "schedule_product_id": str(self.schedule_product.pk),
            "workshop_id": str(self.assembly.pk), "craft_ids": [str(self.assembly_craft.pk)],
            "operation_product_name": "组装方案", "lines": [{
                "craft_id": str(self.assembly_craft.pk), "operation_id": str(self.assembly_op.pk),
                "display_name": "椅脚", "declared_price": "1.50",
            }],
        }

    def changes(self):
        response = self.client.get(self.url, {"category": "ASSEMBLY"})
        self.assertEqual(response.status_code, 200, response.data)
        tags = {str(row["id"]): row["etag"] for row in response.data["data"]["employees"]}
        return [{"employee_id": str(person.pk), "etag": tags[str(person.pk)],
                 "add": [{**self.item, "production_line": index}], "remove": []}
                for index, person in enumerate(self.people, 1)]

    def submit(self, changes, *, match=True):
        headers = {"HTTP_IF_MATCH": ", ".join(change["etag"] for change in changes)} if match else {}
        return self.client.put(self.url, {"category": "ASSEMBLY", "changes": changes}, format="json", **headers)

    def test_team_assigns_individual_lines_and_can_adjust_or_remove_without_reporting(self):
        changes = self.changes()
        self.assertEqual(self.submit(changes).status_code, 204)
        self.assertEqual(set(EmployeeWorkAssignment.objects.values_list("employee_id", "production_line")),
                         {(self.people[0].pk, 1), (self.people[1].pk, 2)})
        self.assertEqual(self.submit(changes).status_code, 412)
        changes = self.changes()
        changes[0]["add"][0]["production_line"] = 3
        changes[1].update(add=[], remove=[self.item])
        self.assertEqual(self.submit(changes).status_code, 204)
        assignment = EmployeeWorkAssignment.objects.get()
        self.assertEqual((assignment.employee_id, assignment.production_line), (self.people[0].pk, 3))
        self.assertFalse(WorkReport.objects.exists())

    def test_batch_is_atomic_and_requires_current_tag_and_valid_workshop_line(self):
        changes = self.changes()
        self.assertEqual(self.submit(changes, match=False).status_code, 428)
        changes[1]["etag"] = '"stale"'
        self.assertEqual(self.submit(changes).status_code, 412)
        self.assertFalse(EmployeeWorkAssignment.objects.exists())
        changes = self.changes()
        changes[1]["add"][0].pop("production_line")
        self.assertEqual(self.submit(changes).status_code, 400)
        self.assertFalse(EmployeeWorkAssignment.objects.exists())

    def test_completed_assignment_cannot_be_removed_or_reassigned(self):
        changes = self.changes()
        self.assertEqual(self.submit(changes[:1]).status_code, 204)
        WorkshopPlanExecution.objects.create(schedule_product=self.schedule_product, craft=self.assembly_craft,
                                             status="COMPLETED")
        changes = self.changes()
        changes[0].update(add=[], remove=[self.item])
        self.assertEqual(self.submit(changes).status_code, 400)
        self.assertEqual(list(EmployeeWorkAssignment.objects.values_list("employee_id", flat=True)), [self.people[0].pk])

    @override_settings(ACCESS_RESOURCE_SCOPES_ENABLED=True)
    def test_supervisor_can_adjust_only_with_write_permission_and_matching_workshop_scope(self):
        changes = self.changes()
        user = get_user_model().objects.create_user(username="assignment-reader")
        actor = Employee.objects.create(user=user, employee_code="ASSIGN-READER", display_name="派工查看")
        user.user_permissions.add(Permission.objects.get(codename="view_workreport"),
                                  Permission.objects.get(codename="view_all_productionschedule"))
        self.client.force_authenticate(user)
        self.assertEqual(self.submit(changes).status_code, 403)
        user.user_permissions.add(Permission.objects.get(codename="add_workreport"))
        scoped = ["workshop_reporting.view_workreport", "workshop_reporting.add_workreport"]
        grant_workshop_role(actor, scoped, [self.workshop])
        self.client.force_authenticate(get_user_model().objects.get(pk=user.pk))
        self.assertEqual(self.submit(changes).status_code, 403)
        self.assertFalse(EmployeeWorkAssignment.objects.exists())
        grant_workshop_role(actor, scoped, [self.assembly])
        self.client = APIClient(enforce_csrf_checks=True)
        self.client.force_login(user)
        self.assertEqual(self.submit(changes).status_code, 403)
        self.client.get("/api/auth/me/")
        self.client.credentials(HTTP_X_CSRFTOKEN=self.client.cookies["csrftoken"].value)
        self.assertEqual(self.submit(changes).status_code, 204)
        self.assertEqual(EmployeeWorkAssignment.objects.count(), 2)

from copy import copy
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier
from unittest.mock import patch
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.db import close_old_connections, connections, transaction
from django.test import TransactionTestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient, APITestCase

from apps.access_control.tests.test_resource_scopes import grant_workshop_role
from apps.audit.models import AuditLog
from apps.organizations.models import Employee
from apps.production_scheduling.models import ProductionScheduleProductCraft
from apps.workshop_config.models import Craft, Operation, Workshop
from apps.workshop_config.tests.factories import production_employee
from ..models import PendingWorkReport, WageSchemeLine, WorkReport, WorkReportLine
from . import test_workshop_reporting_api as fixtures


@override_settings(MODULE_ACCESS_ENABLED=False, SALES_ACCESS_ENABLED=False, ACCESS_RESOURCE_SCOPES_ENABLED=False)
class PunchGroupTests(APITestCase):
    base = "/api/v1/workshop-reporting/pending-work-reports/"
    create_approved_scheme = fixtures.WorkshopReportingApiTests.create_approved_scheme

    def scheme_payload(self):
        payload = fixtures.WorkshopReportingApiTests.scheme_payload(self)
        operation = Operation.objects.create(operation_number="GROUP-2", product_name=self.operation.product_name,
                                            craft=self.craft, name="钻孔", reporting_unit=self.unit)
        payload["lines"].append({**payload["lines"][0], "operation_id": str(operation.pk)})
        return payload

    def setUp(self):
        fixtures.WorkshopReportingApiTests.setUp(self)
        scheme = self.create_approved_scheme().data["data"]
        self.lines = [WageSchemeLine.objects.get(pk=x["id"]) for x in scheme["lines"]]
        self.today = timezone.localdate()

    def capture(self, qty, *, line=None, worker=None, product=None, date=None, production_line=None):
        line = line or self.lines[0]
        product = product or self.schedule_product
        return PendingWorkReport.objects.create(
            punch_id=uuid4(), assignment_id=uuid4(), employee=worker or self.worker, work_date=date or self.today,
            schedule_product=product, scheme_line=line, scheme_revision=line.scheme.revision, quantity=qty,
            production_line=production_line, task_number=product.schedule.production_task.task_number,
            product_name=product.product_line.product_name_snapshot, display_name=line.display_name_snapshot,
            operation_name=line.operation_name_snapshot, unit=line.unit_name_snapshot,
        )

    def groups(self, client=None, **filters):
        response = (client or self.client).get(self.base + "groups/", filters)
        self.assertEqual(response.status_code, 200, response.data)
        return response.data

    def confirm(self, group, client=None, **changes):
        return (client or self.client).post(self.base + f"groups/{group['task_id']}/confirm/",
            {"date": group["work_date"], "row_ids": [r["id"] for r in group["rows"]], **changes},
            format="json", HTTP_IF_MATCH=group["etag"])

    def second_product(self, *, second_task=False):
        schedule = self.schedule
        if second_task:
            task = copy(self.task)
            task.pk, task.task_number = uuid4(), "AA-001"
            task.contract_number, task.status = "GROUP-CONTRACT-002", "READY"
            task.save(force_insert=True)
            schedule = copy(self.schedule)
            schedule.pk, schedule.production_task, schedule.schedule_number = uuid4(), task, "PC-AA-001"
            schedule.source_snapshot = {"task_number": task.task_number}
            schedule.client_request_id = uuid4()
            schedule.save(force_insert=True)
        line = copy(self.product_line)
        line.pk, line.production_task, line.line_number = uuid4(), schedule.production_task, 2
        product_info = copy(self.product_line.product)
        product_info.pk, product_info.product_number, product_info.product_name = uuid4(), "GROUP-SECOND", "第二款"
        product_info.product_code = "GROUP-CODE-002"
        product_info.save(force_insert=True)
        line.product, line.product_number_snapshot, line.product_name_snapshot = (
            product_info, product_info.product_number, product_info.product_name)
        line.product_code_snapshot = product_info.product_code
        line.save(force_insert=True)
        product = copy(self.schedule_product)
        product.pk, product.schedule, product.product_line, product.line_number = uuid4(), schedule, line, 2
        product.product_snapshot = {"product_name": "第二款", "specification": "原规格", "color_name": "青色"}
        product.save(force_insert=True)
        if second_task:
            task.status = "IN_PRODUCTION"
            task.save(update_fields=["status", "updated_at"])
        return product

    def assembly_scheme(self, product):
        shop, _ = Workshop.objects.get_or_create(name="装配车间")
        craft = Craft.objects.create(craft_type="INTERNAL", workshop=shop, name="装配组", plan_category="ASSEMBLY")
        ProductionScheduleProductCraft.objects.create(schedule_product=product, craft=craft,
            craft_type_snapshot="INTERNAL", craft_name_snapshot=craft.name, plan_category="ASSEMBLY")
        op = Operation.objects.create(operation_number="GROUP-AS", product_name="装配组", craft=craft, name="组装")
        url = "/api/v1/workshop-reporting/wage-schemes/"
        created = self.client.post(url, {"product_line_id": str(product.product_line_id),
            "schedule_product_id": str(product.pk), "workshop_id": str(shop.pk), "craft_ids": [str(craft.pk)],
            "operation_product_name": "装配组", "lines": [{"craft_id": str(craft.pk), "operation_id": str(op.pk),
                                                    "display_name": "组装", "declared_price": "2"}]}, format="json")
        self.assertEqual(created.status_code, 201, created.data)
        url += created.data["data"]["id"] + "/"
        submitted = self.client.post(url + "submit/", {}, format="json", HTTP_IF_MATCH=created["ETag"])
        approved = self.client.post(url + "approve/", {}, format="json", HTTP_IF_MATCH=submitted["ETag"])
        self.assertEqual(approved.status_code, 200, approved.data)
        return WageSchemeLine.objects.get(pk=approved.data["data"]["lines"][0]["id"]), production_employee(
            workshop=shop, position="装配工", name="装配员工", is_supervisor=False)

    def test_same_product_groups_employees_and_operations_and_is_idempotent(self):
        other = production_employee(workshop=self.workshop, position="操作工", name="同组员工", is_supervisor=False)
        rows = [self.capture(2), self.capture(3), self.capture(7, worker=other),
                self.capture(5, line=self.lines[1]), self.capture(0, line=self.lines[1], worker=other)]
        group, = self.groups()["data"]
        self.assertEqual((group["row_count"], group["employee_count"]), (5, 2))
        legacy = self.client.post(self.base + group["rows"][0]["id"] + "/confirm/", {}, format="json",
                                  HTTP_IF_MATCH=group["rows"][0]["etag"])
        self.assertEqual(legacy.status_code, 409, legacy.data)
        accepted = self.confirm(group)
        self.assertEqual(accepted.status_code, 200, accepted.data)
        report = WorkReport.objects.get()
        self.assertEqual(accepted.data["data"]["reports"], [{"id": str(report.pk), "report_number": report.report_number}])
        self.assertCountEqual(report.lines.values_list("scheme_line_id", "workshop_employee_id", "quantity"), [
            (self.lines[0].pk, self.worker.pk, 5), (self.lines[0].pk, other.pk, 7), (self.lines[1].pk, self.worker.pk, 5)])
        self.assertEqual(PendingWorkReport.objects.filter(report=report).count(), 4)
        rows[-1].refresh_from_db()
        self.assertIsNotNone(rows[-1].confirmed_at)
        self.assertIsNone(rows[-1].report_id)
        self.assertEqual(self.groups(status="CONFIRMED")["data"], [accepted.data["data"]])
        self.capture(2)
        self.assertEqual(self.confirm(group).data, accepted.data)
        self.assertEqual(WorkReport.objects.count(), 1)
        self.assertEqual(self.groups()["data"][0]["row_count"], 1)

    def test_cross_product_workshop_rolls_back_and_then_creates_separate_official_reports(self):
        product = self.second_product()
        line, worker = self.assembly_scheme(product)
        metal = self.capture(5)
        assembly = self.capture(6, product=product, line=line, worker=worker, production_line=1)
        # 使锁顺序里的第二张报工超量，第一张创建成功也必须随事务回滚。
        invalid = metal if metal.schedule_product_id > assembly.schedule_product_id else assembly
        updated = invalid.quantity
        invalid.quantity = 9999
        invalid.save()
        group, = self.groups()["data"]
        self.assertEqual(self.confirm(group).status_code, 400)
        self.assertFalse(WorkReport.objects.exists())
        self.assertFalse(PendingWorkReport.objects.filter(confirmed_at__isnull=False).exists())
        invalid.quantity = updated
        invalid.save()
        group, = self.groups()["data"]
        second = next(r for r in group["rows"] if r["employee_id"] == str(worker.pk))
        self.assertEqual((second["product_base_name"], second["product_specification"], second["product_color"]),
                         ("第二款", "原规格", "青色"))
        response = self.confirm(group)
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(len(response.data["data"]["reports"]), 2)
        self.assertCountEqual(WorkReport.objects.values_list("schedule_product_id", "workshop_id"),
                              [(metal.schedule_product_id, self.workshop.pk), (product.pk, worker.workshop_id)])

    def adjust(self, row, quantity, client=None, **extra):
        return (client or self.client).patch(self.base + f"{row['id']}/", {"quantity": quantity, **extra}, format="json", HTTP_IF_MATCH=row["etag"])

    def test_a_wrong_count_can_be_corrected_before_it_goes_in(self):
        other = production_employee(workshop=self.workshop, position="操作工", name="同组员工", is_supervisor=False)
        wrong, right = self.capture(45), self.capture(6, worker=other)
        group, = self.groups()["data"]
        row = next(item for item in group["rows"] if item["id"] == str(wrong.pk))
        self.assertEqual((row["reported_quantity"], row["adjusted_by_name"]), (None, None))
        changed = self.adjust(row, 4)
        self.assertEqual(changed.status_code, 200, changed.data)
        fixed = changed.data["data"]
        self.assertEqual((fixed["quantity"], fixed["reported_quantity"], fixed["adjusted_by_name"]), (4, 45, self.employee.display_name))
        log = AuditLog.objects.get(object_type="PUNCH_WORK_REPORT", object_id=wrong.pk, action="ADJUSTED")
        self.assertEqual((log.before_data, log.after_data), ({"quantity": 45}, {"quantity": 4, "reported_quantity": 45}))
        self.assertEqual(self.adjust(row, 5).status_code, 412)  # 别人刚改过，要看过新的再改
        self.assertEqual(self.confirm(group).status_code, 412)  # 看着改之前的数交，不行
        again = self.adjust(fixed, 3).data["data"]
        self.assertEqual((again["quantity"], again["reported_quantity"]), (3, 45))  # 改几次，留的都是员工报的那个
        fresh, = self.groups()["data"]
        self.assertEqual(self.confirm(fresh).status_code, 200)
        self.assertCountEqual(WorkReport.objects.get().lines.values_list("workshop_employee_id", "quantity"), [(self.worker.pk, 3), (other.pk, 6)])
        done = next(item for item in self.groups(status="CONFIRMED")["data"][0]["rows"] if item["id"] == str(wrong.pk))
        self.assertEqual((done["quantity"], done["reported_quantity"]), (3, 45))
        late = self.adjust(done, 9)
        self.assertEqual(late.status_code, 409)
        self.assertIn("改报工", str(late.data))
        right.refresh_from_db()
        self.assertIsNone(right.reported_quantity)

    def test_corrected_to_nothing_or_back_to_what_was_reported(self):
        self.capture(45)
        self.capture(6, worker=production_employee(workshop=self.workshop, position="操作工", name="同组员工", is_supervisor=False))
        row = next(item for item in self.groups()["data"][0]["rows"] if item["quantity"] == 45)
        back = self.adjust(self.adjust(row, 40).data["data"], 45).data["data"]
        self.assertEqual((back["quantity"], back["reported_quantity"], back["adjusted_by_name"]), (45, None, None))
        self.assertEqual(self.adjust(back, 0).status_code, 200)  # 不算他的
        self.assertEqual(self.confirm(self.groups()["data"][0]).status_code, 200)
        self.assertEqual(WorkReport.objects.get().lines.get().quantity, 6)

    def test_more_than_what_is_left_is_told_on_the_spot(self):
        """剩余可报是同一张单同一天待核的加起来算的，和整单提交用同一条规矩。"""
        left = int(self.lines[0].required_quantity_snapshot)
        other = production_employee(workshop=self.workshop, position="操作工", name="同组员工", is_supervisor=False)
        mine, his = self.capture(left - 10), self.capture(5, worker=other)
        row = lambda pk: next(item for item in self.groups()["data"][0]["rows"] if item["id"] == str(pk))
        refused = self.adjust(row(mine.pk), left)
        self.assertEqual(refused.status_code, 400)
        self.assertIn(f"剩余可报 {left}，本次合计 {left + 5}，超出 5 次", str(refused.data))
        mine.refresh_from_db()
        self.assertEqual((mine.quantity, mine.reported_quantity), (left - 10, None))
        self.assertFalse(AuditLog.objects.filter(object_type="PUNCH_WORK_REPORT").exists())
        full = self.adjust(row(mine.pk), left - 5)  # 正好报完，不算超出
        self.assertEqual((full.status_code, full.data["data"]["notice"]), (200, ""))
        self.assertEqual(self.confirm(self.groups()["data"][0]).status_code, 200)
        self.assertEqual(sorted(WorkReport.objects.get().lines.values_list("quantity", flat=True)), [5, left - 5])

    def test_two_wrong_counts_can_be_brought_down_one_by_one(self):
        left = int(self.lines[0].required_quantity_snapshot)
        other = production_employee(workshop=self.workshop, position="操作工", name="同组员工", is_supervisor=False)
        for quantity, worker in ((left * 3, self.worker), (left * 2, other)):
            self.capture(quantity, worker=worker)
        rows = {item["quantity"]: item for item in self.groups()["data"][0]["rows"]}
        first = self.adjust(rows[left * 3], 1)
        self.assertEqual(first.status_code, 200)
        self.assertIn("剩余可报", first.data["data"]["notice"])  # 改了，另一条还多着，说一声
        second = self.adjust(rows[left * 2], 2)
        self.assertEqual((second.status_code, second.data["data"]["notice"]), (200, ""))

    def test_another_problem_with_the_order_does_not_stop_the_correction(self):
        self.capture(5)
        PendingWorkReport.objects.update(scheme_revision=99)  # 工价后来变过，提交时才说
        row = self.groups()["data"][0]["rows"][0]
        self.assertEqual(self.adjust(row, 6).status_code, 200)
        self.assertEqual(self.confirm(self.groups()["data"][0]).status_code, 409)

    def test_only_the_count_and_only_whole_numbers_can_be_changed(self):
        self.capture(45)
        row = self.groups()["data"][0]["rows"][0]
        for body in ({"quantity": -1}, {"quantity": "1.5"}, {"quantity": None}, {}, {"quantity": 4, "employee_id": str(self.worker.pk)}):
            response = self.client.patch(self.base + f"{row['id']}/", body, format="json", HTTP_IF_MATCH=row["etag"])
            self.assertEqual(response.status_code, 400, body)
        self.assertEqual(self.client.patch(self.base + f"{row['id']}/", {"quantity": 4}, format="json").status_code, 428)
        self.assertEqual(PendingWorkReport.objects.get().quantity, 45)

    @override_settings(ACCESS_RESOURCE_SCOPES_ENABLED=True)
    def test_only_who_can_verify_that_workshop_can_change_a_count(self):
        product = self.second_product()
        line, worker = self.assembly_scheme(product)
        self.capture(4)
        self.capture(5, product=product, line=line, worker=worker, production_line=1)
        rows = {item["quantity"]: item for item in self.groups()["data"][0]["rows"]}
        user = get_user_model().objects.create_user("count-supervisor")
        supervisor = Employee.objects.create(user=user, employee_code="COUNT-SUP", display_name="主管")
        grant_workshop_role(supervisor, ["workshop_reporting.view_workreport"], [self.workshop])
        client = APIClient()
        client.force_authenticate(user)
        self.assertEqual(self.adjust(rows[4], 3, client).status_code, 403)  # 只能看
        grant_workshop_role(supervisor, ["workshop_reporting.add_workreport"], [self.workshop])
        client.force_authenticate(get_user_model().objects.get(pk=user.pk))
        self.assertEqual(self.adjust(rows[5], 3, client).status_code, 404)  # 别的车间的
        self.assertEqual(self.adjust(rows[4], 3, client).status_code, 200)
        self.assertEqual(sorted(PendingWorkReport.objects.values_list("quantity", flat=True)), [3, 5])

    @override_settings(ACCESS_RESOURCE_SCOPES_ENABLED=True)
    def test_scope_only_confirms_visible_workshop_and_refuses_visible_but_read_only_group(self):
        product = self.second_product()
        line, worker = self.assembly_scheme(product)
        allowed, hidden = self.capture(4), self.capture(5, product=product, line=line, worker=worker, production_line=1)
        user = get_user_model().objects.create_user("group-supervisor")
        supervisor = Employee.objects.create(user=user, employee_code="GROUP-SUP", display_name="主管")
        perms = Permission.objects.filter(content_type__app_label="workshop_reporting")
        user.user_permissions.add(*perms.filter(codename__in=("view_workreport", "view_all_workreport")))
        grant_workshop_role(supervisor, ["workshop_reporting.view_workreport"], [self.workshop])
        client = APIClient()
        client.force_authenticate(user)
        group, = self.groups(client)["data"]
        self.assertFalse(group["can_confirm"])
        self.assertEqual(self.confirm(group, client).status_code, 403)
        user.user_permissions.remove(perms.get(codename="view_all_workreport"))
        grant_workshop_role(supervisor, ["workshop_reporting.add_workreport"], [self.workshop])
        client.force_authenticate(get_user_model().objects.get(pk=user.pk))
        scoped, = self.groups(client)["data"]
        self.assertEqual([r["id"] for r in scoped["rows"]], [str(allowed.pk)])
        self.assertEqual(self.confirm(group, client).status_code, 412)
        self.assertEqual(self.confirm(scoped, client).status_code, 200)
        hidden.refresh_from_db()
        self.assertIsNone(hidden.confirmed_at)

    def test_group_pagination_date_filters_and_expired_or_incomplete_zero_snapshot(self):
        self.capture(0)
        group, = self.groups()["data"]
        second = self.capture(0)
        self.capture(0, date=self.today - timedelta(days=1))
        product = self.second_product(second_task=True)
        line, worker = self.assembly_scheme(product)
        self.capture(0, product=product, line=line, worker=worker, production_line=1)
        self.assertEqual(self.confirm(group).status_code, 412)
        page = self.groups(page_size=1)
        self.assertEqual(page["meta"]["total"], 2)
        self.assertEqual(page["data"][0]["task_number"], "AA-001")
        group, = self.groups(page=2, page_size=1)["data"]
        self.assertEqual(group["row_count"], 2)
        self.assertEqual(self.confirm(group, row_ids=[str(second.pk)]).status_code, 412)
        self.assertEqual(self.confirm(group, row_ids=[str(second.pk)] * 2).status_code, 400)
        self.assertEqual(self.confirm(group, date=str(self.today - timedelta(days=1))).status_code, 404)
        self.assertEqual(self.client.post(self.base + f"groups/{self.task.pk}/confirm/",
                         {"date": str(self.today), "row_ids": [str(second.pk)]}, format="json").status_code, 428)
        result = self.confirm(group)
        self.assertEqual(result.status_code, 200, result.data)
        self.assertEqual(result.data["data"]["reports"], [])
        self.assertFalse(WorkReportLine.objects.exists())
        self.assertEqual(self.groups(date=str(self.today - timedelta(days=1)))["data"][0]["row_count"], 1)

    def test_group_endpoint_preserves_formal_completion_confirmation(self):
        for line in self.lines:
            self.capture(int(line.required_quantity_snapshot), line=line)
        group, = self.groups()["data"]
        first = self.confirm(group)
        self.assertEqual(first.status_code, 400, first.data)
        self.assertIn("confirm_plan_completion", first.data["error"]["field_errors"])
        self.assertFalse(WorkReport.objects.exists())
        self.assertEqual(self.confirm(group, confirm_plan_completion=True).status_code, 200)
        self.assertTrue(WorkReport.objects.get().completed_plan)

    def test_session_csrf_and_group_migration_precede_formal_writes(self):
        self.capture(4)
        client = APIClient(enforce_csrf_checks=True)
        client.force_login(self.user)
        group, = self.groups(client)["data"]
        self.assertEqual(self.confirm(group, client).status_code, 403)
        token = client.get("/api/auth/me/").cookies["csrftoken"].value
        client.credentials(HTTP_X_CSRFTOKEN=token)
        with patch("apps.workshop_reporting.punch_reports.pending_schema_ready",
                   side_effect=lambda **kw: "migration" not in kw):
            denied = self.confirm(group, client)
        self.assertEqual(denied.status_code, 409)
        self.assertEqual(denied.data["error"]["code"], "DATABASE_MIGRATION_REQUIRED")
        self.assertFalse(WorkReport.objects.exists())
        self.assertEqual(self.confirm(group, client).status_code, 200)


class ConcurrentPunchGroupTests(TransactionTestCase):
    base = PunchGroupTests.base
    scheme_payload = PunchGroupTests.scheme_payload
    create_approved_scheme = PunchGroupTests.create_approved_scheme
    capture = PunchGroupTests.capture
    groups = PunchGroupTests.groups
    confirm = PunchGroupTests.confirm

    def test_two_supervisors_confirm_same_group_once(self):
        with transaction.atomic():
            PunchGroupTests.setUp(self)
            self.capture(3)
            self.capture(4, line=self.lines[1])
            second_user = get_user_model().objects.create_superuser("second-group-supervisor")
            Employee.objects.create(user=second_user, employee_code="GROUP-SECOND", display_name="另一个主管")
        group, = self.groups()["data"]
        barrier = Barrier(2)

        def post_group(user):
            close_old_connections()
            try:
                client = APIClient()
                client.force_authenticate(user)
                barrier.wait(timeout=10)
                response = self.confirm(group, client)
                return response.status_code, response.data
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(post_group, (self.user, second_user)))
        self.assertEqual([status for status, _ in results], [200, 200], results)
        self.assertEqual(results[0][1], results[1][1])
        self.assertEqual(WorkReport.objects.count(), 1)
        self.assertEqual(WorkReportLine.objects.count(), 2)

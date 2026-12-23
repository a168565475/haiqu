"""生产看板汇总：数字与生产工作台同源，各块按来源权限分别给出。"""
from datetime import date, timedelta
from types import SimpleNamespace
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, override_settings
from django.utils import timezone
from rest_framework.test import APITestCase

from apps.access_control.tests.test_resource_scopes import ScopedActorMixin, grant_workshop_role
from apps.outsourcing.quality_models import OutsourcingQualityReceipt
from apps.outsourcing.tests.test_plan_orders_api import PlanApiFixture
from apps.workshop_config.models import Craft, Workshop
from apps.workshop_reporting.models import WorkReport, WorkReportLine, WorkshopPlanExecution

from ..board import order_stages, stage_state
from ..models import ProductionTaskStatus
from . import test_dashboard_api as dashboard


URL = "/api/v1/production-board/"


class StageStateTests(SimpleTestCase):
    def test_unknown_progress_is_not_shown_as_not_started(self):
        cases = ((None, False, "UNKNOWN"), (None, True, "DONE"), (0, False, "WAITING"), (40, False, "WORKING"), (100, False, "DONE"))
        for percent, completed, expected in cases:
            with self.subTest(percent=percent, completed=completed):
                self.assertEqual(stage_state({"percent": percent}, completed), expected)

    def test_fully_outsourced_sewing_is_not_listed_or_counted_overdue(self):
        due = date(2026, 12, 1)
        plan = SimpleNamespace(pk="plan", sewing_return_date=due, metal_return_date=due, finished_inbound_date=due, dashboard_crafts=[
            SimpleNamespace(plan_category="METAL", craft_id="metal"), SimpleNamespace(plan_category="SEWING", craft_id="sewing"),
        ])
        progress = {key: {"percent": 0, "label": "0%"} for key in ("metal", "cutting", "sewing", "assembly_report", "assembly")}
        for sewing, expected in (({}, ["金工", "车缝", "入库"]), ({"plan": {"外袋": 5}}, ["金工", "车缝", "入库"]), ({"plan": {}}, ["金工", "入库"])):
            with self.subTest(sewing=sewing):
                stages = order_stages([plan], progress, set(), sewing, due + timedelta(days=1))
                self.assertEqual([row["label"] for row in stages], expected)
                self.assertEqual(sum(row["overdue"] for row in stages), len(expected) - 1)


@override_settings(SALES_ACCESS_ENABLED=False, MODULE_ACCESS_ENABLED=False, ACCESS_RESOURCE_SCOPES_ENABLED=True)
class ProductionBoardApiTests(dashboard.DashboardFixture, APITestCase):
    report_view = "workshop_reporting.view_workreport"

    def reporting_data(self):
        """报工按车间授权才可见，这里把有报工的金工车间授权给当前员工。"""
        workshop = dashboard.ProductionDashboardApiTests.reporting_data(self)
        grant_workshop_role(self.employee, [self.report_view], [workshop])
        return workshop

    def board(self):
        response = self.client.get(URL)
        self.assertEqual(response.status_code, 200, response.data)
        return response.data["data"]

    def test_order_counts_and_rows_cover_every_open_task(self):
        self.task("OLD", -40)
        self.task("PAUSE", -2, ProductionTaskStatus.PAUSED)
        self.task("TODAY", 0)
        self.task("DAY7", 7)
        self.task("READY", 40, ProductionTaskStatus.READY)
        self.task("DRAFT", 0, ProductionTaskStatus.DRAFT)
        self.task("CANCELLED", 0, ProductionTaskStatus.CANCELLED)
        for suffix, day in (("DONE", timezone.now()), ("OLD-DONE", timezone.now() - timedelta(days=2))):
            task = self.task(suffix, -1, ProductionTaskStatus.COMPLETED)
            type(task).objects.filter(pk=task.pk).update(completed_at=day)
        orders = self.board()["orders"]["data"]
        self.assertEqual(orders["counts"], {
            "waiting": 1, "working": 3, "paused": 1, "completed_today": 1, "due_soon": 1, "overdue": 2,
        })
        self.assertEqual([row["task_number"] for row in orders["items"]],
                         ["DASH-OLD", "DASH-PAUSE", "DASH-TODAY", "DASH-DAY7", "DASH-READY"])
        # 没有排产权限时前端据此写明原因，不能当成还没排产
        self.assertFalse(orders["schedules_readable"])
        first = orders["items"][0]
        self.assertEqual((first["days_to_due"], first["quantity"], first["unit"], first["scheduled"], first["stages"]),
                         (-40, 100, "看板件", False, []))

    def test_reports_rank_employees_and_list_only_today(self):
        self.reporting_data()
        # 中途改名仍是同一个人
        for day, name in ((self.today, "看板工人"), (self.today - timedelta(days=1), "旧姓名")):
            WorkReportLine.objects.filter(report__production_date=day).update(employee_name_snapshot=name)
        reports = self.board()["reports"]["data"]
        yesterday = self.today - timedelta(days=1)
        self.assertEqual((reports["today"], reports["yesterday"], reports["latest_date"]), (15, 10, self.today))
        self.assertEqual([(row["process"], row["quantity"]) for row in reports["recent"]], [("切管", 15)])
        self.assertEqual(len(reports["daily"]), self.today.day)
        self.assertEqual(reports["daily"][-1], {"date": self.today, "quantity": 15})
        worker, = reports["employees"]
        self.assertEqual((worker["name"], worker["today"]), ("看板工人", 15))
        self.assertEqual(worker["month"], 25 if yesterday.month == self.today.month else 15)

    def test_no_report_today_keeps_the_latest_date(self):
        self.reporting_data()
        WorkReport.objects.filter(production_date=self.today).update(production_date=self.today - timedelta(days=3))
        reports = self.board()["reports"]
        self.assertEqual(reports["state"], "READY")
        self.assertEqual((reports["data"]["today"], reports["data"]["recent"]), (0, []))
        self.assertEqual(reports["data"]["latest_date"], self.today - timedelta(days=1))

    def test_stages_follow_the_dashboard_and_confirmed_plans_count_as_done(self):
        self.grant("production_scheduling.view_productionschedule")
        self.reporting_data()
        workbench = self.client.get(self.url, {"days": 7}).data["data"]["sections"]["tasks"]["data"]["items"][0]
        orders = self.board()["orders"]["data"]
        self.assertTrue(orders["schedules_readable"])
        order, = orders["items"]
        metal, receipt = order["stages"]
        self.assertEqual((metal["label"], receipt["label"]), ("金工", "入库"))
        self.assertEqual(metal["percent"], workbench["stages"]["metal"]["percent"])
        self.assertEqual((metal["due_date"], metal["overdue"]), (self.today, False))
        craft = Craft.objects.get(name="看板金工")
        plan = WorkReport.objects.first().schedule_product
        WorkshopPlanExecution.objects.create(schedule_product=plan, craft=craft, status="COMPLETED",
                                             completed_at=timezone.now(), completed_by_employee=self.employee)
        metal = self.board()["orders"]["data"]["items"][0]["stages"][0]
        self.assertEqual((metal["state"], metal["note"], metal["due_date"]), ("DONE", "车间已确认完成", None))

    def test_each_section_follows_its_own_permission(self):
        self.task("SCOPE")
        data = self.board()
        self.assertEqual({key: data[key]["state"] for key in ("orders", "reports", "quality")},
                         {"orders": "READY", "reports": "FORBIDDEN", "quality": "FORBIDDEN"})
        self.assertIsNone(data["reports"]["data"])
        self.reporting_data()
        self.user.user_permissions.clear()
        self.client.force_authenticate(get_user_model().objects.get(pk=self.user.pk))
        data = self.board()
        self.assertEqual((data["orders"]["state"], data["reports"]["state"]), ("FORBIDDEN", "READY"))

    def test_account_without_any_source_permission_is_refused(self):
        self.user.user_permissions.clear()
        self.client.force_authenticate(get_user_model().objects.get(pk=self.user.pk))
        self.assertEqual(self.client.get(URL).status_code, 403)
        self.client.force_authenticate(None)
        self.assertIn(self.client.get(URL).status_code, (401, 403))

    def test_reports_obey_workshop_scope(self):
        dashboard.ProductionDashboardApiTests.reporting_data(self)
        other, _ = Workshop.objects.get_or_create(name="装配车间")
        grant_workshop_role(self.employee, [self.report_view], [other])
        reports = self.board()["reports"]
        self.assertEqual((reports["state"], reports["data"]["today"], reports["data"]["employees"]), ("EMPTY", 0, []))

    def test_is_read_only(self):
        for method in ("post", "put", "patch", "delete"):
            self.assertEqual(getattr(self.client, method)(URL, {}, format="json").status_code, 405)


@override_settings(MODULE_ACCESS_ENABLED=True, SALES_ACCESS_ENABLED=True, TUBE_OUTSOURCING_ENABLED=True,
                   PUBLIC_STOCK_FLOW_ENABLED=True, ACCESS_RESOURCE_SCOPES_ENABLED=True, ACCESS_MANAGEMENT_ENABLED=True)
class QualityBoardTests(ScopedActorMixin, PlanApiFixture, APITestCase):
    view = "outsourcing.view_outsourcingqualityreceipt"

    def setUp(self):
        super().setUp()
        self.order = self.plan()
        self.scoped_actor()
        self.crafts = [Craft.objects.create(name=name, craft_type="EXTERNAL") for name in ("看板喷塑", "看板丝印")]

    def receipt(self, number, craft, status, received, defective, reason="", checked_at=None):
        receipt = OutsourcingQualityReceipt.objects.create(
            source_kind="PLAN", source_id=uuid4(), order_id=self.order["id"], receipt_number=number, order_number=number,
            craft=craft, craft_name=craft.name, receipt_date=timezone.localdate(), received_by=self.scope_employee,
            **({"status": status, "checked_by": self.scope_employee, "checked_at": checked_at or timezone.now()}
               if status == "CHECKED" else {}))
        receipt.lines.create(source_line_id=uuid4(), part_name="侧架", unit="支", factory_name="加工厂甲", received_quantity=received,
                             **({"accepted_quantity": received - defective, "defective_quantity": defective,
                                 "defect_reason": reason} if status == "CHECKED" else {}))

    def quality(self):
        response = self.client.get(URL)
        self.assertEqual(response.status_code, 200, response.data)
        return response.data["data"]["quality"]

    def test_only_checked_receipts_count_and_craft_scope_applies(self):
        self.receipt("B-1", self.crafts[0], "CHECKED", 100, 4, "划伤")
        self.receipt("B-2", self.crafts[0], "CHECKED", 50, 0)
        self.receipt("B-3", self.crafts[0], "PENDING", 80, 0)
        self.receipt("B-4", self.crafts[1], "CHECKED", 70, 7, "色差")
        self.grant(self.view, "CRAFT", [self.crafts[0]])
        section = self.quality()
        data = section["data"]
        self.assertEqual((section["state"], data["pending"]), ("READY", 1))
        self.assertEqual((data["today"]["checked"], data["today"]["defective"]), (150, 4))
        self.assertEqual(data["reasons"], [{"name": "划伤", "quantity": 4}])
        # 待检的回货不能显示成 0 不良
        self.assertCountEqual([row["defective"] for row in data["recent"]], [4, 0, None])

    def test_reader_without_receipts_sees_an_empty_section(self):
        self.grant(self.view, "CRAFT", [self.crafts[0]])
        self.assertEqual(self.quality()["state"], "EMPTY")

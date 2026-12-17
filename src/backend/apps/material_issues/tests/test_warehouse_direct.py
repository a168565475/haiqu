"""仓库直接发料和车间申请共用库存、实际领料人及退料来源。"""
from decimal import Decimal
from uuid import uuid4

from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APITestCase

from apps.access_control.tests.test_resource_scopes import ScopedActorMixin
from apps.inventory.models import MaterialStockMovement, PublicStockBalance, PublicStockMovement
from apps.wecom.models import NotificationEvent

from ..models import MaterialIssue
from . import test_task_cutting, test_task_packaging, test_task_sewing_assembly
from .test_stock_limited_issue import OrdinaryStockFixture, PublicStockFixture


ROOT = "/api/v1/material-issues/"
DIRECT = "material_issues.direct_materialissue"
VIEW = "material_issues.view_materialissue"


class DirectIssueMixin(ScopedActorMixin):
    def issue_direct(self, payload):
        response = self.client.post(ROOT + "direct-issue/", payload, format="json")
        self.assertEqual(response.status_code, 201, response.data)
        self.assertTrue(response["ETag"])
        data = response.data["data"]
        self.assertTrue(data["is_warehouse_direct"])
        self.assertEqual(data["status"], "ISSUED")
        self.assertEqual(data["created_by"]["id"], str(self.scope_employee.pk))
        self.assertEqual(data["issued_by"]["id"], str(self.scope_employee.pk))
        self.assertEqual(data["recipient"]["id"], str(payload["recipient_workshop_employee_id"]))
        return data

    def choices_for(self, task):
        response = self.client.get(ROOT + "direct-options/", {"search": task.task_number})
        self.assertEqual(response.status_code, 200, response.data)
        row, = response.data["data"]
        self.assertEqual(str(row["id"]), str(task.pk))
        return {item["plan_category"]: item for item in row["choices"]}


@override_settings(ACCESS_MANAGEMENT_ENABLED=True, MODULE_ACCESS_ENABLED=True, SALES_ACCESS_ENABLED=True,
                   ACCESS_RESOURCE_SCOPES_ENABLED=True, PUBLIC_STOCK_FLOW_ENABLED=False,
                   PUBLIC_STOCK_ISSUES_ENABLED=True)
class WarehouseDirectPipeTests(DirectIssueMixin, PublicStockFixture, APITestCase):
    def setUp(self):
        super().setUp()
        self.scoped_actor()
        self.grant(VIEW)

    def test_warehouse_only_grants_issue_whole_bars_once_and_keep_source_on_reads(self):
        self.grant(DIRECT, "WORKSHOP", [self.workshop])
        self.assertEqual(self.client.get(ROOT + "direct-options/", {"search": "查无此任务"}).data["data"], [])
        choices = self.choices_for(self.task)
        self.assertEqual(set(choices), {"METAL"})
        metal = choices["METAL"]
        self.assertEqual(metal["issue_scope"], "PRODUCT")
        self.assertEqual(str(metal["schedule_product_id"]), str(self.schedule_product.pk))
        self.assertEqual(str(metal["product_line_id"]), str(self.product_line.pk))
        payload = self.issue_payload(12)
        self.assertEqual(self.client.post(ROOT, payload, format="json").status_code, 403)
        first = self.issue_direct(payload)
        self.assertEqual(self.issue_direct(payload)["id"], first["id"])
        changed = self.client.post(ROOT + "direct-issue/", dict(payload, remark="不同请求"), format="json")
        self.assertEqual(changed.status_code, 409, changed.data)
        self.assertEqual(MaterialIssue.objects.count(), 1)
        self.assertFalse(NotificationEvent.objects.filter(event_code="MATERIAL_ISSUE_SUBMITTED").exists())
        self.public_pipe.refresh_from_db()
        self.assertEqual((self.public_pipe.quantity, self.public_pipe.meter_quantity), (8, Decimal("24.4")))
        self.assertEqual(PublicStockMovement.objects.get(direction="OUT").quantity, 2)
        self.assertEqual(self.balance().quantity, 337)
        detail = self.client.get(ROOT + first["id"] + "/").data["data"]
        self.assertTrue(detail["is_warehouse_direct"])
        self.assertEqual(Decimal(detail["lines"][0]["issued_quantity"]), 12)
        summary, = self.client.get(ROOT, {"production_task_id": self.task.pk}).data["data"]
        self.assertTrue(summary["is_warehouse_direct"])

    def test_review_permission_or_another_workshop_cannot_issue_for_metal(self):
        self.grant("material_issues.review_materialissue")
        payload = self.issue_payload(12)
        self.assertEqual(self.client.get(ROOT + "direct-options/").status_code, 403)
        self.assertEqual(self.client.post(ROOT + "direct-issue/", payload, format="json").status_code, 403)
        self.grant(DIRECT, "WORKSHOP", [self.assembly])
        choices = self.choices_for(self.task)
        self.assertNotIn("METAL", choices)
        self.assertEqual(choices["ASSEMBLY"]["issue_scope"], "TASK_ASSEMBLY")
        denied = self.client.post(ROOT + "direct-issue/", payload, format="json")
        self.assertEqual(denied.status_code, 403, denied.data)
        self.assertFalse(MaterialIssue.objects.exists())
        self.assertFalse(PublicStockMovement.objects.filter(direction="OUT").exists())

    def test_wrong_recipient_fractional_bar_or_stock_shortage_never_leave_a_draft(self):
        self.grant(DIRECT)
        for payload in (self.issue_payload(12, recipient=self.assembly_recipient),
                        self.issue_payload(5), self.issue_payload(66)):
            with self.subTest(payload=payload):
                result = self.client.post(ROOT + "direct-issue/", payload, format="json")
                self.assertEqual(result.status_code, 400, result.data)
                self.assertFalse(MaterialIssue.objects.exists())
                self.assertFalse(PublicStockMovement.objects.filter(direction="OUT").exists())


@override_settings(ACCESS_MANAGEMENT_ENABLED=True, MODULE_ACCESS_ENABLED=True, SALES_ACCESS_ENABLED=True,
                   ACCESS_RESOURCE_SCOPES_ENABLED=True, PUBLIC_STOCK_FLOW_ENABLED=False,
                   PUBLIC_STOCK_ISSUES_ENABLED=False)
class WarehouseAndWorkshopTests(DirectIssueMixin, OrdinaryStockFixture, APITestCase):
    def test_direct_permission_cannot_self_review_or_convert_a_pending_application(self):
        self.scoped_actor()
        for permission in (VIEW, DIRECT, "material_issues.add_materialissue",
                           "material_issues.submit_materialissue", "material_issues.review_materialissue"):
            self.grant(permission)
        payload = self.issue_payload(500)
        created = self.client.post(ROOT, payload, format="json")
        self.assertEqual(created.status_code, 201, created.data)
        path = ROOT + created.data["data"]["id"] + "/"
        pending = self.client.post(path + "submit/", {}, format="json", HTTP_IF_MATCH=created["ETag"])
        self.assertEqual(pending.status_code, 200, pending.data)
        self.assertFalse(pending.data["data"]["is_warehouse_direct"])
        denied = self.client.post(path + "confirm-issue/", {"request_id": uuid4()}, format="json",
                                  HTTP_IF_MATCH=pending["ETag"])
        self.assertEqual(denied.status_code, 403, denied.data)
        collision = self.client.post(ROOT + "direct-issue/", payload, format="json")
        self.assertEqual(collision.status_code, 409, collision.data)
        shortage = self.client.post(ROOT + "direct-issue/", self.issue_payload(101), format="json")
        self.assertEqual(shortage.status_code, 400, shortage.data)
        self.assertEqual(MaterialIssue.objects.get().status, "PENDING_REVIEW")
        self.assertFalse(MaterialStockMovement.objects.filter(direction="OUT").exists())
        self.issue_direct(self.issue_payload(100))
        self.assertEqual(self.ordinary_balance().quantity, 500)
        self.assertEqual(NotificationEvent.objects.filter(event_code="MATERIAL_ISSUE_SUBMITTED").count(), 1)


@override_settings(ACCESS_MANAGEMENT_ENABLED=True, MODULE_ACCESS_ENABLED=True, SALES_ACCESS_ENABLED=True,
                   ACCESS_RESOURCE_SCOPES_ENABLED=True, PUBLIC_STOCK_FLOW_ENABLED=True,
                   PUBLIC_STOCK_ISSUES_ENABLED=True)
class WarehouseDirectTaskTests(DirectIssueMixin, APITestCase):
    def setUp(self):
        self.scoped_actor()
        self.grant(VIEW)
        self.grant(DIRECT)

    def test_cutting_across_two_products_can_be_returned_to_original_stock(self):
        fixture = test_task_cutting.TaskMaterialFixture()
        fixture.setUp()
        fixture.fabric(fixture.bom_line, stock="18.4")
        fixture.fabric(fixture.blue_line)
        self.assertEqual(self.choices_for(fixture.task)["CUTTING"]["issue_scope"], "TASK_CUTTING")
        item, = fixture.choices()["items"]
        payload = fixture.payload(item, "12.3456")
        issued = self.issue_direct(payload)
        self.assertEqual(self.issue_direct(payload)["id"], issued["id"])
        self.assertEqual(MaterialIssue.objects.filter(assembly_root_id=issued["id"], status="ISSUED").count(), 2)
        self.assertEqual(PublicStockBalance.objects.get().quantity, Decimal("6.0544"))
        self.assertFalse(NotificationEvent.objects.filter(event_code="MATERIAL_ISSUE_SUBMITTED").exists())
        endpoint = "/api/v1/material-returns/"
        candidates = fixture.review.get(endpoint + "candidates/", {"task_id": fixture.task.pk})
        self.assertEqual(len(candidates.data["data"]), 2)
        returned = fixture.review.post(endpoint, {"task_id": fixture.task.pk, "request_id": uuid4(),
            "lines": [{"source_id": row["source_id"], "quantity": "1.1"} for row in candidates.data["data"]]},
            format="json", HTTP_IF_MATCH=candidates["ETag"])
        self.assertEqual(returned.status_code, 201, returned.data)
        self.assertEqual(PublicStockBalance.objects.get().quantity, Decimal("8.2544"))
        detail = self.client.get(ROOT + issued["id"] + "/").data["data"]
        self.assertEqual(Decimal(detail["lines"][0]["net_issued_quantity"]), Decimal("10.1456"))

    def check_set_issue(self, category):
        fixture = test_task_sewing_assembly.TaskSewingAssemblyTests()
        fixture.setUp()
        fixture.prepare(category)
        self.assertEqual(self.choices_for(fixture.task)[category]["issue_scope"], "TASK_" + category)
        row, = fixture.raw()
        issued = self.issue_direct(dict(fixture.payload(row, "1002"), reference_set_count=600))
        self.assertEqual(issued["reference_set_count"], 600)
        self.assertEqual(Decimal(issued["lines"][0]["issued_quantity"]), 1002)
        self.assertEqual(PublicStockBalance.objects.get().quantity, 4998)

    def test_sewing_uses_actual_quantity(self):
        self.check_set_issue("SEWING")

    def test_assembly_uses_actual_quantity(self):
        self.check_set_issue("ASSEMBLY")

    def test_assembly_direct_issue_combines_cartons_and_hardware_once(self):
        fixture = test_task_sewing_assembly.TaskSewingAssemblyTests()
        fixture.setUp()
        fixture.prepare_packaging()
        choices = self.choices_for(fixture.task)
        self.assertNotIn("PACKAGING", choices)
        self.assertEqual(choices["ASSEMBLY"]["issue_scope"], "TASK_ASSEMBLY")
        # 五金可出库，纸箱库存 12 但总需求 10，混领失败不可留下任何领料单和扣库记录。
        invalid = fixture.mixed_payload(cartons="11")
        denied = self.client.post(ROOT + "direct-issue/", invalid, format="json")
        self.assertEqual(denied.status_code, 400, denied.data)
        self.assertFalse(MaterialIssue.objects.exists())
        self.assertFalse(PublicStockMovement.objects.filter(direction="OUT").exists())
        payload = fixture.mixed_payload()
        result = self.issue_direct(payload)
        self.assertEqual(self.issue_direct(payload)["id"], result["id"])
        self.assertEqual((result["issue_scope"], result["line_count"]), ("TASK_ASSEMBLY", 2))
        self.assertCountEqual([(r["section_code"], Decimal(r["issued_quantity"])) for r in result["lines"]],
                              [("HARDWARE", 1002), ("PACKAGING", 3)])
        self.assertCountEqual(PublicStockBalance.objects.values_list("quantity", flat=True), [4998, 9])
        self.assertCountEqual(PublicStockMovement.objects.filter(direction="OUT").values_list("quantity", flat=True),
                              [1000, 2, 3])
        summary, = self.client.get(ROOT, {"production_task_id": fixture.task.pk}).data["data"]
        self.assertEqual((summary["id"], summary["line_count"]), (result["id"], 2))
        self.assertFalse(NotificationEvent.objects.filter(event_code="MATERIAL_ISSUE_SUBMITTED").exists())

    def test_packaging_without_assembly_plan_still_uses_assembly_and_respects_legacy_pending_quantity(self):
        fixture = test_task_packaging.TaskPackagingTests()
        fixture.setUp()
        self.assertFalse(fixture.schedule_product.crafts.filter(plan_category="ASSEMBLY").exists())
        choices = self.choices_for(fixture.task)
        self.assertNotIn("PACKAGING", choices)
        self.assertEqual(choices["ASSEMBLY"]["issue_scope"], "TASK_ASSEMBLY")
        fixture.submit(fixture.edit_legacy(3))
        scope = dict(fixture.scope, issue_scope="TASK_ASSEMBLY")
        page = self.client.get(ROOT + "requirements/", scope)
        self.assertEqual(page.status_code, 200, page.data)
        package, = page.data["data"]["items"]
        self.assertEqual((package["section_code"], Decimal(package["max_issue_quantity"])), ("PACKAGING", 2))
        line = {"requirement_id": package["requirement_id"], "requested_quantity": 3}
        payload = {**scope, "client_request_id": uuid4(), "issue_at": timezone.now(),
                   "recipient_workshop_employee_id": fixture.recipient.pk, "lines": [line]}
        over = self.client.post(ROOT + "direct-issue/", payload, format="json")
        self.assertEqual(over.status_code, 400, over.data)
        self.assertEqual(PublicStockBalance.objects.get().quantity, 8)
        line["requested_quantity"] = 2
        old = {**payload, "issue_scope": "TASK_PACKAGING",
               "lines": [{"requirement_id": fixture.row()["requirement_id"], "requested_quantity": 2}]}
        denied = self.client.post(ROOT + "direct-issue/", old, format="json")
        self.assertEqual(denied.status_code, 400, denied.data)
        self.assertEqual(self.issue_direct(payload)["issue_scope"], "TASK_ASSEMBLY")
        self.assertEqual(PublicStockBalance.objects.get().quantity, 6)
        self.assertEqual(Decimal(fixture.row()["max_issue_quantity"]), 0)

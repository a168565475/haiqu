from decimal import Decimal
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APIClient, APITestCase

from apps.inventory import warehouse_workbench_internal as board
from apps.inventory.catalog_stock_identity import build_catalog_stock_identity
from apps.inventory.models import MaterialStockMovement, PublicStockBalance, PublicStockMovement
from apps.inventory.public_stock_services import credit_public_stock
from apps.material_catalog.models import MaterialCatalog
from apps.organizations.models import Employee

from ..models import MaterialIssue, OrderMaterialRequirement
from . import test_cutting_issue_regression as fixture


@override_settings(PUBLIC_STOCK_ISSUES_ENABLED=True, PUBLIC_STOCK_FLOW_ENABLED=True)
class TaskMaterialFixture(APITestCase):
    url = "/api/v1/material-issues/"

    def setUp(self):
        fixture.CuttingIssueRegressionTests.setUp(self)
        self.scope = {"issue_scope": "TASK_CUTTING", "production_task_id": str(self.task.pk),
                      "workshop_id": str(self.workshop.pk)}
        reviewer = get_user_model().objects.create_user("cutting_task_reviewer")
        Employee.objects.create(user=reviewer, employee_code="CUT-REVIEW", display_name="裁剪仓管")
        reviewer.user_permissions.set(self.user.user_permissions.all())
        self.review = APIClient()
        self.review.force_authenticate(reviewer)
        self.blue, self.blue_line = self.add_product(2, "蓝色")
        self.catalog = MaterialCatalog.objects.create(category_key="FABRIC", template_key="FABRIC", name="面布")
        self.catalog.allowed_units.create(unit=self.stock.unit, scope="BASE")

    def add_product(self, number, color, *, cutting=True):
        product = type(self.product_line).objects.get(pk=self.product_line.pk)
        product.pk, product.line_number, product.color_name_snapshot = None, number, color
        product.save()
        bom = type(self.bom).objects.get(pk=self.bom.pk)
        bom.pk, bom.product_line, bom.bom_number = None, product, f"CUTTING-{number}"
        bom.save()
        section = type(self.bom_line.section).objects.get(pk=self.bom_line.section_id)
        section.pk, section.bom = None, bom
        section.save()
        line = type(self.bom_line).objects.get(pk=self.bom_line.pk)
        line.pk, line.section, line.component_identity = None, section, uuid4()
        line.save()
        if cutting:
            plan = type(self.schedule_product).objects.get(pk=self.schedule_product.pk)
            plan.pk, plan.product_line, plan.line_number = None, product, number
            plan.save()
            craft = self.schedule_product.crafts.get(plan_category="CUTTING")
            craft.pk, craft.schedule_product = None, plan
            craft.save()
        return product, line

    def fabric(self, line, color="黑色", spec="420D", quantity="9.2", stock=None, *, code=None):
        snapshot = {
            "schema_version": 1, "catalog_id": str(self.catalog.pk), "catalog_version": self.catalog.updated_at.isoformat(),
            "category_key": "FABRIC", "template_key": "FABRIC", "name": self.catalog.name,
            "scope": "BASE", "processing_state": "RAW", "processing_stage": "RAW", "completed_craft": None,
            "semi_kind": None, "attributes": {"color": color, "width": "1.5", "material": "PU", "fabric_spec": spec},
            "unit_id": str(self.stock.unit_id), "unit_name": "米", "display_name": f"面布 / {color} / {spec}",
        }
        if code:
            snapshot.update(color_card="测试色卡", color_code=code, color_name=color, product_color_id=None)
        line.material_catalog, line.material_selection_snapshot = self.catalog, snapshot
        line.raw_values = {"workbook_quantity": {"total_purchase_quantity": quantity}}
        line.total_purchase_quantity = quantity
        line.save()
        if stock:
            identity = build_catalog_stock_identity(material_catalog_id=self.catalog.pk, material_selection_snapshot=snapshot)
            credit_public_stock(identity=identity, zone=self.zone, quantity=Decimal(stock), source_type="CUTTING_TEST",
                                source_id=uuid4(), source_line_id=uuid4(), actor_employee=self.employee)

    def choices(self):
        result = self.client.get(self.url + "requirements/", self.scope)
        self.assertEqual(result.status_code, 200, result.data)
        return result.data["data"]

    def payload(self, row, quantity):
        return {**self.scope, "client_request_id": str(uuid4()), "recipient_workshop_employee_id": str(self.recipient.pk),
                "issue_at": timezone.now().isoformat(),
                "lines": [{"requirement_id": row["requirement_id"], "requested_quantity": quantity}]}

    def submit(self, payload):
        created = self.client.post(self.url, payload, format="json")
        self.assertEqual(created.status_code, 201, created.data)
        path = self.url + created.data["data"]["id"] + "/"
        pending = self.client.post(path + "submit/", {}, format="json", HTTP_IF_MATCH=created["ETag"])
        self.assertEqual(pending.status_code, 200, pending.data)
        return path, pending

    def confirm(self, path, pending):
        request = {"request_id": str(uuid4())}
        result = self.review.post(path + "confirm-issue/", request, format="json", HTTP_IF_MATCH=pending["ETag"])
        self.assertEqual(result.status_code, 200, result.data)
        retry = self.review.post(path + "confirm-issue/", request, format="json", HTTP_IF_MATCH=pending["ETag"])
        self.assertEqual(retry.status_code, 200, retry.data)
        return result.data["data"]["lines"]


class TaskCuttingTests(TaskMaterialFixture):
    def test_same_fabric_across_products_decimal_partial_review_confirm_and_return(self):
        self.fabric(self.bom_line, stock="18.4")
        self.fabric(self.blue_line)
        self.add_product(3, "未排裁剪", cutting=False)
        options = self.choices()
        self.assertEqual([p["id"] for p in options["products"]], [str(self.product_line.pk), str(self.blue.pk)])
        self.assertEqual(options["blockers"], [])
        item, = options["items"]
        self.assertEqual((Decimal(item["required_quantity"]), Decimal(item["max_issue_quantity"])),
                         (Decimal("18.4"), Decimal("18.4")))
        self.assertFalse(OrderMaterialRequirement.objects.exists())
        too_much = self.client.post(self.url, self.payload(item, "18.4001"), format="json")
        self.assertEqual(too_much.status_code, 400, too_much.data)
        self.assertFalse(MaterialIssue.objects.exists())
        payload = self.payload(item, "12.3456")
        path, pending = self.submit(payload)
        root_id = pending.data["data"]["id"]
        self.assertEqual(pending.data["data"]["issue_scope"], "TASK_CUTTING")
        self.assertEqual(pending.data["data"]["plan_category"], "CUTTING")
        self.assertEqual(self.client.post(self.url, payload, format="json").data["data"]["id"], root_id)
        self.assertEqual(MaterialIssue.objects.filter(assembly_root_id=root_id).count(), 2)
        self.assertEqual(PublicStockBalance.objects.get().quantity, Decimal("18.4"))
        row, = self.choices()["items"]
        self.assertEqual((Decimal(row["pending_issue_quantity"]), Decimal(row["max_issue_quantity"])),
                         (Decimal("12.3456"), Decimal("6.0544")))
        req = pending.renderer_context["request"]
        self.assertEqual(board.issue_queryset(req, "PENDING_REVIEW").filter(production_task=self.task).count(), 1)
        warehouse = board.detail(req, "issue", "issue", root_id)
        self.assertEqual(warehouse["row"]["product"], "裁剪整单领料")
        warehouse_line, = warehouse["lines"]
        self.assertEqual((warehouse_line["unit"], Decimal(warehouse_line["required"])), ("米", Decimal("12.3456")))
        preview = self.review.post(path + "preview-issue/", {}, format="json")
        self.assertTrue(preview.data["data"]["can_confirm"], preview.data)
        check, = preview.data["data"]["lines"]
        self.assertEqual(Decimal(check["max_issue_quantity"]), Decimal("18.4"))
        self.assertEqual(Decimal(check["pending_issue_quantity"]), 0)
        issued, = self.confirm(path, pending)
        self.assertEqual(Decimal(issued["issued_quantity"]), Decimal("12.3456"))
        self.assertEqual(Decimal(issued["stock_before"]), Decimal("18.4"))
        self.assertEqual(Decimal(issued["stock_after"]), Decimal("6.0544"))
        self.assertEqual(PublicStockBalance.objects.get().quantity, Decimal("6.0544"))
        self.assertEqual(sum(PublicStockMovement.objects.filter(direction="OUT").values_list("quantity", flat=True)),
                         Decimal("12.3456"))
        choices = self.review.get("/api/v1/material-returns/candidates/", {"task_id": self.task.pk})
        self.assertEqual(len(choices.data["data"]), 2)
        returned = self.review.post("/api/v1/material-returns/", {
            "task_id": self.task.pk, "request_id": uuid4(),
            "lines": [{"source_id": r["source_id"], "quantity": "1.1"} for r in choices.data["data"]]
        }, format="json", HTTP_IF_MATCH=choices["ETag"])
        self.assertEqual(returned.status_code, 201, returned.data)
        self.assertEqual(PublicStockBalance.objects.get().quantity, Decimal("8.2544"))
        actual, = self.client.get(path).data["data"]["lines"]
        self.assertEqual(Decimal(actual["net_issued_quantity"]), Decimal("10.1456"))
        self.assertEqual(Decimal(self.choices()["items"][0]["internal_issued_quantity"]), Decimal("10.1456"))

    def test_actual_color_or_specification_separates_lines_and_invalid_sources_do_not_merge(self):
        self.fabric(self.bom_line, color="红色", stock="12")
        self.fabric(self.blue_line, color="蓝色", stock="8")
        _, other = self.add_product(3, "第三款")
        self.fabric(other, color="蓝色", spec="600D", stock="6")
        _, supplied = self.add_product(4, "客户自供")
        self.fabric(supplied, color="红色")
        supplied.raw_values["purchase_required"] = False
        supplied.save(update_fields=["raw_values"])
        _, missing = self.add_product(5, "缺用量")
        self.fabric(missing, quantity="")
        result = self.choices()
        self.assertTrue(result["blockers"][0]["excluded_from_issue"])
        self.assertCountEqual([(r["color"], Decimal(r["required_quantity"]), Decimal(r["max_issue_quantity"]))
                               for r in result["items"]], [("红色", Decimal("9.2"), 12), ("蓝色", Decimal("9.2"), 8),
                                                          ("蓝色", Decimal("9.2"), 6)])
        payload = self.payload(result["items"][0], "2")
        payload["lines"].append(self.payload(result["items"][1], "3")["lines"][0])
        path, pending = self.submit(payload)
        rows = self.confirm(path, pending)
        self.assertEqual([(r["color"], Decimal(r["issued_quantity"])) for r in rows], [("红色", 2), ("蓝色", 3)])
        self.assertCountEqual(PublicStockBalance.objects.values_list("quantity", flat=True), [10, 5, 6])

    def test_existing_per_color_pending_is_counted_once_and_only_remaining_color_is_charged(self):
        self.fabric(self.bom_line, stock="18.4")
        self.fabric(self.blue_line)
        individual = self.client.get(self.url + "requirements/", {
            "production_task_id": self.task.pk, "workshop_id": self.workshop.pk,
            "product_line_id": self.product_line.pk, "plan_category": "CUTTING",
        }).data["data"]["items"][0]
        payload = self.payload(individual, "9.2")
        payload.pop("issue_scope")
        self.submit(dict(payload, product_line_id=self.product_line.pk, plan_category="CUTTING",
                         schedule_product_id=self.schedule_product.pk))
        item, = self.choices()["items"]
        self.assertEqual([Decimal(item[k]) for k in ("required_quantity", "pending_issue_quantity",
                                                     "order_remaining", "max_issue_quantity")],
                         [Decimal("18.4"), Decimal("9.2"), Decimal("9.2"), Decimal("9.2")])
        path, pending = self.submit(self.payload(item, "9.2"))
        member = MaterialIssue.objects.get(assembly_root_id=pending.data["data"]["id"])
        self.assertEqual(member.product_line_id, self.blue.pk)
        self.assertEqual(Decimal(self.choices()["items"][0]["max_issue_quantity"]), 0)
        self.confirm(path, pending)
        self.assertEqual(PublicStockBalance.objects.get().quantity, Decimal("9.2"))

    def test_same_color_name_different_color_codes_are_distinguishable_and_stock_is_independent(self):
        self.fabric(self.bom_line, color="红色", code="A1", stock="8")
        self.fabric(self.blue_line, color="红色", code="B1", stock="3")
        red_a, red_b = self.choices()["items"]
        self.assertEqual([red_a["color"], red_b["color"]], ["测试色卡 / A1 / 红色", "测试色卡 / B1 / 红色"])
        denied = self.client.post(self.url, self.payload(red_b, "4"), format="json")
        self.assertEqual(denied.status_code, 400, denied.data)
        payload = self.payload(red_a, "8")
        payload["lines"].extend(self.payload(red_b, "3")["lines"])
        path, pending = self.submit(payload)
        rows = self.confirm(path, pending)
        self.assertEqual([(r["color"], Decimal(r["issued_quantity"])) for r in rows],
                         [(red_a["color"], 8), (red_b["color"], 3)])
        self.assertFalse(PublicStockBalance.objects.filter(quantity__gt=0).exists())

    def test_same_stock_in_two_parts_of_one_product_and_another_color_uses_one_balance(self):
        extra = type(self.bom_line).objects.get(pk=self.bom_line.pk)
        extra.pk, extra.component_identity, extra.line_number, extra.part_name = None, uuid4(), 7, "靠背"
        self.bom_line.part_name = "座面"
        self.fabric(self.bom_line, quantity="1.25", stock="6")
        self.fabric(extra, quantity="2")
        self.fabric(self.blue_line, quantity="3.5")
        row, = self.choices()["items"]
        self.assertEqual(Decimal(row["required_quantity"]), Decimal("6.75"))
        self.assertEqual(Decimal(row["max_issue_quantity"]), Decimal("6"))
        self.assertIn("座面", row["part_names"])
        self.assertIn("靠背", row["part_names"])
        path, pending = self.submit(self.payload(row, "6"))
        preview = self.review.post(path + "preview-issue/", {}, format="json")
        self.assertTrue(preview.data["data"]["can_confirm"], preview.data)
        self.assertEqual(len(preview.data["data"]["lines"]), 1)
        row, = self.confirm(path, pending)
        self.assertEqual(Decimal(row["issued_quantity"]), 6)
        self.assertEqual(Decimal(row["order_remaining"]), Decimal("0.75"))
        self.assertEqual(PublicStockBalance.objects.get().quantity, 0)

    def test_shared_old_requirement_maintains_each_product_source_once(self):
        item, = self.choices()["items"]
        self.assertEqual(Decimal(item["required_quantity"]), 1000)
        self.assertEqual(Decimal(item["max_issue_quantity"]), 600)
        path, pending = self.submit(self.payload(item, "550.5"))
        row, = pending.data["data"]["lines"]
        self.assertEqual(Decimal(row["required_quantity"]), 1000)
        self.assertEqual(Decimal(row["max_issue_quantity"]), 600)
        row, = self.confirm(path, pending)
        self.assertEqual(Decimal(row["issued_quantity"]), Decimal("550.5"))
        self.assertEqual(Decimal(row["order_remaining"]), Decimal("449.5"))
        self.stock.refresh_from_db()
        self.assertEqual(self.stock.quantity, Decimal("49.5"))
        self.assertEqual(sum(MaterialStockMovement.objects.values_list("quantity", flat=True)), Decimal("550.5"))

    def test_rejects_mixed_scope_duplicate_direct_and_stale_sources_before_creating_an_issue(self):
        self.fabric(self.bom_line, stock="18.4")
        self.fabric(self.blue_line)
        item, = self.choices()["items"]
        payload = self.payload(item, "1.5")
        line, = payload["lines"]
        for changes in (
            {"product_line_id": str(self.blue.pk)}, {"schedule_product_id": str(self.schedule_product.pk)},
            {"lines": [line, line]}, {"lines": [dict(line, source_kind="CUTTING_DIRECT")]},
        ):
            with self.subTest(changes=changes):
                denied = self.client.post(self.url, {**payload, **changes}, format="json")
                self.assertEqual(denied.status_code, 400, denied.data)
        denied = self.client.get(self.url + "requirements/", dict(self.scope, product_line_id=self.blue.pk))
        self.assertEqual(denied.status_code, 400, denied.data)
        self.fabric(self.blue_line, color="蓝色")
        stale = self.client.post(self.url, payload, format="json")
        self.assertEqual(stale.status_code, 409, stale.data)
        self.assertFalse(MaterialIssue.objects.exists())
        self.assertFalse(PublicStockMovement.objects.filter(direction="OUT").exists())

    def test_session_edit_return_and_resubmit_keep_one_visible_application(self):
        self.fabric(self.bom_line, stock="18.4")
        self.fabric(self.blue_line)
        item, = self.choices()["items"]
        payload = self.payload(item, "12.5")
        session = APIClient(enforce_csrf_checks=True)
        session.force_login(self.user)
        denied = session.post(self.url, payload, format="json")
        self.assertEqual(denied.status_code, 403, denied.data)
        self.assertFalse(MaterialIssue.objects.exists())
        session.get("/api/auth/me/")
        created = session.post(self.url, payload, format="json", HTTP_X_CSRFTOKEN=session.cookies["csrftoken"].value)
        self.assertEqual(created.status_code, 201, created.data)
        path = self.url + created.data["data"]["id"] + "/"
        changes = {"lines": self.payload(item, "3.75")["lines"]}
        missing = self.client.patch(path, changes, format="json")
        self.assertEqual(missing.status_code, 428, missing.data)
        invalid = self.client.patch(path, {"issue_scope": "PRODUCT"}, format="json", HTTP_IF_MATCH=created["ETag"])
        self.assertEqual(invalid.status_code, 400, invalid.data)
        edited = self.client.patch(path, changes, format="json", HTTP_IF_MATCH=created["ETag"])
        self.assertEqual(edited.status_code, 200, edited.data)
        stale = self.client.patch(path, changes, format="json", HTTP_IF_MATCH=created["ETag"])
        self.assertEqual(stale.status_code, 412, stale.data)
        pending = self.client.post(path + "submit/", {}, format="json", HTTP_IF_MATCH=edited["ETag"])
        self.assertEqual(pending.status_code, 200, pending.data)
        self.assertEqual(Decimal(self.choices()["items"][0]["pending_issue_quantity"]), Decimal("3.75"))
        returned = self.review.post(path + "return/", {"reason": "调整数量"}, format="json", HTTP_IF_MATCH=pending["ETag"])
        self.assertEqual(returned.status_code, 200, returned.data)
        self.assertEqual(Decimal(self.choices()["items"][0]["pending_issue_quantity"]), 0)
        changed = self.client.patch(path, {"lines": payload["lines"]}, format="json", HTTP_IF_MATCH=returned["ETag"])
        self.assertEqual(changed.status_code, 200, changed.data)
        pending = self.client.post(path + "submit/", {}, format="json", HTTP_IF_MATCH=changed["ETag"])
        self.assertEqual(pending.status_code, 200, pending.data)
        self.assertEqual(Decimal(self.choices()["items"][0]["pending_issue_quantity"]), Decimal("12.5"))
        page = self.client.get(self.url, self.scope)
        self.assertEqual(page.status_code, 200, page.data)
        self.assertEqual([row["id"] for row in page.data["data"]], [created.data["data"]["id"]])
        self.confirm(path, pending)
        self.assertEqual(PublicStockBalance.objects.get().quantity, Decimal("5.9"))

    def test_one_selected_source_losing_usage_does_not_partially_deduct_the_other(self):
        self.fabric(self.bom_line, stock="18.4")
        self.fabric(self.blue_line)
        item, = self.choices()["items"]
        path, pending = self.submit(self.payload(item, "14"))
        self.fabric(self.blue_line, quantity="")
        preview = self.review.post(path + "preview-issue/", {}, format="json")
        self.assertEqual(preview.status_code, 200, preview.data)
        self.assertFalse(preview.data["data"]["can_confirm"], preview.data)
        denied = self.review.post(path + "confirm-issue/", {"request_id": uuid4()},
                                  format="json", HTTP_IF_MATCH=pending["ETag"])
        self.assertEqual(denied.status_code, 409, denied.data)
        self.assertEqual(denied.data["error"]["code"], "SOURCE_CHANGED")
        self.assertFalse(MaterialIssue.objects.exclude(status="PENDING_REVIEW").exists())
        self.assertFalse(PublicStockMovement.objects.filter(direction="OUT").exists())
        self.assertEqual(PublicStockBalance.objects.get().quantity, Decimal("18.4"))

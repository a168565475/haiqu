"""使用虚构单据，经过实际 API、事务、目录与回读查询。须在专用测试库运行。"""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from datetime import timedelta
from decimal import Decimal
from threading import Barrier
from unittest.mock import patch
from uuid import uuid4

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.db import connections
from django.http import HttpRequest
from django.middleware.csrf import get_token
from django.utils import timezone
from rest_framework.test import APIClient, APITestCase, APITransactionTestCase

from apps.audit.models import AuditLog
from apps.customers.models import CustomerAccount, CustomerAssignment
from apps.material_catalog.models import MaterialCatalog
from apps.organizations.models import Employee
from apps.product_catalog.models import ProductCatalog, ProductCatalogCategory, ProductCatalogName
from apps.production_tasks.models import DeliveryMethod, OrderSource, ProductionTask, ProductionTaskProduct, ProductionTaskStatus
from apps.products.models import RawMaterialInformation
from apps.reference_data.models import Currency, ProductionUnit, TubeCalculationFormula
from apps.reference_data.tube_formulas import DEFAULT_TUBE_FORMULAS

from ..import_plan.draft_lines import PreparedDraft
from ..models import Bom, BomImportPolicy, BomImportDraftReceipt, BomLine, BomStatus


BASE = "/api/v1/boms/import-plans/"


def unit(name):
    return ProductionUnit.objects.get(unit_name=name, status="ACTIVE", archived_at=None)


def directory(category, template, name, attrs, measurement):
    catalog = MaterialCatalog.objects.create(category_key=category, template_key=template, name=name)
    u = unit(measurement)
    catalog.allowed_units.create(unit=u, scope="BASE")
    shape = None
    for key, value in attrs.items():
        option = catalog.attribute_values.create(scope="BASE", field_key=key, value=value,
                                                 parent=shape if key == "section_size" else None)
        if key == "shape":
            shape = option
    return {"name": name, "material_catalog_id": str(catalog.pk),
            "material_selection": {"unit_id": str(u.pk), "attributes": attrs}}


class DraftFixtures:
    def employee_user(self, code, *, grants=True):
        user = get_user_model().objects.create_user(username=code)
        Employee.objects.create(user=user, employee_code=code, display_name="虚构经办人")
        if grants:
            user.user_permissions.set(Permission.objects.filter(
                content_type__app_label__in=("boms", "production_tasks", "material_catalog"),
                codename__in=("add_bom", "view_bom", "view_productiontask", "view_all_productiontask", "view_materialcatalog"),
            ))
        return user

    def setUp(self):
        # 事务用例结束时 Django 会清空表，不能依赖迁移时写入的基础资料一直存在。
        currency, _ = Currency.objects.get_or_create(code="CNY", defaults={"numeric_code": "156", "chinese_name": "人民币"})
        for name, code in (("套", "SET"), ("个", "PCS"), ("根", "BAR"), ("片", "PIECE"), ("米", "M")):
            ProductionUnit.objects.get_or_create(unit_name=name, defaults={"unit_code": f"P3_{code}"})
        TubeCalculationFormula.objects.get_or_create(group_key="ROUND", defaults=DEFAULT_TUBE_FORMULAS["ROUND"])
        self.user = self.employee_user("PLAN_DRAFT")
        self.employee = self.user.employee_profile
        policy, _ = BomImportPolicy.objects.get_or_create(singleton=True)
        policy.allowed_employees.add(self.employee)
        customer = CustomerAccount.objects.create(account_code="DEMO_PLAN", account_name="虚构客户", primary_country_code="CN")
        CustomerAssignment.objects.create(customer_account=customer, employee=self.employee, assignment_role="PRIMARY_OWNER",
                                          effective_from=timezone.now())
        today = timezone.localdate()
        self.task = ProductionTask.objects.create(
            task_number="DEMO-P3", contract_number="DEMO-C", order_source=OrderSource.NEW, order_number="DEMO-O",
            customer_account=customer, salesperson=self.employee, order_date=today, delivery_date=today + timedelta(days=15),
            currency=currency, includes_tax=True,
            order_tolerance_percent=Decimal("3"), is_repeat_order=False, preproduction_sample_required=False,
            delivery_method=DeliveryMethod.SPLIT, status=ProductionTaskStatus.READY, created_by_employee=self.employee,
        )
        category = ProductCatalogCategory.objects.create(name="虚构分区")
        name = ProductCatalogName.objects.create(name="示例成品", category=category)
        self.product = ProductCatalog.objects.create(name=name, materials=["钢"])
        self.products = [self.new_product(1, 10)]
        self.item = {"sheet": "用料", "cell": "D8", "source_text": "连接块 小号", "category": "五金件",
                     "unit": "个", "supply": "自购", "scope": "ALL", "quantity": {"per_unit": 2, "purchase_total": 21},
                     **directory("HARDWARE", "HARDWARE", "连接块", {"specification": "小号"}, "个")}
        self.client.force_authenticate(self.user)

    def new_product(self, index, quantity):
        product = ProductionTaskProduct.objects.create(
            production_task=self.task, line_number=index, product_catalog=self.product, product_name_snapshot="示例成品",
            product_number_snapshot=f"DEMO-{index}", material_snapshot="钢", color_name_snapshot=f"色{index}",
            quantity=quantity, unit=unit("套"), currency=self.task.currency, unit_price=1, total_amount=quantity, exchange_rate=1)
        return {"id": str(product.pk), "quantity": quantity, "material": "钢", "product_catalog_id": str(self.product.pk)}

    def payload(self, *rows):
        return {"production_task_id": str(self.task.pk),
                "extraction": {"task": self.task.task_number, "products": deepcopy(self.products),
                               "rows": deepcopy(list(rows or [self.item]))}}

    def build(self, *rows):
        body = self.payload(*rows)
        res = self.client.post(BASE + "build/", body, format="json")
        self.assertEqual(res.status_code, 200, res.data)
        self.preview = res.data["data"]
        body["plan_token"] = self.preview["plan_token"]
        return body, {"HTTP_IF_MATCH": res["ETag"], "HTTP_IDEMPOTENCY_KEY": str(uuid4())}

    def save(self, payload, status_code=201):
        body, headers = payload
        res = self.client.post(BASE + "save-draft/", body, format="json", **headers)
        self.assertEqual(res.status_code, status_code, res.data)
        return res


class ImportDraftTests(DraftFixtures, APITestCase):
    def test_session_post_requires_csrf_even_with_signed_plan(self):
        body, headers = self.build()
        client = APIClient(enforce_csrf_checks=True)
        client.force_login(self.user)
        denied = client.post(BASE + "save-draft/", body, format="json", **headers)
        self.assertEqual(denied.status_code, 403)
        self.assertFalse(Bom.objects.exists())
        cookie = HttpRequest()
        token = get_token(cookie)
        client.cookies[settings.CSRF_COOKIE_NAME] = cookie.META["CSRF_COOKIE"]
        allowed = client.post(BASE + "save-draft/", body, format="json", HTTP_X_CSRFTOKEN=token, **headers)
        self.assertEqual(allowed.status_code, 201, allowed.data)

    def test_real_save_and_replay_no_product_write_or_confirmation(self):
        before_product = ProductCatalog.objects.values().get(pk=self.product.pk)
        before_line = ProductionTaskProduct.objects.values().get(production_task=self.task)
        before_task = ProductionTask.objects.values().get(pk=self.task.pk)
        payload = self.build()
        self.assertEqual((Bom.objects.count(), BomImportDraftReceipt.objects.count()), (0, 0))
        self.assertEqual(self.preview["checks"]["exit_code"], 0)
        saved = self.save(payload)
        self.assertEqual(saved["Idempotency-Replayed"], "false")
        again = self.save(payload, 200)
        self.assertEqual(again["Idempotency-Replayed"], "true")
        self.assertEqual(again.json(), saved.json())
        self.assertEqual(saved.data["data"]["readback_diff"],
                         {"matched": True, "checked_boms": 1, "checked_lines": 1, "differences": []})
        bom = Bom.objects.get()
        self.assertEqual(bom.status, BomStatus.PENDING_CONFIRMATION)
        self.assertIsNone(bom.product_information_confirmed_at)
        self.assertIsNone(bom.product_information_confirmed_by_employee_id)
        self.assertIsNone(bom.confirmed_at)
        item = BomLine.objects.get()
        self.assertEqual((str(item.material_catalog_id), item.part_name), (self.item["material_catalog_id"], self.item["name"]))
        self.assertEqual((item.unit_consumption, item.total_consumption, item.budget_quantity,
                          item.purchase_consumption, item.total_purchase_quantity), ("2", "", "", "", ""))
        self.assertEqual(item.raw_values["import_plan"]["cell"], "D8")
        self.assertEqual(BomImportDraftReceipt.objects.count(), 1)
        self.assertEqual(list(AuditLog.objects.filter(object_type="BOM").values_list("action", flat=True)), ["CREATE"])
        self.assertEqual(before_product, ProductCatalog.objects.values().get(pk=self.product.pk))
        self.assertEqual(before_line, ProductionTaskProduct.objects.values().get(production_task=self.task))
        self.assertEqual(before_task, ProductionTask.objects.values().get(pk=self.task.pk))
        detail = self.client.get(f"/api/v1/boms/{bom.pk}/")
        self.assertEqual(detail.status_code, 200, detail.data)
        self.assertEqual(detail["ETag"], saved.data["data"]["drafts"][0]["etag"])
        actual = detail.data["data"]["sections"][0]["lines"][0]
        self.assertEqual((actual["unit_consumption"], actual["total_consumption"]), ("2", ""))

    def test_pure_text_rejected_explicit_pending_retained_no_catalog_creation(self):
        row = {k: v for k, v in self.item.items() if k not in ("material_catalog_id", "material_selection")}
        self.save(self.build(row), 400)
        self.assertFalse(Bom.objects.exists())
        self.assertFalse(BomImportDraftReceipt.objects.exists())
        for malformed in [dict(row, pending_new="true"), dict(self.item, pending_new=True)]:
            self.assertEqual(self.client.post(BASE + "build/", self.payload(malformed), format="json").status_code, 400)
        before = MaterialCatalog.objects.count(), RawMaterialInformation.objects.count()
        result = self.save(self.build(dict(row, pending_new=True, name="待选配件")))
        self.assertEqual(result.data["data"]["drafts"][0]["pending_new_count"], 1)
        self.assertEqual(result.data["data"]["check_exit_code"], 1)
        line = BomLine.objects.get()
        self.assertTrue(line.raw_values["import_material_matching_deferred"])
        self.assertIsNone(line.material_catalog_id)
        self.assertEqual((MaterialCatalog.objects.count(), RawMaterialInformation.objects.count()), before)

    def test_missing_or_tampered_token_and_forged_server_fields(self):
        inp, headers = self.build()
        self.save((self.payload(), headers), 400)
        self.save(({**inp, "plan_token": inp["plan_token"] + "a"}, headers), 400)
        for params in ({"intent": "verify"}, {"lines": []}, {"product_information_confirmed_at": "now"}):
            self.save(({**inp, **params}, headers), 400)
        changed = deepcopy(inp)
        changed["extraction"]["rows"][0]["quantity"]["purchase_total"] = 100
        self.save((changed, headers), 400)
        self.save((inp, {"HTTP_IF_MATCH": headers["HTTP_IF_MATCH"]}), 400)
        self.save((inp, {"HTTP_IDEMPOTENCY_KEY": "test"}), 428)
        self.save((inp, {**headers, "HTTP_IF_MATCH": '"stale"'}), 409)
        self.assertFalse(Bom.objects.exists())
        self.assertFalse(BomImportDraftReceipt.objects.exists())

    def test_recheck_employee_and_authorization_including_replay(self):
        payload = self.build()
        self.client.force_authenticate(self.employee_user("OTHER"))
        self.save(payload, 403)
        self.client.force_authenticate(self.employee_user("DENIED", grants=False))
        self.save(payload, 403)
        self.assertEqual(self.client.post(BASE + "build/", self.payload(), format="json").status_code, 403)
        self.client.force_authenticate(self.user)
        self.save(payload)
        self.user.user_permissions.clear()
        self.client.force_authenticate(get_user_model().objects.get(pk=self.user.pk))
        self.save(payload, 403)
        self.assertEqual(Bom.objects.count(), 1)

    def test_stale_task_product_or_catalog_returns_409_and_does_not_consume_key(self):
        for record in (self.task, self.task.products.get(), MaterialCatalog.objects.get(pk=self.item["material_catalog_id"])):
            body, headers = self.build()
            record.save(update_fields=["updated_at"])
            self.save((body, headers), 409)
            self.assertEqual(BomImportDraftReceipt.objects.count(), 0)
        fresh, h = self.build()
        self.save((fresh, {**h, "HTTP_IDEMPOTENCY_KEY": headers["HTTP_IDEMPOTENCY_KEY"]}))
        self.assertEqual(Bom.objects.count(), 1)

    def test_competing_new_version_and_key_reuse_do_not_duplicate(self):
        first = self.build()
        competing = self.build()
        self.save(first)
        self.save(competing, 409)
        revised, h = self.build(dict(self.item, quantity={"per_unit": 1, "purchase_total": 10}))
        self.save((revised, {**h, "HTTP_IDEMPOTENCY_KEY": first[1]["HTTP_IDEMPOTENCY_KEY"]}), 409)
        self.assertEqual(Bom.objects.count(), 1)
        self.save((revised, h))
        self.assertEqual(sorted(Bom.objects.values_list("version_number", flat=True)), [1, 2])
        self.assertEqual(BomLine.objects.get(section__bom__version_number=1).unit_consumption, "2")
        Bom.objects.get(version_number=1).save(update_fields=["updated_at"])
        self.save(first, 409)
        self.assertEqual(Bom.objects.count(), 2)

    def test_two_products_each_purchase_by_unit_external_keeps_zero_manufacturing(self):
        from apps.procurement.services import _source_quantity
        self.products.append(self.new_product(2, 12))
        shared = dict(self.item, quantity={"per_unit": 2, "net_total": 44, "purchase_total": 47})
        external = dict(self.item, cell="D9", source_text="外供配件", supply="外供",
                        quantity={"per_unit": 0, "purchase_per_unit": 0})
        payload = self.build(shared, external)
        response = self.save(payload)
        self.save(payload, 200)
        self.assertEqual((Bom.objects.count(), BomLine.objects.count(), BomImportDraftReceipt.objects.count()), (2, 4, 1))
        self.assertEqual(response.data["data"]["readback_diff"]["checked_lines"], 4)
        lines = BomLine.objects.order_by("section__bom__product_line__line_number")
        self.assertEqual([_source_quantity(line, line.section.bom)[0] for line in lines.filter(source_row_number=8)], [20, 24])
        self.assertEqual([(line.purchase_required, line.total_consumption, line.total_purchase_quantity, line.budget_quantity)
                          for line in lines.filter(source_row_number=8)], [(True, "", "", "")] * 2)
        for line in lines.filter(source_row_number=9):
            self.assertFalse(line.purchase_required)
            self.assertEqual((line.unit_consumption, line.total_consumption, line.purchase_consumption), ("0", "", ""))

    def test_readback_detects_persisted_difference_and_rolls_back_whole_batch(self):
        self.products.append(self.new_product(2, 12))
        payload = self.build(dict(self.item, quantity={"per_unit": 1, "purchase_total": 22}))
        persist = PreparedDraft.persist

        def change_second_after_insert(draft, bom):
            persist(draft, bom)
            if draft.product_id == self.products[-1]["id"]:
                BomLine.objects.filter(section__bom=bom).update(total_consumption="999")

        with patch.object(PreparedDraft, "persist", change_second_after_insert):
            response = self.save(payload, 409)
        diff = response.data["error"]["meta"]["readback_diff"]
        self.assertFalse(diff["matched"])
        self.assertEqual((diff["checked_boms"], diff["checked_lines"]), (2, 2))
        delta, = diff["differences"]
        self.assertEqual((delta["cell"], delta["field"], delta["expected"], delta["actual"]), ("D8", "total_consumption", "", "999"))
        self.assertFalse(Bom.objects.exists())
        self.assertFalse(BomLine.objects.exists())
        self.assertFalse(BomImportDraftReceipt.objects.exists())
        self.assertFalse(AuditLog.objects.filter(object_type="BOM").exists())
        self.save(payload)

    def test_readback_checks_effective_purchase_flag_and_source_metadata(self):
        outside = dict(self.item, source_text="外供连接块", supply="外供", quantity={"per_unit": 2})
        payload = self.build(outside)
        persist = PreparedDraft.persist

        def change_flags_after_insert(draft, bom):
            persist(draft, bom)
            line = BomLine.objects.get(section__bom=bom)
            BomLine.objects.filter(pk=line.pk).update(raw_values={**line.raw_values, "purchase_required": 0})
            Bom.objects.filter(pk=bom.pk).update(source_metadata={})

        with patch.object(PreparedDraft, "persist", change_flags_after_insert):
            response = self.save(payload, 409)
        changes = response.data["error"]["meta"]["readback_diff"]["differences"]
        self.assertEqual({c["field"] for c in changes}, {"source_metadata", "purchase_required"})
        flag = next(c for c in changes if c["field"] == "purchase_required")
        self.assertEqual((flag["cell"], flag["expected"], flag["actual"]), ("D8", False, True))
        self.assertFalse(Bom.objects.exists())
        self.assertFalse(BomImportDraftReceipt.objects.exists())

    def test_invalid_selection_and_unassigned_row_cannot_silently_disappear(self):
        unlisted = deepcopy(self.item)
        unlisted["material_selection"]["attributes"]["specification"] = "目录中未维护"
        self.save(self.build(unlisted), 400)
        self.save(self.build(dict(self.item, name="另一个品名")), 400)
        self.save(self.build(dict(self.item, material_catalog_id=str(uuid4()))), 400)
        self.save(self.build(self.item, dict(self.item, cell="D9", scope="UNKNOWN")), 400)
        self.save(self.build(dict(self.item, source_text="外供", supply="自购")), 400)
        self.assertFalse(Bom.objects.exists())
        self.assertFalse(BomImportDraftReceipt.objects.exists())
        self.assertEqual(MaterialCatalog.objects.get(pk=self.item["material_catalog_id"]).attribute_values.count(), 1)

    def test_pipe_totals_match_erp_and_external_tube_is_not_purchased(self):
        self.products.append(self.new_product(2, 10))
        tube = {"sheet": "用料", "cell": "C10", "source_text": "钢管电镀", "unit": "根", "category": "管材类",
                "supply": "自购", "scope": "ALL", "quantity": {"per_unit": 2, "purchase_total": 12},
                "pipe": {"cutting_length_mm": 500, "pieces_per_bar": 4, "source_raw_bar_length_m": "2.1"},
                **directory("TUBE", "TUBE", "圆管", {"shape": "圆管", "section_size": "20",
                                                      "thickness": "1", "material": "钢"}, "根")}
        outside = dict(tube, source_text="外供钢管电镀", cell="C11", supply="外供", quantity={"per_unit": 1})
        self.save(self.build(tube, outside))
        ordered = BomLine.objects.order_by("section__bom__product_line__line_number")
        lines = list(ordered.filter(source_row_number=10))
        self.assertEqual([line.suggested_bar_count for line in lines], [5, 7])
        self.assertEqual(sum(line.suggested_purchase_meters for line in lines), Decimal("25.2"))
        for line in lines:
            self.assertEqual(line.total_consumption, "20")
            self.assertTrue(line.raw_values["tube_formula_snapshot"]["updated_at"])
        for line in ordered.filter(source_row_number=11):
            self.assertFalse(line.purchase_required)
            self.assertEqual((line.total_consumption, line.total_purchase_quantity), ("10", ""))

    def test_measured_tube_weight_needs_single_object_evidence_and_survives_readback(self):
        tube = {"sheet": "用料", "cell": "C10", "source_text": "钢管电镀", "unit": "根", "category": "管材类",
                "supply": "自购", "scope": "ALL", "quantity": {"per_unit": 2, "purchase_total": 5},
                "pipe": {"cutting_length_mm": 500, "pieces_per_bar": 4, "source_raw_bar_length_m": "2.1"},
                "tube_weights": {"cut": {"cell": "H10", "unit_weight_kg": "0.3", "measurement_text": "总重实测 300g"},
                                 "bar": {"cell": "M10", "unit_weight_kg": "1.25", "measurement_text": "整根单支实测 1.25kg"}},
                **directory("TUBE", "TUBE", "估算核对管", {"shape": "圆管", "section_size": "20",
                                                       "thickness": "1", "material": "钢"}, "根")}
        self.save(self.build(tube), 400)
        self.assertFalse(Bom.objects.exists())
        tube["tube_weights"]["cut"]["measurement_text"] = "切段单支实测 300g"
        self.save(self.build(tube))
        raw = BomLine.objects.get().raw_values
        self.assertTrue(raw["tube_metrics_manual"])
        self.assertEqual((raw["purchase_unit_weight_kg"], raw["long_material_unit_weight_kg"],
                          raw["long_material_total_weight_kg"]), ("0.3000", "1.2500", "6.2500"))
        self.assertEqual(raw["import_plan"]["cut"]["cell"], "H10")

    def test_hardware_weight_and_pending_unidentified_rivet_are_separate(self):
        washer = dict(self.item, material="钢", specification="M6", **directory(
            "HARDWARE", "HARDWARE", "平垫片", {"material": "钢", "specification": "M6"}, "个"))
        pending = {"sheet": "用料", "cell": "D9", "source_text": "铆钉", "category": "五金件", "name": "铆钉",
                   "unit": "个", "supply": "自购", "pending_new": True, "quantity": {"per_unit": 1, "purchase_total": 10}}
        response = self.save(self.build(washer, pending))
        self.assertEqual(response.data["data"]["check_exit_code"], 1)
        self.assertEqual(self.preview["checks"]["questions"][0]["code"], "WEIGHT_KIND")
        known = BomLine.objects.get(source_row_number=8)
        self.assertEqual(known.raw_values["hardware_weight_mode"], "AUTO")
        self.assertEqual(known.raw_values["hardware_weight_snapshot"], self.preview["plan"]["lines"][0]["hardware_weight"]["calculation_snapshot"])
        self.assertGreater(Decimal(known.weight_grams), 0)
        self.assertNotIn("hardware_weight_mode", BomLine.objects.get(source_row_number=9).raw_values)

    def test_selected_plastic_washer_can_be_saved_without_metal_weight(self):
        washer = dict(self.item, category="塑料件类", source_text="测试塑料垫片 小号 PE",
                      specification="小号", **directory(
                          "PLASTIC", "PLASTIC", "测试塑料垫片", {"specification": "小号", "material": "PE"}, "个"))
        payload = self.build(washer)
        self.assertEqual(self.preview["plan"]["questions"], [])
        self.assertEqual(self.preview["checks"]["questions"], [])
        self.assertNotIn("hardware_weight", self.preview["plan"]["lines"][0])
        self.save(payload)
        line = BomLine.objects.get(source_row_number=8)
        self.assertEqual(str(line.material_catalog_id), washer["material_catalog_id"])
        self.assertNotIn("hardware_weight_mode", line.raw_values)
        self.assertNotIn("hardware_weight_snapshot", line.raw_values)

    def test_fabric_conversion_cut_links_and_component_ratios(self):
        fabric = {"sheet": "布面", "cell": "D10", "source_text": "网布面料", "category": "面料类", "unit": "码",
                  "supply": "自购", "quantity": {"per_unit": 2, "purchase_total": 20}, "purchase_cell": "M10",
                  **directory("FABRIC", "AUXILIARY_GENERAL", "网布", {"specification": "标准网"}, "米")}
        part = {"sheet": "布面", "cell": "B11", "source_text": "面部", "category": "裁剪明细", "unit": "个",
                "role": "SEWN_PART", "quantity": {"per_unit": 2}, "name": "面部", "pending_new": True}
        cut = {"sheet": "布面", "cell": "B12", "source_text": "18×9/10厘米", "specification": "18×10cm",
               "role": "CUT_PIECE", "unit": "片", "category": "裁剪明细", "quantity": {"per_unit": 6},
               "links": {"parent_part_row": 11, "fabric_source_row": 10},
               **directory("FABRIC_SEMI", "FABRIC_SEMI", "面片", {}, "片")}
        self.save(self.build(cut, part, fabric))
        source = BomLine.objects.get(source_row_number=10)
        self.assertEqual((source.unit, source.total_consumption, source.total_purchase_quantity), ("米", "18.288", "18.288"))
        self.assertEqual(source.raw_values["import_plan"]["unit"], "码")
        piece = BomLine.objects.get(component_kind="CUT_PIECE")
        self.assertEqual((piece.parent_part.parts_per_product, piece.pieces_per_part, piece.total_consumption), (2, 3, "60"))
        self.assertEqual(piece.fabric_source_line_id, source.pk)
        self.assertFalse(piece.purchase_required)
        self.assertTrue(piece.material_selection_snapshot["selection_kind"])

    def test_new_endpoint_never_calls_automatic_review_or_other_draft_refresh(self):
        with patch("apps.boms.services._reuse_confirmed_product_review", side_effect=AssertionError("复用了产品核对")), \
                patch("apps.boms.services.refresh_last_pipe_draft", side_effect=AssertionError("修改了其他草稿")):
            self.save(self.build())
        self.assertIsNone(Bom.objects.get().product_information_confirmed_at)


class ImportDraftConcurrencyTests(DraftFixtures, APITransactionTestCase):
    def test_same_key_in_two_transactions_creates_exactly_one_draft(self):
        body, headers = self.build()
        barrier = Barrier(2, timeout=15)
        user_id = self.user.pk

        def submit():
            try:
                client = APIClient()
                client.force_authenticate(get_user_model().objects.get(pk=user_id))
                barrier.wait()
                result = client.post(BASE + "save-draft/", body, format="json", **headers)
                return result.status_code, result.json()
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            requests = [pool.submit(submit) for _ in range(2)]
            results = [f.result(timeout=30) for f in requests]
        self.assertEqual(sorted(code for code, _ in results), [200, 201], results)
        self.assertEqual(results[0][1], results[1][1])
        self.assertEqual((Bom.objects.count(), BomLine.objects.count(), BomImportDraftReceipt.objects.count()), (1, 1, 1))
        self.assertEqual(AuditLog.objects.filter(object_type="BOM", action="CREATE").count(), 1)

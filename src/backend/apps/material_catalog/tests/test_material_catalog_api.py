from unittest.mock import patch
from uuid import uuid4

from django.apps import apps
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.db import IntegrityError, transaction
from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APIClient, APITestCase

from apps.audit.models import AuditLog
from apps.customers.models import CustomerAccount
from apps.inventory.models import MaterialTransfer, MaterialTransferLine, PublicStockBalance, Warehouse, WarehouseZone
from apps.organizations.models import Employee
from apps.procurement.models import PurchaseGroup, PurchaseGroupLine
from apps.production_tasks.models import ProductionTask
from apps.products.models import RawMaterialInformation
from apps.reference_data.models import Currency, ProductionUnit


ROOT = "/api/v1/material-catalog/"


class MaterialCatalogApiTests(APITestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_superuser(
            username="catalog_admin", password="CatalogTestPassword123!", email=""
        )
        self.employee = Employee.objects.create(
            user=self.user, employee_code="CATALOG_ADMIN", display_name="原料管理测试员"
        )
        self.client = APIClient()
        self.client.force_authenticate(self.user)
        self.sequence = 0

    def create_catalog(self, **overrides):
        self.sequence += 1
        payload = {"name": f"铁管 {self.sequence}", "category_key": "TUBE", "template_key": "TUBE"}
        payload.update(overrides)
        response = self.client.post(ROOT, payload, format="json")
        self.assertEqual(response.status_code, 201, getattr(response, "data", None))
        self.assertIn("ETag", response)
        return response

    def write(self, previous, method, suffix="", payload=None):
        url = f"{ROOT}{previous.data['data']['id']}/{suffix}"
        return getattr(self.client, method)(
            url, payload or {}, format="json", HTTP_IF_MATCH=previous["ETag"]
        )

    def add_value(self, previous, field="material", value="Q235", scope="BASE", parent_id=None):
        return self.write(previous, "post", "values/", {
            "scope": scope, "field_key": field, "value": value, "parent_id": parent_id,
        })

    def assert_write(self, response):
        self.assertEqual(response.status_code, 200, getattr(response, "data", None))
        self.assertIn("ETag", response)
        return response

    def test_options_exposes_fixed_templates_and_available_units(self):
        response = self.client.get(f"{ROOT}options/")
        self.assertEqual(response.status_code, 200)
        categories = {row["key"]: row for row in response.data["data"]["categories"]}
        self.assertEqual(set(categories), {"TUBE", "FABRIC", "HARDWARE", "PLASTIC", "PACKAGING", "AUXILIARY", "FABRIC_SEMI"})
        self.assertEqual({row["key"] for row in categories["PACKAGING"]["templates"]}, {"CARTON", "BAG", "PACKAGING_GENERAL"})
        self.assertEqual({row["key"] for row in categories["AUXILIARY"]["templates"]}, {"TAPE", "COTTON", "AUXILIARY_GENERAL"})
        self.assertTrue(categories["TUBE"]["templates"][0]["supports_spray"])
        self.assertFalse(categories["FABRIC"]["templates"][0]["supports_spray"])
        self.assertEqual({row["key"] for row in response.data["data"]["spray_fields"]}, {"color", "length", "unit"})
        self.assertEqual(response.data["data"]["units"], [])

    def test_packaging_box_defaults_preserve_input_colors_and_exclude_labels(self):
        for template, name, is_box in (
            ("CARTON", "11号半盖", True), ("PACKAGING_GENERAL", "外箱/12号", True),
            ("PACKAGING_GENERAL", "彩色展示盒", True), ("PACKAGING_GENERAL", "邮购盒（两个装）", True),
            ("PACKAGING_GENERAL", "11号-半盖（外箱）", True), ("PACKAGING_GENERAL", "彩盒", True),
            ("PACKAGING_GENERAL", "外箱不干胶", False), ("PACKAGING_GENERAL", "箱唛贴纸", False),
            ("PACKAGING_GENERAL", "外箱胶带", False), ("BAG", "外箱袋", False),
        ):
            with self.subTest(name=name):
                response = self.create_catalog(category_key="PACKAGING", template_key=template, name=name,
                    values=[{"id": str(uuid4()), "scope": "BASE", "field_key": "color", "value": "白", "parent_id": None}])
                colors = [row["value"] for row in response.data["data"]["values"] if row["field_key"] == "color"]
                self.assertCountEqual(colors, ["白", "彩盒", "棕盒"] if is_box else ["白"])

    def test_existing_box_colors_backfill_is_idempotent(self):
        from importlib import import_module
        from django.db import connection

        backfill = import_module("apps.material_catalog.migrations.0008_packaging_box_colors").add_box_colors
        Catalog = apps.get_model("material_catalog", "MaterialCatalog")
        targets = [Catalog.objects.create(category_key="PACKAGING", template_key=template, name=name)
                   for template, name in (("CARTON", "12号"), ("PACKAGING_GENERAL", "外箱-12号全盖"),
                                          ("PACKAGING_GENERAL", "外箱箱唛牛皮纸不干胶"))]
        for catalog in targets:
            catalog.attribute_values.create(scope="BASE", field_key="color", value="白")
        with connection.schema_editor(atomic=False) as editor:
            backfill(apps, editor)
            backfill(apps, editor)
        for catalog in targets:
            expected = ["白"] if catalog == targets[-1] else ["白", "彩盒", "棕盒"]
            self.assertCountEqual(catalog.attribute_values.values_list("value", flat=True), expected)

    def test_creation_trims_name_adds_no_color_and_preserves_legacy_materials(self):
        before = list(RawMaterialInformation.objects.order_by("id").values_list("id", "updated_at"))
        response = self.create_catalog(name="  铁管  ")
        data = response.data["data"]
        self.assertEqual(data["name"], "铁管")
        self.assertFalse(data["spray_enabled"])
        self.assertEqual([(v["scope"], v["field_key"], v["value"]) for v in data["values"]], [("BASE", "color", "无颜色")])
        self.assertEqual(data["units"], [])
        detail = self.client.get(f"{ROOT}{data['id']}/")
        self.assertEqual(detail["ETag"], response["ETag"])
        self.assertEqual(before, list(RawMaterialInformation.objects.order_by("id").values_list("id", "updated_at")))
        audit = AuditLog.objects.get(object_type="MATERIAL_CATALOG", object_id=data["id"])
        self.assertEqual(audit.actor_employee_id, self.employee.pk)
        self.assertEqual(audit.after_data["name"], "铁管")

    def test_hardware_flow_unit_save_and_delete_preserve_allowed_units(self):
        current = self.create_catalog(name="螺丝", category_key="HARDWARE", template_key="HARDWARE")
        unit = ProductionUnit.objects.filter(status="ACTIVE", archived_at__isnull=True).first()
        current = self.assert_write(self.write(current, "post", "units/", {"scope": "BASE", "unit_id": str(unit.pk)}))
        allowed_units = current.data["data"]["units"]
        current = self.assert_write(self.add_value(current, field="flow_unit", value="KG"))
        self.assertEqual(current.data["data"]["units"], allowed_units)
        self.assertEqual(self.add_value(current, field="flow_unit", value="KG").status_code, 400)
        option = next(value for value in current.data["data"]["values"] if value["field_key"] == "flow_unit")
        self.assertEqual((option["scope"], option["value"]), ("BASE", "KG"))
        current = self.assert_write(self.write(current, "delete", f"values/{option['id']}/"))
        self.assertEqual(current.data["data"]["units"], allowed_units)
        self.assertFalse(any(value["field_key"] == "flow_unit" for value in current.data["data"]["values"]))
        model = apps.get_model("material_catalog", "MaterialAttributeValue")
        self.assertFalse(model.objects.filter(pk=option["id"]).exists())

    def test_flow_unit_is_rejected_outside_hardware_base_group(self):
        tube = self.create_catalog()
        self.assertEqual(self.add_value(tube, field="flow_unit", value="KG").status_code, 400)
        hardware = self.create_catalog(category_key="HARDWARE", template_key="HARDWARE")
        hardware = self.assert_write(self.write(hardware, "patch", payload={"spray_enabled": True}))
        self.assertEqual(self.add_value(hardware, field="flow_unit", value="KG", scope="SPRAY").status_code, 400)

    def test_packaging_box_shapes_are_independent_options_and_delete_without_losing_size(self):
        for template, size_field in (("CARTON", "size"), ("BAG", "size"), ("PACKAGING_GENERAL", "specification")):
            with self.subTest(template=template):
                current = self.create_catalog(category_key="PACKAGING", template_key=template)
                current = self.assert_write(self.add_value(current, field=size_field, value="95*65"))
                if template == "BAG":
                    current = self.assert_write(self.add_value(current, field="bag_type", value="自封袋"))
                current = self.assert_write(self.add_value(current, field="box_type", value="半盖"))
                current = self.assert_write(self.add_value(current, field="box_type", value="天地盖"))
                self.assertEqual(self.add_value(current, field="box_type", value="半盖").status_code, 400)
                shapes = [value for value in current.data["data"]["values"] if value["field_key"] == "box_type"]
                self.assertEqual({value["value"] for value in shapes}, {"半盖", "天地盖"})
                self.assertTrue(all(value["scope"] == "BASE" and value["parent_id"] is None for value in shapes))
                current = self.assert_write(self.write(current, "delete", f"values/{shapes[0]['id']}/"))
                self.assertEqual(sum(value["field_key"] == "box_type" for value in current.data["data"]["values"]), 1)
                self.assertTrue(any(value["field_key"] == size_field and value["value"] == "95*65" for value in current.data["data"]["values"]))
                if template == "BAG":
                    self.assertTrue(any(value["field_key"] == "bag_type" and value["value"] == "自封袋" for value in current.data["data"]["values"]))
                self.assertEqual(current.data["data"]["units"], [])

    def test_packaging_models_save_and_delete_preserve_size_box_shape_thickness_and_units(self):
        options = self.client.get(f"{ROOT}options/").data["data"]["categories"]
        templates = next(category for category in options if category["key"] == "PACKAGING")["templates"]
        self.assertTrue(all({"key": "model", "label": "型号", "kind": "text"} in template["fields"] for template in templates))
        unit = ProductionUnit.objects.filter(status="ACTIVE", archived_at__isnull=True).first()
        for template, size_field in (("CARTON", "size"), ("BAG", "size"), ("PACKAGING_GENERAL", "specification")):
            with self.subTest(template=template):
                current = self.create_catalog(category_key="PACKAGING", template_key=template)
                current = self.assert_write(self.add_value(current, field=size_field, value="78*65"))
                current = self.assert_write(self.add_value(current, field="box_type", value="半盖"))
                if template == "BAG":
                    current = self.assert_write(self.add_value(current, field="thickness", value="3丝"))
                current = self.assert_write(self.write(current, "post", "units/", {"scope": "BASE", "unit_id": str(unit.pk)}))
                original_values, original_units = current.data["data"]["values"], current.data["data"]["units"]
                for model in ("2.5MM", "10.1*7.6"):
                    current = self.assert_write(self.add_value(current, field="model", value=model))
                self.assertEqual(self.add_value(current, field="model", value="2.5MM").status_code, 400)
                models = [value for value in current.data["data"]["values"] if value["field_key"] == "model"]
                self.assertEqual({value["value"] for value in models}, {"2.5MM", "10.1*7.6"})
                current = self.assert_write(self.write(current, "delete", f"values/{models[0]['id']}/"))
                self.assertEqual(sum(value["field_key"] == "model" for value in current.data["data"]["values"]), 1)
                self.assertEqual([value for value in current.data["data"]["values"] if value["field_key"] != "model"], original_values)
                self.assertEqual(current.data["data"]["units"], original_units)
                self.assertEqual(self.add_value(current, field="model", value="2.5MM", scope="SPRAY").status_code, 400)

    def test_fabric_semi_width_save_and_delete_preserve_specification_and_units(self):
        options = self.client.get(f"{ROOT}options/").data["data"]["categories"]
        fields = next(category for category in options if category["key"] == "FABRIC_SEMI")["templates"][0]["fields"]
        self.assertIn({"key": "width", "label": "门幅", "kind": "text"}, fields)
        current = self.create_catalog(name="椅面", category_key="FABRIC_SEMI", template_key="FABRIC_SEMI")
        current = self.assert_write(self.add_value(current, field="specification", value="103*60/49*80/29"))
        unit = ProductionUnit.objects.filter(status="ACTIVE", archived_at__isnull=True).first()
        current = self.assert_write(self.write(current, "post", "units/", {"scope": "BASE", "unit_id": str(unit.pk)}))
        allowed_units = current.data["data"]["units"]
        # 1.50 只是写法不同，会认成已有的 1.5，不多出一条。
        for width in ("1.5", "1.50", "1.6"):
            current = self.assert_write(self.add_value(current, field="width", value=width))
        self.assertEqual(self.add_value(current, field="width", value="1.5").status_code, 400)
        widths = [value for value in current.data["data"]["values"] if value["field_key"] == "width"]
        self.assertEqual({value["value"] for value in widths}, {"1.5", "1.6"})
        current = self.assert_write(self.write(current, "delete", f"values/{widths[0]['id']}/"))
        self.assertEqual(sum(value["field_key"] == "width" for value in current.data["data"]["values"]), 1)
        self.assertTrue(any(value["field_key"] == "specification" and value["value"] == "103*60/49*80/29" for value in current.data["data"]["values"]))
        self.assertEqual(current.data["data"]["units"], allowed_units)
        self.assertEqual(self.add_value(current, field="width", value="1.5", scope="SPRAY").status_code, 400)

    def test_duplicate_names_are_rejected_within_category_only(self):
        self.create_catalog(name="圆管")
        duplicate = self.client.post(ROOT, {"name": " 圆管 ", "category_key": "TUBE", "template_key": "TUBE"}, format="json")
        self.assertEqual(duplicate.status_code, 400)
        self.create_catalog(name="圆管", category_key="HARDWARE", template_key="HARDWARE")

    def test_invalid_category_template_and_unknown_payload_keys_are_rejected(self):
        for payload in (
            {"name": "A", "category_key": "UNKNOWN", "template_key": "UNKNOWN"},
            {"name": "A", "category_key": "PACKAGING", "template_key": "TUBE"},
            {"name": "A", "category_key": "AUXILIARY"},
            {"name": " ", "category_key": "TUBE", "template_key": "TUBE"},
            {"name": "A", "category_key": "TUBE", "template_key": "TUBE", "unit": "米"},
        ):
            with self.subTest(payload=payload):
                response = self.client.post(ROOT, payload, format="json")
                self.assertEqual(response.status_code, 400)
                self.assertIn("field_errors", response.data["error"])

    def test_list_filters_category_and_name_without_generating_combinations(self):
        first = self.create_catalog(name="钢管")
        self.create_catalog(name="钢管", category_key="HARDWARE", template_key="HARDWARE")
        self.create_catalog(name="铜管")
        current = self.assert_write(self.add_value(first, value="Q235"))
        self.assert_write(self.add_value(current, value="Q345"))
        response = self.client.get(ROOT, {"category": "TUBE", "q": "钢", "page_size": 1})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["meta"]["total"], 1)
        self.assertEqual(response.data["data"][0]["id"], first.data["data"]["id"])
        self.assertEqual(self.client.get(ROOT).data["meta"]["total"], 3)
        self.assertEqual(self.client.get(ROOT, {"category": "OTHER"}).status_code, 400)

    def test_values_are_per_catalog_and_reject_duplicates_and_blank_values(self):
        first = self.create_catalog()
        second = self.create_catalog()
        current = self.assert_write(self.add_value(first, value=" Q235 "))
        self.assertNotEqual(current["ETag"], first["ETag"])
        self.assertEqual(self.add_value(current, value="Q235").status_code, 400)
        self.assertEqual(self.add_value(current, value="  ").status_code, 400)
        self.assert_write(self.add_value(second, value="Q235"))
        self.assertEqual(len(current.data["data"]["values"]), 2)

    def test_fixed_template_fields_and_scope_are_enforced(self):
        catalog = self.create_catalog()
        for field, scope in (("fabric_spec", "BASE"), ("unit", "BASE"), ("material", "SPRAY"), ("color", "OTHER")):
            with self.subTest(field=field, scope=scope):
                self.assertEqual(self.add_value(catalog, field=field, scope=scope).status_code, 400)
        self.assertEqual(self.add_value(catalog, field="color", value="黑色", scope="SPRAY").status_code, 400)

    def test_edit_attribute_preserves_identity_and_records_old_and_new_value(self):
        current = self.assert_write(self.add_value(self.create_catalog(), value="Q235"))
        option = next(row for row in current.data["data"]["values"] if row["field_key"] == "material")
        legacy = list(RawMaterialInformation.objects.order_by("id").values_list("id", "updated_at"))
        changed = self.assert_write(self.write(current, "patch", f"values/{option['id']}/", {"value": " Q345 "}))
        edited = next(row for row in changed.data["data"]["values"] if row["id"] == option["id"])
        self.assertEqual(edited, {**option, "value": "Q345"})
        self.assertEqual(len(changed.data["data"]["values"]), len(current.data["data"]["values"]))
        self.assertNotEqual(changed["ETag"], current["ETag"])
        detail = self.client.get(f"{ROOT}{current.data['data']['id']}/")
        self.assertEqual(detail.data, changed.data)
        self.assertEqual(legacy, list(RawMaterialInformation.objects.order_by("id").values_list("id", "updated_at")))
        audit = AuditLog.objects.get(object_type="MATERIAL_CATALOG", object_id=current.data["data"]["id"], action="VALUE_CHANGED")
        self.assertIn(option, audit.before_data["values"])
        self.assertIn(edited, audit.after_data["values"])

    def test_edit_shape_and_dimension_preserve_parent_links_and_other_values(self):
        current = self.assert_write(self.add_value(self.create_catalog(), field="shape", value="方管"))
        shape = next(row for row in current.data["data"]["values"] if row["field_key"] == "shape")
        current = self.assert_write(self.add_value(current, field="section_size", value="20×30", parent_id=shape["id"]))
        dimension = next(row for row in current.data["data"]["values"] if row["field_key"] == "section_size")
        changed = self.assert_write(self.write(current, "patch", f"values/{shape['id']}/", {"value": "矩形管"}))
        self.assertIn(dimension, changed.data["data"]["values"])
        changed = self.assert_write(self.write(changed, "patch", f"values/{dimension['id']}/", {"value": "30×40"}))
        self.assertIn({**dimension, "value": "30*40"}, changed.data["data"]["values"])
        self.assertIn({**shape, "value": "矩形管"}, changed.data["data"]["values"])
        self.assertEqual(self.write(changed, "delete", f"values/{shape['id']}/").status_code, 400)

    def test_edit_value_rejects_active_duplicate_and_can_use_deleted_value(self):
        current = self.assert_write(self.add_value(self.create_catalog(), value="Q235"))
        original = next(row for row in current.data["data"]["values"] if row["field_key"] == "material")
        current = self.assert_write(self.add_value(current, value="Q345"))
        duplicate = next(row for row in current.data["data"]["values"] if row["value"] == "Q345")
        suffix = f"values/{original['id']}/"
        self.assertEqual(self.write(current, "patch", suffix, {"value": "Q345"}).status_code, 400)
        current = self.assert_write(self.write(current, "delete", f"values/{duplicate['id']}/"))
        changed = self.assert_write(self.write(current, "patch", suffix, {"value": "Q345"}))
        self.assertTrue(any(row["id"] == original["id"] and row["value"] == "Q345" for row in changed.data["data"]["values"]))

    def test_edit_value_rejects_missing_blank_oversized_and_relationship_payloads(self):
        current = self.create_catalog()
        option_id = current.data["data"]["values"][0]["id"]
        for payload in ({}, {"value": " "}, {"value": "x" * 301}, {"value": "蓝色", "scope": "SPRAY"},
                        {"value": "蓝色", "field_key": "material"}, {"value": "蓝色", "parent_id": str(uuid4())}):
            with self.subTest(payload=payload):
                self.assertEqual(self.write(current, "patch", f"values/{option_id}/", payload).status_code, 400)
        self.assertEqual(self.client.get(f"{ROOT}{current.data['data']['id']}/").data, current.data)

    def test_edit_values_and_units_reject_other_catalog_archived_and_unknown_options(self):
        current = self.create_catalog()
        value_id = current.data["data"]["values"][0]["id"]
        unit = ProductionUnit.objects.filter(status="ACTIVE", archived_at__isnull=True).first()
        current = self.assert_write(self.write(current, "post", "units/", {"scope": "BASE", "unit_id": str(unit.pk)}))
        unit_id = current.data["data"]["units"][0]["id"]
        other = self.create_catalog()
        for suffix, payload in ((f"values/{value_id}/", {"value": "蓝色"}),
                                (f"units/{unit_id}/", {"unit_id": str(unit.pk)})):
            self.assertEqual(self.write(other, "patch", suffix, payload).status_code, 404)
            current = self.assert_write(self.write(current, "delete", suffix))
            self.assertEqual(self.write(current, "patch", suffix, payload).status_code, 404)
        for resource, payload in (("values", {"value": "蓝色"}), ("units", {"unit_id": str(unit.pk)})):
            self.assertEqual(self.write(current, "patch", f"{resource}/{uuid4()}/", payload).status_code, 404)

    def test_edit_rejects_disabled_spray_group_without_changing_hidden_options(self):
        current = self.assert_write(self.write(self.create_catalog(), "patch", payload={"spray_enabled": True}))
        value = next(row for row in current.data["data"]["values"] if row["scope"] == "SPRAY")
        unit = ProductionUnit.objects.filter(status="ACTIVE", archived_at__isnull=True).first()
        current = self.assert_write(self.write(current, "post", "units/", {"scope": "SPRAY", "unit_id": str(unit.pk)}))
        option = current.data["data"]["units"][0]
        current = self.assert_write(self.write(current, "patch", payload={"spray_enabled": False}))
        for suffix, payload in ((f"values/{value['id']}/", {"value": "蓝色"}),
                                (f"units/{option['id']}/", {"unit_id": str(unit.pk)})):
            self.assertEqual(self.write(current, "patch", suffix, payload).status_code, 400)
        self.assertEqual(self.client.get(f"{ROOT}{current.data['data']['id']}/").data, current.data)

    def test_edit_unit_preserves_option_identity_and_does_not_rename_unit_dictionary(self):
        first, second = list(ProductionUnit.objects.filter(status="ACTIVE", archived_at__isnull=True)[:2])
        current = self.assert_write(self.write(self.create_catalog(), "post", "units/", {"scope": "BASE", "unit_id": str(first.pk)}))
        option = current.data["data"]["units"][0]
        dictionary = list(ProductionUnit.objects.order_by("id").values_list("id", "unit_name", "updated_at"))
        changed = self.assert_write(self.write(current, "patch", f"units/{option['id']}/", {"unit_id": str(second.pk)}))
        edited = {**option, "unit_id": str(second.pk), "unit_name": second.unit_name}
        self.assertEqual(changed.data["data"]["units"], [edited])
        self.assertEqual(changed.data["data"]["values"], current.data["data"]["values"])
        self.assertNotEqual(changed["ETag"], current["ETag"])
        self.assertEqual(dictionary, list(ProductionUnit.objects.order_by("id").values_list("id", "unit_name", "updated_at")))
        audit = AuditLog.objects.get(object_type="MATERIAL_CATALOG", object_id=current.data["data"]["id"], action="UNIT_CHANGED")
        self.assertEqual(audit.before_data["units"], [option])
        self.assertEqual(audit.after_data["units"], [edited])

    def test_edit_unit_rejects_duplicates_invalid_and_inactive_units(self):
        first, second = list(ProductionUnit.objects.filter(status="ACTIVE", archived_at__isnull=True)[:2])
        current = self.create_catalog()
        for unit in (first, second):
            current = self.assert_write(self.write(current, "post", "units/", {"scope": "BASE", "unit_id": str(unit.pk)}))
        option, duplicate = current.data["data"]["units"]
        suffix = f"units/{option['id']}/"
        self.assertEqual(self.write(current, "patch", suffix, {"unit_id": str(second.pk)}).status_code, 400)
        current = self.assert_write(self.write(current, "delete", f"units/{duplicate['id']}/"))
        current = self.assert_write(self.write(current, "patch", suffix, {"unit_id": str(second.pk)}))
        current = self.assert_write(self.write(current, "patch", suffix, {"unit_id": str(first.pk)}))
        for payload in ({}, {"unit_id": "bad"}, {"unit_id": str(uuid4())},
                        {"unit_id": str(first.pk), "scope": "SPRAY"}):
            with self.subTest(payload=payload):
                self.assertEqual(self.write(current, "patch", suffix, payload).status_code, 400)
        second.status = "INACTIVE"
        second.save(update_fields=["status", "updated_at"])
        self.assertEqual(self.write(current, "patch", suffix, {"unit_id": str(second.pk)}).status_code, 400)
        self.assertEqual(self.client.get(f"{ROOT}{current.data['data']['id']}/").data, current.data)

    def test_edit_options_require_fresh_etag_and_roll_back_on_audit_failure(self):
        current = self.create_catalog()
        first, second = list(ProductionUnit.objects.filter(status="ACTIVE", archived_at__isnull=True)[:2])
        current = self.assert_write(self.write(current, "post", "units/", {"scope": "BASE", "unit_id": str(first.pk)}))
        value_id = current.data["data"]["values"][0]["id"]
        option_id = current.data["data"]["units"][0]["id"]
        stale = current
        current = self.assert_write(self.add_value(current))
        for suffix, payload in ((f"values/{value_id}/", {"value": "蓝色"}),
                                (f"units/{option_id}/", {"unit_id": str(second.pk)})):
            with self.subTest(suffix=suffix):
                url = f"{ROOT}{current.data['data']['id']}/{suffix}"
                self.assertEqual(self.client.patch(url, payload, format="json").status_code, 428)
                self.assertEqual(self.write(stale, "patch", suffix, payload).status_code, 412)
                with patch("apps.material_catalog.services.write_audit_log", side_effect=RuntimeError("audit unavailable")):
                    with self.assertRaisesRegex(RuntimeError, "audit unavailable"):
                        self.write(current, "patch", suffix, payload)
                detail = self.client.get(f"{ROOT}{current.data['data']['id']}/")
                self.assertEqual((detail.data, detail["ETag"]), (current.data, current["ETag"]))

    def test_edit_same_value_and_unit_is_a_noop(self):
        current = self.create_catalog()
        value = current.data["data"]["values"][0]
        unit = ProductionUnit.objects.filter(status="ACTIVE", archived_at__isnull=True).first()
        current = self.assert_write(self.write(current, "post", "units/", {"scope": "BASE", "unit_id": str(unit.pk)}))
        option = current.data["data"]["units"][0]
        audits_before = AuditLog.objects.filter(object_type="MATERIAL_CATALOG", object_id=current.data["data"]["id"]).count()
        for suffix, payload in ((f"values/{value['id']}/", {"value": f" {value['value']} "}),
                                (f"units/{option['id']}/", {"unit_id": str(unit.pk)})):
            unchanged = self.assert_write(self.write(current, "patch", suffix, payload))
            self.assertEqual((unchanged.data, unchanged["ETag"]), (current.data, current["ETag"]))
        self.assertEqual(AuditLog.objects.filter(object_type="MATERIAL_CATALOG", object_id=current.data["data"]["id"]).count(), audits_before)

    def test_section_sizes_require_live_shape_in_same_catalog(self):
        first = self.create_catalog()
        second = self.create_catalog()
        shaped = self.assert_write(self.add_value(first, field="shape", value="异形管"))
        shape_id = next(v["id"] for v in shaped.data["data"]["values"] if v["field_key"] == "shape")
        self.assertEqual(self.add_value(shaped, field="section_size", value="20×30").status_code, 400)
        self.assertEqual(self.add_value(second, field="section_size", value="20×30", parent_id=shape_id).status_code, 400)
        self.assertEqual(self.add_value(shaped, field="material", parent_id=shape_id).status_code, 400)
        sized = self.assert_write(self.add_value(shaped, field="section_size", value="20×30", parent_id=shape_id))
        size_id = next(v["id"] for v in sized.data["data"]["values"] if v["field_key"] == "section_size")
        self.assertEqual(self.add_value(sized, field="section_size", value="30×40", parent_id=size_id).status_code, 400)
        self.assertEqual(self.write(sized, "delete", f"values/{shape_id}/").status_code, 400)
        without_size = self.assert_write(self.write(sized, "delete", f"values/{size_id}/"))
        without_shape = self.assert_write(self.write(without_size, "delete", f"values/{shape_id}/"))
        self.assertEqual(self.add_value(without_shape, field="section_size", value="20×30", parent_id=shape_id).status_code, 400)

    def test_same_dimension_text_can_belong_to_different_shapes(self):
        current = self.create_catalog()
        current = self.assert_write(self.add_value(current, field="shape", value="方管"))
        current = self.assert_write(self.add_value(current, field="shape", value="矩形管"))
        shapes = [v["id"] for v in current.data["data"]["values"] if v["field_key"] == "shape"]
        for shape in shapes:
            current = self.assert_write(self.add_value(current, field="section_size", value="20×20", parent_id=shape))
        self.assertEqual(sum(v["field_key"] == "section_size" for v in current.data["data"]["values"]), 2)

    def test_value_delete_and_readdition_create_new_option_with_audit(self):
        current = self.assert_write(self.add_value(self.create_catalog()))
        option_id = next(v["id"] for v in current.data["data"]["values"] if v["field_key"] == "material")
        deleted = self.assert_write(self.write(current, "delete", f"values/{option_id}/"))
        model = apps.get_model("material_catalog", "MaterialAttributeValue")
        self.assertFalse(model.objects.filter(pk=option_id).exists())
        self.assertEqual(self.write(deleted, "delete", f"values/{option_id}/").status_code, 404)
        restored = self.assert_write(self.add_value(deleted))
        self.assertNotEqual(option_id, next(v["id"] for v in restored.data["data"]["values"] if v["field_key"] == "material"))
        actions = set(AuditLog.objects.filter(object_type="MATERIAL_CATALOG", object_id=current.data["data"]["id"]).values_list("action", flat=True))
        self.assertTrue({"VALUE_REMOVED", "VALUE_ADDED"}.issubset(actions))

    def test_spray_toggle_preserves_same_catalog_and_hidden_group_values(self):
        original = self.create_catalog()
        enabled = self.assert_write(self.write(original, "patch", payload={"spray_enabled": True}))
        self.assertEqual(original.data["data"]["id"], enabled.data["data"]["id"])
        self.assertEqual([(v["field_key"], v["value"]) for v in enabled.data["data"]["values"] if v["scope"] == "SPRAY"], [("color", "无颜色")])
        colored = self.assert_write(self.add_value(enabled, field="color", value="黑色", scope="SPRAY"))
        disabled = self.assert_write(self.write(colored, "patch", payload={"spray_enabled": False}))
        self.assertEqual(colored.data["data"]["values"], disabled.data["data"]["values"])
        self.assertEqual(self.add_value(disabled, field="length", value="100", scope="SPRAY").status_code, 400)
        restored = self.assert_write(self.write(disabled, "patch", payload={"spray_enabled": True}))
        self.assertEqual(colored.data["data"]["values"], restored.data["data"]["values"])

    def test_spray_rejected_for_fabric_and_main_patch_cannot_rename_or_change_category(self):
        fabric = self.create_catalog(category_key="FABRIC", template_key="FABRIC")
        self.assertEqual(self.write(fabric, "patch", payload={"spray_enabled": True}).status_code, 400)
        for payload in ({"name": "新名称"}, {"category_key": "TUBE"}, {"spray_enabled": "yes"}, {}):
            with self.subTest(payload=payload):
                self.assertEqual(self.write(fabric, "patch", payload=payload).status_code, 400)

    def test_reenabling_spray_does_not_restore_a_deliberately_removed_default_color(self):
        current = self.assert_write(self.write(self.create_catalog(), "patch", payload={"spray_enabled": True}))
        color_id = next(v["id"] for v in current.data["data"]["values"] if v["scope"] == "SPRAY")
        current = self.assert_write(self.write(current, "delete", f"values/{color_id}/"))
        current = self.assert_write(self.write(current, "patch", payload={"spray_enabled": False}))
        current = self.assert_write(self.write(current, "patch", payload={"spray_enabled": True}))
        self.assertFalse(any(v["scope"] == "SPRAY" for v in current.data["data"]["values"]))

    def test_spray_options_can_be_managed_for_hardware_without_duplicating_base(self):
        current = self.create_catalog(category_key="HARDWARE", template_key="HARDWARE")
        current = self.assert_write(self.add_value(current, field="surface_finish", value="镀锌"))
        current = self.assert_write(self.write(current, "patch", payload={"spray_enabled": True}))
        current = self.assert_write(self.add_value(current, field="length", value="按图纸", scope="SPRAY"))
        unit = ProductionUnit.objects.filter(status="ACTIVE", archived_at__isnull=True).first()
        current = self.assert_write(self.write(current, "post", "units/", {"scope": "SPRAY", "unit_id": str(unit.pk)}))
        self.assertEqual(sum(v["field_key"] == "surface_finish" for v in current.data["data"]["values"]), 1)
        option_id = current.data["data"]["units"][0]["id"]
        self.assert_write(self.write(current, "delete", f"units/{option_id}/"))

    def test_every_confirmed_template_accepts_its_distinct_fields(self):
        examples = [
            ("FABRIC", "FABRIC", "finish", "PU涂层"),
            ("HARDWARE", "HARDWARE", "thread", "M6"),
            ("PLASTIC", "PLASTIC", "tube_size", "20×30"),
            ("PACKAGING", "CARTON", "layers", "五层"),
            ("PACKAGING", "BAG", "bag_type", "自封袋"),
            ("PACKAGING", "PACKAGING_GENERAL", "specification", "10×20"),
            ("AUXILIARY", "TAPE", "width", "20"),
            ("AUXILIARY", "COTTON", "gram_weight", "120"),
            ("AUXILIARY", "AUXILIARY_GENERAL", "specification", "30×40"),
            ("FABRIC_SEMI", "FABRIC_SEMI", "process", "双线车缝V1"),
        ]
        for category, template, field, value in examples:
            with self.subTest(template=template):
                current = self.create_catalog(category_key=category, template_key=template)
                result = self.assert_write(self.add_value(current, field=field, value=value))
                stored = value.replace("×", "*")
                self.assertTrue(any(row["field_key"] == field and row["value"] == stored for row in result.data["data"]["values"]))

    def test_generic_templates_keep_independent_values_and_reject_specialized_fields_and_spray(self):
        for category, template, specialized in (
            ("PACKAGING", "PACKAGING_GENERAL", "CARTON"),
            ("AUXILIARY", "AUXILIARY_GENERAL", "TAPE"),
        ):
            with self.subTest(template=template):
                current = self.create_catalog(name="通用品名", category_key=category, template_key=template)
                for field, value in (("material", "通用材质"), ("color", "白色"), ("specification", "10×20"), ("specification", "30×40")):
                    current = self.assert_write(self.add_value(current, field=field, value=value))
                self.assertEqual(
                    {row["value"] for row in current.data["data"]["values"] if row["field_key"] == "specification"},
                    {"10*20", "30*40"},
                )
                unit = ProductionUnit.objects.filter(status="ACTIVE", archived_at__isnull=True).first()
                current = self.assert_write(self.write(current, "post", "units/", {"scope": "BASE", "unit_id": str(unit.pk)}))
                for field in ("layers", "width", "size"):
                    self.assertEqual(self.add_value(current, field=field, value="不能套用专用属性").status_code, 400)
                self.assertEqual(self.write(current, "patch", payload={"spray_enabled": True}).status_code, 400)
                duplicate = self.client.post(ROOT, {
                    "name": "通用品名", "category_key": category, "template_key": specialized,
                }, format="json")
                self.assertEqual(duplicate.status_code, 400)
                detail = self.client.get(f"{ROOT}{current.data['data']['id']}/")
                self.assertEqual(detail.data, current.data)

    def test_confirmed_templates_save_unified_specifications_without_attribute_combinations(self):
        for category, template in (
            ("PLASTIC", "PLASTIC"), ("FABRIC_SEMI", "FABRIC_SEMI"),
            ("AUXILIARY", "TAPE"), ("AUXILIARY", "COTTON"),
        ):
            with self.subTest(template=template):
                current = self.create_catalog(category_key=category, template_key=template)
                for field, value in (
                    ("specification", "Φ20×30 / 厚0.8；A型"),
                    ("specification", "30×40×2（含接头）\n按图加工"),
                    ("material", "材质甲"), ("material", "材质乙"),
                ):
                    current = self.assert_write(self.add_value(current, field=field, value=value))
                detail = self.client.get(f"{ROOT}{current.data['data']['id']}/")
                self.assertEqual(detail.status_code, 200)
                values = detail.data["data"]["values"]
                self.assertEqual(len(values), 5)
                self.assertEqual(
                    [row["value"] for row in values if row["field_key"] == "specification"],
                    ["∅20*30 / 厚0.8;A型", "30*40*2(含接头)\n按图加工"],
                )
                self.assertEqual(self.add_value(current, field="specification", value="喷塑不能维护", scope="SPRAY").status_code, 400)

    def test_unconfirmed_templates_and_enabled_spray_reject_specification(self):
        for category, template in (
            ("TUBE", "TUBE"), ("FABRIC", "FABRIC"),
            ("PACKAGING", "CARTON"), ("PACKAGING", "BAG"),
        ):
            with self.subTest(template=template):
                current = self.create_catalog(category_key=category, template_key=template)
                self.assertEqual(self.add_value(current, field="specification", value="不适用规格").status_code, 400)
        current = self.create_catalog(category_key="HARDWARE", template_key="HARDWARE")
        current = self.assert_write(self.write(current, "patch", payload={"spray_enabled": True}))
        self.assertEqual(self.add_value(current, field="specification", value="喷塑不能维护", scope="SPRAY").status_code, 400)

    def test_generic_template_category_and_spray_rules_are_enforced_by_database(self):
        model = apps.get_model("material_catalog", "MaterialCatalog")
        for category, template, other_category in (
            ("PACKAGING", "PACKAGING_GENERAL", "AUXILIARY"),
            ("AUXILIARY", "AUXILIARY_GENERAL", "PACKAGING"),
        ):
            with self.subTest(template=template):
                model.objects.create(name="合法通用档案", category_key=category, template_key=template)
                with self.assertRaises(IntegrityError), transaction.atomic():
                    model.objects.create(name="错配类别", category_key=other_category, template_key=template)
                with self.assertRaises(IntegrityError), transaction.atomic():
                    model.objects.create(name="不允许喷塑", category_key=category, template_key=template, spray_enabled=True)

    def test_deleting_allowed_unit_removes_link_and_preserves_shared_unit(self):
        current = self.create_catalog()
        units = list(ProductionUnit.objects.filter(status="ACTIVE", archived_at__isnull=True)[:2])
        for unit in units:
            current = self.assert_write(self.write(current, "post", "units/", {"scope": "BASE", "unit_id": str(unit.pk)}))
        self.assertEqual({row["unit_id"] for row in current.data["data"]["units"]}, {str(unit.pk) for unit in units})
        for row in current.data["data"]["units"]:
            self.assertEqual(set(row), {"id", "scope", "unit_id", "unit_name"})
        self.assertEqual(self.write(current, "post", "units/", {"scope": "BASE", "unit_id": str(units[0].pk)}).status_code, 400)
        option_id = current.data["data"]["units"][0]["id"]
        deleted = self.assert_write(self.write(current, "delete", f"units/{option_id}/"))
        self.assertFalse(apps.get_model("material_catalog", "MaterialAllowedUnit").objects.filter(pk=option_id).exists())
        restored = self.assert_write(self.write(deleted, "post", "units/", {"scope": "BASE", "unit_id": str(units[0].pk)}))
        new_option = next(row for row in restored.data["data"]["units"] if row["unit_id"] == str(units[0].pk))
        self.assertNotEqual(new_option["id"], option_id)

    def test_unit_selection_rejects_disabled_unknown_and_wrong_scope_units(self):
        current = self.create_catalog()
        unit = ProductionUnit.objects.filter(status="ACTIVE").first()
        unit.status = "INACTIVE"
        unit.save()
        for payload in (
            {"scope": "BASE", "unit_id": str(unit.pk)},
            {"scope": "BASE", "unit_id": str(uuid4())},
            {"scope": "SPRAY", "unit_id": str(unit.pk)},
            {"scope": "BASE", "unit_id": str(unit.pk), "conversion_rate": 1000},
        ):
            with self.subTest(payload=payload):
                self.assertEqual(self.write(current, "post", "units/", payload).status_code, 400)

    def test_missing_and_stale_etag_reject_writes_without_side_effects(self):
        first = self.create_catalog()
        url = f"{ROOT}{first.data['data']['id']}/values/"
        payload = {"scope": "BASE", "field_key": "material", "value": "Q235"}
        missing = self.client.post(url, payload, format="json")
        self.assertEqual(missing.status_code, 428)
        updated = self.assert_write(self.add_value(first))
        stale = self.add_value(first, value="Q345")
        self.assertEqual(stale.status_code, 412)
        self.assertEqual(self.client.get(f"{ROOT}{first.data['data']['id']}/").data, updated.data)

    def test_cross_catalog_deletions_and_nonexistent_children_are_rejected(self):
        first = self.assert_write(self.add_value(self.create_catalog()))
        second = self.create_catalog()
        value_id = next(v["id"] for v in first.data["data"]["values"] if v["field_key"] == "material")
        self.assertEqual(self.write(second, "delete", f"values/{value_id}/").status_code, 404)
        self.assertEqual(self.write(second, "delete", f"units/{uuid4()}/").status_code, 404)
        self.assertEqual(self.write(first, "delete").status_code, 204)
        self.assertEqual(self.client.get(f"{ROOT}{second.data['data']['id']}/").status_code, 200)

    def test_archived_name_and_deleted_name_can_each_be_created_again(self):
        model = apps.get_model("material_catalog", "MaterialCatalog")
        attrs = {"name": "前脚连接支撑", "category_key": "HARDWARE", "template_key": "HARDWARE"}
        archived = model.objects.create(**attrs, archived_at=timezone.now())
        current = self.create_catalog(**attrs)
        current = self.assert_write(self.write(current, "post", "units/", {"scope": "BASE", "unit_name": "目录专用测试单位"}))
        deleted_id = current.data["data"]["id"]
        self.assertEqual(self.write(current, "delete").status_code, 204)
        self.assertFalse(model.objects.filter(pk=deleted_id).exists())
        self.assertFalse(ProductionUnit.all_objects.filter(catalog_owner_id=deleted_id).exists())
        log = AuditLog.objects.get(object_id=deleted_id, action="DELETED")
        self.assertEqual(set(log.before_data), {"category_key", "name", "value_count", "unit_option_count"})
        self.assertEqual(log.before_data["unit_option_count"], 1)
        self.assertNotEqual(self.create_catalog(**attrs).data["data"]["id"], deleted_id)
        archived.refresh_from_db()
        self.assertIsNotNone(archived.archived_at)

    def test_editor_save_deletes_removed_values_and_allowed_units(self):
        catalog = self.create_catalog()
        catalog = self.assert_write(self.write(catalog, "post", "units/", {"scope": "BASE", "unit_name": "测试单位"}))
        data = catalog.data["data"]
        saved = self.assert_write(self.write(catalog, "put", payload={
            "name": data["name"], "spray_enabled": False, "base_warehouse_id": None,
            "semi_warehouse_id": None, "values": [], "units": [],
        }))
        self.assertEqual((saved.data["data"]["values"], saved.data["data"]["units"]), ([], []))
        model = apps.get_model("material_catalog", "MaterialCatalog")
        root = model.objects.get(pk=data["id"])
        self.assertFalse(root.attribute_values.exists())
        self.assertFalse(root.allowed_units.exists())
        self.assertFalse(ProductionUnit.all_objects.filter(pk=data["units"][0]["unit_id"]).exists())
        change = AuditLog.objects.get(object_id=root.pk, action="CATALOG_SAVED")
        self.assertEqual(change.before_data["removed_counts"], {"values": len(data["values"]), "units": 1})
        self.assertNotIn("values", change.before_data)

    def test_catalog_used_by_frozen_purchase_demand_cannot_be_deleted(self):
        catalog = self.create_catalog()
        catalog = self.assert_write(self.write(catalog, "post", "units/", {"scope": "BASE", "unit_name": "采购专用捆"}))
        option = catalog.data["data"]["units"][0]
        pk = catalog.data["data"]["id"]
        customer = CustomerAccount.objects.create(account_code="CAT-DELETE", account_name="原料测试", primary_country_code="CN")
        currency, _ = Currency.objects.get_or_create(code="CNY", defaults={"numeric_code": "156", "chinese_name": "人民币"})
        task = ProductionTask.objects.create(task_number="CAT-DELETE", contract_number="CT-DELETE", order_number="SO-DELETE",
            order_source="NEW", customer_account=customer, salesperson=self.employee, currency=currency,
            order_date=timezone.localdate(), delivery_date=timezone.localdate(), delivery_method="SINGLE",
            includes_tax=True, order_tolerance_percent=0, is_repeat_order=False, preproduction_sample_required=False)
        group = PurchaseGroup.objects.create(group_number="CGZD261129001", production_task=task)
        frozen = PurchaseGroupLine.objects.create(purchase_group=group, line_number=1,
            source_snapshot={"source_contributions": [{"source_snapshot": {"material_catalog_id": pk}}]})
        catalog = self.assert_write(self.write(catalog, "delete", f"units/{option['id']}/"))
        self.assertTrue(ProductionUnit.all_objects.filter(pk=option["unit_id"]).exists())
        blocked = self.write(catalog, "delete")
        self.assertEqual(blocked.status_code, 400)
        self.assertIn("采购单", str(blocked.data))
        self.assertEqual(self.client.get(f"{ROOT}{pk}/").data, catalog.data)
        self.assertTrue(PurchaseGroupLine.objects.filter(pk=frozen.pk).exists())

    def test_full_unit_edit_keeps_stock_and_transfer_history_and_only_deletes_detached_units(self):
        current = self.create_catalog()
        for name in ("库存专用捆", "调拨专用捆", "待更名捆"):
            current = self.assert_write(self.write(current, "post", "units/", {"scope": "BASE", "unit_name": name}))
        data = current.data["data"]
        options = {row["unit_name"]: row for row in data["units"]}
        stock, transfer, renamed = (options[name] for name in ("库存专用捆", "调拨专用捆", "待更名捆"))
        unrelated = ProductionUnit.all_objects.create(catalog_owner_id=data["id"], unit_code="UNLINKED", unit_name="旧档单位")
        warehouse = Warehouse.objects.create(warehouse_number="UNIT", warehouse_name="测试仓", warehouse_type="MATERIAL")
        zone = WarehouseZone.objects.create(warehouse=warehouse, zone_name="一区")
        PublicStockBalance.objects.create(stock_kind="CATALOG_RAW", identity_key="2"*64, identity_snapshot={},
            material_catalog_id=data["id"], unit_id=stock["unit_id"], zone=zone, quantity=1)
        voucher = MaterialTransfer.objects.create(transfer_number="UNIT-TEST", client_request_id=uuid4(),
            direction="IN", remark="单位快照保护", operated_by_employee=self.employee)
        MaterialTransferLine.objects.create(transfer=voucher, material_catalog_id=data["id"], zone=zone, quantity=1,
            material_selection_snapshot={"catalog_id": data["id"], "unit_id": transfer["unit_id"], "unit_name": transfer["unit_name"]})
        saved = self.assert_write(self.write(current, "put", payload={
            "name": data["name"], "spray_enabled": False, "base_warehouse_id": None, "semi_warehouse_id": None,
            "values": [], "units": [{"id": renamed["id"], "scope": "BASE", "unit_name": "新生产单位"}],
        }))
        self.assertNotEqual(saved.data["data"]["units"][0]["unit_id"], renamed["unit_id"])
        self.assertFalse(ProductionUnit.all_objects.filter(pk=renamed["unit_id"]).exists())
        self.assertEqual(ProductionUnit.all_objects.filter(pk__in=[stock["unit_id"], transfer["unit_id"], unrelated.pk]).count(), 3)

    def test_stock_reference_names_warehouse_and_rolls_back_option_deletions(self):
        catalog = self.create_catalog(name="前脚连接支撑", category_key="HARDWARE", template_key="HARDWARE")
        unit = ProductionUnit.objects.filter(archived_at__isnull=True, status="ACTIVE").first()
        warehouse = Warehouse.objects.create(warehouse_number="MATDEL", warehouse_name="原料删除测试仓", warehouse_type="MATERIAL")
        zone = WarehouseZone.objects.create(warehouse=warehouse, zone_name="一区")
        balance = PublicStockBalance.objects.create(stock_kind="CATALOG_RAW", identity_key="1"*64, identity_snapshot={},
            material_catalog_id=catalog.data["data"]["id"], unit=unit, zone=zone, quantity=1)
        rejected = self.write(catalog, "delete")
        self.assertEqual(rejected.status_code, 400)
        self.assertIn("仓库库存", str(rejected.data))
        self.assertEqual(self.client.get(f"{ROOT}{catalog.data['data']['id']}/").data, catalog.data)
        self.assertEqual(PublicStockBalance.objects.get(pk=balance.pk).quantity, 1)

    def test_all_mutation_routes_require_parent_etag(self):
        current = self.create_catalog()
        catalog_id = current.data["data"]["id"]
        value_id = current.data["data"]["values"][0]["id"]
        unit = ProductionUnit.objects.filter(status="ACTIVE", archived_at__isnull=True).first()
        current = self.assert_write(self.write(current, "post", "units/", {"scope": "BASE", "unit_id": str(unit.pk)}))
        option_id = current.data["data"]["units"][0]["id"]
        for method, suffix, payload in (
            ("patch", "", {"spray_enabled": True}),
            ("post", "units/", {"scope": "BASE", "unit_id": str(unit.pk)}),
            ("patch", f"values/{value_id}/", {"value": "蓝色"}),
            ("patch", f"units/{option_id}/", {"unit_id": str(unit.pk)}),
            ("delete", f"values/{value_id}/", {}),
            ("delete", f"units/{option_id}/", {}),
        ):
            with self.subTest(method=method, suffix=suffix):
                response = getattr(self.client, method)(f"{ROOT}{catalog_id}/{suffix}", payload, format="json")
                self.assertEqual(response.status_code, 428)

    def test_value_and_main_etag_roll_back_when_audit_write_fails(self):
        original = self.create_catalog()
        with patch("apps.material_catalog.services.write_audit_log", side_effect=RuntimeError("audit unavailable")):
            with self.assertRaisesRegex(RuntimeError, "audit unavailable"):
                self.add_value(original)
        detail = self.client.get(f"{ROOT}{original.data['data']['id']}/")
        self.assertEqual(detail.data, original.data)
        self.assertEqual(detail["ETag"], original["ETag"])

    def test_duplicate_name_is_also_prevented_at_database_boundary(self):
        original = self.create_catalog(name="铁管")
        model = apps.get_model("material_catalog", "MaterialCatalog")
        with self.assertRaises(IntegrityError), transaction.atomic():
            model.objects.create(name=original.data["data"]["name"], category_key="TUBE", template_key="TUBE")

    def test_module_permission_catalog_registers_new_resource(self):
        self.create_catalog()
        from apps.access_control.catalog import catalog
        entries = [row for row in catalog() if row["code"].startswith("material_catalog.")]
        self.assertEqual({row["code"] for row in entries}, {
            "material_catalog.view_materialcatalog", "material_catalog.add_materialcatalog", "material_catalog.change_materialcatalog",
        })
        self.assertTrue(all(row["available"] and row["resource_name"] == "原料管理" for row in entries))

    @override_settings(ACCESS_MANAGEMENT_ENABLED=False, SALES_ACCESS_ENABLED=False, MODULE_ACCESS_ENABLED=False)
    def test_view_permission_does_not_authorize_any_write(self):
        catalog = self.create_catalog()
        user = get_user_model().objects.create_user(username="catalog_reader")
        Employee.objects.create(user=user, employee_code="CATALOG_READER", display_name="只读员工")
        user.user_permissions.add(Permission.objects.get(content_type__app_label="material_catalog", codename="view_materialcatalog"))
        self.client.force_authenticate(user)
        self.assertEqual(self.client.get(ROOT).status_code, 200)
        self.assertEqual(self.client.get(f"{ROOT}options/").status_code, 200)
        self.assertEqual(self.client.post(ROOT, {"name": "A", "category_key": "TUBE", "template_key": "TUBE"}, format="json").status_code, 403)
        self.assertEqual(self.add_value(catalog).status_code, 403)
        self.assertEqual(self.write(catalog, "patch", payload={"spray_enabled": True}).status_code, 403)
        self.assertEqual(self.write(catalog, "patch", f"values/{catalog.data['data']['values'][0]['id']}/", {"value": "蓝色"}).status_code, 403)
        self.assertEqual(self.write(catalog, "patch", f"units/{uuid4()}/", {"unit_id": str(uuid4())}).status_code, 403)
        self.assertEqual(self.write(catalog, "delete", f"values/{catalog.data['data']['values'][0]['id']}/").status_code, 403)

    def test_anonymous_and_inactive_employee_cannot_access_catalog(self):
        response = self.client.get(ROOT)
        self.assertEqual(response.status_code, 200)
        self.client.force_authenticate(None)
        self.assertEqual(self.client.get(ROOT).status_code, 401)
        for resource, payload in (("values", {"value": "蓝色"}), ("units", {"unit_id": str(uuid4())})):
            self.assertEqual(self.client.patch(f"{ROOT}{uuid4()}/{resource}/{uuid4()}/", payload, format="json").status_code, 401)
        user = get_user_model().objects.create_user(username="catalog_inactive")
        Employee.objects.create(user=user, employee_code="CATALOG_INACTIVE", display_name="停用员工", status="INACTIVE")
        self.client.force_authenticate(user)
        self.assertEqual(self.client.get(ROOT).status_code, 403)
        for resource, payload in (("values", {"value": "蓝色"}), ("units", {"unit_id": str(uuid4())})):
            self.assertEqual(self.client.patch(f"{ROOT}{uuid4()}/{resource}/{uuid4()}/", payload, format="json").status_code, 403)

    def test_session_writes_require_csrf(self):
        self.assertEqual(self.client.get(ROOT).status_code, 200)
        client = APIClient(enforce_csrf_checks=True)
        client.force_login(self.user)
        payload = {"name": "Session 原料", "category_key": "TUBE", "template_key": "TUBE"}
        self.assertEqual(client.post(ROOT, payload, format="json").status_code, 403)
        client.get("/api/auth/me/")
        token = client.cookies["csrftoken"].value
        response = client.post(ROOT, payload, format="json", HTTP_X_CSRFTOKEN=token)
        self.assertEqual(response.status_code, 201, response.data)
        catalog_url = f"{ROOT}{response.data['data']['id']}/"
        first, second = list(ProductionUnit.objects.filter(status="ACTIVE", archived_at__isnull=True)[:2])
        response = client.post(f"{catalog_url}units/", {"scope": "BASE", "unit_id": str(first.pk)},
                               format="json", HTTP_X_CSRFTOKEN=token, HTTP_IF_MATCH=response["ETag"])
        self.assertEqual(response.status_code, 200, response.data)
        value_id = response.data["data"]["values"][0]["id"]
        option_id = response.data["data"]["units"][0]["id"]
        for suffix, payload in ((f"values/{value_id}/", {"value": "蓝色"}),
                                (f"units/{option_id}/", {"unit_id": str(second.pk)})):
            self.assertEqual(client.patch(f"{catalog_url}{suffix}", payload, format="json", HTTP_IF_MATCH=response["ETag"]).status_code, 403)
            response = client.patch(f"{catalog_url}{suffix}", payload, format="json",
                                    HTTP_X_CSRFTOKEN=token, HTTP_IF_MATCH=response["ETag"])
            self.assertEqual(response.status_code, 200, response.data)

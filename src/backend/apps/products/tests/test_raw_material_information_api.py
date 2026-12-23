from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.db import connection
from rest_framework.test import APIClient, APITestCase

from apps.audit.models import AuditLog
from apps.organizations.models import Employee
from apps.products.models import RawMaterialInformation
from apps.reference_data.models import ProductCategory, ProductColor, ProductionUnit


class RawMaterialInformationApiTests(APITestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(username="raw_material_admin")
        self.employee = Employee.objects.create(
            user=self.user,
            employee_code="RAW_MATERIAL_ADMIN",
            display_name="原料信息管理员",
        )
        self.user.user_permissions.set(
            Permission.objects.filter(content_type__app_label="products")
        )
        self.client = APIClient()
        self.client.force_authenticate(self.user)

    def valid_payload(self, suffix="001", *, packaging=False):
        category = ProductCategory.objects.get(
            item_type="MATERIAL",
            category_name="包材" if packaging else "管材",
        )
        unit = ProductionUnit.objects.filter(status="ACTIVE").first()
        color = ProductColor.objects.filter(status="ACTIVE").first()
        return {
            "item_type": "MATERIAL",
            "category": str(category.pk),
            "material_name": f"自动化测试原料-{suffix}",
            "specification": "100*50*30",
            "unit": str(unit.pk),
            "color": str(color.pk),
            "material": "测试材质",
            "is_packaging_auxiliary": packaging,
            "box_shape": "HALF_COVER" if packaging else "",
            "notes": "测试备注",
            "warehouse_number": "CK008",
            "warehouse_name": "包材仓",
        }

    def test_seed_import_is_complete_and_preserves_history(self):
        self.assertEqual(RawMaterialInformation.objects.count(), 4897)
        self.assertEqual(RawMaterialInformation.objects.filter(item_type="MATERIAL").count(), 3137)
        self.assertEqual(RawMaterialInformation.objects.filter(item_type="SEMI_FINISHED").count(), 1760)
        self.assertEqual(RawMaterialInformation.objects.filter(is_packaging_auxiliary=True).count(), 10)
        self.assertEqual(RawMaterialInformation.objects.filter(box_shape="HALF_COVER").count(), 162)
        self.assertEqual(RawMaterialInformation.objects.filter(box_shape="FULL_COVER").count(), 75)
        self.assertEqual(RawMaterialInformation.objects.filter(box_shape="LID_AND_BASE").count(), 1)
        self.assertEqual(RawMaterialInformation.objects.filter(box_shape="DISPLAY_BOX").count(), 1)
        self.assertEqual(
            RawMaterialInformation.objects.values("warehouse_number", "warehouse_name").distinct().count(),
            8,
        )
        self.assertEqual(
            set(
                RawMaterialInformation.objects.filter(source_row_number__in=(63, 64))
                .values_list("specification", flat=True)
            ),
            {"16*0.7*6430", "20*28*0.8*6420"},
        )
        self.assertFalse(
            RawMaterialInformation.objects.get(source_row_number=53).is_packaging_auxiliary
        )
        self.assertTrue(
            RawMaterialInformation.objects.get(source_row_number=197).is_packaging_auxiliary
        )
        self.assertTrue(
            ProductCategory.objects.filter(
                item_type="SEMI_FINISHED",
                category_name="喷塑五金",
            ).exists()
        )

    def test_list_filters_options_and_search_are_paginated(self):
        category = ProductCategory.objects.get(
            item_type="SEMI_FINISHED",
            category_name="喷塑五金",
        )
        options = self.client.get("/api/v1/raw-materials/options/")
        filtered = self.client.get(
            f"/api/v1/raw-materials/?item_type=SEMI_FINISHED&category_id={category.pk}&page_size=100"
        )
        searched = self.client.get("/api/v1/raw-materials/", {"q": "87×23×30.5", "item_type": "MATERIAL"})

        self.assertEqual(options.status_code, 200, options.data)
        self.assertEqual(len(options.data["data"]["units"]), 13)
        self.assertIn("片", [item["unit_name"] for item in options.data["data"]["units"]])
        self.assertEqual(len(options.data["data"]["colors"]), 324)
        self.assertEqual(len(options.data["data"]["warehouses"]), 8)
        self.assertEqual(len(options.data["data"]["box_shapes"]), 5)
        self.assertTrue(
            any(
                item["item_type"] == "SEMI_FINISHED" and item["category_name"] == "喷塑五金"
                for item in options.data["data"]["categories"]
            )
        )
        self.assertEqual(filtered.status_code, 200, filtered.data)
        self.assertEqual(filtered.data["meta"]["total"], 29)
        row = next(row for row in searched.data["data"] if row["source_row_number"] == 53)
        self.assertEqual((row["material_name"], row["warehouse_number"], row["warehouse_name"]),
                         ("12号半盖纸箱", "CK008", "包材仓"))
        self.assertNotIn("material_number", row)

    def test_list_accepts_every_public_ordering_key_and_rejects_unknown_values(self):
        ordering_keys = [
            "item_type",
            "category_name",
            "material_name",
            "specification",
            "unit_name",
            "color_name",
            "warehouse",
            "is_packaging_auxiliary",
            "box_shape",
            "updated_at",
        ]

        for ordering_key in ordering_keys:
            for ordering in (ordering_key, f"-{ordering_key}"):
                with self.subTest(ordering=ordering):
                    response = self.client.get(
                        "/api/v1/raw-materials/",
                        {"ordering": ordering, "page_size": 5},
                    )
                    self.assertEqual(response.status_code, 200, response.data)
                    self.assertLessEqual(len(response.data["data"]), 5)

        rejected = self.client.get(
            "/api/v1/raw-materials/",
            {"ordering": "category__archived_at"},
        )
        self.assertEqual(rejected.status_code, 400, rejected.data)
        self.assertIn("ordering", rejected.data["error"]["field_errors"])

    def test_display_ordering_places_empty_values_last_and_keeps_ties_stable(self):
        package_category = ProductCategory.objects.get(
            item_type="MATERIAL",
            category_name="包材",
        )
        semi_finished_category = ProductCategory.objects.get(
            item_type="SEMI_FINISHED",
            category_name="喷塑五金",
        )
        unit = ProductionUnit.objects.filter(status="ACTIVE").first()
        shared = {
            "material_name": "QA 排序同值",
            "specification": "QA-SORT-SPEC",
            "unit": unit,
            "material": "",
            "notes": "",
            "warehouse_number": "CK008",
            "warehouse_name": "包材仓",
        }
        first = RawMaterialInformation.objects.create(
            **shared,
            item_type="MATERIAL",
            category=package_category,
            color_snapshot="A",
            is_packaging_auxiliary=False,
            box_shape="HALF_COVER",
            source_row_number=900001,
        )
        second = RawMaterialInformation.objects.create(
            **shared,
            item_type="MATERIAL",
            category=package_category,
            color_snapshot="A",
            is_packaging_auxiliary=True,
            box_shape="FULL_COVER",
            source_row_number=900002,
        )
        empty = RawMaterialInformation.objects.create(
            **shared,
            item_type="SEMI_FINISHED",
            category=semi_finished_category,
            color_snapshot="",
            is_packaging_auxiliary=False,
            box_shape="",
            source_row_number=900003,
        )

        color_response = self.client.get(
            "/api/v1/raw-materials/",
            {"q": "QA-SORT-", "ordering": "color_name", "page_size": 10},
        )
        self.assertEqual(
            [row["id"] for row in color_response.data["data"]],
            [str(first.pk), str(second.pk), str(empty.pk)],
        )

        packaging_response = self.client.get(
            "/api/v1/raw-materials/",
            {"q": "QA-SORT-", "ordering": "is_packaging_auxiliary", "page_size": 10},
        )
        self.assertEqual(
            [row["id"] for row in packaging_response.data["data"]],
            [str(first.pk), str(second.pk), str(empty.pk)],
        )

        box_shape_response = self.client.get(
            "/api/v1/raw-materials/",
            {"q": "QA-SORT-", "ordering": "box_shape", "page_size": 10},
        )
        self.assertEqual(box_shape_response.data["data"][-1]["id"], str(empty.pk))

    def test_create_enforces_type_category_package_and_warehouse_rules(self):
        payload = self.valid_payload("PACKAGE", packaging=True)
        created = self.client.post("/api/v1/raw-materials/", payload, format="json")
        self.assertEqual(created.status_code, 201, created.data)
        self.assertEqual(created.data["data"]["item_type"], "MATERIAL")
        self.assertTrue(created.data["data"]["is_packaging_auxiliary"])
        self.assertEqual(created.data["data"]["box_shape"], "HALF_COVER")
        self.assertTrue(created.data["data"]["color_name"])

        mismatched = self.valid_payload("MISMATCH")
        mismatched["category"] = str(
            ProductCategory.objects.get(item_type="SEMI_FINISHED", category_name="喷塑管材").pk
        )
        mismatch_response = self.client.post("/api/v1/raw-materials/", mismatched, format="json")
        self.assertEqual(mismatch_response.status_code, 400, mismatch_response.data)
        self.assertIn("category", mismatch_response.data["error"]["field_errors"])

        non_packaging = self.valid_payload("NON-PACKAGE")
        non_packaging["is_packaging_auxiliary"] = True
        non_packaging["box_shape"] = "FULL_COVER"
        non_package_response = self.client.post("/api/v1/raw-materials/", non_packaging, format="json")
        self.assertEqual(non_package_response.status_code, 400, non_package_response.data)
        self.assertIn("is_packaging_auxiliary", non_package_response.data["error"]["field_errors"])

        invalid_warehouse = self.valid_payload("WAREHOUSE")
        invalid_warehouse["warehouse_number"] = "CK008"
        invalid_warehouse["warehouse_name"] = "错误仓库"
        warehouse_response = self.client.post("/api/v1/raw-materials/", invalid_warehouse, format="json")
        self.assertEqual(warehouse_response.status_code, 400, warehouse_response.data)
        self.assertIn("warehouse_name", warehouse_response.data["error"]["field_errors"])

    def test_update_requires_etag_preserves_legacy_color_and_writes_audit_log(self):
        historical = RawMaterialInformation.objects.get(source_row_number=53)
        detail_url = f"/api/v1/raw-materials/{historical.pk}/"
        retrieved = self.client.get(detail_url)
        etag = retrieved["ETag"]
        self.assertIsNone(retrieved.data["data"]["color"])
        self.assertEqual(retrieved.data["data"]["color_name"], "/")

        missing = self.client.patch(detail_url, {"notes": "不应更新"}, format="json")
        updated = self.client.patch(
            detail_url,
            {"notes": "已更新备注"},
            format="json",
            HTTP_IF_MATCH=etag,
        )
        stale = self.client.patch(
            detail_url,
            {"notes": "过期更新"},
            format="json",
            HTTP_IF_MATCH=etag,
        )

        self.assertEqual(missing.status_code, 428)
        self.assertEqual(updated.status_code, 200, updated.data)
        self.assertEqual(updated.data["data"]["color_name"], "/")
        self.assertEqual(stale.status_code, 412, stale.data)
        self.assertTrue(
            AuditLog.objects.filter(
                object_type="RAW_MATERIAL_INFORMATION",
                object_id=historical.pk,
                action="UPDATED",
            ).exists()
        )

    def test_raw_material_has_no_number_in_storage_or_api(self):
        with connection.cursor() as cursor:
            fields = connection.introspection.get_table_description(cursor, RawMaterialInformation._meta.db_table)
        self.assertNotIn("material_number", {field.name for field in fields})
        self.assertNotIn("semi_finished_number", {field.name for field in fields})
        payload = self.valid_payload()
        ids = []
        for suffix in ("A", "B"):
            payload["material_name"] = f"测试原料-{suffix}"
            created = self.client.post("/api/v1/raw-materials/", payload, format="json")
            self.assertEqual(created.status_code, 201, created.data)
            self.assertNotIn("material_number", created.data["data"])
            ids.append(created.data["data"]["id"])
        self.assertNotEqual(*ids)
        rejected = self.client.post("/api/v1/raw-materials/", {**payload, "material_number": "OLD"}, format="json")
        self.assertEqual(rejected.status_code, 400)
        self.assertIn("material_number", rejected.data["error"]["field_errors"])

    def test_semi_finished_archives_can_share_a_name_and_use_distinct_ids_without_numbers(self):
        payload = self.valid_payload()
        payload.update(item_type="SEMI_FINISHED", material_name="测试椅面背大片", category=str(
            ProductCategory.objects.get(item_type="SEMI_FINISHED", category_name="喷塑管材").pk
        ))
        ids = []
        for specification in ("111×62 cm", "80×58 cm"):
            created = self.client.post("/api/v1/raw-materials/", {**payload, "specification": specification}, format="json")
            self.assertEqual(created.status_code, 201, created.data)
            self.assertNotIn("material_number", created.data["data"])
            ids.append(created.data["data"]["id"])
        self.assertNotEqual(*ids)
        found = self.client.get("/api/v1/raw-materials/", {"q": "测试椅面背大片", "item_type": "SEMI_FINISHED"})
        self.assertEqual({row["id"] for row in found.data["data"]}, set(ids))
        detail_url = f"/api/v1/raw-materials/{ids[0]}/"
        updated = self.client.patch(detail_url, {"notes": "裁片确认"}, format="json",
                                    HTTP_IF_MATCH=self.client.get(detail_url)["ETag"])
        self.assertEqual(updated.status_code, 200, updated.data)
        self.assertNotIn("material_number", updated.data["data"])
        rejected = self.client.post("/api/v1/raw-materials/", {**payload, "material_number": "OLD"}, format="json")
        self.assertEqual(rejected.status_code, 400, rejected.data)

    def test_view_permission_is_required(self):
        self.user.user_permissions.clear()
        if hasattr(self.user, "_perm_cache"):
            del self.user._perm_cache

        response = self.client.get("/api/v1/raw-materials/")
        options = self.client.get("/api/v1/raw-materials/options/")

        self.assertEqual(response.status_code, 403)
        self.assertEqual(options.status_code, 403)

    def test_write_pipe_dimensions_and_patch_keeps_other_data(self):
        data = {**self.valid_payload(), "diameter": "25*15", "thickness": "1.2", "length": "6000mm"}
        response = self.client.post("/api/v1/raw-materials/", data, format="json")
        self.assertEqual(response.status_code, 201, response.data)
        row = response.data["data"]
        self.assertEqual((row["diameter"], row["thickness"], row["length"]), ("25*15", "1.2", "6000mm"))
        url = "/api/v1/raw-materials/{}/".format(row["id"])
        updated = self.client.patch(url, {"thickness": "0.8"}, HTTP_IF_MATCH=response["ETag"], format="json")
        self.assertEqual(updated.status_code, 200, updated.data)
        again = self.client.get(url).data["data"]
        self.assertEqual((again["diameter"], again["length"], again["thickness"], again["notes"]),
                         ("25*15", "6000mm", "0.8", data["notes"]))
        self.assertEqual(self.client.patch(url, {"length": "500mm"}, HTTP_IF_MATCH=response["ETag"],
                                           format="json").status_code, 412)
        for field, value in (("diameter", "19*"), ("thickness", "-1"), ("length", "6m"), ("gram_weight_gsm", 150)):
            bad = self.client.patch(url, {field: value}, HTTP_IF_MATCH=updated["ETag"], format="json")
            self.assertEqual(bad.status_code, 400, bad.data)

    def test_fabric_width_and_gram_weight_round_trip_without_changing_weight_kg(self):
        fabric = {**self.valid_payload(), "width": "1.5", "gram_weight_gsm": "215.5",
                  "category": str(ProductCategory.objects.get(item_type="MATERIAL", category_name="面料").pk)}
        created = self.client.post("/api/v1/raw-materials/", fabric, format="json")
        self.assertEqual(created.status_code, 201, created.data)
        values = self.client.get(f"/api/v1/raw-materials/{created.data['data']['id']}/").data["data"]
        self.assertEqual((values["width"], values["gram_weight_gsm"], values["weight_kg"]), ("1.5", "215.500", ""))
        for column, value in (("gram_weight_gsm", "0"), ("width", "1.5米"), ("width", "-1")):
            failed = self.client.post("/api/v1/raw-materials/", {**fabric, column: value}, format="json")
            self.assertEqual(failed.status_code, 400, failed.data)

    def test_packaging_dimensions_retain_units_used_by_this_category(self):
        payload = {**self.valid_payload(packaging=True), "thickness": "4丝", "length": "250mm"}
        result = self.client.post("/api/v1/raw-materials/", payload, format="json")
        self.assertEqual(result.status_code, 201, result.data)
        self.assertEqual((result.data["data"]["thickness"], result.data["data"]["length"]), ("4丝", "250mm"))

    def test_unit_weight_can_be_created_and_updated_without_changing_gram_weight(self):
        for category_name, unit_name, weight_kg, measured in (
            ("管材", "根", "2.3150", "2.2960"), ("五金", "个", "0.00828000", "0.00621"),
        ):
            with self.subTest(category=category_name):
                category = ProductCategory.objects.get(item_type="MATERIAL", category_name=category_name)
                unit = ProductionUnit.objects.get(unit_name=unit_name)
                payload = {
                    **self.valid_payload(category_name), "category": str(category.pk),
                    "unit": str(unit.pk), "weight_kg": weight_kg,
                }
                created = self.client.post("/api/v1/raw-materials/", payload, format="json")
                self.assertEqual(created.status_code, 201, created.data)
                url = f"/api/v1/raw-materials/{created.data['data']['id']}/"
                detail = self.client.get(url)
                self.assertEqual(detail.data["data"]["weight_kg"], weight_kg)
                self.assertIsNone(detail.data["data"]["gram_weight_gsm"])
                self.assertEqual(str(detail.data["data"]["unit"]), str(unit.pk))
                patch = {"weight_kg": measured}
                self.assertEqual(self.client.patch(url, patch, format="json").status_code, 428)
                saved = self.client.patch(url, patch, format="json", HTTP_IF_MATCH=detail["ETag"])
                self.assertEqual(saved.status_code, 200, saved.data)
                self.assertEqual(self.client.get(url).data["data"]["weight_kg"], measured)
                self.assertEqual(self.client.patch(url, patch, format="json", HTTP_IF_MATCH=detail["ETag"]).status_code, 412)
                cleared = self.client.patch(url, {"weight_kg": ""}, format="json", HTTP_IF_MATCH=saved["ETag"])
                self.assertEqual(cleared.status_code, 200, cleared.data)
                self.assertEqual(self.client.get(url).data["data"]["weight_kg"], "")

    def test_unit_weight_rejects_invalid_measures_and_preserves_legacy_unknown(self):
        legacy = RawMaterialInformation.objects.filter(item_type="MATERIAL", archived_at__isnull=True).first()
        RawMaterialInformation.objects.filter(pk=legacy.pk).update(weight_kg="/")
        url = f"/api/v1/raw-materials/{legacy.pk}/"
        before = self.client.get(url)
        for value in ("0", "-1", "NaN", "8.28g", "0.000000001"):
            with self.subTest(value=value):
                failed = self.client.patch(url, {"weight_kg": value}, format="json", HTTP_IF_MATCH=before["ETag"])
                self.assertEqual(failed.status_code, 400, failed.data)
                self.assertIn("weight_kg", failed.data["error"]["field_errors"])
        result = self.client.patch(url, {"notes": "保留旧档案", "weight_kg": "/"}, format="json", HTTP_IF_MATCH=before["ETag"])
        self.assertEqual(result.status_code, 200, result.data)
        self.assertEqual(result.data["data"]["weight_kg"], "/")
        self.user.user_permissions.remove(Permission.objects.get(codename="change_rawmaterialinformation"))
        self.client.force_authenticate(get_user_model().objects.get(pk=self.user.pk))
        denied = self.client.patch(url, {"weight_kg": "0.007"}, format="json", HTTP_IF_MATCH=result["ETag"])
        self.assertEqual(denied.status_code, 403, denied.data)

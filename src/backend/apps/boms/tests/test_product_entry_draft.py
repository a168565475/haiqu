from django.contrib.auth.models import Permission
from django.utils import timezone
from rest_framework.test import APIRequestFactory

from apps.audit.models import AuditLog
from apps.product_catalog.finalization import finalize_product_entry
from apps.product_catalog.models import ProductCatalog, ProductCatalogColor
from apps.product_catalog.selection import resolve_product_selection
from apps.production_tasks.models import ProductionTask, ProductionTaskStatus
from apps.production_tasks.tests import test_catalog_business_flow as flow
from apps.reference_data.models import ProductionUnit


class BomProductEntryDraftTests(flow.CatalogProductionBomBusinessTests):
    def setUp(self):
        super().setUp()
        # 公共夹具在 PMC 审批时一并指定跟单员，开启模块权限后该动作需要生产计划编辑权。
        self.approver.user.user_permissions.add(Permission.objects.get(
            content_type__app_label="access_control", codename="edit_productionplan",
        ))
        self.user.user_permissions.add(*Permission.objects.filter(content_type__app_label="product_catalog"))
        self.user.user_permissions.add(Permission.objects.get(codename="add_productionunit"))

    def draft(self):
        values = {"category_name": "BOM临时产品类别", "name": "BOM临时产品", "item_number": "NEW-ITEM",
                  "product_code": "NEW-CODE", "specification": "80*100", "unit_name": "BOM临时单位",
                  "color_name": "酒红色", "material": "铝"}
        return {**values, "sources": {field: "typed" for field in values}}

    def review_draft(self, bom):
        current = self.client.get(f"/api/v1/boms/{bom.pk}/")
        reviewed = self.client.post(f"/api/v1/boms/{bom.pk}/confirm-product/",
            {"product_catalog_id": None, "product_selection": {"draft": self.draft()}},
            format="json", HTTP_IF_MATCH=current["ETag"])
        self.assertEqual(reviewed.status_code, 200, reviewed.data)
        self.assertTrue(reviewed.data["data"]["product_information_confirmed"])
        return reviewed

    def catalog_draft(self, color="蓝色"):
        name = self.catalog.name
        draft = {
            "category_id": str(name.category_id), "category_name": name.category.name,
            "name_id": str(name.pk), "name": name.name,
            "item_number": self.catalog.item_number, "product_code": self.catalog.product_code,
            "specification": self.catalog.specification, "unit_id": str(self.unit.pk), "unit_name": self.unit.unit_name,
            "color_name": color, "color_id": str(self.blue.pk) if color == self.blue.value else None, "material": "铁",
            "sources": {field: "selected" for field in self.draft()["sources"]},
        }
        if draft["color_id"] is None:
            draft["sources"]["color_name"] = "typed"
        return {"draft": draft, "catalog_version": self.catalog.updated_at.isoformat()}

    def create_reviewed_catalog_bom(self, color="蓝色"):
        created = self.client.post("/api/v1/production-tasks/", self.catalog_payload(), format="json")
        self.assertEqual(created.status_code, 201, created.data)
        task = ProductionTask.objects.get(pk=created.data["data"]["id"])
        task.status = ProductionTaskStatus.READY
        task.save(update_fields=["status"])
        bom = self.create_bom_with_material(task.products.get())
        return bom, self.confirm_bom(bom, self.catalog_draft(color))

    def change_catalog(self, method, suffix="", data=None):
        url = f"/api/v1/product-catalog/{self.catalog.pk}/"
        current = self.client.get(url)
        self.assertEqual(current.status_code, 200, current.data)
        response = getattr(self.client, method)(url + suffix, data or {}, format="json", HTTP_IF_MATCH=current["ETag"])
        self.assertEqual(response.status_code, 200, response.data)
        self.catalog.refresh_from_db()

    def test_product_review_refreshes_saved_draft_after_color_is_added(self):
        bom, _ = self.create_reviewed_catalog_bom()
        self.change_catalog("post", "colors/", {"value": "绿色"})

        reviewed = self.confirm_bom(bom)
        snapshot = reviewed.data["data"]["product_selection_snapshot"]
        self.assertEqual(snapshot["catalog_version"], self.catalog.updated_at.isoformat())
        self.assertEqual(snapshot["specification"], "60*80")
        self.assertEqual(snapshot["color_id"], str(self.blue.pk))
        self.verify_bom(bom, reviewed)

    def test_first_color_adds_material_and_second_typed_color_can_review_original_task_draft(self):
        data = self.catalog_payload()
        selection = self.catalog_draft(color="藏青色")
        selection["draft"]["material"] = "涤纶布+钢管"
        selection["draft"]["sources"]["material"] = "typed"
        data["products"][0]["product_selection"] = selection
        created = self.client.post("/api/v1/production-tasks/", data, format="json")
        self.assertEqual(created.status_code, 201, created.data)
        task = ProductionTask.objects.get(pk=created.data["data"]["id"])
        task.status = ProductionTaskStatus.READY
        task.save(update_fields=["status"])
        request = APIRequestFactory().post("/api/v1/boms/verify/", {}, format="json")
        request.user, request.employee = self.user, self.employee
        first = self.catalog_draft(color="黑")
        first["draft"]["material"] = "涤纶布+钢管"
        first["draft"]["sources"]["material"] = "typed"
        _, snapshot = resolve_product_selection(self.catalog.pk, first)
        finalize_product_entry(snapshot=snapshot, catalog_id=self.catalog.pk, request=request, actor_employee=self.employee)
        self.catalog.refresh_from_db()
        line = task.products.get()
        bom = self.create_bom_with_material(line)
        reviewed = self.confirm_bom(bom)
        saved = reviewed.data["data"]["product_selection_snapshot"]
        self.assertEqual(saved["catalog_version"], self.catalog.updated_at.isoformat())
        self.assertEqual(saved["color_name"], "藏青色")
        self.assertEqual(saved["material"], "涤纶布+钢管")
        self.assertEqual(saved["catalog_id"], str(self.catalog.pk))
        self.assertFalse(self.catalog.colors.filter(value="藏青色").exists())
        line.refresh_from_db()
        self.assertEqual(line.product_selection_snapshot["catalog_version"], selection["catalog_version"])
        self.verify_bom(bom, reviewed)
        self.assertEqual(self.catalog.colors.filter(value="藏青色").count(), 1)
        self.assertEqual(self.catalog.materials.count("涤纶布+钢管"), 1)

    def test_material_additions_allowed_but_replacement_and_attribute_changes_rejected(self):
        bom, _ = self.create_reviewed_catalog_bom(color="藏青色")
        self.change_catalog("patch", data={"materials": ["铁", "铝", "钢"]})
        reviewed = self.confirm_bom(bom)
        self.assertEqual(reviewed.data["data"]["product_selection_snapshot"]["material"], "铁")
        self.change_catalog("patch", data={"materials": ["铁", "铝", "木"]})
        response = self.client.post(f"/api/v1/boms/{bom.pk}/confirm-product/",
            {"product_catalog_id": str(self.catalog.pk)}, format="json", HTTP_IF_MATCH=reviewed["ETag"])
        self.assertEqual(response.status_code, 400, response.data)
        self.assertIn("产品信息已变化", str(response.data))

    def test_previously_reviewed_bom_can_verify_after_other_boms_add_colors(self):
        bom, reviewed = self.create_reviewed_catalog_bom(color="藏青色")
        request = APIRequestFactory().post("/api/v1/boms/verify/", {}, format="json")
        request.user = self.user
        request.employee = self.employee
        for color in ("藏青色", "墨绿色"):
            _, snapshot = resolve_product_selection(self.catalog.pk, self.catalog_draft(color))
            finalize_product_entry(snapshot=snapshot, catalog_id=self.catalog.pk,
                                   request=request, actor_employee=self.employee)
            self.catalog.refresh_from_db()

        self.verify_bom(bom, reviewed)
        bom.refresh_from_db()
        self.assertEqual(bom.product_selection_snapshot["catalog_version"], self.catalog.updated_at.isoformat())
        self.assertEqual(bom.product_selection_snapshot["color_name"], "藏青色")
        self.assertEqual(bom.product_catalog_id, self.catalog.pk)

    def test_previously_reviewed_bom_can_use_color_additions_in_historical_audit(self):
        bom, reviewed = self.create_reviewed_catalog_bom(color="藏青色")
        previous_colors = list(self.catalog.colors.values_list("value", flat=True))
        ProductCatalogColor.objects.create(product=self.catalog, value="藏青色")
        self.catalog.save(update_fields=["updated_at"])
        # 已有线上记录的此类审计没有单独保存档案版本时间。
        AuditLog.objects.create(
            object_type="PRODUCT_CATALOG", object_id=self.catalog.pk, action="UPDATED",
            before_data={"colors": previous_colors, "materials": self.catalog.materials},
            after_data={"color": "藏青色", "material": "铁", "source": "BOM_CONFIRMATION"},
            occurred_at=timezone.now(),
        )

        self.verify_bom(bom, reviewed)
        bom.refresh_from_db()
        self.assertEqual(bom.product_selection_snapshot["catalog_version"], self.catalog.updated_at.isoformat())

    def test_product_review_rejects_spec_change_even_after_another_color_is_added(self):
        bom, reviewed = self.create_reviewed_catalog_bom()
        self.change_catalog("patch", data={"specification": "80*100"})
        self.change_catalog("post", "colors/", {"value": "绿色"})

        response = self.client.post(f"/api/v1/boms/{bom.pk}/confirm-product/",
            {"product_catalog_id": str(self.catalog.pk)}, format="json", HTTP_IF_MATCH=reviewed["ETag"])
        self.assertEqual(response.status_code, 400, response.data)
        self.assertIn("product_selection", response.data["error"]["field_errors"])
        bom.refresh_from_db()
        self.assertEqual(bom.specification_snapshot, "60*80")

    def test_selected_color_in_use_cannot_be_removed_and_review_still_accepts_it(self):
        # ddc8b1db 起颜色删除为物理删除，且被任何单据选用的颜色不能删除，BOM 不会再遇到“已删颜色”。
        bom, reviewed = self.create_reviewed_catalog_bom()
        url = f"/api/v1/product-catalog/{self.catalog.pk}/"
        current = self.client.get(url)
        removed = self.client.delete(f"{url}colors/{self.blue.pk}/", format="json", HTTP_IF_MATCH=current["ETag"])
        self.assertEqual(removed.status_code, 400, removed.data)
        self.assertIn("正在使用该选项，不能删除", str(removed.data))
        self.assertTrue(ProductCatalogColor.objects.filter(pk=self.blue.pk).exists())

        response = self.client.post(f"/api/v1/boms/{bom.pk}/confirm-product/",
            {"product_catalog_id": str(self.catalog.pk)}, format="json", HTTP_IF_MATCH=reviewed["ETag"])
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data["data"]["product_selection_snapshot"]["color_id"], str(self.blue.pk))

    def test_product_review_rejects_removed_selected_color(self):
        bom, reviewed = self.create_reviewed_catalog_bom()
        url = f"/api/v1/product-catalog/{self.catalog.pk}/"
        blocked = self.client.delete(f"{url}colors/{self.blue.pk}/", HTTP_IF_MATCH=self.client.get(url)["ETag"])
        self.assertEqual(blocked.status_code, 400, blocked.data)
        self.assertIn("正在使用", str(blocked.data))
        self.assertTrue(self.catalog.colors.filter(pk=self.blue.pk).exists())

        # 正常删除会被引用拦截。构造历史颜色已停用、之后又补充其他颜色的档案。
        self.blue.archived_at = timezone.now()
        self.blue.save(update_fields=["archived_at"])
        self.change_catalog("post", "colors/", {"value": "绿色"})

        response = self.client.post(f"/api/v1/boms/{bom.pk}/confirm-product/",
            {"product_catalog_id": str(self.catalog.pk)}, format="json", HTTP_IF_MATCH=reviewed["ETag"])
        self.assertEqual(response.status_code, 400, response.data)
        self.assertIn("product_selection", response.data["error"]["field_errors"])
        self.assertIn("所选颜色", str(response.data))

    def test_review_only_saves_draft_and_verify_creates_final_catalog(self):
        _, line = self.create_catalog_task()
        bom = self.create_bom_with_material(line)
        product_count = ProductCatalog.objects.count()
        reviewed = self.review_draft(bom)
        self.assertEqual(ProductCatalog.objects.count(), product_count)
        self.assertFalse(ProductionUnit.objects.filter(unit_name="BOM临时单位").exists())
        self.verify_bom(bom, reviewed)
        bom.refresh_from_db()
        line.refresh_from_db()
        self.assertIsNotNone(bom.product_catalog_id)
        self.assertEqual(bom.product_catalog_id, line.product_catalog_id)
        self.assertEqual(line.unit.unit_name, "BOM临时单位")
        self.assertEqual(bom.product_selection_snapshot["entry_state"], "confirmed")
        self.assertEqual(list(ProductCatalogColor.objects.filter(product_id=bom.product_catalog_id).values_list("value", flat=True)), ["酒红色"])

    def test_failed_bom_validation_does_not_create_catalog(self):
        _, line = self.create_catalog_task()
        bom = self.create_bom_with_material(line)
        self.review_draft(bom)
        from apps.boms.models import Bom
        Bom.objects.filter(pk=bom.pk).update(line_count=0)
        current = self.client.get(f"/api/v1/boms/{bom.pk}/")
        response = self.client.post(f"/api/v1/boms/{bom.pk}/verify/", {}, format="json", HTTP_IF_MATCH=current["ETag"])
        self.assertEqual(response.status_code, 400, response.data)
        self.assertFalse(ProductCatalog.objects.filter(item_number="NEW-ITEM").exists())
        self.assertFalse(ProductionUnit.objects.filter(unit_name="BOM临时单位").exists())

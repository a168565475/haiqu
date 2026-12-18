"""确认写法属于最终行及其原格。只影响候选顺序，不新增自动选档依据。"""
from copy import deepcopy
from types import SimpleNamespace
from uuid import uuid4

from django.contrib.auth.models import Permission
from django.utils import timezone
from rest_framework.test import APIClient, APITestCase

from apps.assistant_api.models import AssistantToken
from apps.material_catalog.models import MaterialCatalog

from ..mcp.queries import catalog_suggestions
from ..models import Bom, BomImportPolicy, BomLine
from .test_import_plan_drafts import directory
from .test_pending_save import PendingDraftFixtures


class PendingHistoryTests(PendingDraftFixtures, APITestCase):
    def setUp(self):
        super().setUp()
        self.header = Bom.objects.filter(pk=self.bom.pk)
        self.verified = {"confirmed_at": timezone.now(), "confirmed_by_employee": self.employee, "status": "VERIFIED"}

    def search(self, **changes):
        request = SimpleNamespace(user=self.user, employee=self.employee)
        args = dict(text=self.source["name"], category="五金件", specification="小号", unit="个")
        return catalog_suggestions(request, {**args, **changes})

    def review_product(self):
        self.user.user_permissions.add(Permission.objects.get(content_type__app_label="boms", codename="verify_bom"))
        self.user = self.user.__class__.objects.get(pk=self.user.pk)
        self.client.force_authenticate(self.user)
        self.product.product_code, self.product.item_number = "PENDING-01", "DEMO-01"
        self.product.unit, self.product.specification = "套", "60*80"
        self.product.save()
        color = self.product.colors.create(value="色1")
        product = {
            "product_catalog_id": str(self.product.pk), "product_selection": {
                "catalog_version": self.product.updated_at.isoformat(), "color_id": str(color.pk), "material": "钢",
            },
        }
        reviewed = self.client.post(self.url + "confirm-product/", product, format="json",
                                    HTTP_IF_MATCH=self.client.get(self.url)["ETag"])
        self.assertEqual(reviewed.status_code, 200, reviewed.data)
        return reviewed["ETag"]

    def test_default_allows_only_manual_confirmation_after_review_and_activates_choice(self):
        etag = self.review_product()
        self.assertFalse(BomImportPolicy.objects.get().draft_only)
        refused = self.client.post(self.url + "verify/", {}, format="json", HTTP_IF_MATCH=etag)
        self.assertEqual(refused.status_code, 400, refused.data)
        self.assertIn("尚未核对", str(refused.data))
        self.select(self.item)
        self.assertEqual(self.search()["items"], [])
        # 让已通过身份校验的导入令牌进入业务层，排除普通接口未登录导致的拒绝。
        headers = {"format": "json", "HTTP_IF_MATCH": self.client.get(self.url)["ETag"]}
        importer = APIClient()
        token = AssistantToken(employee=self.employee, purpose=AssistantToken.BOM_IMPORT, can_act=True)
        importer.force_authenticate(self.user, token=token)
        blocked = importer.post(self.url + "verify/", {}, **headers)
        self.assertEqual(blocked.status_code, 403, blocked.data)
        self.assertIn("导入令牌只能保存草稿", str(blocked.data))
        self.assertIsNone(self.header.get().confirmed_at)
        self.assertEqual(self.search()["items"], [])

        # 同一经办人核对同一版本，用 ERP 会话完成确认，写法才进入历史。
        employee = APIClient()
        employee.force_login(self.user)
        verified = employee.post(self.url + "verify/", {}, **headers)
        self.assertEqual(verified.status_code, 200, verified.data)
        self.assertEqual(verified.data["data"]["status"], "VERIFIED")
        self.assertEqual(self.header.get().confirmed_by_employee_id, self.employee.pk)
        result = self.search()
        self.assertEqual(result["decision"], "review")
        self.assertEqual(result["top3"][0]["id"], self.item["material_catalog_id"])
        self.assertEqual(result["top3"][0]["confirmed_bom_count"], 1)

    def test_pause_blocks_manual_confirmation_of_an_already_reviewed_draft(self):
        self.review_product()
        self.select(self.item)
        etag = self.client.get(self.url)["ETag"]
        policy = BomImportPolicy.objects.get()
        policy.draft_only = True
        policy.save()
        employee = APIClient()
        employee.force_login(self.user)
        blocked = employee.post(self.url + "verify/", {}, format="json", HTTP_IF_MATCH=etag)
        self.assertEqual(blocked.status_code, 403, blocked.data)
        self.assertIn("已暂停确认导入单", str(blocked.data))
        self.assertIsNone(self.header.get().confirmed_at)
        self.assertEqual(self.search()["items"], [])

    def test_copy_of_archived_line_requires_explicit_choice_before_either_confirmation(self):
        self.select(self.item)
        self.header.update(**self.verified)
        original = self.line
        snapshot = deepcopy(original.material_selection_snapshot)
        replacement = directory("HARDWARE", "HARDWARE", "保留连接件", {"specification": "小号"}, "个")
        MaterialCatalog.objects.filter(pk=original.material_catalog_id).update(
            archived_at=timezone.now(), replacement_catalog_id=replacement["material_catalog_id"],
        )
        detail = self.client.get(self.url).data["data"]
        old, = [line for section in detail["sections"] for line in section["lines"]]
        self.assertTrue(old["material_catalog_archived"])
        self.assertEqual(old["material_catalog_id"], self.item["material_catalog_id"])
        copied = self.client.post("/api/v1/boms/", {
            "production_task_product_id": self.products[0]["id"], "creation_method": "COPY",
            "source_bom_id": str(self.bom.pk),
        }, format="json")
        self.assertEqual(copied.status_code, 201, copied.data)
        self.bom = Bom.objects.get(pk=copied.data["data"]["id"])
        self.line = BomLine.objects.get(section__bom=self.bom)
        self.url = f"/api/v1/boms/{self.bom.pk}/"
        self.review_product()
        self.select(None)  # 未处理时仍可保存为草稿，不能自动替换或另建档案。
        self.assertEqual(self.line.material_catalog_id, original.material_catalog_id)
        self.assertEqual(self.line.material_selection_snapshot, snapshot)
        row, = self.client.get(self.url + "pending-catalog/").data["data"]["items"]
        self.assertEqual(row["reason"], "档案已归档，请重新选档")
        self.assertEqual((row["source_name"], row["source_specification"], row["unit"]), ("连接块", "小号", "个"))
        first = row["candidates"][0]
        self.assertEqual(first["id"], replacement["material_catalog_id"])
        self.assertEqual(first["selection"]["attributes"], {"specification": "小号"})
        body, headers = self.submission()
        body["intent"] = "verify"
        for response in (
            self.client.post(self.url + "material-save-preview/", body, **headers),
            self.client.patch(self.url, body, **headers),
            self.client.post(self.url + "verify/", {}, **headers),
        ):
            self.assertEqual(response.status_code, 400, response.data)
            self.assertIn("档案已归档，请重新选档", str(response.data))
        self.bom.refresh_from_db()
        self.assertIsNone(self.bom.confirmed_at)
        current, = [line for section in body["sections"] for line in section["lines"]]
        current.update(material_catalog_id=first["id"], material_selection=first["selection"])
        done = self.client.patch(self.url, body, **headers)
        self.assertEqual(done.status_code, 200, done.data)
        self.assertEqual(done.data["data"]["status"], "VERIFIED")
        new, = [line for section in done.data["data"]["sections"] for line in section["lines"]]
        self.assertFalse(new["material_catalog_archived"])
        self.assertEqual(new["material_catalog_id"], first["id"])
        original.refresh_from_db()
        self.assertEqual(original.material_selection_snapshot, snapshot)
        self.assertEqual(str(original.material_catalog_id), self.item["material_catalog_id"])
        self.assertEqual(self.header.get().confirmed_at, self.verified["confirmed_at"])
        self.assertEqual(MaterialCatalog.objects.count(), 2)

    def test_archived_after_save_needs_review_with_or_without_matching_specification(self):
        self.select(self.item)
        source = MaterialCatalog.objects.filter(pk=self.line.material_catalog_id)
        source.update(archived_at=timezone.now())
        row, = self.client.get(self.url + "pending-catalog/").data["data"]["items"]
        self.assertEqual(row["candidates"], [])
        self.assertEqual(row["reason"], "档案已归档，请重新选档")
        other = directory("HARDWARE", "HARDWARE", "可选连接件", {"specification": "大号"}, "个")
        source.update(replacement_catalog_id=other["material_catalog_id"])
        row, = self.client.get(self.url + "pending-catalog/").data["data"]["items"]
        self.assertEqual(row["candidates"][0]["id"], other["material_catalog_id"])
        self.assertIsNone(row["candidates"][0]["selection"])

    def test_only_final_choice_ranks_after_confirmation_and_never_as_auto_alias(self):
        literal = directory("HARDWARE", "HARDWARE", "现场旧称", {"specification": "小号"}, "个")
        self.select(self.item)
        replacement = directory("HARDWARE", "HARDWARE", "另一个连接件", {"specification": "小号"}, "个")
        self.select(replacement)
        self.assertEqual([x["id"] for x in self.search()["items"]], [literal["material_catalog_id"]])
        self.header.update(**self.verified)
        result = self.search()
        self.assertEqual([x["id"] for x in result["top3"]],
                         [replacement["material_catalog_id"], literal["material_catalog_id"]])
        self.assertEqual(result["top3"][0]["confirmed_bom_count"], 1)
        self.assertFalse(result["top3"][0]["confirmed_alias"])
        self.assertEqual(self.search(unit="PCS")["top3"][0]["id"], replacement["material_catalog_id"])
        self.assertIsNone(result["auto_selected_id"])
        for changes in ({"specification": "大号"}, {"unit": "片"}, {"category": "塑料件类"}):
            with self.subTest(changes=changes):
                self.assertNotIn(replacement["material_catalog_id"], [x["id"] for x in self.search(**changes)["items"]])

    def test_rejects_trial_stale_or_untrusted_manual_links(self):
        self.select(self.item)
        self.header.update(**self.verified)
        self.assertEqual(self.search()["items"][0]["id"], self.item["material_catalog_id"])
        self.header.update(confirmation_reason="试选")
        self.assertEqual(self.search()["items"], [])
        self.header.update(confirmation_reason="")
        for key, field, value in (
            ("manual_catalog", "line_id", str(uuid4())), ("manual_catalog", "bom_id", str(uuid4())),
            ("manual_catalog", "employee_id", ""), ("manual_catalog", "catalog_id", str(uuid4())),
            ("source_catalog", "verified", False), ("source_catalog", "specification", "大号"),
        ):
            with self.subTest(key=key, field=field):
                raw = deepcopy(self.line.raw_values)
                raw["import_plan"][key][field] = value
                BomLine.objects.filter(pk=self.line.pk).update(raw_values=raw)
                self.assertEqual(self.search()["items"], [])

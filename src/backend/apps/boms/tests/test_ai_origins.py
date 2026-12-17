"""AI 新建清单和草稿提示使用真实的导入、详情接口及隔离库中的虚构材料。"""
import json
from io import StringIO

from django.core.management import call_command
from django.utils import timezone
from rest_framework.test import APITestCase

from apps.material_catalog.models import AiCatalogOrigin, MaterialCatalog
from ..ai_origins import matches
from ..models import Bom, BomLine, BomStatus
from .test_import_plan_drafts import DraftFixtures


class AiOriginTests(DraftFixtures, APITestCase):
    def setUp(self):
        super().setUp()
        self.catalog = MaterialCatalog.objects.get(pk=self.item["material_catalog_id"])
        common = dict(employee_id=self.employee.pk, task_number=self.task.task_number, sheet="用料", name_cell="D8",
                      source_kind="WORKBOOK", source_sha256="a" * 64, category_key="HARDWARE",
                      catalog_id=self.catalog.pk, name=self.catalog.name)
        self.name = AiCatalogOrigin.objects.create(**common, kind="CATALOG", cell="D8", source_text="连接块")
        self.option = AiCatalogOrigin.objects.create(
            **common, kind="OPTION", cell="E8", source_text="小号", field_key="specification",
            value="小号", option_id=self.catalog.attribute_values.get().pk,
        )

    def report(self):
        out = StringIO()
        call_command("report_ai_catalog", stdout=out)
        rows = json.loads(out.getvalue())
        self.assertEqual(len(rows), 2)
        self.assertNotIn(self.employee.employee_code, out.getvalue())
        return {row["类型"]: row for row in rows}

    def labels(self):
        response = self.client.get(f"/api/v1/boms/{Bom.objects.get().pk}/")
        self.assertEqual(response.status_code, 200, response.data)
        return response.data["data"]["sections"][0]["lines"][0]["ai_created"]

    def test_original_cell_badge_without_selection_does_not_count_as_usage(self):
        row = {k: v for k, v in self.item.items() if k not in ("material_catalog_id", "material_selection")}
        self.save(self.build(dict(row, pending_new=True)))
        line = BomLine.objects.get()
        self.assertFalse(self.labels())
        source = {"sheet": "用料", "cell": "D8", "workbook_sha256": "a" * 64}
        line.raw_values["import_plan"]["source_catalog"] = source
        line.save(update_fields=["raw_values"])
        self.assertCountEqual(self.labels(), ["本格新建待选 · 品名 · 连接块", "本格新建待选 · 属性 · 连接块 · 小号"])
        for key, other in (("workbook_sha256", "b" * 64), ("sheet", "参考表"), ("cell", "D9")):
            line.raw_values["import_plan"]["source_catalog"] = {**source, key: other}
            line.save(update_fields=["raw_values"])
            self.assertEqual(self.labels(), [])
        for result in self.report().values():
            self.assertEqual((result["使用情况"], result["草稿份数"], result["已确认份数"]), ("未使用", 0, 0))

    def test_real_draft_badges_and_confirmed_usage_distinct_per_bom(self):
        self.save(self.build())
        self.assertCountEqual(self.labels(), ["品名 · 连接块", "属性 · 连接块 · 小号"])
        line = BomLine.objects.get()
        snapshot = line.material_selection_snapshot
        self.assertEqual(snapshot["catalog_id"], str(self.catalog.pk))
        line.pk = None
        line.line_number = 2
        line.save(force_insert=True)
        rows = self.report()
        self.assertEqual(rows["品名"]["任务单"], self.task.task_number)
        self.assertEqual(rows["品名"]["格址"], "D8")
        self.assertEqual(rows["属性选项"]["格址"], "E8")
        self.assertEqual(rows["属性选项"]["选项ID"], str(self.option.option_id))
        for row in rows.values():
            self.assertEqual((row["使用情况"], row["草稿份数"], row["已确认份数"]), ("仅草稿使用", 1, 0))
        # 第二份 BOM 独立建立。同一份已确认单即使有两行同档案，也只贡献一份使用。
        product = self.new_product(2, 10)
        bom = Bom.objects.create(
            bom_number="DEMO-VERIFIED", production_task=self.task, product_line_id=product["id"],
            creation_method="BLANK", status=BomStatus.VERIFIED, order_quantity=10,
            confirmed_by_employee=self.employee, confirmed_at=timezone.now(),
        )
        section = bom.sections.create(title="五金件", section_type="ACCESSORY", line_number=1)
        for n in (1, 2):
            section.lines.create(line_number=n, part_name=self.catalog.name, material_catalog=self.catalog,
                                 material_selection_snapshot=snapshot)
        for row in self.report().values():
            self.assertEqual((row["使用情况"], row["草稿份数"], row["已确认份数"]), ("已确认使用", 1, 1))

    def test_attribute_must_belong_to_same_catalog_field_shape_and_scope(self):
        self.save(self.build())
        line = BomLine.objects.get()
        snapshot = line.material_selection_snapshot
        self.assertFalse(matches(self.option, {**snapshot, "attributes": {"size": "小号"}}))
        self.assertFalse(matches(self.option, {**snapshot, "scope": "SPRAY"}))
        self.assertFalse(matches(self.name, {**snapshot, "catalog_id": ""}))
        self.option.field_key = "color"
        self.option.value = "红色"
        named = {**snapshot, "attributes": {"color": "红色"}}
        self.assertTrue(matches(self.option, named))
        self.assertFalse(matches(self.option, {**named, "color_card": "示例色卡", "color_code": "01"}))
        self.assertFalse(matches(self.option, {**named, "product_color_id": str(self.option.pk)}))
        self.option.field_key = "section_size"
        self.option.value = "16"
        self.option.parent_value = "圆管"
        self.assertFalse(matches(self.option, {**snapshot, "attributes": {"shape": "方管", "section_size": "16"}}))
        self.assertTrue(matches(self.option, {**snapshot, "attributes": {"shape": "圆管", "section_size": "16"}}))
        # 同名品名被使用和该品名下某一具体选项被使用必须分开统计。
        line.material_selection_snapshot = {**snapshot, "attributes": {"specification": "大号"}}
        line.save(update_fields=["material_selection_snapshot"])
        self.assertEqual(self.labels(), ["品名 · 连接块"])
        rows = self.report()
        self.assertEqual(rows["品名"]["草稿份数"], 1)
        self.assertEqual(rows["属性选项"]["草稿份数"], 0)

"""真实 MCP 和测试库。所有来源工作簿和经办人均为虚构。"""
import base64
from io import BytesIO
from uuid import uuid4

from django.test import SimpleTestCase, override_settings
from django.utils import timezone
from openpyxl import load_workbook
from rest_framework.exceptions import ValidationError
from rest_framework.test import APIClient, APITestCase

from apps.material_catalog.models import MaterialCatalog
from ..mcp.batch_choices import parse_reply
from ..mcp.state import retrieve, store
from ..models import BomLine
from . import test_bom_mcp as mcp
from .test_import_plan_drafts import DraftFixtures, directory


class ReplyTests(SimpleTestCase):
    def test_cells_and_ranges_share_one_reply(self):
        cells = {f"D{i}" for i in range(10, 24)}
        self.assertEqual(parse_reply("D10-D20 都选第一个，D21 跳过；Ｄ２２ 选２\nd23 选第三个。", cells),
                         {**{f"D{i}": 1 for i in range(10, 21)}, "D21": 0, "D22": 2, "D23": 3})

    def test_ambiguous_missing_overlapping_or_unbounded_ranges_reject_the_whole_reply(self):
        for text in ("D10-D12 选1", "D11 跳过", "D10-E12 选2", "D12-D10 选3", "D10选1，D10选2",
                     "都选第一", "D10 选4", "D10 选1 其他也一样", "D10-D9999999 选1", "D10 选1；不确定"):
            with self.subTest(text=text), self.assertRaises(ValidationError):
                parse_reply(text, {"D10", "D12", "E12"})


@override_settings(DEBUG=True, FILE_VIRUS_SCAN_ENABLED=False, CACHES={
    name: {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}
    for name in ("default", "configuration", "wecom", "bom_import")
})
class BatchChoicesTests(DraftFixtures, APITestCase):
    tool = mcp.BomMcpTests.tool
    rpc = mcp.BomMcpTests.rpc

    def setUp(self):
        super().setUp()
        self.client = APIClient(enforce_csrf_checks=True)
        self.credentials(self.employee, "BATCH_DEMO")

    def credentials(self, employee, code):
        token = mcp.issue(employee, mcp.assign(employee, code))
        self.client.credentials(HTTP_AUTHORIZATION="Bearer " + token)

    def source(self, cells=(8,), spec="小号"):
        book = load_workbook(BytesIO(mcp.workbook(specification=spec)))
        stream, rows = BytesIO(), []
        for i, number in enumerate(cells):
            for column in "ABDEIK":
                book.active[f"{column}{number}"] = book.active[column + "8"].value
            book.active[f"A{number}"] = number - 7
            row = self.payload()["extraction"]["rows"][0]
            del row["material_catalog_id"], row["material_selection"]
            row.update(pending_new=True, cell=f"D{number}", source_text=f"连接块 {spec}", item_key=f"item-{i}")
            rows.append(row)
        book.save(stream)
        data = self.tool("read_workbook", {"filename": "示例.xlsx",
                         "content_base64": base64.b64encode(stream.getvalue()).decode()})
        result = self.tool("submit_extraction", {"workbook_id": data["workbook_id"], **self.payload(*rows)})
        return {"extraction_id": result["extraction_id"], "sheet": "用料", "category": "五金件"}

    def test_paginated_multirow_reply_and_actual_draft_readback(self):
        args = self.source((8, 9, 10))
        first = self.tool("list_catalog_batch", {**args, "limit": 2})
        self.assertEqual(first["next_offset"], 2)
        self.assertIn("E8 小号", first["items"][0]["source_text"])
        top = first["items"][0]["top3"][0]
        self.assertEqual((top["name"], top["category"], top["confirmed_bom_count"]), ("连接块", "五金件", 0))
        self.assertTrue(top["selectable"], top)
        reply = {"batch_id": first["batch_id"], "reply": "D8-D9 都选第一个，D10 跳过"}
        self.tool("apply_catalog_batch", reply, error=400)
        last = self.tool("list_catalog_batch", {**args, "offset": first["next_offset"]})
        self.assertEqual((last["batch_id"], last["next_offset"]), (first["batch_id"], None))
        self.tool("apply_catalog_batch", {**reply, "reply": "D8 选1，D9 选2"}, error=400)
        result = self.tool("apply_catalog_batch", reply)
        self.assertEqual((result["selected"], result["skipped"]), (["D8", "D9"], ["D10"]))
        self.tool("apply_catalog_batch", reply, error=409)
        self.assertNotEqual(result["extraction_id"], args["extraction_id"])
        plan = self.tool("build_import_plan", {"extraction_id": result["extraction_id"]})
        checks = self.tool("check_import_plan", {"plan_id": plan["plan_id"]})
        self.assertEqual(checks["draft_blockers"], {}, checks)
        key = {"idempotency_key": str(uuid4())}
        self.tool("save_bom_draft", {**key, "checked_id": checks["checked_id"]})
        self.assertTrue(self.tool("readback_diff", key)["readback_diff"]["matched"])
        lines = {line.raw_values["import_plan"]["cell"]: line for line in BomLine.objects.all()}
        for cell in ("D8", "D9"):
            line = lines[cell]
            self.assertEqual(str(line.material_catalog_id), self.item["material_catalog_id"])
            audit = line.raw_values["import_plan"]["source_catalog"]["batch_choice"]
            self.assertEqual(audit["employee_id"], str(self.employee.pk))
            self.assertNotIn("binding", audit)
        self.assertIsNone(lines["D10"].material_catalog_id)

    def test_cannot_forge_a_catalog_swap_old_batch_or_use_another_employee(self):
        source = self.source()
        batch = self.tool("list_catalog_batch", source)
        args = {"batch_id": batch["batch_id"], "reply": "D8 选1"}
        self.tool("apply_catalog_batch", {**args, "catalog_id": self.item["material_catalog_id"]}, error=400)
        self.tool("apply_catalog_batch", {**args, "extraction_id": self.source()["extraction_id"]}, error=400)
        newer = self.tool("list_catalog_batch", source)
        self.tool("apply_catalog_batch", args, error=409)
        args["batch_id"] = newer["batch_id"]
        self.credentials(self.employee_user("OTHER").employee_profile, "OTHER_DEMO")
        self.tool("apply_catalog_batch", args, error=404)

    def test_stale_catalog_and_changed_task_rejected(self):
        source = self.source()
        batch = self.tool("list_catalog_batch", source)
        MaterialCatalog.objects.filter(pk=self.item["material_catalog_id"]).update(updated_at=timezone.now())
        self.tool("apply_catalog_batch", {"batch_id": batch["batch_id"], "reply": "D8 选1"}, error=409)
        batch = self.tool("list_catalog_batch", source)
        self.task.products.update(quantity=99)
        self.tool("apply_catalog_batch", {"batch_id": batch["batch_id"], "reply": "D8 选1"}, error=409)

    def test_same_cell_and_missing_attributes_must_be_reviewed(self):
        for args in (self.source((8, 8)), self.source(spec="大号")):
            batch = self.tool("list_catalog_batch", args)
            self.assertFalse(batch["items"][0]["top3"][0]["selectable"])
            self.tool("apply_catalog_batch", {"batch_id": batch["batch_id"], "reply": "D8 选1"}, error=400)

    def test_only_the_chosen_rank_can_reach_the_plan(self):
        other = directory("HARDWARE", "HARDWARE", "备用连接块", {"specification": "小号"}, "个")
        batch = self.tool("list_catalog_batch", self.source())
        self.assertEqual(batch["items"][0]["top3"][1]["name"], "备用连接块")
        result = self.tool("apply_catalog_batch", {"batch_id": batch["batch_id"], "reply": "D8 选第二个"})
        entry = retrieve(self.employee, "extraction", result["extraction_id"])
        row = entry["body"]["extraction"]["rows"][0]
        self.assertEqual(row["material_catalog_id"], other["material_catalog_id"])
        row.update(name=self.item["name"], material_catalog_id=self.item["material_catalog_id"],
                   material_selection=self.item["material_selection"])
        eid = store(self.employee, "extraction", entry)
        plan = self.tool("build_import_plan", {"extraction_id": eid})
        checks = self.tool("check_import_plan", {"plan_id": plan["plan_id"]})
        self.assertIn("catalog", checks["draft_blockers"])

    def test_replacement_ranks_first_and_requires_explicit_reply(self):
        kept = directory("HARDWARE", "HARDWARE", "示例接头", {"specification": "小号"}, "个")
        MaterialCatalog.objects.filter(pk=self.item["material_catalog_id"]).update(
            archived_at=timezone.now(), replacement_catalog_id=kept["material_catalog_id"],
        )
        for i in range(4):
            directory("HARDWARE", "HARDWARE", f"连接块{i}", {"specification": "小号"}, "个")
        for query in ({"text": "连接块"}, {"category": "五金件", "text": "连接块", "specification": "小号", "unit": "个"}):
            result = self.tool("search_catalog", query)
            self.assertEqual(result["top3"][0]["id"], kept["material_catalog_id"])
            self.assertIsNone(result["auto_selected_id"])
        batch = self.tool("list_catalog_batch", self.source())
        self.assertEqual(batch["items"][0]["top3"][0]["name"], kept["name"])
        self.assertTrue(batch["items"][0]["top3"][0]["archived_replacement"])
        applied = self.tool("apply_catalog_batch", {"batch_id": batch["batch_id"], "reply": "D8 选1"})
        plan = self.tool("build_import_plan", {"extraction_id": applied["extraction_id"]})
        checks = self.tool("check_import_plan", {"plan_id": plan["plan_id"]})
        self.assertEqual(checks["draft_blockers"], {}, checks)
        self.tool("save_bom_draft", {"idempotency_key": str(uuid4()), "checked_id": checks["checked_id"]})
        line = BomLine.objects.get()
        self.assertEqual(str(line.material_catalog_id), kept["material_catalog_id"])
        self.assertEqual(line.raw_values["import_plan"]["source_catalog"]["name"], "连接块")

    def test_archived_name_does_not_waive_specification_checks(self):
        kept = directory("HARDWARE", "HARDWARE", "示例接头", {"specification": "大号"}, "个")
        MaterialCatalog.objects.filter(pk=self.item["material_catalog_id"]).update(
            archived_at=timezone.now(), replacement_catalog_id=kept["material_catalog_id"],
        )
        batch = self.tool("list_catalog_batch", self.source())
        first = batch["items"][0]["top3"][0]
        self.assertEqual(first["name"], kept["name"])
        self.assertIn("归档", batch["items"][0]["reason"])
        self.assertFalse(first["selectable"])
        self.tool("apply_catalog_batch", {"batch_id": batch["batch_id"], "reply": "D8 选1"}, error=400)

    def test_component_references_are_manual_and_keep_cut_quantity(self):
        from openpyxl import Workbook
        book, stream = Workbook(), BytesIO()
        sheet = book.active
        sheet.title = "用料"
        sheet["A6"] = "面辅料清单"
        sheet.append(["序号", "配件名称", "", "裁片名称", "", "", "裁片量", "裁片尺寸",
                      "颜色", "门幅", "单位", "单采购量", "订单量", "总采购量"])
        sheet.append([1, "椅面", "", "中间拼布", "", "", 1, "106.5*43/33.5",
                      "300*300D牛津布PE涂层/银灰/1.5门幅", "", "M", "1.17", 10, "11.7"])
        book.save(stream)
        uploaded = self.tool("read_workbook", {"filename": "部位.xlsx",
                             "content_base64": base64.b64encode(stream.getvalue()).decode()})
        rows = []
        for name, cell, role, unit in (("椅面", "B8", "SEWN_PART", "个"), ("中间拼布", "D8", "CUT_PIECE", "片")):
            directory("FABRIC_SEMI", "FABRIC_SEMI", name, {}, unit)
            rows.append(dict(sheet="用料", cell=cell, category="裁剪明细", role=role, unit=unit, name=name,
                             source_text=name, quantity={"per_unit": 1}, pending_new=True))
        rows[1].update(cut_cell="G8", cut_basis="PER_PRODUCT", links={"parent_part_row": 8})
        args = {"workbook_id": uploaded["workbook_id"], **self.payload(*rows)}
        source = self.tool("submit_extraction", args)
        batch = self.tool("list_catalog_batch", {"extraction_id": source["extraction_id"],
                                                "sheet": "用料", "category": "裁剪明细"})
        self.assertEqual({(item["cell"], item["role"]) for item in batch["items"]},
                         {("B8", "SEWN_PART"), ("D8", "CUT_PIECE")})
        self.assertTrue(all(item["top3"][0]["selectable"] for item in batch["items"]), batch)
        applied = self.tool("apply_catalog_batch", {"batch_id": batch["batch_id"], "reply": "B8 选1，D8 选1"})
        entry = retrieve(self.employee, "extraction", applied["extraction_id"])
        for row in entry["body"]["extraction"]["rows"]:
            self.assertEqual(row["material_selection"]["processing_state"], "PROCESSED")
            self.assertEqual(row["material_selection"]["attributes"], {})
            self.assertEqual(row["quantity"], {"per_unit": 1})
        args["extraction"]["rows"][1]["unit"] = "个"
        bad = self.tool("submit_extraction", args)
        batch = self.tool("list_catalog_batch", {"extraction_id": bad["extraction_id"],
                                                "sheet": "用料", "category": "裁剪明细"})
        self.assertFalse(batch["items"][1]["top3"][0]["selectable"])
        self.tool("apply_catalog_batch", {"batch_id": batch["batch_id"], "reply": "D8 选1"}, error=400)
        kept = directory("FABRIC_SEMI", "FABRIC_SEMI", "中间-拼布", {}, "片")
        MaterialCatalog.objects.filter(category_key="FABRIC_SEMI", name="中间拼布").update(
            archived_at=timezone.now(), replacement_catalog_id=kept["material_catalog_id"],
        )
        batch = self.tool("list_catalog_batch", {"extraction_id": source["extraction_id"],
                                                "sheet": "用料", "category": "裁剪明细"})
        self.assertEqual(batch["items"][1]["top3"][0]["name"], kept["name"])
        applied = self.tool("apply_catalog_batch", {"batch_id": batch["batch_id"], "reply": "D8 选1"})
        entry = retrieve(self.employee, "extraction", applied["extraction_id"])
        row = entry["body"]["extraction"]["rows"][1]
        self.assertEqual(row["name"], kept["name"])
        self.assertEqual(entry["catalog_sources"][1]["name"], "中间拼布")
        self.assertEqual(row["quantity"], {"per_unit": 1})

import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from workbook_mcp import read_tool
from workbook_tools import prepare_job


class WorkbookToolsTests(unittest.TestCase):
    def test_scope_is_checked_before_parser_or_database(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            job = root / "job"
            job.mkdir()
            other_job = root / "other.xlsx"
            other_job.write_bytes(b"unread")
            with self.assertRaisesRegex(ValueError, "当前任务"):
                prepare_job(job, [other_job], root)
            wrong_type = job / "file.txt"
            wrong_type.write_text("unread", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "XLS"):
                prepare_job(job, [wrong_type], root)

    def test_tools_cannot_read_paths_or_other_sources(self):
        with self.assertRaises(ValueError):
            read_tool({}, "source_list", {"path": "/other/job"})
        with self.assertRaises(ValueError):
            read_tool({"sources": []}, "source_read", {"source": "file_2", "sheet": "Other"})
        with self.assertRaises(ValueError):
            read_tool({"fields": {}}, "erp_fields", {"group": "employees"})
        with self.assertRaises(ValueError):
            read_tool({}, "erp_task_choices", {"group": []})

    @unittest.skipUnless(os.getenv("WORKBOOK_TEST_BACKEND"), "Requires ERP backend image and ClamAV")
    def test_scanned_workbook_through_stdio(self):
        from django.db.backends.base.base import BaseDatabaseWrapper
        from openpyxl import Workbook
        from openpyxl.comments import Comment

        with TemporaryDirectory() as directory:
            job = Path(directory)
            path = job / "测试输入.xlsx"
            book = Workbook()
            sheet = book.active
            sheet.title = "任意排版"
            sheet["C4"] = "测试原文"
            sheet["G12"] = "=1+2"
            sheet["C4"].comment = Comment("测试批注", "测试")
            sheet.merge_cells("C4:E4")
            book.create_sheet("第二张表")["A6"] = "其他来源"
            book.save(path)
            with patch.object(BaseDatabaseWrapper, "ensure_connection", side_effect=AssertionError("Database access")):
                evidence = prepare_job(job, [path], Path(os.environ["WORKBOOK_TEST_BACKEND"]))
            fields = evidence["fields"]
            self.assertEqual(fields["bom_create"]["fields"]["workbook"]["type"], "FileField")
            self.assertIn("product_catalog_id", fields["task_product"]["fields"])
            self.assertIn("order_date", fields["task"]["fields"])
            self.assertIn("delivery_date", fields["delivery_batch"]["fields"])
            self.assertEqual(evidence["sources"][0]["scan_status"], "CLEAN")
            evidence["task_choices"] = {"units": [{"id": "test-unit", "unit_name": "测试单位"}]}
            evidence_path = job / "evidence.json"
            evidence_path.write_text(json.dumps(evidence), encoding="utf-8")
            messages = [
                {"id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}},
                {"method": "notifications/initialized"},
                {"id": 2, "method": "tools/list"},
                {"id": 3, "method": "tools/call", "params": {"name": "source_list"}},
                {"id": 4, "method": "tools/call", "params": {"name": "source_read", "arguments":
                    {"source": "file_1", "sheet": "任意排版", "limit": 1}}},
                {"id": 5, "method": "tools/call", "params": {"name": "source_read", "arguments":
                    {"source": "file_1", "sheet": "任意排版", "offset": 1}}},
                {"id": 6, "method": "tools/call", "params": {"name": "erp_fields", "arguments":
                    {"group": "bom_line", "field": "part_name"}}},
                {"id": 7, "method": "tools/call", "params": {"name": "erp_source", "arguments":
                    {"group": "task", "offset": 0}}},
                {"id": 8, "method": "tools/call", "params": {"name": "erp_task_choices", "arguments":
                    {"group": "units"}}},
            ]
            lines = "".join(json.dumps({"jsonrpc": "2.0", **msg}) + "\n" for msg in messages)
            result = subprocess.run([sys.executable, "-I", "-B", str(Path(__file__).with_name("workbook_mcp.py")),
                                     str(evidence_path)], input=lines, text=True, capture_output=True,
                                    timeout=15, check=True)
            replies = [json.loads(line) for line in result.stdout.splitlines()]
            self.assertEqual([r["id"] for r in replies], list(range(1, 9)))
            self.assertEqual({t["name"] for t in replies[1]["result"]["tools"]},
                             {"source_list", "source_read", "erp_fields", "erp_source", "erp_task_choices"})
            listing, first, second, field, source_code, choices = [
                json.loads(r["result"]["content"][0]["text"]) for r in replies[2:]]
            self.assertIn("class ProductionTaskWriteSerializer", source_code["code"])
            self.assertEqual(choices, evidence["task_choices"])
            self.assertEqual([s["name"] for s in listing["sources"][0]["sheets"]], ["任意排版", "第二张表"])
            self.assertEqual(first["items"][0]["text"], "测试原文")
            self.assertEqual(first["next_offset"], 1)
            self.assertEqual(second["items"][0]["ref"], "G12")
            self.assertEqual(second["items"][0]["formula"], "1+2")
            self.assertIsNone(second["next_offset"])
            self.assertNotEqual(first["items"][0]["source_id"], second["items"][0]["source_id"])
            self.assertTrue(field["fields"]["part_name"]["required"])
            for kind, value in (("merged_cells", "C4:E4"), ("comments", "测试批注")):
                answer = read_tool(evidence, "source_read", {"source": "file_1", "sheet": "任意排版", "kind": kind})
                self.assertIn(value, str(answer["items"]))


if __name__ == "__main__":
    unittest.main()

import json
import runpy
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile


ROOT = Path(__file__).resolve().parents[1]
BOM = "/api/v1/boms/00000000-0000-0000-0000-000000000001/"
CAT = "00000000-0000-0000-0000-000000000002"


class WorkBuddyRequests(unittest.TestCase):
    def test_mcp_package_has_no_generic_client_or_embedded_key(self):
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "bom.zip"
            runpy.run_path(str(ROOT / "package.py"))["build"](output)
            with ZipFile(output) as archive:
                self.assertEqual(archive.namelist(), ["haiqu-erp-import/SKILL.md"])
                guide = archive.read(archive.namelist()[0]).decode()
            for old in ("erp.py request", "confirm-product", "Authorization", "Bearer ", "/api/v1/"):
                self.assertNotIn(old, guide)
            for name in ("read_workbook", "get_task_context", "search_catalog", "submit_extraction",
                         "build_import_plan", "check_import_plan", "save_bom_draft", "readback_diff"):
                self.assertIn(name, guide)
            self.assertIn("任务号、BOM 号、版本、已保存行数、检查退出码、违规项、资料不足项、待经办人回答的问题", guide)
            self.assertIn("经办人明确同意", guide)
            self.assertIn("先只传 `text` 查全部分区", guide)
            for term in ("specification", "spec_match", "confirmed_alias", "不能按排名自动选档",
                         "confirmed_bom_count", "unit", "decision=auto", "auto_selected_id", "top3", "经办人选"):
                self.assertIn(term, guide)
            self.assertIn("不能唯一确定就留待核", guide)
            self.assertIn("退出码为 0 且回读相符", guide)
            for old in ("0.9144", "硬规则", "read_rules.py", "全部核对通过"):
                self.assertNotIn(old, guide)

    def test_task_client_rejects_all_bom_requests_before_opening_a_session(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            output = root / "tasks.zip"
            runpy.run_path(str(ROOT / "package.py"))["build"](output, with_tasks=True)
            with ZipFile(output) as archive:
                self.assertFalse(any("material_requests" in name for name in archive.namelist()))
                archive.extractall(tmp)
            scripts = root / "haiqu-erp-import" / "scripts"
            cli = scripts / "erp.py"
            check = subprocess.run([sys.executable, "-B", str(cli), "--help"], capture_output=True, check=True)
            self.assertIn(b"task-draft", check.stdout)
            self.assertNotIn(b"request", check.stdout)
            session = runpy.run_path(str(scripts / "task_session.py"))
            for method, target in (("PATCH", BOM), ("POST", BOM + "material-save-preview/"),
                                   ("POST", BOM + "confirm-product/"), ("GET", BOM),
                                   ("POST", "/api/v1/material-catalog/"), ("PATCH", "/api/v1/product-catalog/" + CAT + "/")):
                with self.assertRaises(session["ErpError"]):
                    session["request"](None, None, method, target)
                reject = subprocess.run([sys.executable, "-B", str(cli), "request", method, target], capture_output=True)
                self.assertEqual(reject.returncode, 2)
            for method, target in (("GET", session["TASKS"] + "?q=TEST"), ("POST", session["TASKS"]),
                                   ("GET", session["TASKS"] + CAT + "/")):
                session["require_task_route"](method, target)
            with patch.object(sys, "path", [str(scripts), *sys.path]):
                entry = runpy.run_path(str(cli))
                from argparse import Namespace
                method, url, *_ = entry["task_operation"](Namespace(command="find-task", text="X&path=/boms", page=1))
                self.assertEqual((method, url), ("GET", "/api/v1/production-tasks/?q=X%26path%3D%2Fboms&page=1"))

from io import BytesIO
import json
from pathlib import Path
import runpy
import unittest
from zipfile import ZipFile


ROOT = Path(__file__).resolve().parents[1]
build_paired = runpy.run_path(str(ROOT / "package.py"))["build_paired"]
PREFIX = "hitree-bom-pilot/"
FILES = ["SKILL.md", "属性写法对照.md", "scripts/buddy.py", "scripts/upload.py"]


class PairedPackageTests(unittest.TestCase):
    def test_private_invitation_is_only_in_one_file(self):
        invitation = "Ab1_" * 16
        buf = BytesIO()
        build_paired(buf, invitation=invitation)
        with ZipFile(buf) as package:
            self.assertIsNone(package.testzip())
            self.assertEqual(package.namelist(), [PREFIX + name for name in FILES + ["pairing.json"]])
            entry = package.getinfo(PREFIX + "pairing.json")
            self.assertEqual(entry.external_attr >> 16, 0o100600)
            self.assertEqual(json.loads(package.read(entry)), {"version": 1, "invitation": invitation})
            for name in FILES:
                self.assertNotIn(invitation.encode(), package.read(PREFIX + name))

    def test_unsigned_structure_and_first_use_instructions(self):
        buf = BytesIO()
        build_paired(buf)
        with ZipFile(buf) as package:
            self.assertEqual(package.namelist(), [PREFIX + name for name in FILES])
            for name in FILES[1:]:
                self.assertEqual(package.read(PREFIX + name), (ROOT / name).read_bytes())
            guide = package.read(PREFIX + "SKILL.md").decode()
        self.assertTrue(guide.startswith("---\nname: hitree-bom-pilot\n"))
        for step in ("buddy.py check", "buddy.py tools", "buddy.py upload", "buddy.py call", "首次自动配对",
                     "生产任务单和用料表一起发来", "不要求员工再手输", "首单不新建品名", "其他新属性和新写法只列出建议", "管材专用步骤（首单也适用）",
                     "tube_dimensions=true", "tube_updates", "linked=true", "delta_bars", "严禁确认 BOM 或发起采购", "等负责人核对", "首单跳过本段",
                     "未做病毒扫描", "read_workbook", "get_task_context", "search_catalog", "submit_extraction",
                     "list_catalog_batch", "apply_catalog_batch", "build_import_plan", "check_import_plan",
                     "color_reply", "save_bom_draft", "readback_diff", "退出码为 0 且回读相符"):
            self.assertIn(step, guide)
        for obsolete in ("scripts/upload.py", "task.md", "haiqu-bom-import", "mcp.json", "Bearer "):
            self.assertNotIn(obsolete, guide)

    def test_rejects_bad_input_without_leaking_or_overwriting(self):
        for value in ("", "A" * 63, "a" * 65, "a" * 63 + "/", 19):
            buf = BytesIO()
            with self.assertRaisesRegex(ValueError, "^首次配对邀请格式无效。$"):
                build_paired(buf, invitation=value)
            self.assertEqual(buf.getvalue(), b"")
        buf = BytesIO(b"existing")
        with self.assertRaises(FileExistsError):
            build_paired(buf, invitation="A" * 64)
        self.assertEqual(buf.getvalue(), b"existing")

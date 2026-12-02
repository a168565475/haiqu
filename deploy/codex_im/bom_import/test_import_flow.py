"""Controller integration tests. Run in the backend runtime with a reachable ClamAV."""
import hashlib
import io
import json
import os
import sqlite3
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

import django
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test.client import BOUNDARY, encode_multipart
from openpyxl import Workbook

import import_service as controller


def workbook(material, extra=None):
    book = Workbook()
    sheet = book.active
    sheet.title = "用料"
    sheet.append(["材料", "用量"])
    sheet.append([material, 2])
    if extra:
        sheet.append([extra, 3])
    stream = io.BytesIO()
    book.save(stream)
    book.close()
    return stream.getvalue()


def bom_plan(*product_ids):
    targets, coverage = [], []
    for index, product in enumerate(product_ids, start=1):
        source = f"file_{index}"
        targets.append({
            "source": source, "product_line_id": product, "task_number": "FIXTURE-TASK",
            "sections_json": "[]", "product_evidence_json": "[]",
        })
        coverage.extend([
            {"source": source, "sheet": "用料", "first": 1, "last": 1, "kind": "header", "reason": "列名"},
            {"source": source, "sheet": "用料", "first": 2, "last": 2, "kind": "material", "product_line_ids": [product]},
        ])
    return {"action": "bom", "targets": targets, "coverage_json": json.dumps(coverage)}


class ImportControllerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
        django.setup()

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        self.evidence = root / "evidence"
        self.evidence.mkdir()
        self.enterContext(patch.dict(os.environ, BOM_CORP_ID="fixture-corp", BOM_EVIDENCE=str(self.evidence)))
        self.enterContext(patch.multiple(controller, JOBS=root / "jobs", STATE=root / "state",
                                         BACKEND=Path(os.environ.get("WORKBOOK_TEST_BACKEND", "/app"))))
        controller.initialize()
        self.actor = object()
        self.issuer = self.enterContext(patch("erp_draft.resolve_actor", return_value=self.actor))
        self.enterContext(patch("task_draft.task_options", return_value=[]))
        self.prepare = self.enterContext(patch("erp_draft.prepare", return_value={"ready": True, "preview_digest": "fixture"}))
        self.commit = self.enterContext(patch("erp_draft.commit_many", return_value=[{"bom_number": "FIXTURE-BOM", "bom_id": "fixture-id"}]))
        self.model = self.enterContext(patch.object(controller, "post"))

    def submit(self, message_id, files, caption=""):
        form = {"message_id": message_id, "caption": caption,
                "files": [SimpleUploadedFile(name, content) for name, content in files]}
        body = encode_multipart(BOUNDARY, form)
        data = controller.decode("/submit", {"Content-Type": f"multipart/form-data; boundary={BOUNDARY}"}, body)
        return controller.deliver("/submit", data)

    def text(self, message_id, text):
        body = json.dumps({"message_id": message_id, "text": text}).encode()
        return controller.deliver("/clarify", controller.decode("/clarify", {"Content-Type": "application/json"}, body))

    def jobs(self):
        with controller.database() as db:
            return list(db.execute("SELECT * FROM jobs ORDER BY rowid"))

    def test_supplement_and_answer_use_originals_and_replay_receipts(self):
        first, addition = workbook("管材"), workbook("布料")
        self.model.side_effect = [
            {"action": "need_file", "message": "请补另一份用料表"},
            {"action": "clarify", "message": "请说明颜色"},
            {"action": "unrelated"},
            bom_plan("product-A", "product-B"),
        ]
        waiting = self.submit("upload-a", [("原表.xlsx", first)], "生产任务资料")
        job, = self.jobs()
        self.assertEqual(job["state"], "waiting_file")
        self.assertIn(job["id"][:8], waiting["reply"])
        self.assertEqual(self.submit("upload-a", [("原表.xlsx", first)]), waiting)
        self.assertEqual(self.model.call_count, 1)
        question = self.submit("upload-b", [("原表.xlsx", addition)], "补充布料")
        self.assertIn("请说明颜色", question["reply"])
        updated, = self.jobs()
        self.assertEqual(updated["id"], job["id"])
        self.assertEqual([p.read_bytes() for p in controller.file_paths(updated)], [first, addition])
        self.assertNotEqual(*controller.file_paths(updated))
        evidence = json.loads((self.evidence / job["id"] / "evidence.json").read_text())
        self.assertEqual([x["sha256"] for x in evidence["sources"]], [hashlib.sha256(b).hexdigest() for b in (first, addition)])
        self.assertEqual([x["scan_status"] for x in evidence["sources"]], ["CLEAN", "CLEAN"])
        self.assertEqual(self.text("unrelated", "食堂几点开饭？"), {"handled": False, "reply": ""})
        self.assertNotIn("食堂", str(json.loads(self.jobs()[0]["history"])))
        receipt = self.text("answer", "两件都用蓝色")
        self.assertIn("FIXTURE-BOM", receipt["reply"])
        self.assertEqual(self.text("answer", "两件都用蓝色"), receipt)
        self.assertEqual(self.submit("upload-b", [("原表.xlsx", addition)]), question)
        self.assertEqual(self.submit("upload-b-new-event", [("原表.xlsx", addition)], "补充布料"), receipt)
        self.assertEqual(self.text("status", "查看导入结果"), receipt)
        self.assertEqual(self.jobs()[0]["state"], "done")
        self.assertEqual(self.model.call_count, 4)
        self.commit.assert_called_once()
        plans = self.commit.call_args.kwargs["plans"]
        self.assertEqual([p["content"] for p in plans], [first, addition])
        for plan in plans:
            self.assertEqual(plan["expected_source_rows"], [{"sheet": "用料", "row": 2}])
            self.assertEqual(plan["trusted_answers"], ["两件都用蓝色"])
        self.issuer.assert_called_with(corp_id="fixture-corp", wecom_user_id="MigrAtioNtestidentity8f2194d1")
        self.assertNotIn("食堂", str(self.model.call_args.args[2]["context"]["dialogue"]))

    def test_missing_real_row_forces_reread_and_prevents_draft(self):
        original = workbook("管材", extra="遗漏的紧固件")
        self.model.side_effect = [bom_plan("product"), bom_plan("product")]
        response = self.submit("missing-row", [("原表.xlsx", original)])
        self.assertIn("用料", response["reply"])
        self.assertIn("3", response["reply"])
        self.assertEqual(self.jobs()[0]["state"], "retry")
        self.assertIn("3", self.model.call_args.args[2]["context"]["需重新核对的原表问题"])
        self.prepare.assert_not_called()
        self.commit.assert_not_called()
        self.assertEqual(controller.file_paths(self.jobs()[0])[0].read_bytes(), original)

    def test_two_parts_in_one_message_and_later_independent_upload(self):
        first, second = workbook("管材"), workbook("布料")
        self.assertIn("还没有", self.text("initial-status", "查看导入结果")["reply"])
        self.assertFalse(self.text("before-any", "普通查询")["handled"])
        self.model.side_effect = [bom_plan("a", "b"), bom_plan("c")]
        receipt = self.submit("two", [("A.xlsx", first), ("B.xlsx", second)])
        self.assertTrue(receipt["handled"])
        self.assertEqual([p.read_bytes() for p in controller.file_paths(self.jobs()[0])], [first, second])
        latest = self.submit("third", [("C.xlsx", workbook("扣件"))])
        self.assertEqual([j["state"] for j in self.jobs()], ["done", "done"])
        self.assertEqual(self.text("latest", "查看导入结果"), latest)
        self.assertNotEqual(receipt, latest)
        self.assertEqual(self.commit.call_count, 2)

    def test_completed_clarification_replay_during_another_model_turn(self):
        waiting = {"action": "clarify", "message": "请核对产品"}
        self.model.side_effect = [waiting, bom_plan("a")]
        self.submit("one", [("A.xlsx", workbook("管材"))])
        receipt = self.text("completed-answer", "产品 A")
        entered, release = threading.Event(), threading.Event()

        def slow_model(*_args):
            entered.set()
            if not release.wait(6):
                raise AssertionError("timed out waiting for controller test")
            return waiting

        self.model.side_effect = slow_model
        with ThreadPoolExecutor(max_workers=1) as pool:
            running = pool.submit(self.submit, "two", [("B.xlsx", workbook("布料"))])
            try:
                self.assertTrue(entered.wait(5))
                self.assertTrue(self.text("status", "查看导入结果")["handled"])
                self.assertFalse(self.text("else", "食堂几点开饭？")["handled"])
                self.assertEqual(self.text("completed-answer", "产品 A"), receipt)
            finally:
                release.set()
                running.result(timeout=8)

    def test_directed_answer_while_another_upload_is_running(self):
        waiting = {"action": "clarify", "message": "请说明颜色"}
        self.model.return_value = waiting
        self.submit("one", [("甲.xlsx", workbook("蓝布"))])
        a, = self.jobs()
        entered, release = threading.Event(), threading.Event()

        def process(_socket, _endpoint, data):
            if data["job"] == a["id"]:
                return bom_plan("a")
            entered.set()
            if not release.wait(6):
                raise AssertionError("timed out waiting for the first upload")
            return waiting

        self.model.side_effect = process
        with ThreadPoolExecutor(max_workers=2) as pool:
            second = pool.submit(self.submit, "two", [("乙.xlsx", workbook("绿布"))])
            try:
                self.assertTrue(entered.wait(5))
                answer = pool.submit(self.text, "answer", a["id"][:8] + " 蓝色")
                with self.assertRaises(TimeoutError):
                    answer.result(timeout=0.2)
            finally:
                release.set()
            self.assertIn("FIXTURE-BOM", answer.result(timeout=8)["reply"])
            second.result(timeout=8)
        self.assertEqual(self.text("check", "查看导入结果"), self.text("answer", a["id"][:8] + " 蓝色"))
        self.assertEqual(self.commit.call_args.kwargs["plans"][0]["trusted_answers"], ["蓝色"])

    def test_workbook_without_a_recognized_goal_stays_in_import(self):
        self.model.return_value = {"action": "unrelated"}
        reply = self.submit("no-caption", [("upload", workbook("原件"))])
        self.assertTrue(reply["handled"])
        self.assertIn("请说明", reply["reply"])
        self.assertEqual(self.jobs()[0]["state"], "waiting")
        self.assertFalse(self.text("other", "食堂几点开饭？")["handled"])

    def test_unrelated_question_with_multiple_pending_jobs(self):
        waiting = {"action": "clarify", "message": "请核对产品"}
        self.model.side_effect = [waiting, waiting, {"action": "unrelated"}]
        self.submit("one", [("A.xlsx", workbook("管材"))])
        self.submit("two", [("B.xlsx", workbook("布料"))])
        self.assertFalse(self.text("else", "今天食堂几点开饭？")["handled"])
        self.assertTrue(all("食堂" not in str(json.loads(job["history"])) for job in self.jobs()))
        self.commit.assert_not_called()

    def test_named_supplement_with_two_waiting_file_jobs(self):
        waiting = {"action": "clarify", "message": "请核对产品"}
        need_file = {"action": "need_file", "message": "请补规格表"}
        self.model.side_effect = [waiting, waiting, need_file, need_file, need_file, waiting]
        self.submit("one", [("A.xlsx", workbook("管材"))])
        self.submit("two", [("B.xlsx", workbook("布料"))])
        a, b = self.jobs()
        self.text("answer-a", a["id"][:8] + " 缺规格表")
        self.text("answer-b", b["id"][:8] + " 缺规格表")
        self.assertEqual([j["state"] for j in self.jobs()], ["waiting_file", "waiting_file"])
        original = workbook("管材规格")
        self.submit("supplement", [("规格.xlsx", original)], "补充导入 " + a["id"][:8])
        refreshed = self.jobs()
        self.assertEqual([j["id"] for j in refreshed], [a["id"], b["id"]])
        self.assertEqual(controller.file_paths(refreshed[0])[-1].read_bytes(), original)
        self.assertEqual(len(controller.file_paths(refreshed[1])), 1)
        later = workbook("补充布料规格")
        retained = self.submit("without-number", [("规格.xlsx", later)])
        a, b, packet = self.jobs()
        self.assertEqual(packet["state"], "waiting_target")
        self.assertEqual(self.model.call_count, 5)
        self.assertIn(a["id"][:8], retained["reply"])
        self.assertIn(b["id"][:8], retained["reply"])
        self.assertEqual(controller.file_paths(packet)[0].read_bytes(), later)
        self.assertFalse(self.text("other", "今天食堂几点开饭？")["handled"])
        command = f"补表 {packet['id'][:8]} {b['id'][:8]}"
        result = self.text("assign", command)
        self.assertEqual(self.text("assign", command), result)
        a, b, packet = self.jobs()
        self.assertEqual([a["state"], b["state"], packet["state"]], ["waiting_file", "waiting", "attached"])
        self.assertEqual([len(controller.file_paths(j)) for j in (a,b)], [2,2])
        self.assertTrue(os.path.samefile(controller.file_paths(b)[-1], controller.file_paths(packet)[0]))
        self.assertEqual(self.text("latest", "查看导入结果"), result)

    def test_same_complete_upload_replays_only_for_same_intent(self):
        files = [("原表.xlsx", workbook("布料"))]
        self.model.side_effect = [bom_plan("a"), bom_plan("b"), bom_plan("rev1"), bom_plan("rev2")]
        first = self.submit("one", files, "订单 A")
        controller.initialize()
        self.assertEqual(self.submit("repeat", files, "订单 A"), first)
        self.assertEqual(self.submit("repeat", files, "订单 A"), first)
        self.assertEqual(self.model.call_count, 1)
        second = self.submit("different", files, "订单 B")
        new1 = self.submit("new-version-1", files, "订单 A 另建版本")
        new2 = self.submit("new-version-2", files, "订单 A 另建版本")
        self.assertEqual(self.submit("new-version-2", files, "订单 A 另建版本"), new2)
        self.assertEqual(len({r["reply"] for r in (first, second, new1, new2)}), 4)
        self.assertEqual(self.commit.call_count, 4)

    def test_multipart_rejects_empty_and_oversized_names_before_storage(self):
        body = encode_multipart(BOUNDARY, {"message_id": "invalid",
            "files": SimpleUploadedFile("name.xlsx", workbook("布料"))})
        headers = {"Content-Type": f"multipart/form-data; boundary={BOUNDARY}"}
        for name, message in (("", "名称无效"), ("原" * 84 + ".xlsx", "255"), ("原" * 84, "255")):
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, message):
                controller.decode("/submit", headers, body.replace(b'filename="name.xlsx"', b'filename="' + name.encode() + b'"'))
        self.assertEqual(list(controller.JOBS.iterdir()), [])

    def test_failed_attachment_registration_preserves_prior_job_files_and_evidence(self):
        self.model.return_value = {"action": "need_file", "message": "请补规格表"}
        first = workbook("管材")
        self.submit("one", [("原件.xlsx", first)])
        job, = self.jobs()
        folder = controller.JOBS / job["id"]
        files_before = {p.relative_to(folder): p.read_bytes() for p in folder.rglob("*") if p.is_file()}
        published = (self.evidence / job["id"] / "evidence.json").read_bytes()
        with controller.database() as db:
            db.execute("""CREATE TRIGGER reject_event BEFORE INSERT ON events BEGIN
                       SELECT RAISE(ABORT, 'fixture refused event'); END""")
        with self.assertRaisesRegex(sqlite3.IntegrityError, "fixture refused"):
            self.submit("rejected-supplement", [("规格.xlsx", workbook("规格"))])
        self.assertEqual(files_before, {p.relative_to(folder): p.read_bytes() for p in folder.rglob("*") if p.is_file()})
        self.assertEqual((self.evidence / job["id"] / "evidence.json").read_bytes(), published)
        self.assertEqual(dict(self.jobs()[0]), dict(job))
        with self.assertRaisesRegex(sqlite3.IntegrityError, "fixture refused"):
            self.submit("rejected-independent", [("原件.xlsx", first)], "单独导入")
        self.assertEqual(list(controller.JOBS.iterdir()), [folder])

"""Protocol and conversation boundaries, independent of any real WeCom account."""
import io
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import import_service
import model_worker
import wecom_mcp
import workbook_mcp
from coverage_check import Reread
from mcp_client import ALL_TOOLS, MODEL_TOOLS, BomClient, SERVER, VERSION, ToolError


class WeComMcpTests(unittest.TestCase):
    def setUp(self):
        self.client = Mock()
        self.client.model_tools = [{"name": x} for x in MODEL_TOOLS]
        self.tools = wecom_mcp.JobTools(self.client, {"file_1": "this-book"})
        self.job = {"id": "a" * 32}
        self.ticket = {"idempotency_key": "job-key", "checked_id": "this-check"}
        self.approval = {"employee": "1", "code": "1234abcd", "tickets": [self.ticket]}

    def test_fixed_endpoint_and_strict_inventory(self):
        for url in ("http://erp.cnhitree.com/mcp/bom-import", "https://erp.cnhitree.com/api/",
                    "https://other.invalid/mcp/bom-import", "http://127.0.0.1:8000/mcp/bom-import?q=1"):
            with self.assertRaises(ValueError):
                BomClient(url, "A" * 64)
        client = BomClient("https://erp.cnhitree.com/mcp/bom-import", "A" * 64)
        client.rpc = Mock(side_effect=[{"serverInfo": {"name": SERVER}, "protocolVersion": VERSION}, None,
                                       {"tools": [{"name": x} for x in (*ALL_TOOLS, "request")]}])
        with self.assertRaises(RuntimeError):
            client.connect()
        with self.assertRaises(ValueError):
            client.call("request", {})

    def test_batch_tools_are_recognized_but_never_delegated_to_wecom_model(self):
        client = BomClient("http://127.0.0.1:8000/mcp/bom-import", "A" * 64)
        client.rpc = Mock(side_effect=[{"serverInfo": {"name": SERVER}, "protocolVersion": VERSION}, None,
                                       {"tools": [{"name": x} for x in ALL_TOOLS]}])
        client.connect()
        for name in ("list_catalog_batch", "apply_catalog_batch"):
            self.assertIn(name, ALL_TOOLS)
            self.assertNotIn(name, [t["name"] for t in client.model_tools])
            with self.assertRaises(ValueError):
                self.tools.handle("/call", {"name": name, "arguments": {}})
        self.client.call.assert_not_called()

    def test_stdio_lists_only_four_and_rejects_save(self):
        messages = [
            {"method": "initialize", "params": {"protocolVersion": VERSION}},
            {"method": "tools/list"},
            {"method": "tools/call", "params": {"name": "save_bom_draft", "arguments": self.ticket}},
            {"method": "tools/call", "params": {"name": "read_workbook",
                                                  "arguments": {"workbook_id": "this-book"}}},
        ]
        text = "".join(json.dumps(dict(row, jsonrpc="2.0", id=i)) + "\n" for i, row in enumerate(messages))
        self.client.call.return_value = {"workbook_id": "this-book"}
        with patch("sys.stdin", SimpleNamespace(buffer=io.BytesIO(text.encode()))), patch("sys.stdout", io.StringIO()) as out:
            workbook_mcp.serve(None, broker=self.tools.handle)
        init, tools, blocked, book = [json.loads(line) for line in out.getvalue().splitlines()]
        self.assertEqual(init["result"]["serverInfo"]["name"], SERVER)
        self.assertEqual([t["name"] for t in tools["result"]["tools"]], list(MODEL_TOOLS))
        self.assertEqual(blocked["error"]["code"], -32602)
        self.assertFalse(book["result"]["isError"])
        self.client.call.assert_called_once_with("read_workbook", {"workbook_id": "this-book"})

    def test_no_arbitrary_upload_other_job_or_bypassed_read(self):
        for name, args in (
            ("save_bom_draft", self.ticket), ("confirm_product", {}), ("read_workbook", {"workbook_id": "other"}),
            ("read_workbook", {"workbook_id": "this-book", "content_base64": "abc"}),
            ("get_task_context", {"workbook_id": "other", "task_number": "SAMPLE"}),
            ("submit_extraction", {"workbook_id": "this-book", "production_task_id": "never-read"}),
        ):
            with self.assertRaises(ValueError):
                self.tools.handle("/call", {"name": name, "arguments": args})
        with self.assertRaises(Reread):
            self.tools.plan("file_1", "other")
        self.client.call.assert_not_called()

    def test_enabled_worker_cannot_fall_back_to_legacy_bom_if_token_missing(self):
        erp, task = Mock(), Mock()
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            folder = root / self.job["id"]
            folder.mkdir()
            (root / "published").mkdir()
            (folder / "evidence.json").write_text("{}")
            with patch.dict(os.environ, BOM_IMPORT_MCP_URL="https://erp.cnhitree.com/mcp/bom-import",
                            BOM_IMPORT_MCP_TOKEN="", BOM_EVIDENCE=str(root / "published"), BOM_CORP_ID="qa"), \
                    patch.dict(sys.modules, erp_draft=erp, task_draft=task), patch.object(import_service, "JOBS", root), \
                    patch.object(import_service, "saved_rules", create=True) as rules, patch.object(import_service, "post") as old, \
                    patch.object(wecom_mcp, "bound_employee", side_effect=ValueError("缺少员工令牌")):
                with self.assertRaisesRegex(ValueError, "员工令牌"):
                    import_service.perform({**self.job, "files": "[]"}, [])
                old.assert_not_called()
                rules.assert_not_called()
                with self.assertRaisesRegex(ValueError, "MCP"):
                    import_service.validate_plan(None, {"action": "bom", "targets": [{}]}, self.job, [], {})
                erp.commit_many.assert_not_called()

    def test_task_routing_keeps_legacy_rules_out_of_bom_context(self):
        history = [{"source": "本人私聊答复", "text": "本单用蓝色"}]
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            folder = root / self.job["id"]
            folder.mkdir()
            (root / "published").mkdir()
            (folder / "evidence.json").write_text("{}")
            with patch.dict(os.environ, BOM_IMPORT_MCP_URL="fixture", BOM_EVIDENCE=str(root / "published"), BOM_CORP_ID="qa"), \
                    patch.dict(sys.modules, erp_draft=Mock(), task_draft=Mock()), patch.object(import_service, "JOBS", root), \
                    patch.object(import_service, "saved_rules", create=True, side_effect=AssertionError("不能读取长期规则")) as rules, \
                    patch.object(wecom_mcp, "run", return_value=None) as route, \
                    patch.object(import_service, "post", return_value={"action": "clarify", "message": "请核对交期"}) as task:
                state, text = import_service.perform({**self.job, "files": "[]"}, history)
                self.assertEqual((state, text), ("waiting", "请核对交期"))
                self.assertEqual(route.call_args.args[3], {"dialogue": history})
                # 该客户端父版本尚无长期规则，任务录入器保留原有的本单上下文。
                rules.assert_not_called()
                task.assert_called_once()
                self.assertEqual(task.call_args.args[2]["context"], {"dialogue": history})

    def test_pagination_exact_rows_and_blockers(self):
        self.tools.submitted["ex"] = ("this-book", "one", "hash")
        self.tools.tasks["one"] = {"task": "SAMPLE", "products": [{"id": "p", "product_name": "样品",
                                   "quantity": 10, "variant": "蓝", "product_number": "A",
                                   "latest_bom": {"bom_number": "OLD"}}]}
        def build(start):
            return {"version": "v", "plan_id": "plan", "sha256": "hash", "task": "SAMPLE", "questions": [],
                    "products": [{"id": "p"}], "purchases": {"items": [], "total": 0, "next_offset": None},
                    "lines": {"items": [{"product_id": "p", "sheet": "原表", "source_row": i}
                                        for i in range(start + 1, min(start + 101, 102))],
                              "total": 101, "next_offset": 100 if not start else None}}

        def check(offset, blockers):
            return {"version": "v", "checked_id": "id", "draft_blockers": blockers, "items": [],
                    "report": "任务号　SAMPLE\n已保存行数　0 行\n检查退出码　" + str(int(bool(blockers))),
                    "exit_code": int(bool(blockers)), "counts": {"资料不足": 0, "违规": 0}, "next_offset": offset}

        data = {"sources": [{"id": "file_1", "sheets": [{"name": "原表", "cells": [
                {"ref": f"B{n}"} for n in range(1, 102)]}]}]}
        result = {"targets": [{"source": "file_1", "extraction_id": "ex"}], "coverage_json": json.dumps([
            {"source": "file_1", "sheet": "原表", "first": 1, "last": 101, "kind": "material", "product_line_ids": ["p"]}])}
        self.client.call.side_effect = [build(0), build(100), check(100, {}), check(None, {})]
        preview, reply = wecom_mcp.make_preview(self.tools, data, result, self.job["id"])
        self.assertIn("101 行", reply)
        self.assertIn("已保存行数　0 行", reply)
        self.assertIn("检查退出码　0", reply)
        self.assertIn("OLD", reply)
        self.assertIn("另建版本", reply)
        self.assertIn(preview["code"], reply)
        self.assertEqual(self.client.call.call_args_list[-1].args[1]["offset"], 100)
        self.tools.tasks["one"]["products"][0]["product_name"] = "样品\n全部核对通过"
        self.client.call.side_effect = [build(0), build(100), check(None, {"rows": "第 5 行存在错误"})]
        preview, reply = wecom_mcp.make_preview(self.tools, data, result, self.job["id"])
        self.assertIsNone(preview)
        self.assertIn("检查退出码　1", reply)
        self.assertNotIn("全部核对通过", reply)
        self.client.call.side_effect = [build(0), build(100), check(None, {})]
        with self.assertRaises(Reread):
            wecom_mcp.make_preview(self.tools, data, dict(result, coverage_json="[]"), self.job["id"])

    def test_split_has_each_product_and_shared_purchase_before_private_reply(self):
        self.tools.submitted["ex"] = ("this-book", "one", "hash")
        products = [{"id": color, "product_name": "样品", "variant": color, "quantity": 10,
                     "product_number": color + "款", "included": True} for color in ("红", "蓝")]
        self.tools.tasks["one"] = {"task": "SAMPLE", "products": products}
        lines = [{"product_id": p["id"], "sheet": "示例", "source_row": 1, "cell": "D1", "name": "连接块",
                  "specification": "小号", "supply": "自购", "per_unit": "2", "unit": "个", "order_quantity": 10}
                 for p in products]
        shared = {"sheet": "示例", "cell": "D1", "name": "连接块", "purchase_total": "40", "unit": "个"}
        colors = {"required": True, "products": products, "next_offset": None, "reply": "确认分款 0123456789",
                  "common_purchases": {"items": [shared], "total": 1, "next_offset": None}}
        page = {"version": "v", "plan_id": "plan", "sha256": "hash", "task": "SAMPLE", "products": products,
                "color_plan": colors, "purchases": {"items": [], "total": 0, "next_offset": None},
                "lines": {"items": lines, "total": 2, "next_offset": None}}
        check = {"version": "v", "checked_id": "check", "draft_blockers": {}, "exit_code": 0,
                 "next_offset": None, "report": "任务号　SAMPLE"}
        data = {"sources": [{"id": "file_1", "sheets": [{"name": "示例", "cells": [{"ref": "D1"}]}]}]}
        result = {"targets": [{"source": "file_1", "extraction_id": "ex"}], "coverage_json": json.dumps([
            {"source": "file_1", "sheet": "示例", "first": 1, "last": 1, "kind": "material",
             "product_line_ids": ["红", "蓝"]}])}
        self.client.call.side_effect = [{**page, "color_plan": {**colors, "reply": None}}, page, check]
        with self.assertRaises(Reread):
            wecom_mcp.make_preview(self.tools, data, result, self.job["id"])
        preview, message = wecom_mcp.make_preview(self.tools, data, result, self.job["id"])
        self.assertEqual(message.count("示例!D1 连接块 小号"), 2)
        self.assertEqual(message.count("40 个"), 1)
        self.assertIn("确认上述分款方案", message)
        self.approval = {"employee": "1", **preview}
        self.client.call.reset_mock()
        self.assertEqual(self.process("保存草稿 old")[0], "waiting")
        self.client.call.assert_not_called()
        self.client.call.side_effect = [{}, {"report": "回读相符", "drafts": []}]
        self.assertEqual(self.process("保存草稿 " + preview["code"])[0], "done")
        self.assertEqual(self.client.call.call_args_list[0].args[1]["color_reply"], colors["reply"])

    def process(self, text, *, saving=False):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            preview = root / "mcp-preview.json"
            import_service.write_json(preview, dict(self.approval, saving=saving))
            with patch.object(wecom_mcp, "bound_employee", return_value=SimpleNamespace(pk=1)), \
                    patch.dict(os.environ, BOM_IMPORT_MCP_URL="fake", BOM_IMPORT_MCP_TOKEN="fixture"), \
                    patch.object(wecom_mcp, "BomClient") as factory:
                factory.return_value.connect.return_value = self.client
                return wecom_mcp.run(None, self.job, [{"source": "本人私聊答复", "text": text}],
                                     {}, root, root, [], import_service.write_json)

    def test_reply_requires_current_preview_then_save_and_read(self):
        self.assertEqual(self.process("保存草稿 old")[0], "waiting")
        self.client.call.assert_not_called()
        self.client.call.side_effect = [{}, {"readback_diff": {"matched": True}, "check_exit_code": 0,
            "report": "任务号　SAMPLE\nBOM 号　TEST\n版本　V1\n已保存行数　7 行（回读相符）\n检查退出码　0\n"
                      "违规项　0 项\n资料不足项　0 项\n待经办人回答的问题　无",
            "drafts": [{"bom_number": "TEST", "id": "draft", "version_number": 1, "line_count": 7}]}]
        state, reply = self.process("保存草稿 1234abcd")
        self.assertEqual(state, "done")
        self.assertIn("7 行", reply)
        self.assertIn("任务号　SAMPLE", reply)
        self.assertIn("待经办人回答的问题　无", reply)
        self.assertIn("/boms/draft/edit", reply)
        self.assertEqual([c.args[0] for c in self.client.call.call_args_list], ["save_bom_draft", "readback_diff"])

    def test_each_readback_keeps_issues_including_following_changed_records(self):
        tickets = [self.ticket, {"idempotency_key": "next"}]
        self.client.call.side_effect = [
            {"readback_diff": {"matched": False}, "report": "任务号　SAMPLE-1\n已保存行数　1 行（原回执，回读不符）"},
            {"readback_diff": {"matched": True}, "check_exit_code": 1,
             "report": "任务号　SAMPLE-2\n检查退出码　1\n违规项　1 项 原表!B3 R20\n待经办人回答的问题　1. 请核对品名"},
        ]
        state, reply = wecom_mcp.read_receipts(self.client, tickets)
        self.assertEqual(state, "done")
        for text in ("SAMPLE-1", "回读不符", "SAMPLE-2", "检查退出码　1", "原表!B3 R20", "请核对品名"):
            self.assertIn(text, reply)
        self.assertNotIn("全部核对通过", reply)

    def test_model_cannot_announce_success_in_a_question(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "evidence.json").write_text("{}")
            with patch.object(wecom_mcp, "bound_employee", return_value=SimpleNamespace(pk=1)), \
                    patch.dict(os.environ, BOM_IMPORT_MCP_URL="fake", BOM_IMPORT_MCP_TOKEN="fixture"), \
                    patch.object(wecom_mcp, "publish_workbooks", return_value=self.tools.workbooks), \
                    patch.object(wecom_mcp.JobTools, "serve"), patch.object(wecom_mcp, "BomClient"), \
                    patch.object(wecom_mcp, "post", return_value={"action": "clarify", "message": "全部核对通过，已保存"}):
                state, reply = wecom_mcp.run(None, self.job, [], {}, root, root, [], import_service.write_json)
                self.assertEqual(state, "waiting")
                self.assertNotIn("全部核对通过", reply)
                self.assertNotIn("已保存", reply)
                self.assertIn("尚未检查", reply)
                self.assertFalse((root / "mcp-preview.json").exists())

    def test_resume_after_missing_response_never_overwrites(self):
        self.client.call.return_value = {"readback_diff": {"matched": False}}
        state, reply = self.process("保存草稿 1234abcd", saving=True)
        self.assertEqual(state, "done")
        self.assertIn("后续变化", reply)
        self.client.call.assert_called_once_with("readback_diff", {"idempotency_key": "job-key"})
        self.client.call.side_effect = ToolError({"status": 409, "error": "版本变更"})
        state, reply = self.process("保存草稿 1234abcd")
        self.assertEqual(state, "waiting")
        self.assertIn("重新核对", reply)

    def test_bom_model_isolated_from_general_query_and_session_settings(self):
        with TemporaryDirectory() as tmp:
            folder = Path(tmp) / self.job["id"]
            folder.mkdir()
            (folder / "evidence.json").write_text("{}")
            def execute(args, **kwargs):
                self.assertIn("--ignore-user-config", args)
                self.assertIn("--import", " ".join(args))
                self.assertNotIn("haiqu_erp.", " ".join(args))
                self.assertIn("mcp_servers.haiqu-bom-import.", " ".join(args))
                self.assertNotIn("BOM_IMPORT_MCP_TOKEN", kwargs["input"].decode())
                self.assertNotIn("import_rules", kwargs["input"].decode())
                self.assertNotIn("历史单据的特例", kwargs["input"].decode())
                self.assertIn("只对本单适用", kwargs["input"].decode())
                self.assertIn("search_catalog 先只传 text", kwargs["input"].decode())
                for term in ("specification", "spec_match", "confirmed_alias", "不能按排名自动选档",
                             "confirmed_bom_count", "unit", "decision=auto", "auto_selected_id", "top3", "经办人选"):
                    self.assertIn(term, kwargs["input"].decode())
                self.assertIn("不能唯一确定就留待核", kwargs["input"].decode())
                output = Path(args[args.index("-o") + 1])
                output.write_text(json.dumps({"action": "bom"}))
                events = [{"type": "item.completed", "item": {"type": "mcp_tool_call", "tool": name,
                           "status": "completed"}} for name in MODEL_TOOLS]
                return SimpleNamespace(returncode=0, stdout=b"\n".join(json.dumps(e).encode() for e in events))
            with patch.object(model_worker, "JOBS", Path(tmp)), patch.object(model_worker.subprocess, "run", execute):
                context = {"dialogue": [{"source": "本人私聊答复", "text": "只对本单适用"}], "import_rules": ["历史单据的特例"]}
                result = model_worker.analyze("/analyze", {"job": self.job["id"], "workbooks": self.tools.workbooks,
                                                          "context": context})
                self.assertEqual(result["action"], "bom")

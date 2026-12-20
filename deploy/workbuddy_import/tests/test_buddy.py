"""只使用虚构邀请和内存 HTTP 替身，不读取员工配置。"""
from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stderr, redirect_stdout
import hashlib
from io import BytesIO, StringIO, TextIOWrapper
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import MagicMock, patch

with patch.object(sys, "path", [str(Path(__file__).resolve().parents[1] / "scripts"), *sys.path]):
    import buddy


CODE = "i" * 64
PAIR = {"paired": True}
PING = {"jsonrpc": "2.0", "id": 1, "result": {}}


class BuddyTests(unittest.TestCase):
    def mock(self, context):
        obj = context.__enter__()
        self.addCleanup(context.__exit__, None, None, None)
        return obj

    def setUp(self):
        self.home = Path(self.mock(tempfile.TemporaryDirectory(dir=Path(__file__).parent)))
        self.mock(patch.object(Path, "home", return_value=self.home))
        self.invite = self.home / "pairing.json"
        self.invite.write_text(json.dumps({"version": 1, "invitation": CODE}))
        self.mock(patch.object(buddy, "INVITE_FILE", self.invite))
        self.network = self.mock(patch.object(buddy.http.client, "HTTPSConnection"))
        self.network.side_effect = []
        self.mock(patch.object(buddy.http.client, "HTTPConnection", side_effect=AssertionError("禁止回退 HTTP")))

    def replies(self, *bodies):
        clients = []
        for body in bodies:
            client = MagicMock()
            if isinstance(body, Exception):
                client.getresponse.side_effect = body
            else:
                status, payload = body if isinstance(body, tuple) else (200, body)
                response = client.getresponse.return_value
                response.status = status
                response.read.return_value = json.dumps(payload).encode()
            clients.append(client)
        self.network.side_effect = clients
        return clients

    def cli(self, *args, data=b"{}"):
        out, err = StringIO(), StringIO()
        with patch.object(sys, "argv", ["buddy.py", *args]), redirect_stdout(out), redirect_stderr(err), \
                patch.object(sys, "stdin", TextIOWrapper(BytesIO(data), encoding="utf-8")):
            result = buddy.main()
        self.assertNotIn(CODE, out.getvalue() + err.getvalue())
        return result, out.getvalue(), err.getvalue()

    def test_paired_upload_cannot_fall_back_to_another_manual_login(self):
        with patch.object(buddy.upload, "__file__", str(self.home / "scripts" / "upload.py")):
            with self.assertRaisesRegex(buddy.upload.UploadError, "buddy.py upload"):
                buddy.upload.connection()
        self.network.assert_not_called()

    def test_pair_digest_then_ping_and_reuse_key_without_manual_configuration(self):
        legacy = self.home / ".workbuddy" / "mcp.json"
        legacy.parent.mkdir()
        legacy.write_bytes(b"do not parse or overwrite")
        pair, ping, reuse = self.replies(PAIR, PING, PING)
        self.assertEqual(self.cli("check"), (0, '{"paired": true}\n', ""))
        self.assertEqual(self.cli("check")[0], 0)
        self.assertEqual(legacy.read_bytes(), b"do not parse or overwrite")
        for call in self.network.call_args_list:
            self.assertEqual(call.args, ("erp.cnhitree.com",))
        method, path, body, headers = pair.request.call_args.args
        self.assertEqual((method, path), ("POST", "/mcp/bom-import/pair"))
        self.assertNotIn("Authorization", headers)
        secret, fresh = buddy.device_key(CODE)
        self.assertFalse(fresh)
        digest = hashlib.sha256(("bom_import:" + secret).encode()).hexdigest()
        self.assertEqual(json.loads(body), {"invitation": CODE, "device_digest": digest})
        for client in (ping, reuse):
            method, path, body, headers = client.request.call_args.args
            self.assertEqual((method, path), ("POST", "/mcp/bom-import"))
            self.assertEqual(json.loads(body)["method"], "ping")
            self.assertEqual(headers["Authorization"], "Bearer " + secret)
        if os.name != "nt":
            self.assertEqual(next(self.home.rglob("*.key")).stat().st_mode & 0o777, 0o600)

    def test_concurrent_key_creation_is_atomic_and_other_invitation_has_its_own_key(self):
        with ThreadPoolExecutor(max_workers=5) as pool:
            keys = list(pool.map(buddy.device_key, [CODE] * 5))
        self.assertEqual(len({key for key, _ in keys}), 1)
        self.assertEqual(sum(fresh for _, fresh in keys), 1)
        self.assertNotEqual(buddy.device_key("b" * 64)[0], keys[0][0])
        self.assertEqual(len(list(self.home.rglob("*.key"))), 2)

    def test_lost_reply_after_pair_recovers_using_only_ping(self):
        first, resumed = self.replies(TimeoutError(CODE), PING)
        self.assertEqual(self.cli("check")[0], 1)
        self.assertEqual(self.cli("check")[0], 0)
        self.assertEqual(first.request.call_args.args[1], "/mcp/bom-import/pair")
        self.assertEqual(json.loads(resumed.request.call_args.args[2])["method"], "ping")

    def test_lost_request_can_redeem_same_key_but_invalid_or_revoked_key_fails_closed(self):
        first, _, retry, _, _, _, _ = self.replies(
            TimeoutError(CODE), (401, {}), PAIR, PING, (401, {}), (403, {"echo": CODE}), (401, {}))
        self.assertEqual(self.cli("check")[0], 1)
        self.assertEqual(self.cli("check")[0], 0)
        self.assertEqual(first.request.call_args.args[2], retry.request.call_args.args[2])
        self.assertEqual(self.cli("tools")[0], 1)

    def test_no_redirect_no_server_error_text_no_extra_tool(self):
        self.replies((307, {"echo": CODE, "Location": "https://example.invalid/"}))
        self.assertEqual(self.cli("check")[0], 1)
        self.network.assert_called_once()
        self.network.reset_mock()
        for args in (["call", "confirm_bom"], ["call", "request"], ["call", "save_bom_draft", CODE]):
            self.assertEqual(self.cli(*args)[0], 1)
        self.assertEqual(self.cli("call", "search_catalog", data=b"[]")[0], 1)
        self.invite.unlink()
        self.assertEqual(self.cli("check")[0], 1)
        self.invite.write_text(json.dumps({"version": 1, "invitation": CODE, "url": "https://example.invalid/"}))
        self.assertEqual(self.cli("check")[0], 1)
        self.network.assert_not_called()

    def test_list_filters_unknown_tools_call_uses_stdin_and_reports_business_failure(self):
        catalog = {"name": "search_catalog"}
        tool_list = {"tools": [catalog, {"name": "confirm_bom"}]}
        failure = {"structuredContent": {"error": "资料待核"}, "isError": True}
        *_, call = self.replies(PAIR, PING, {**PING, "result": tool_list}, PING, {**PING, "result": failure})
        self.assertEqual(json.loads(self.cli("tools")[1]), {"tools": [catalog]})
        args = {"text": "防松螺母"}
        code, out, err = self.cli("call", "search_catalog", data=json.dumps(args, ensure_ascii=False).encode())
        self.assertEqual((code, json.loads(out), err), (1, {"error": "资料待核"}, ""))
        self.assertEqual(json.loads(call.request.call_args.args[2])["params"],
                         {"name": "search_catalog", "arguments": args})

    def test_existing_client_forwards_server_tube_arguments_and_new_handle(self):
        args = {"extraction_id": "2" * 32, "sheet": "用料", "cell": "D8", "tube_dimensions": True}
        result = {"linked": True, "extraction_id": "3" * 32, "attributes": {"thickness": "1.8"}}
        _, _, call = self.replies(PAIR, PING, {**PING, "result": {"structuredContent": result, "isError": False}})
        code, out, err = self.cli("call", "create_material_entry", data=json.dumps(args).encode())
        self.assertEqual((code, json.loads(out), err), (0, result, ""))
        self.assertEqual(json.loads(call.request.call_args.args[2])["params"],
                         {"name": "create_material_entry", "arguments": args})

    def test_upload_uses_only_paired_token_and_preserves_scan_status(self):
        path = self.home / "模拟.xlsx"
        path.write_bytes(b"demo")
        receipt = {"workbook_id": "4" * 32, "size": 4, "sha256": hashlib.sha256(b"demo").hexdigest(),
                   "scan_status": "SKIPPED"}
        _, ping, client = self.replies(PAIR, PING, {**receipt, "scan_message": CODE})
        code, out, err = self.cli("upload", str(path))
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(json.loads(out), {**receipt, "scan_message": "未做病毒扫描"})
        client.putrequest.assert_called_once_with("POST", "/mcp/bom-import/upload")
        client.putheader.assert_any_call("Authorization", ping.request.call_args.args[3]["Authorization"])

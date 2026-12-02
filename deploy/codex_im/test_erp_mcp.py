import io
import json
import subprocess
import sys
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

import erp_mcp


class ERPReadTests(unittest.TestCase):
    def test_stdio_discovery_and_protocol_errors(self):
        def request(method, identifier, **params):
            return json.dumps({"jsonrpc": "2.0", "id": identifier, "method": method, "params": params})

        lines = [
            "{invalid",
            request("initialize", 1, protocolVersion="2025-06-18", capabilities={},
                    clientInfo={"name": "test", "version": "1"}),
            '{"jsonrpc":"2.0","method":"notifications/initialized"}',
            request("tools/list", 2), request("ping", 3),
            request("tools/call", 4, name="unknown"),
            request("unexpected", 5),
            request("tools/call", 6, name="erp_query", arguments={"resource": "employees"}),
        ]
        result = subprocess.run([sys.executable, "-I", "-B", str(Path(erp_mcp.__file__))],
                                input="\n".join(lines) + "\n", capture_output=True,
                                encoding="utf-8", timeout=5, check=True)
        replies = [json.loads(line) for line in result.stdout.splitlines()]
        self.assertEqual([r["id"] for r in replies], [None, 1, 2, 3, 4, 5, 6])
        self.assertEqual(replies[0]["error"]["code"], -32700)
        self.assertEqual(replies[1]["result"]["protocolVersion"], "2025-06-18")
        self.assertEqual({t["name"] for t in replies[2]["result"]["tools"]}, {"erp_query", "erp_schema"})
        self.assertEqual(replies[3]["result"], {})
        self.assertEqual([r["error"]["code"] for r in replies[4:6]], [-32602, -32601])
        self.assertTrue(replies[6]["result"]["isError"])

    def test_allowed_paths_and_literal_search(self):
        identifier = str(uuid4())
        for resource in ("tasks", "boms", "materials", "raw-materials", "products", "product-records"):
            self.assertEqual(erp_mcp.query_path({"resource": resource, "id": identifier}),
                             f"/{resource}/{identifier}")
        keyword = "零件 + &?/%"
        path = erp_mcp.query_path({"resource": "boms", "id": identifier, "related": "lines",
                                   "q": keyword, "page": 2, "page_size": 1})
        self.assertEqual(urlsplit(path).path, f"/boms/{identifier}/lines")
        self.assertEqual(parse_qs(urlsplit(path).query), {"q": [keyword], "page": ["2"], "page_size": ["1"]})

    def test_invalid_paths_never_reach_socket(self):
        identifier = str(uuid4())
        invalid = [
            {"resource": "../foo"}, {"resource": ["tasks"]}, {"sql": "select 1"},
            {"resource": "tasks", "id": "/schema"}, {"resource": "tasks", "id": None},
            {"resource": "tasks", "id": identifier, "q": "x"},
            {"resource": "tasks", "related": "boms"},
            {"resource": "tasks", "id": identifier, "related": "units"},
            {"resource": "tasks", "id": identifier, "related": "deliveries", "q": "x"},
            {"resource": "materials", "page_size": True}, {"resource": "materials", "page_size": 101},
            {"resource": "materials", "page": 0}, {"resource": "materials", "q": "x" * 161},
            {"resource": "products", "q": "\ud800"}, {"resource": "products", "q": "\0"},
        ]
        with patch.object(erp_mcp, "read_erp") as service:
            for args in invalid:
                with self.subTest(args=args):
                    self.assertTrue(erp_mcp.call_tool("erp_query", args)["isError"])
            self.assertTrue(erp_mcp.call_tool("erp_schema", {"url": "file:///example"})["isError"])
            service.assert_not_called()

    def test_fixed_socket_http_request_and_unavailable_service(self):
        # Exercise Python's real HTTP request/response parser with an in-memory socket peer.
        payload = b'{"data":[],"page":1,"page_size":1,"has_more":false}'
        response = b"HTTP/1.1 200 OK\r\nContent-Length: %d\r\n\r\n" % len(payload) + payload
        keyword = f"ERP-MCP-CHECK-{uuid4()}"
        peer = MagicMock()
        peer.makefile.return_value = io.BytesIO(response)
        # The deployment target is Linux. Some Windows Python builds omit AF_UNIX.
        family = getattr(erp_mcp.socket, "AF_UNIX", 1)
        with patch.object(erp_mcp.socket, "AF_UNIX", family, create=True), \
                patch.object(erp_mcp.socket, "socket", return_value=peer) as factory:
            result = erp_mcp.call_tool("erp_query", {"resource": "tasks", "q": keyword, "page_size": 1})
            factory.assert_called_once_with(erp_mcp.socket.AF_UNIX, erp_mcp.socket.SOCK_STREAM)
            peer.connect.assert_called_once_with("/run/erp-read/query.sock")
            self.assertIn(f"GET /tasks?q={keyword}&page_size=1 HTTP/1.1".encode(), peer.sendall.call_args.args[0])
            self.assertEqual(json.loads(result["content"][0]["text"]), json.loads(payload))
        with patch.object(erp_mcp.socket, "AF_UNIX", family, create=True), \
                patch.object(erp_mcp.socket, "socket", side_effect=OSError("local detail")):
            failure = erp_mcp.call_tool("erp_schema", {})
            self.assertTrue(failure["isError"])
            self.assertNotIn("local detail", failure["content"][0]["text"])


if __name__ == "__main__":
    unittest.main()

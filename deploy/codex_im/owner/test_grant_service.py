import hashlib
import hmac
import http.client
import json
from http.server import ThreadingHTTPServer
import socket
import socketserver
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import Mock, patch

import grant_service as grant


OWNER = {"id": 7, "username": "erp-owner", "employee": {"id": "employee-7", "status": "ACTIVE"},
         "is_superuser": True, "waiting_for_role": False}
BINDING = {"employee_id": "employee-7", "username": "erp-owner", "role_status": "active", "user_id": "MigrAtioNtestidentity8f2194d1"}


class IdentityTests(unittest.TestCase):
    def resolve(self, user=OWNER, binding=BINDING, switch=None, duplicate=False):
        me = {"authenticated": True, "user": user}
        if switch is not None:
            me["account_switch"] = switch
        rows = [binding, binding] if duplicate else [binding]
        self.erp = Mock(side_effect=[me, {"data": rows, "count": len(rows)}])
        with patch.object(grant, "erp_get", self.erp):
            return grant.browser_identity("sessionid=test_session")

    def test_exact_erp_identity_and_fixed_paths(self):
        authenticated, owner = self.resolve(switch={"active": False, "can_return": False, "identity_version": "v1"})
        self.assertTrue(authenticated)
        self.assertEqual(owner, {"user_id": 7, "employee_id": "employee-7", "username": "erp-owner"})
        self.assertEqual([args.args[0] for args in self.erp.call_args_list], [grant.ME, grant.BINDINGS])
        self.assertEqual(self.erp.call_args_list[-1].args[-1], "v1")

    def test_one_user_and_employee_must_match_exactly(self):
        cases = (
            {"user": {**OWNER, "is_superuser": False}},
            {"user": {**OWNER, "employee": {**OWNER["employee"], "status": "INACTIVE"}}},
            {"user": {**OWNER, "waiting_for_role": True}},
            {"switch": {"active": True, "can_return": True, "identity_version": "v1"}},
            {"binding": {**BINDING, "user_id": "migrationtestidentity8f2194d1"}},
            {"binding": {**BINDING, "employee_id": "other"}},
            {"binding": {**BINDING, "username": "other"}},
            {"binding": {**BINDING, "role_status": "inactive"}},
            {"duplicate": True},
        )
        for case in cases:
            with self.subTest(case=case):
                self.assertEqual(self.resolve(**case), (True, None))

    def test_no_session_is_anonymous(self):
        with patch.object(grant, "erp_get") as erp:
            self.assertEqual(grant.browser_identity(""), (False, None))
        erp.assert_not_called()

    def test_redirect_never_gets_credentials(self):
        with patch.object(http.client, "HTTPSConnection") as factory:
            connection = factory.return_value
            connection.getresponse.return_value.status = 302
            with self.assertRaises(grant.Failure) as denied:
                grant.erp_get(grant.ME, "sessionid=opaque")
            self.assertEqual(denied.exception.code, "erp_unavailable")
            factory.assert_called_once_with(grant.ERP_HOST, timeout=6)
            connection.request.assert_called_once_with("GET", grant.ME, headers={
                "Accept": "application/json", "Cookie": "sessionid=opaque"})
            self.assertRaises(ValueError, grant.erp_get, "/admin/", "sessionid=opaque")


class GrantsTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "state.json"
        self.clock = Mock(return_value=10000)
        self.source = Mock(return_value={"files": []})
        self.snapshot = self.path.with_name("identity.json")
        key = bytes(range(32))
        self.service = grant.Grants(self.path, key, "test-bot", clock=self.clock, source=self.source,
                                    identity_path=self.snapshot)
        digest = hmac.new(key, b"wecom-owner-dm-v1\ntest-bot\nMigrAtioNtestidentity8f2194d1", hashlib.sha256).hexdigest()
        self.dm = {"session_key": f"wecom:owner-dm-v1-{digest}:MigrAtioNtestidentity8f2194d1", "project": "haiqu-wecom"}
        self.identity = {"user_id": 7, "employee_id": "employee-7", "username": "erp-owner"}
        self.live = {**self.identity, "wecom_user_id": "MigrAtioNtestidentity8f2194d1", "checked_at": 10000, "active": True}
        self.snapshot.write_text(json.dumps(self.live))

    def begin(self):
        result = self.service.private({**self.dm, "action": "begin"})
        self.assertTrue(result["url"].startswith(grant.ORIGIN + grant.BASE + "#"))
        return result["url"].split("#")[1]

    def test_one_time_and_persistence(self):
        challenge = self.begin()
        self.assertNotIn(challenge, self.path.read_text())
        self.assertNotIn(self.dm["session_key"], self.path.read_text())
        self.service.authorize(self.identity, challenge)
        self.assertTrue(self.service.private({**self.dm, "action": "status"})["authorized"])
        self.assertIsNone(self.service.status(self.identity)["expires_at"])
        self.assertRaises(grant.Failure, self.service.authorize, self.identity, challenge)
        self.assertTrue(grant.Grants(self.path, bytes(range(32)), "test-bot").status(self.identity)["authorized"])
        self.assertFalse(grant.Grants(self.path, bytes(range(32)), "different-bot").status(self.identity)["authorized"])

    def test_expiry_replacement_and_revoke(self):
        first, second = self.begin(), self.begin()
        self.assertRaises(grant.Failure, self.service.authorize, self.identity, first)
        self.clock.return_value += 600
        self.snapshot.write_text(json.dumps({**self.live, "checked_at": self.clock.return_value}))
        self.assertRaises(grant.Failure, self.service.authorize, self.identity, second)
        self.service.authorize(self.identity, self.begin())
        self.assertEqual(self.service.private({**self.dm, "action": "source_read", "arguments": {"path": "README.md"}}),
                         {"files": []})
        pending = self.begin()
        self.service.revoke(self.identity)
        self.assertRaises(grant.Failure, self.service.authorize, self.identity, pending)
        self.assertRaises(grant.Failure, self.service.private, {**self.dm, "action": "source_read", "arguments": {}})
        self.assertEqual(self.source.call_count, 1)

    def test_other_bound_account_cannot_renew_or_revoke(self):
        self.service.authorize(self.identity, self.begin())
        other = {**self.identity, "user_id": 8}
        self.assertFalse(self.service.status(other)["authorized"])
        self.assertRaises(grant.Failure, self.service.authorize, other, self.begin())
        self.assertRaises(grant.Failure, self.service.revoke, other)
        self.assertTrue(self.service.status(self.identity)["authorized"])

    def test_missing_stale_inactive_and_reassigned_identities_block_runtime(self):
        self.service.authorize(self.identity, self.begin())
        for state, diff in (("stale", {"checked_at": 9880}), ("stale", {"checked_at": 10001}),
                            ("inactive", {"active": False}), ("mismatch", {"employee_id": "other"}),
                            ("mismatch", {"username": "other"}), ("mismatch", {"user_id": True}),
                            ("mismatch", {"wecom_user_id": "someone"}), ("unavailable", None)):
            if diff is None:
                self.snapshot.unlink()
            else:
                self.snapshot.write_text(json.dumps({**self.live, **diff}))
            with self.subTest(diff=diff):
                status = self.service.private({**self.dm, "action": "status"})
                self.assertTrue(status["bound"])
                self.assertFalse(status["authorized"])
                self.assertEqual(status["identity_check"], state)
                self.assertTrue(self.service.status(self.identity)["authorized"])
                self.assertRaises(grant.Failure, self.service.private,
                                  {**self.dm, "action": "source_read", "arguments": {}})
        self.source.assert_not_called()

    def test_group_other_project_and_unsigned_requests_denied(self):
        for override in ({"project": "elsewhere"}, {"session_key": "wecom:room:MigrAtioNtestidentity8f2194d1"},
                         {"session_key": self.dm["session_key"] + " "}, {"session_key": 1}):
            for action in ("begin", "status", "source_search", "source_read"):
                with self.subTest(override=override, action=action):
                    self.assertRaises(grant.Failure, self.service.private, {**self.dm, **override, "action": action})
        self.assertRaises(grant.Failure, self.service.private, {**self.dm, "action": "source_search", "arguments": {}})
        self.source.assert_not_called()
        self.assertFalse(self.path.exists())

    def test_concurrent_challenge_only_consumed_once(self):
        challenge = self.begin()
        def confirm(_):
            try:
                self.service.authorize(self.identity, challenge)
                return True
            except grant.Failure:
                return False
        with ThreadPoolExecutor(2) as workers:
            self.assertEqual(sorted(workers.map(confirm, (1, 2))), [False, True])
        self.assertTrue(self.service.status(self.identity)["authorized"])


class HttpTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.dir = Path(directory.name)
        self.grants = grant.Grants(self.dir / "state.json", bytes(range(32)), "test")
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), grant.RequestHandler)
        self.serve(self.server, False)
        self.csrf = "c" * 32
        self.headers = {"Content-Type": "application/json", "Origin": grant.ORIGIN, "X-CSRFToken": self.csrf,
                        "Cookie": "sessionid=opaque; csrftoken=" + self.csrf + "; unrelated=private"}
        self.dm = {"session_key": self.grants.session.decode(), "project": "haiqu-wecom"}

    def serve(self, server, private):
        server.grants, server.private = self.grants, private
        worker = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": .02}, daemon=True)
        worker.start()
        self.addCleanup(server.server_close)
        self.addCleanup(worker.join)
        self.addCleanup(server.shutdown)

    def request(self, method, path, data=None, headers=None, connection=None):
        connection = connection or http.client.HTTPConnection(*self.server.server_address, timeout=3)
        try:
            body = None if data is None else json.dumps(data)
            connection.request(method, path, body=body, headers=headers or {})
            response = connection.getresponse()
            raw = response.read()
            return response.status, response.headers, (json.loads(raw) if response.headers.get_content_type()
                                                       == "application/json" else raw.decode())
        finally:
            connection.close()

    def test_public_private_separation_and_csrf(self):
        status, _, body = self.request("POST", "/private", {**self.dm, "action": "begin"}, self.headers)
        self.assertEqual((status, body), (404, {"error": "not_found"}))
        status, _, body = self.request("GET", grant.BASE + "api/state")
        self.assertEqual(status, 200)
        self.assertFalse(body["authenticated"])
        challenge = self.grants.private({**self.dm, "action": "begin"})["url"].split("#")[1]
        target = grant.BASE + "api/authorize"
        for change, expected in (({"Origin": "https://outside.example"}, 403), ({"X-CSRFToken": "fake"}, 403),
                                 ({"Content-Type": "text/plain"}, 415)):
            with self.subTest(change=change), patch.object(grant, "erp_get") as upstream:
                self.assertEqual(self.request("POST", target, {"challenge": challenge}, {**self.headers, **change})[0],
                                 expected)
                upstream.assert_not_called()
        def upstream(path, cookie, version=""):
            self.assertNotIn("unrelated", cookie)
            self.assertIn("sessionid=opaque", cookie)
            return ({"authenticated": True, "user": OWNER} if path == grant.ME else {"data": [BINDING], "count": 1})
        with patch.object(grant, "erp_get", side_effect=upstream):
            status, headers, body = self.request("POST", target, {"challenge": challenge}, self.headers)
            self.assertEqual(status, 200)
            self.assertTrue(body["authorized"])
            self.assertIsNone(headers.get("Set-Cookie"))
            self.assertNotIn("opaque", self.grants.path.read_text())
            self.assertEqual(self.request("POST", target, {"challenge": challenge}, self.headers)[0], 409)
            self.assertFalse(self.request("POST", grant.BASE + "api/revoke", {}, self.headers)[2]["authorized"])

    @unittest.skipUnless(hasattr(socketserver, "ThreadingUnixStreamServer"), "Requires Linux Unix stream server")
    def test_real_unix_socket_and_public_page(self):
        socket_path = str(self.dir / "owner.sock")
        server = socketserver.ThreadingUnixStreamServer(socket_path, grant.RequestHandler)
        self.serve(server, True)
        for route, data, expected in (("/private", {**self.dm, "action": "begin"}, 200),
                                      ("/private", {**self.dm, "session_key": "wecom:group:x", "action": "begin"}, 403),
                                      (grant.BASE + "api/state", {}, 404)):
            connection = http.client.HTTPConnection("localhost")
            connection.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            connection.sock.connect(socket_path)
            result = self.request("POST", route, data, {"Content-Type": "application/json"}, connection)
            self.assertEqual(result[0], expected)
        status, headers, html = self.request("GET", grant.BASE)
        self.assertEqual(status, 200)
        self.assertIn("<script>", html)
        self.assertIn("script-src 'sha256-", headers["Content-Security-Policy"])
        self.assertEqual(headers["Referrer-Policy"], "no-referrer")


if __name__ == "__main__":
    unittest.main()

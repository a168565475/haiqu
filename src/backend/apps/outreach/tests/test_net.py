import http.server
import os
import socket
import threading
import urllib.request
from unittest.mock import patch

from django.test import SimpleTestCase

from apps.mailer import changyou
from apps.outreach import finders, xfindly
from apps.outreach.providers import web


class ProxyRuleTests(SimpleTestCase):
    """获客代理只给 OpenAI、Hunter、Snov：容器里设了 HTTP(S)_PROXY 时，畅邮、XFindly、读官网照样直连。"""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(200)
                self.send_header("Content-Type", "text/plain")
                self.end_headers()
                self.wfile.write(b"direct")

            def log_message(self, *args):
                pass

        cls.server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.url = f"http://127.0.0.1:{cls.server.server_address[1]}/"
        dead = socket.socket()
        dead.bind(("127.0.0.1", 0))
        cls.proxy = f"http://127.0.0.1:{dead.getsockname()[1]}"  # 没人监听：走代理就连不上
        dead.close()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        super().tearDownClass()

    def proxy_env(self):
        names = ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy")
        return patch.dict(os.environ, {**{name: self.proxy for name in names}, "NO_PROXY": "", "no_proxy": ""})

    def test_other_requests_ignore_the_proxy(self):
        with self.proxy_env():
            with changyou._urlopen(urllib.request.Request(self.url), 5) as response:
                self.assertEqual(response.read(), b"direct")
            status, _, body = xfindly.http_request("GET", self.url)
            self.assertEqual((status, body), (200, b"direct"))
            with web._opener().open(self.url, timeout=5) as response:
                self.assertEqual(response.read(), b"direct")

    def test_hunter_and_snov_still_use_the_proxy(self):
        # urllib 第一次 urlopen 时按当时的环境变量建 opener 并缓存，这里清掉缓存，按代理环境重建
        with self.proxy_env(), patch("urllib.request._opener", None):
            with self.assertRaises(finders.FinderError):
                finders.http_json("GET", self.url)

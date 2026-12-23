import json
import logging
from unittest.mock import patch

from django.db import OperationalError, connection, transaction
from django.http import HttpResponse
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import path
from rest_framework.permissions import AllowAny
from rest_framework.views import APIView


SECRET = "客户机密内容"


class OpenView(APIView):
    authentication_classes, permission_classes = (), (AllowAny,)


class BrokenRule(OpenView):
    def get(self, request, pk):
        with transaction.atomic(), connection.cursor() as cursor:
            cursor.execute("CREATE TEMP TABLE log_probe (name text CONSTRAINT log_probe_rule CHECK (name = '')) ON COMMIT DROP")
            cursor.execute("INSERT INTO log_probe VALUES (%s)", [SECRET])


class TooSlow(OpenView):
    def get(self, request):
        with transaction.atomic(), connection.cursor() as cursor:
            cursor.execute("SET LOCAL statement_timeout = '50ms'")
            cursor.execute("SELECT pg_sleep(5)")


class Locked(OpenView):
    def get(self, request):
        cause = type("LockNotAvailable", (Exception,), {"sqlstate": "55P03"})()
        raise OperationalError(SECRET) from cause


class Normal(OpenView):
    def get(self, request, pk):
        with connection.cursor() as cursor:
            cursor.execute("SELECT %s", [SECRET])
        return HttpResponse("ok")


def crash(request):
    raise ValueError(SECRET)


urlpatterns = [
    path("api/v1/rule/<int:pk>/", BrokenRule.as_view()), path("api/v1/slow/", TooSlow.as_view()),
    path("api/v1/locked/", Locked.as_view()), path("api/v1/normal/<int:pk>/", Normal.as_view()),
    path("api/v1/crash/", crash),
]


@override_settings(ROOT_URLCONF=__name__)
class RequestLogTests(TestCase):
    def setUp(self):
        self.client.raise_request_exception = False

    def entry(self, url):
        with self.assertLogs("erp.requests", "WARNING") as logs:
            response = self.client.get(url)
        self.assertEqual(len(logs.output), 1)
        text = logs.records[0].getMessage()
        self.assertNotIn(SECRET, text)
        self.assertNotIn("\n", text)
        return response, json.loads(text)

    def test_failed_save_says_which_rule_and_which_line_without_the_content(self):
        response, entry = self.entry("/api/v1/rule/7/")
        self.assertEqual(response.status_code, 500)
        self.assertEqual((entry["kind"], entry["status"], entry["method"]), ("error", 500, "GET"))
        self.assertEqual((entry["route"], entry["pk"]), ("api/v1/rule/<int:pk>/", "7"))
        self.assertEqual((entry["error"], entry["constraint"]), ("IntegrityError", "log_probe_rule"))
        self.assertRegex(entry["at"][-1], r"^apps/core/tests/test_request_log\.py:\d+ get$")
        self.assertEqual(entry["request_id"], response["X-Request-ID"])

    def test_plain_crash_is_recorded(self):
        response, entry = self.entry("/api/v1/crash/")
        self.assertEqual((response.status_code, entry["error"]), (500, "ValueError"))
        self.assertRegex(entry["at"][-1], r"test_request_log\.py:\d+ crash$")

    def test_query_over_the_limit_gets_a_clear_message(self):
        response, entry = self.entry("/api/v1/slow/")
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json()["error"]["code"], "DATABASE_BUSY")
        self.assertIn("处理时间过长", response.json()["error"]["message"])
        self.assertEqual((entry["error"], entry["sqlstate"]), ("OperationalError", "57014"))

    def test_waiting_too_long_for_someone_else_gets_a_clear_message(self):
        response, entry = self.entry("/api/v1/locked/")
        self.assertEqual(response.status_code, 503)
        self.assertIn("正被其他操作占用", response.json()["error"]["message"])
        self.assertEqual(entry["sqlstate"], "55P03")

    def test_slow_request_shows_database_share_and_slowest_statement(self):
        with patch("apps.core.request_log.SLOW_SECONDS", 0):
            response, entry = self.entry("/api/v1/normal/7/")
        self.assertEqual((response.status_code, entry["kind"], entry["queries"]), (200, "slow", 1))
        self.assertEqual(entry["slowest_sql"], "SELECT %s")
        self.assertGreaterEqual(entry["ms"], entry["db_ms"])
        self.assertNotIn("error", entry)

    def test_normal_request_writes_nothing(self):
        with self.assertNoLogs("erp.requests"):
            self.assertEqual(self.client.get("/api/v1/normal/7/").status_code, 200)

    def test_missing_page_writes_nothing(self):
        with self.assertNoLogs("erp.requests"):
            self.assertEqual(self.client.get("/api/v1/nothing-here/").status_code, 404)


class RequestLogSetupTests(SimpleTestCase):
    def test_records_reach_the_container_log(self):
        handlers = logging.getLogger("erp.requests").handlers
        self.assertEqual([type(item) for item in handlers], [logging.StreamHandler])
        self.assertEqual(handlers[0].filters, [])

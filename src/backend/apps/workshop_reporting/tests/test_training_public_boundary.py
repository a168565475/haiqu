from unittest.mock import patch

from django.core.exceptions import DisallowedHost
from django.core.management.base import CommandError
from django.test import RequestFactory, SimpleTestCase, override_settings

from apps.workshop_reporting.training_database import private_connection
from apps.workshop_reporting.training_gateway import serve
from apps.workshop_reporting.training_launch import training_available_on_host


class PublicTrainingBoundaryTests(SimpleTestCase):
    @patch.dict("os.environ", {"HQ_TRAINING_PUBLIC_ORIGIN": "https://training.erp.cnhitree.com"})
    @override_settings(DEBUG=False, ALLOWED_HOSTS=["erp.cnhitree.com", "localhost"])
    def test_live_launch_uses_only_the_https_erp_host(self):
        factory = RequestFactory()
        self.assertTrue(training_available_on_host(factory.get("/", secure=True, HTTP_HOST="erp.cnhitree.com")))
        self.assertFalse(training_available_on_host(factory.get("/", HTTP_HOST="erp.cnhitree.com")))
        self.assertFalse(training_available_on_host(factory.get("/", secure=True, HTTP_HOST="localhost")))
        with self.assertRaises(DisallowedHost):
            training_available_on_host(factory.get("/", secure=True, HTTP_HOST="other.example"))

    @patch.dict("os.environ", {"HQ_TRAINING_PUBLIC_ORIGIN": "https://training.erp.cnhitree.com",
                              "HQ_TRAINING_POSTGRES_USER": "practice", "HQ_TRAINING_POSTGRES_PASSWORD": ""})
    @patch("apps.workshop_reporting.training_database.psycopg.connect")
    def test_no_fallback_to_the_business_database(self, connect):
        with self.assertRaises(CommandError):
            private_connection("postgres")
        connect.assert_not_called()

    @patch.dict("os.environ", {"HQ_TRAINING_PUBLIC_ORIGIN": "https://training.erp.cnhitree.com",
                              "HQ_TRAINING_PORT": "18771"})
    def test_proxy_accepts_the_practice_domain_and_tls_only(self):
        for host, proto, wanted in [
            ("erp.cnhitree.com", "https", "400 Bad Request"),
            ("training.erp.cnhitree.com", "http", "400 Bad Request"),
            ("training.erp.cnhitree.com", "https", "200 OK"),
        ]:
            with self.subTest(host=host, proto=proto):
                start = []
                response = serve({
                    "HTTP_HOST": host, "PATH_INFO": "/__training__/enter",
                    "REQUEST_METHOD": "GET", "HTTP_X_FORWARDED_PROTO": proto,
                }, lambda status, headers: start.extend((status, dict(headers))))
                self.assertEqual(start[0], wanted)
                if wanted == "200 OK":
                    self.assertIn("frame-ancestors https://erp.cnhitree.com", start[1]["Content-Security-Policy"])
                    self.assertTrue(response[0])

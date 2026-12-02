import hashlib
from types import SimpleNamespace
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from cryptography.fernet import Fernet
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.core.cache import caches
from django.test import SimpleTestCase, TestCase, override_settings
from rest_framework.test import APIClient

from apps.organizations.models import Employee
from apps.wecom.attendance_location import LocationPageSerializer
from apps.wecom.client import WeComClient, WeComError
from apps.wecom.credentials import encrypt_secret
from apps.wecom.models import WeComBinding, WeComConfig


@override_settings(CACHES={"wecom": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache",
                                     "LOCATION": "wecom-attendance-location-tests"}})
class AttendanceLocationTests(SimpleTestCase):
    origin = "https://erp.example.test"
    page = origin + "/m/attendance/punch"

    def test_signs_only_configured_punch_page_and_preserves_query(self):
        for url in (self.origin + "/", "https://other.test/m/attendance/punch",
                    self.page + "#section", self.page + "/../admin", self.page + "?q=x\ny"):
            with self.subTest(url=url):
                serializer = LocationPageSerializer(data={"url": url}, context={"erp_origin": self.origin})
                self.assertFalse(serializer.is_valid())
        url = self.page + "?b=%2F&a=1"
        serializer = LocationPageSerializer(data={"url": url}, context={"erp_origin": self.origin})
        self.assertTrue(serializer.is_valid(), serializer.errors)
        self.assertEqual(serializer.validated_data["url"], url)

    def test_signs_exact_url_using_cached_enterprise_ticket(self):
        caches["wecom"].clear()
        self.addCleanup(caches["wecom"].clear)
        client = WeComClient(SimpleNamespace(corp_id="testcorp", agent_id="123", secret_ciphertext="test-cipher"))
        with patch.object(client, "_authenticated_get", return_value={
            "errcode": 0, "ticket": "test-ticket", "expires_in": 7200,
        }) as fetch:
            for url in (self.page, self.page + "?a=%2F&b=1"):
                signed = client.location_signature(url)
                self.assertEqual(set(signed), {"corpId", "agentId", "timestamp", "nonceStr", "signature"})
                self.assertEqual((signed["corpId"], signed["agentId"]), ("testcorp", "123"))
                content = f"jsapi_ticket=test-ticket&noncestr={signed['nonceStr']}&timestamp={signed['timestamp']}&url={url}"
                self.assertEqual(signed["signature"], hashlib.sha1(content.encode()).hexdigest())
            fetch.assert_called_once_with("get_jsapi_ticket", {})

    def test_trusted_domain_rejection_is_actionable_and_hides_provider_data(self):
        client = WeComClient(SimpleNamespace(corp_id="untrusted", agent_id="123", secret_ciphertext="test-cipher"))
        with patch.object(client, "_authenticated_get", return_value={"errcode": 50001, "errmsg": "private-token"}):
            with self.assertRaises(WeComError) as error:
                client.location_signature(self.page)
        self.assertIn("可信域名", error.exception.message)
        self.assertNotIn("private-token", error.exception.message)


@override_settings(WECOM_FERNET_KEYS=[Fernet.generate_key().decode()], CACHES={
    "default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"},
    "wecom": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache", "LOCATION": "wecom-location-api-tests"},
})
class AttendanceLocationApiTests(TestCase):
    def authorize(self, client, config, member_id, *, desktop=False):
        next_path = "/m/attendance/punch"
        if desktop:
            init = client.post("/api/auth/wecom/qr/", {"next": next_path}, format="json")
            self.assertEqual(init.status_code, 200)
            state = init.data["state"]
        else:
            init = client.get("/api/auth/wecom/start/", {"next": next_path})
            self.assertEqual(urlsplit(init.url).hostname, "open.weixin.qq.com")
            state = parse_qs(urlsplit(init.url).query)["state"][0]
        with patch.object(WeComClient, "get_identity", return_value={"userid": member_id, "corpid": config.corp_id}), \
             patch.object(WeComClient, "get_member", return_value={"userid": member_id, "name": "定位测试", "status": 1}):
            return client.get("/api/auth/wecom/callback/", {"state": state, "code": "test-only-code"})

    def test_signing_requires_active_bound_employee_and_own_erp_page(self):
        client = APIClient()
        endpoint = "/api/v1/wecom/attendance-location-signature/"
        config = WeComConfig.objects.create(enabled=True, secret_ciphertext=encrypt_secret("test-token"))
        data = {"url": config.erp_origin + "/m/attendance/punch"}
        user = get_user_model().objects.create_user("location-member")
        employee = Employee.objects.create(user=user, employee_code="LOCATION_TEST", display_name="定位测试")
        user.user_permissions.add(Permission.objects.get(content_type__app_label="reference_data", codename="view_country"))
        self.assertEqual(client.post(endpoint, data, format="json").status_code, 401)
        client.force_login(user)
        with patch.object(WeComClient, "_authenticated_get", return_value={
            "errcode": 0, "ticket": "test-api-ticket", "expires_in": 7200,
        }) as fetch:
            self.assertEqual(client.post(endpoint, data, format="json").status_code, 403)
            WeComBinding.objects.create(corp_id=config.corp_id, user_id="member", member_name="定位测试",
                                        source="MANUAL", employee=employee)
            denied = client.post(endpoint, data, format="json")
            self.assertEqual(denied.data["error"]["code"], "PUNCH_WECOM_AUTH_REQUIRED")
            wrong_member = self.authorize(client, config, "other-member")
            self.assertIn("reason=IDENTITY_MISMATCH", wrong_member.url)
            self.assertNotIn("wecom_punch_identity", client.session)
            verified = self.authorize(client, config, "member")
            self.assertEqual(verified.url, "/m/attendance/punch")
            self.assertEqual(client.session["wecom_punch_identity"], {
                "corp_id": config.corp_id, "user_id": "member", "employee_id": str(employee.pk),
            })
            wrong_page = client.post(endpoint, {"url": config.erp_origin + "/other"}, format="json")
            self.assertEqual(wrong_page.status_code, 400)
            fetch.assert_not_called()
            response = client.post(endpoint, data, format="json")
            self.assertEqual(response.status_code, 200, response.data)
            self.assertEqual(response.data["data"]["corpId"], config.corp_id)
            self.assertNotIn("test-api-ticket", response.content.decode())
            self.assertIn("no-store", response["Cache-Control"])
            self.assertEqual(self.authorize(client, config, "member", desktop=True).url, "/m/attendance/punch")
            self.assertNotIn("wecom_punch_identity", client.session)

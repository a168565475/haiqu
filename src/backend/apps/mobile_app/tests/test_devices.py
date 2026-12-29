import io
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.contrib.sessions.models import Session
from django.db import connection
from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APIClient, APITestCase

from apps.access_control.deletion_services import reference_name
from apps.core.local_sync import export
from apps.mobile_app.models import AppDevice
from apps.organizations.models import Employee


URL = "/api/v1/app/devices/"
BODY = {"device_id": "d-1", "platform": "ANDROID", "model": "测试机型", "app_version": "1.0.0", "push_token": ""}


@override_settings(MOBILE_APP_ENABLED=True)
class AppDeviceTests(APITestCase):
    def setUp(self):
        self.employee = self.make_employee("app-device-test", "APP-DEVICE")
        self.client = APIClient(enforce_csrf_checks=True)
        self.client.force_login(self.employee.user)

    def make_employee(self, username, code):
        user = get_user_model().objects.create_user(username=username)
        return Employee.objects.create(user=user, employee_code=code, display_name="测试员工")

    def csrf_token(self):
        self.client.get("/api/auth/me/")
        return self.client.cookies["csrftoken"].value

    def post(self, **changes):
        response = self.client.post(URL, {**BODY, **changes}, format="json", HTTP_X_CSRFTOKEN=self.csrf_token())
        self.assertEqual(response.status_code, 200, response.data)
        return response.data["data"]

    def delete(self, device_id):
        return self.client.delete(f"{URL}{device_id}/", HTTP_X_CSRFTOKEN=self.csrf_token())

    def expire_date(self):
        return Session.objects.get(session_key=self.client.session.session_key).expire_date

    def test_register_extends_this_session_to_90_days(self):
        data = self.post(device_id="d-1")
        expected = timezone.now() + timedelta(days=90)
        self.assertAlmostEqual(self.expire_date(), expected, delta=timedelta(minutes=1))
        self.assertEqual(data["device_id"], "d-1")
        self.assertAlmostEqual(data["session_expires_at"], expected, delta=timedelta(minutes=1))
        self.assertEqual(self.client.cookies["sessionid"]["max-age"], 90 * 24 * 3600)

    def test_register_records_the_device_and_its_session(self):
        self.post(device_id="d-1", push_token="push-1")
        device = AppDevice.objects.get()
        self.assertEqual(
            (device.employee, device.device_id, device.platform, device.model, device.app_version, device.push_token),
            (self.employee, "d-1", "ANDROID", "测试机型", "1.0.0", "push-1"))
        self.assertEqual(device.session_key, self.client.session.session_key)
        self.assertAlmostEqual(device.last_seen_at, timezone.now(), delta=timedelta(minutes=1))

    def test_same_device_twice_is_one_row_and_moves_expiry_forward(self):
        self.post(device_id="d-1", app_version="1.0.0")
        Session.objects.filter(session_key=self.client.session.session_key).update(
            expire_date=timezone.now() + timedelta(days=30))
        self.post(device_id="d-1", app_version="1.1.0")
        self.assertEqual(AppDevice.objects.get().app_version, "1.1.0")
        self.assertGreater(self.expire_date(), timezone.now() + timedelta(days=89))

    def test_registering_again_brings_a_revoked_device_back(self):
        self.post(device_id="d-1")
        self.assertEqual(self.delete("d-1").status_code, 204)
        self.post(device_id="d-1")
        self.assertIsNone(AppDevice.objects.get().revoked_at)

    def test_web_session_without_device_stays_14_days(self):
        self.csrf_token()
        self.assertEqual(self.client.session.get_expiry_age(), 1209600)

    def test_revoke_only_own_device(self):
        self.post(device_id="d-1")
        other = AppDevice.objects.create(
            employee=self.make_employee("app-device-other", "APP-DEVICE-2"), device_id="d-2", platform="ANDROID",
            app_version="1.0.0", last_seen_at=timezone.now())
        self.assertEqual(self.delete("d-1").status_code, 204)
        self.assertIsNotNone(AppDevice.objects.get(device_id="d-1").revoked_at)
        self.assertEqual(self.delete("d-2").status_code, 404)
        other.refresh_from_db()
        self.assertIsNone(other.revoked_at)
        self.assertEqual(self.delete("no-such-device").status_code, 404)

    def test_unknown_platform_is_rejected(self):
        response = self.client.post(
            URL, {**BODY, "platform": "WEB"}, format="json", HTTP_X_CSRFTOKEN=self.csrf_token())
        self.assertEqual(response.status_code, 400)
        self.assertIn("platform", response.data["error"]["field_errors"])

    def test_post_needs_csrf(self):
        self.csrf_token()
        self.assertEqual(self.client.post(URL, BODY, format="json").status_code, 403)
        self.assertFalse(AppDevice.objects.exists())

    def test_https_write_without_origin_or_referer_is_rejected(self):
        # 正式站是 HTTPS：不带 Origin 和 Referer 的写请求 Django 会拒。本机是 HTTP 测不出来，这里钉住。
        token = self.csrf_token()
        bare = self.client.post(URL, BODY, format="json", secure=True, HTTP_X_CSRFTOKEN=token)
        self.assertEqual(bare.status_code, 403)
        ok = self.client.post(URL, BODY, format="json", secure=True, HTTP_X_CSRFTOKEN=token,
                              HTTP_ORIGIN="https://testserver")
        self.assertEqual(ok.status_code, 200, ok.data)

    def test_employee_deletion_names_the_device_in_chinese(self):
        # 删除员工时会说“已被……引用”，不能露出英文表名
        self.post(device_id="d-1")
        self.assertEqual(reference_name(self.employee), "手机 App 登记")

    def test_sessions_are_not_copied_to_the_local_database(self):
        # 本机“同步正式站数据”不带会话；这张表里也有会话号，整张不下载
        self.post(device_id="d-1")
        output = io.BytesIO()
        with connection.cursor() as cursor:
            export.export_data(cursor, output)
        self.assertFalse(self.client.session.session_key.encode() in output.getvalue())

    @override_settings(MOBILE_APP_ENABLED=False)
    def test_switched_off_is_404(self):
        token = self.csrf_token()
        self.assertEqual(self.client.post(URL, BODY, format="json", HTTP_X_CSRFTOKEN=token).status_code, 404)
        self.assertEqual(self.delete("d-1").status_code, 404)

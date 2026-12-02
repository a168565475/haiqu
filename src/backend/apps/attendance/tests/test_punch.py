from unittest.mock import patch

from cryptography.fernet import Fernet
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.core.cache import caches
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from apps.organizations.models import Employee
from apps.wecom.client import WeComError
from apps.wecom.credentials import encrypt_secret
from apps.wecom.models import WeComBinding, WeComConfig


@override_settings(WECOM_FERNET_KEYS=[Fernet.generate_key().decode()], CACHES={
    "default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"},
    "wecom": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache", "LOCATION": "punch-tests"},
})
class PersonalPunchTests(TestCase):
    url = "/api/v1/attendance/punch/"
    coords = {"latitude": 30.12, "longitude": 120.12}

    def setUp(self):
        user = get_user_model().objects.create_user("punch_employee")
        user.user_permissions.add(Permission.objects.get(content_type__app_label="inventory", codename="view_materialinbound"))
        self.employee = Employee.objects.create(user=user, employee_code="P01", display_name="员工")
        WeComConfig.objects.create(corp_id="test-corp", enabled=True, secret_ciphertext=encrypt_secret("private"))
        self.binding = WeComBinding.objects.create(corp_id="test-corp", user_id="Self", employee=self.employee, source="MANUAL")
        self.client = APIClient()
        self.client.force_login(user)
        session = self.client.session
        session["wecom_punch_identity"] = {"corp_id": "test-corp", "user_id": "Self", "employee_id": str(self.employee.pk)}
        session.save()
        caches["wecom"].clear()
        self.addCleanup(caches["wecom"].clear)
        self.upstream = self.enterContext(patch("apps.attendance.punch_services.AttendanceClient")).return_value
        self.locations = [{"name": "厂区", "detail": "测试地址", "radius_m": 100, **self.coords}]
        self.upstream.get_member_punch_rule.return_value = ("工厂", self.locations, "")
        self.upstream.get_records.return_value = []

    def state(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200, response.data)
        return response.data["data"]

    def post(self, etag, **coords):
        return self.client.post(self.url, coords or self.coords, format="json", HTTP_IF_MATCH=etag)

    def test_self_only_and_confirmed_write_once(self):
        state = self.state()
        self.assertEqual(state["locations"], self.locations)
        self.assertEqual(state["records"], [])
        self.assertEqual(self.upstream.get_records.call_args.args[-1], ["Self"])
        etag = state["etag"]
        self.assertEqual(self.post(etag, userid="Other", **self.coords).status_code, 400)
        self.assertEqual(self.post(etag, latitude=0, longitude=0).status_code, 400)
        self.assertEqual(self.post(etag, latitude=91, longitude=0).status_code, 400)
        self.assertEqual(self.post('"stale"').status_code, 412)
        self.upstream.add_punch_record.assert_not_called()
        result = self.post(etag)
        self.assertEqual(result.status_code, 200, result.data)
        self.assertEqual(result.data["data"]["location"], "厂区")
        record = self.upstream.add_punch_record.call_args.args[0]
        self.assertEqual(record["userid"], "Self")
        self.assertEqual(record["lat"], 30120000)
        self.assertEqual(record["lng"], 120120000)
        self.assertEqual(record["device_type"], 3)
        self.assertNotIn("checkin_type", record)
        self.assertTrue(self.state()["blocked_reason"])
        self.assertEqual(self.post(etag).status_code, 409)
        self.upstream.add_punch_record.assert_called_once()

    def test_rule_changes_block_and_missing_location_does_not_write(self):
        etag = self.state()["etag"]
        self.upstream.get_member_punch_rule.return_value = ("工厂", [], "没有可用的打卡地点")
        self.assertTrue(self.state()["blocked_reason"])
        self.assertIn(self.post(etag).status_code, (409, 412))
        self.assertEqual(self.client.post(self.url, {}, format="json").status_code, 400)
        self.upstream.add_punch_record.assert_not_called()

    def test_network_loss_after_sending_never_replays_the_same_state(self):
        etag = self.state()["etag"]
        self.upstream.add_punch_record.side_effect = WeComError("PUNCH_UNCERTAIN", "打卡结果待核实。")
        self.assertEqual(self.post(etag).status_code, 502)
        self.assertEqual(self.post(etag).status_code, 409)
        self.upstream.add_punch_record.assert_called_once()

    def test_explicit_shifts_survive_cache_loss_and_only_bound_test_employee_can_repeat(self):
        self.employee.display_name = "考勤样例员工甲"
        self.employee.save(update_fields=["display_name"])
        for shift in ("morning", "evening"):
            state = self.state()
            self.assertFalse(state["can_repeat"])
            result = self.post(state["etag"], shift=shift, **self.coords)
            self.assertEqual(result.status_code, 200, result.data)
            caches["wecom"].clear()
            replay = self.post(self.state()["etag"], shift=shift, **self.coords)
            self.assertEqual(replay.status_code, 409, replay.data)
        self.binding.user_id = "MigrAtioNtestidentity8f2194d1"
        self.binding.save(update_fields=["user_id"])
        session = self.client.session
        session["wecom_punch_identity"] = {**session["wecom_punch_identity"], "user_id": self.binding.user_id}
        session.save()
        state = self.state()
        self.assertTrue(state["can_repeat"])
        self.assertEqual(self.post(state["etag"], shift="evening", **self.coords).status_code, 200)

    def test_records_use_provider_types_and_refresh_state_after_acknowledgement(self):
        etag = self.state()["etag"]
        self.assertEqual(self.post(etag).status_code, 200)
        seconds = self.upstream.add_punch_record.call_args.args[0]["checkin_time"]
        self.upstream.get_records.return_value = [
            {"checkin_time": seconds, "checkin_type": "下班打卡", "exception_type": "时间异常", "location_title": "厂区"}]
        state = self.state()
        self.assertEqual(state["records"][0]["kind"], "下班打卡")
        self.assertEqual(state["records"][0]["exception"], "时间异常")
        self.assertNotEqual(state["etag"], etag)
        self.assertEqual(state["blocked_reason"], "")
        self.assertEqual(self.post(etag).status_code, 412)
        self.upstream.add_punch_record.assert_called_once()

    def test_auth_binding_and_csrf(self):
        other = APIClient(enforce_csrf_checks=True)
        self.assertIn(other.get(self.url).status_code, (401, 403))
        other.force_login(self.employee.user)
        response = other.get(self.url)
        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.data["error"]["code"], "PUNCH_WECOM_AUTH_REQUIRED")
        self.assertEqual(other.post(self.url, self.coords, format="json").status_code, 403)
        self.binding.delete()
        self.assertEqual(self.client.get(self.url).status_code, 403)
        self.upstream.get_member_punch_rule.assert_not_called()

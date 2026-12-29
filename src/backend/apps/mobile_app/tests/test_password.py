import json

from django.contrib.auth import get_user_model
from django.test import override_settings
from rest_framework.test import APIClient, APITestCase

from apps.audit.models import AuditLog
from apps.mobile_app.models import AppDevice
from apps.organizations.models import Employee


URL = "/api/v1/app/password/"
OLD, NEW = "OldAppPassword974!", "NewAppPassword975!"


@override_settings(MOBILE_APP_ENABLED=True)
class AppPasswordTests(APITestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(username="app-password-test", password=OLD)
        self.employee = Employee.objects.create(user=self.user, employee_code="APP-PASSWORD", display_name="测试员工")
        self.phone = self.signed_in()

    def signed_in(self, password=OLD):
        client = APIClient(enforce_csrf_checks=True)
        client.get("/api/auth/me/")
        response = client.post("/api/auth/login/", {"username": "app-password-test", "password": password},
                               format="json", HTTP_X_CSRFTOKEN=client.cookies["csrftoken"].value)
        self.assertEqual(response.status_code, 200, response.data)
        return client

    def write(self, url, body):
        return self.phone.post(url, body, format="json", HTTP_X_CSRFTOKEN=self.phone.cookies["csrftoken"].value)

    def change(self, current=OLD, new=NEW):
        return self.write(URL, {"current_password": current, "new_password": new})

    def errors(self, response):
        self.assertEqual(response.status_code, 400)
        return response.data["error"]["field_errors"]

    def test_change_keeps_this_session_and_ends_the_others(self):
        other = self.signed_in()
        self.assertEqual(self.change().status_code, 204)
        self.assertIs(self.phone.get("/api/auth/me/").data["authenticated"], True)
        self.assertIs(other.get("/api/auth/me/").data["authenticated"], False)
        self.signed_in(NEW)

    def test_registered_device_follows_the_new_session_and_keeps_90_days(self):
        # 改密码会换一个新的会话号，设备那一行要跟着换，不然以后发通知会当它已经掉线
        body = {"device_id": "d-1", "platform": "ANDROID", "model": "", "app_version": "1.0.0", "push_token": ""}
        self.assertEqual(self.write("/api/v1/app/devices/", body).status_code, 200)
        before = self.phone.session.session_key
        self.assertEqual(self.change().status_code, 204)
        self.assertNotEqual(self.phone.session.session_key, before)
        self.assertEqual(AppDevice.objects.get().session_key, self.phone.session.session_key)
        self.assertEqual(self.phone.session.get_expiry_age(), 90 * 24 * 3600)

    def test_change_is_audited_without_the_passwords(self):
        self.change()
        log = AuditLog.objects.get(object_id=self.employee.pk, action="ACCOUNT_PASSWORD_CHANGE")
        self.assertEqual(log.actor_employee, self.employee)
        recorded = json.dumps([log.before_data, log.after_data])
        self.assertNotIn(OLD, recorded)
        self.assertNotIn(NEW, recorded)

    def test_wrong_current_password(self):
        self.assertEqual(self.errors(self.change(current="wrong")), {"current_password": ["现在的密码不对"]})
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password(OLD))

    def test_weak_new_password(self):
        errors = self.errors(self.change(new="123"))
        self.assertEqual(set(errors), {"new_password"})
        self.assertTrue(all(errors["new_password"]))
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password(OLD))

    def test_account_without_usable_password(self):
        # 企业微信建的账号没设过密码
        self.user.set_unusable_password()
        self.user.save()
        self.phone = APIClient(enforce_csrf_checks=True)
        self.phone.force_login(self.user)
        self.phone.get("/api/auth/me/")
        self.assertEqual(self.errors(self.change()), {"current_password": ["现在的密码不对"]})

    def test_needs_csrf(self):
        response = self.phone.post(URL, {"current_password": OLD, "new_password": NEW}, format="json")
        self.assertEqual(response.status_code, 403)
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password(OLD))

    def test_needs_sign_in(self):
        self.phone = APIClient(enforce_csrf_checks=True)
        self.phone.get("/api/auth/me/")
        self.assertEqual(self.change().status_code, 401)

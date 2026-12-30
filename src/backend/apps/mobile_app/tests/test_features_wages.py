"""工价审批在手机上的入口和待办：轮得到谁批谁才有，批完数字当场就减。"""
from unittest.mock import patch

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.core.cache import caches
from django.test import override_settings
from django.utils import timezone

from apps.workshop_reporting.tests.test_wage_final_approval import API, WageApprovalCase


@override_settings(MOBILE_APP_ENABLED=True, FACTORY_WORK_ENABLED=False, CACHES={
    **settings.CACHES, "mobile_app": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache", "LOCATION": "app-wages"}})
class WageFeatureTests(WageApprovalCase):
    def setUp(self):
        super().setUp()
        caches["mobile_app"].clear()
        self.addCleanup(caches["mobile_app"].clear)

    def todo(self, user):
        """照手机那样取：不清缓存。"""
        self.client.force_authenticate(user)
        response = self.client.get("/api/v1/app/todo/")
        self.assertEqual(response.status_code, 200, response.data)
        return response.data["data"]

    def seen(self, user):
        """(看板第一行, 分段里几条, 入口上的数)；没有的是 None。"""
        data = self.todo(user)
        board = next((row["value"] for row in data["board"] if row["title"] == "工价待批"), None)
        section = next((row["count"] for row in data["sections"] if row["key"] == "wages"), None)
        return board, section, data["badges"].get("workshop.wages")

    def entry(self, user):
        self.client.force_authenticate(user)
        groups = self.client.get("/api/v1/app/config/").data["data"]["workbench"]
        return next(((group["title"], entry["title"]) for group in groups for entry in group["entries"]
                     if entry["key"] == "workshop.wages"), None)

    def decide(self, user, action, body=None):
        with self.captureOnCommitCallbacks(execute=True):
            response = self.act(user, action, body)
        self.assertEqual(response.status_code, 200, response.data)

    def looker(self, code, *actions):
        user, _ = self.person(code, "看的人")
        get_user_model().objects.filter(pk=user.pk).update(is_superuser=False)
        user = get_user_model().objects.get(pk=user.pk)
        user.user_permissions.set(Permission.objects.filter(content_type__app_label="workshop_reporting", codename__in=actions))
        return user

    def test_the_factory_manager_has_the_entry_and_the_row(self):
        manager = self.factory_manager()
        self.assertEqual((self.entry(manager), self.seen(manager)), (("车间", "工价审批"), (0, None, None)))  # 一份都没有，入口照常在
        caches["mobile_app"].clear()
        self.client.force_authenticate(self.user)
        self.submitted()
        data = self.todo(manager)
        self.assertEqual(data["board"][0], {"title": "工价待批", "value": 1, "target": {"kind": "wage_approvals"}})
        self.assertEqual(data["badges"], {"workshop.wages": 1})
        section, = data["sections"]
        self.assertEqual((section["key"], section["title"], section["count"], section["more"]), ("wages", "工价待批", 1, False))
        self.assertEqual(section["rows"], [{
            "title": "工价测试产品", "soft": "金工车间", "tail": "", "number": "HT-WG-001",
            "sub": f"工价测试管理员 {timezone.localdate():%m-%d}", "side": "等你批", "tone": "action", "target": {"kind": "wage", "id": self.pk}}])

    def test_the_number_drops_as_soon_as_he_decides(self):
        manager = self.factory_manager()
        for action, body in (("return", {"comment": "单价高了"}), ("approve", None)):
            with self.subTest(action=action):
                if action == "return":
                    self.submitted()
                else:
                    self.act(self.user, "submit")
                    caches["mobile_app"].clear()
                self.assertEqual(self.seen(manager), (1, 1, 1))
                self.decide(manager, action, body)
                self.assertEqual(self.seen(manager), (0, None, None))

    def test_the_appointed_last_approver_is_told_when_it_is_his_turn(self):
        self.appoint()
        self.submitted()
        self.demote(self.boss_user)
        boss, manager = get_user_model().objects.get(pk=self.boss_user.pk), self.factory_manager()
        self.assertEqual((self.entry(boss), self.seen(boss), self.seen(manager)), (("车间", "工价审批"), (0, None, None), (1, 1, 1)))
        self.decide(manager, "approve")
        self.assertEqual(self.seen(manager), (0, None, None))
        caches["mobile_app"].clear()
        self.assertEqual(self.seen(boss), (1, 1, 1))
        self.decide(boss, "approve")
        self.assertEqual(self.seen(boss), (0, None, None))

    def test_the_number_is_what_the_list_shows(self):
        self.submitted()
        manager = self.factory_manager()
        self.assertEqual(self.seen(manager)[0], self.client.get(f"{API}approval-inbox/").data["data"]["count"])

    def test_someone_whose_turn_never_comes_has_nothing(self):
        self.appoint()
        self.submitted()
        for looker in (self.looker("wage-stranger"), self.looker("wage-looker", "view_wagescheme", "view_all_wagescheme")):
            with self.subTest(looker=looker.username):
                self.assertEqual((self.entry(looker), self.seen(looker)), (None, (None, None, None)))

    def test_an_approval_stands_even_when_the_phone_cache_is_down(self):
        """手机的缓存坏了，电脑上批工价不能跟着报错。"""
        self.submitted()
        with patch.object(caches["mobile_app"], "delete", side_effect=ConnectionError("缓存连不上")), self.assertLogs("django.test"):
            self.decide(self.user, "approve")

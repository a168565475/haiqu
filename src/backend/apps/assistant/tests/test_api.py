from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from apps.access_control.catalog import PERMISSION_CODES
from apps.assistant.memory import MAX_ITEMS
from apps.assistant.models import Alias, AliasStatus, AssistantSettings, Conversation, Memory, Turn
from apps.audit.models import AuditLog
from apps.core.tests.test_identity_switch_api import IdentitySwitchFixtures
from apps.organizations.models import Employee

from .test_runner import say, use
from .test_service import LiveCase

BASE = "/api/v1/assistant/"


def allow(employee, *codes):
    employee.user.user_permissions.add(*Permission.objects.filter(content_type__app_label="assistant", codename__in=codes))


class ApiCase(LiveCase):
    def client_for(self, employee):
        client = APIClient()
        client.force_authenticate(get_user_model().objects.get(pk=employee.user_id))
        return client

    def setUp(self):
        super().setUp()
        allow(self.follower, "use_assistant")
        self.boss, self.staff = self.client_for(self.manager), self.client_for(self.follower)
        self.nobody = self.client_for(Employee.objects.get(pk=self.people["nobody"]))


class ConversationApiTests(ApiCase):
    def test_ask_poll_and_read_back(self):
        created = self.boss.post(BASE + "turns/", {"question": "黑色圆管还有多少？", "page": "/boms"}, format="json")
        self.assertEqual(created.status_code, 201, created.data)
        turn_id = created.data["data"]["id"]
        polled = self.boss.get(BASE + "poll/", {"turn": turn_id}).data["data"]
        self.assertEqual((polled["status"], polled["active"], polled["queue_ahead"], polled["answer"]), ("QUEUED", True, 0, ""))
        self.answer(Turn.objects.get(pk=turn_id), use("find_stock", keyword="黑色 圆管"), say("还有 320 根。"))
        polled = self.boss.get(BASE + "poll/", {"turn": turn_id}).data["data"]
        self.assertEqual((polled["status"], polled["answer"]), ("DONE", "还有 320 根。"))
        self.assertEqual([(s["label"], s["detail"], s["row_count"]) for s in polled["steps"]], [("查库存", "黑色 圆管", 3)])
        row, = self.boss.get(BASE + "conversations/").data["data"]
        detail = self.boss.get(f"{BASE}conversations/{row['id']}/").data["data"]
        self.assertEqual((detail["title"], len(detail["turns"])), ("黑色圆管还有多少？", 1))
        self.assertNotIn("result", str(detail))

    def test_nobody_sees_someone_elses_conversation(self):
        turn = self.ask()
        path = f"{BASE}conversations/{turn.conversation_id}/"
        self.assertEqual(self.staff.get(BASE + "conversations/").data["data"], [])
        for response in (self.staff.get(path), self.staff.patch(path, {"title": "x"}, format="json"), self.staff.delete(path),
                         self.staff.get(BASE + "poll/", {"turn": turn.pk}), self.staff.post(f"{BASE}turns/{turn.pk}/stop/"),
                         self.staff.post(f"{BASE}turns/{turn.pk}/feedback/", {"wrong": True}, format="json")):
            self.assertEqual(response.status_code, 404)
        self.assertEqual(self.staff.post(BASE + "turns/", {"question": "继续", "conversation_id": turn.conversation_id}, format="json").status_code, 400)

    def test_rename_and_delete(self):
        turn = self.ask()
        path = f"{BASE}conversations/{turn.conversation_id}/"
        self.assertEqual(self.boss.patch(path, {"title": "圆管"}, format="json").data["data"]["title"], "圆管")
        Turn.objects.update(status="RUNNING")
        self.assertEqual(self.boss.delete(path).status_code, 409)
        Turn.objects.update(status="DONE")
        self.assertEqual(self.boss.delete(path).status_code, 204)
        self.assertFalse(Conversation.objects.exists())

    def test_second_question_conflicts_and_stop_frees_it(self):
        turn = self.ask()
        again = {"question": "方管呢？", "conversation_id": str(turn.conversation_id)}
        self.assertEqual(self.boss.post(BASE + "turns/", again, format="json").status_code, 409)
        self.assertEqual(self.boss.post(f"{BASE}turns/{turn.pk}/stop/").data["data"]["status"], "STOPPED")
        self.assertEqual(self.boss.post(BASE + "turns/", again, format="json").status_code, 201)


    def test_polling_settles_a_question_nobody_will_answer(self):
        turn = self.ask()
        Turn.objects.filter(pk=turn.pk).update(created_at=timezone.now() - timedelta(minutes=5))
        self.worker_alive.return_value = False
        polled = self.boss.get(BASE + "poll/", {"turn": turn.pk}).data["data"]
        self.assertEqual((polled["status"], polled["active"]), ("FAILED", False))
        self.assertIn("没有在运行", polled["error"])
        self.assertEqual(self.boss.post(BASE + "turns/", {"question": "问"}, format="json").status_code, 409)


class AccessTests(ApiCase):
    def test_permission_gates(self):
        self.assertEqual(self.nobody.get(BASE + "status/").data["data"],
                         {"can_use": False, "can_manage": False, "enabled": True, "testing": False, "remembers": False,
                          "reads_files": False, "reads_originals": False, "runs_tasks": False, "reason": ""})
        for path in ("conversations/", "settings/", "usage/", "issues/"):
            self.assertEqual(self.nobody.get(BASE + path).status_code, 403, path)
        self.assertEqual(self.nobody.post(BASE + "turns/", {"question": "问"}, format="json").status_code, 403)
        self.assertEqual(self.staff.get(BASE + "conversations/").status_code, 200)
        self.assertEqual(self.staff.get(BASE + "settings/").status_code, 403)
        self.assertEqual(APIClient().get(BASE + "status/").status_code, 401)

    def test_permissions_can_be_granted_in_the_role_page(self):
        self.assertTrue({"assistant.use_assistant", "assistant.manage_assistant"} <= set(PERMISSION_CODES))

    def test_closed_switch_blocks_new_questions(self):
        self.assertEqual(self.boss.patch(BASE + "settings/", {"enabled": False}, format="json").status_code, 200)
        self.assertIn("关着", self.staff.get(BASE + "status/").data["data"]["reason"])
        self.assertEqual(self.staff.post(BASE + "turns/", {"question": "问"}, format="json").status_code, 403)


class ManageApiTests(ApiCase):
    def test_only_reported_answers_reach_the_manager(self):
        turn = self.answer(self.ask("圆管呢？", employee=self.follower), say("不知道"))
        self.assertEqual(self.boss.get(BASE + "issues/").data["data"], [])
        self.staff.post(f"{BASE}turns/{turn.pk}/feedback/", {"wrong": True, "note": "明明有"}, format="json")
        issue, = self.boss.get(BASE + "issues/").data["data"]
        self.assertEqual((issue["employee"], issue["question"], issue["report_note"], issue["closed"]), ("林示例", "圆管呢？", "明明有", False))
        path = f"{BASE}issues/{turn.pk}/"
        self.assertEqual(self.boss.patch(path, {"closed": True}, format="json").status_code, 400)
        done = self.boss.patch(path, {"issue_kind": "MISSING_TOOL", "issue_note": "已补", "closed": True}, format="json").data["data"]
        self.assertEqual((done["issue_kind_label"], done["closed"]), ("缺工具", True))
        self.staff.post(f"{BASE}turns/{turn.pk}/feedback/", {"wrong": False}, format="json")
        self.assertEqual(self.boss.get(BASE + "issues/").data["data"], [])

    def test_settings_and_usage(self):
        data = self.boss.get(BASE + "settings/").data["data"]
        self.assertIn({"name": "find_stock", "label": "查库存"}, data["tools"])
        self.assertNotIn("open_page", [tool["name"] for tool in data["tools"]])
        self.assertEqual(self.boss.patch(BASE + "settings/", {"daily_limit_cny": "-1"}, format="json").status_code, 400)
        changed = self.boss.patch(BASE + "settings/", {"daily_limit_cny": "15.5", "disabled_tools": ["find_stock"]}, format="json").data["data"]
        self.assertEqual((changed["daily_limit_cny"], changed["disabled_tools"], changed["updated_by"]), ("15.50", ["find_stock"], "陈示例"))
        self.answer(self.ask(employee=self.follower), say("好"))
        usage = self.boss.get(BASE + "usage/").data["data"]
        self.assertEqual([(row["name"], row["questions"]) for row in usage["people"]], [("林示例", 1)])
        self.assertNotIn("圆管", str(usage))


@override_settings(MODULE_ACCESS_ENABLED=True)
class MemoryApiTests(ApiCase):
    def learn(self):
        """跟单员在对话里教了一个叫法、一条习惯。"""
        turn = self.answer(self.ask("大黑管就是黑色圆管，记住先说超期的", employee=self.follower),
                           use("remember", "a", action="ALIAS", phrase="大黑管", meaning="黑色圆管"),
                           use("remember", "b", action="HABIT", quote="先说超期的"), say("记住了。"))
        return turn, Alias.objects.get(), Memory.objects.get()

    def test_answer_shows_what_was_remembered_until_undone(self):
        turn, alias, habit = self.learn()
        shown = lambda: self.staff.get(BASE + "poll/", {"turn": turn.pk}).data["data"]["memories"]  # noqa: E731
        self.assertEqual([(row["kind"], row["text"]) for row in shown()], [("HABIT", "先说超期的"), ("ALIAS", "大黑管 = 黑色圆管")])
        self.assertEqual(self.staff.delete(f"{BASE}aliases/{alias.pk}/").status_code, 204)
        self.assertEqual(self.staff.delete(f"{BASE}memories/{habit.pk}/").status_code, 204)
        self.assertEqual(shown(), [])

    def test_only_he_can_see_or_change_them(self):
        _, alias, habit = self.learn()
        mine = self.staff.get(BASE + "memories/").data["data"]
        self.assertEqual((len(mine["habits"]), mine["aliases"][0]["phrase"], mine["limit"]), (1, "大黑管", MAX_ITEMS))
        self.assertEqual(self.boss.get(BASE + "memories/").data["data"]["habits"], [])
        for path in (f"memories/{habit.pk}/", f"aliases/{alias.pk}/"):
            self.assertEqual(self.boss.delete(BASE + path).status_code, 404)
        self.assertEqual(self.boss.patch(f"{BASE}aliases/{alias.pk}/", {"proposed": True}, format="json").status_code, 404)
        self.assertEqual(self.nobody.get(BASE + "memories/").status_code, 403)

    def test_manager_sees_a_nickname_only_after_it_is_proposed(self):
        _, alias, _ = self.learn()
        company = BASE + "company-aliases/"
        self.assertEqual(self.boss.get(company).data["data"], [])
        self.assertEqual(self.boss.patch(f"{company}{alias.pk}/", {"approve": True}, format="json").status_code, 404)
        self.assertEqual(self.staff.get(company).status_code, 403)
        self.staff.patch(f"{BASE}aliases/{alias.pk}/", {"proposed": True}, format="json")
        row, = self.boss.get(company).data["data"]
        self.assertEqual((row["proposer"], row["status"]), ("林示例", "PROPOSED"))
        approved = self.boss.patch(f"{company}{alias.pk}/", {"approve": True, "meaning": "黑色 圆管 20"}, format="json").data["data"]
        self.assertEqual((approved["status"], approved["meaning"], approved["reviewer"]), ("APPROVED", "黑色 圆管 20", "陈示例"))
        self.assertEqual(self.staff.delete(f"{BASE}aliases/{alias.pk}/").status_code, 404)  # 全厂的只有管理员能删
        self.assertEqual(self.boss.delete(f"{company}{alias.pk}/").status_code, 204)
        actions = AuditLog.objects.filter(object_type="ASSISTANT_ALIAS").order_by("occurred_at").values_list("action", flat=True)
        self.assertEqual(list(actions), ["APPROVED", "DELETED"])

    def test_rejected_nickname_still_works_for_him(self):
        _, alias, _ = self.learn()
        self.staff.patch(f"{BASE}aliases/{alias.pk}/", {"proposed": True}, format="json")
        url = f"{BASE}company-aliases/{alias.pk}/"
        self.assertEqual(self.boss.patch(url, {"approve": False}, format="json").data["data"]["status"], "REJECTED")
        self.assertEqual(self.boss.patch(url, {"approve": False}, format="json").status_code, 404)
        self.assertEqual(self.staff.get(BASE + "memories/").data["data"]["aliases"][0]["status_label"], "没通过，仍对本人生效")

    def test_company_nicknames_are_checked(self):
        company = BASE + "company-aliases/"
        post = lambda phrase, meaning: self.boss.post(company, {"phrase": phrase, "meaning": meaning}, format="json")  # noqa: E731
        self.assertEqual(post("大黑管", "黑色圆管").status_code, 201)
        self.assertEqual(post("大黑管", "方管").status_code, 409)
        for phrase, meaning, why in (("大客户", "北岸花园", "客户名"), ("老张", "13800138000", "电话"), ("便宜管", "3 元的管", "价格"), ("管", "圆管", "两个字")):
            with self.subTest(meaning=meaning):
                response = post(phrase, meaning)
                self.assertEqual(response.status_code, 400)
                self.assertIn(why, str(response.data))


class IdentitySwitchTests(IdentitySwitchFixtures, TestCase):
    def test_admin_testing_as_an_employee_is_kept_apart(self):
        alive = patch("apps.assistant.services.worker_alive", return_value=True)
        alive.start()
        self.addCleanup(alive.stop)
        self.create_identities()
        AssistantSettings.load()
        AssistantSettings.objects.update(enabled=True)
        allow(self.employee, "use_assistant")
        own = APIClient()
        own.force_authenticate(self.employee.user)
        mine = own.post(BASE + "turns/", {"question": "员工自己的问题"}, format="json").data["data"]
        self.login()
        version = self.switch().data["account_switch"]["identity_version"]
        headers = {"HTTP_X_IDENTITY_VERSION": version}
        self.assertTrue(self.client.get(BASE + "status/", **headers).data["data"]["testing"])
        self.assertEqual(self.client.get(BASE + "conversations/", **headers).data["data"], [])
        self.assertEqual(self.client.get(BASE + "poll/", {"turn": mine["id"]}, **headers).status_code, 404)
        asked = self.post_json(BASE + "turns/", {"question": "管理员在测试"}, version=version)
        self.assertEqual(asked.status_code, 201, asked.content)
        polled = self.client.get(BASE + "poll/", {"turn": asked.data["data"]["id"]}, **headers)
        self.assertEqual(polled.status_code, 200)
        self.assertEqual([row["title"] for row in self.client.get(BASE + "conversations/", **headers).data["data"]], ["管理员在测试"])
        conversation = Conversation.objects.get(title="管理员在测试")
        self.assertEqual((conversation.employee, conversation.tested_by), (self.employee, self.admin))
        self.assertEqual([row["title"] for row in own.get(BASE + "conversations/").data["data"]], ["员工自己的问题"])
        habit = Memory.objects.create(employee=self.employee, text="先说超期的")
        shown = self.client.get(BASE + "memories/", **headers).data["data"]
        self.assertEqual((shown["habits"], shown["aliases"]), ([], []))
        self.assertEqual(self.client.delete(f"{BASE}memories/{habit.pk}/", HTTP_X_CSRFTOKEN=self.csrf(self.client), **headers).status_code, 404)
        self.assertEqual(len(own.get(BASE + "memories/").data["data"]["habits"]), 1)

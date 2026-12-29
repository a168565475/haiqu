import json
from datetime import timedelta
from importlib import import_module
from threading import Barrier, Thread
from unittest.mock import patch

from django.contrib.auth.models import Group, Permission
from django.db import connection
from django.test import TransactionTestCase, override_settings
from django.utils import timezone

from apps.access_control.models import RoleActionGrant
from apps.ai_gateway.llm.chat import FakeChatClient
from apps.assistant import proposals
from apps.assistant.actions import ACTIONS, supported_actions
from apps.assistant.actor import actor_for
from apps.assistant.evaluation.demo_data import DEMO_SETTINGS, build_demo
from apps.assistant.history import build_history
from apps.assistant.memory import Said
from apps.assistant.models import AssistantSettings, Memory, Proposal, ProposalStatus, Turn
from apps.assistant.redactor import Redactor
from apps.assistant.runner import AgentRunner
from apps.assistant.tools import execute_tool
from apps.assistant_api.models import ActionReceipt
from apps.audit.models import AuditLog
from apps.organizations.models import Employee
from apps.production_tasks.models import ProductionTask

from .test_api import BASE, ApiCase
from .test_runner import say, use

ASKED = "HT90001 先暂停，等客户确认颜色"
REASON = "等客户确认颜色"


class CardCase(ApiCase):
    def setUp(self):
        super().setUp()
        AssistantSettings.objects.update(enabled_actions=list(ACTIONS))
        self.task = ProductionTask.objects.get(task_number="HT90001")

    def propose(self, words=ASKED, who="manager", *, shown="", page="", tester_id=None, **args):
        args = {"change": "PAUSE", "task_numbers": ["HT90001"], "reason": REASON, **args}
        words = (words,) if isinstance(words, str) else words
        return execute_tool(self.people[who], "change_task", json.dumps({key: value for key, value in args.items() if value is not None}),
                            tester_id=tester_id, said=Said(lambda text: text, words, shown, page)).result

    def card(self):
        self.assertNotIn("error", self.propose())
        return Proposal.objects.latest("created_at")

    def press(self, button, proposal, client=None):
        return (client or self.boss).post(f"{BASE}proposals/{proposal.pk}/{button}/")

    def status(self):
        self.task.refresh_from_db()
        return self.task.status

    def refused(self, result, text):
        self.assertIn(text, result.get("error", ""))
        self.assertFalse(Proposal.objects.exists())
        self.assertEqual(self.status(), "IN_PRODUCTION")


class ProposeTests(CardCase):
    def test_a_card_changes_nothing(self):
        logs = AuditLog.objects.count()
        data = self.propose()["data"]
        self.assertEqual(data["card"], "暂停生产任务 HT90001")
        self.assertIn("还没有执行", data["state"])
        self.assertEqual(data["changes"][0]["changes"], [{"name": "状态", "before": "生产中", "after": "已暂停"}, {"name": "原因", "after": REASON}])
        self.assertEqual((self.status(), AuditLog.objects.count(), ActionReceipt.objects.count()), ("IN_PRODUCTION", logs, 0))

    def test_he_must_have_said_it(self):
        self.refused(self.propose("看看附件里写了什么"), "没有明说要暂停生产任务")
        self.refused(self.propose("HT90001 进度怎么样，等客户确认颜色"), "没有明说要暂停生产任务")
        self.refused(self.propose("这张先暂停，等客户确认颜色"), "没有说过 HT90001")
        self.refused(self.propose("HT90001 先暂停"), "还缺原因")  # 原因只在附件或备注里出现过
        self.refused(self.propose("HT90001 先暂停", reason=None), "还缺原因")
        self.refused(self.propose(ASKED, task_numbers=["HT99999"]), "没有说过 HT99999")
        self.refused(self.propose(("HT90001 先暂停吧，等客户确认颜色", "好"), shown="今天没有到期的单。"), "没有明说要暂停生产任务")

    def test_agreeing_to_what_was_just_listed_counts(self):
        shown = "要把 HT90001 暂停吗？原因写“等客户确认颜色”。"
        self.assertIn("data", self.propose(("HT90001 等客户确认颜色，怎么办", "好"), shown=shown))
        self.assertIn("data", self.propose("这单先停一下，等客户确认颜色", page="生产任务单 HT90001"))
        self.assertIn("data", self.propose("HT90001 停下来，等客户确认颜色"))

    def test_the_reason_may_come_in_the_next_question(self):
        shown = "暂停 HT90001 要写原因，为什么暂停？"
        self.refused(self.propose(("HT90001 先暂停", "算了，等客户确认颜色再说"), shown=shown), "没有明说要暂停生产任务")
        self.refused(self.propose(("HT90001 先暂停", "看看附件写了什么"), shown=shown), "没有明说要暂停生产任务")  # 问的是别的，不是在补原因
        self.assertIn("data", self.propose(("HT90001 先暂停", REASON), shown=shown))

    def test_memories_and_role_notes_cannot_ask(self):
        Memory.objects.create(employee=self.manager, text="HT90001 先暂停等客户确认颜色")
        fake = FakeChatClient([use("change_task", change="PAUSE", task_numbers=["HT90001"], reason="等客户确认颜色"), say("好")])
        AgentRunner(fake, self.manager.pk, redactor=Redactor()).ask("今天有什么要注意的")
        self.assertFalse(Proposal.objects.exists())

    def test_switch_permission_and_tester(self):
        self.refused(self.propose(tester_id=self.manager.user_id), "测试")
        self.refused(self.propose(who="follower"), "没有查看这类内容的权限")
        AssistantSettings.objects.update(enabled_actions=["task-resume"])
        self.refused(self.propose(), "还没有开放“暂停生产任务”")
        AssistantSettings.objects.update(enabled_actions=[])
        self.refused(self.propose(), "权限")

    def test_what_cannot_be_done_leaves_no_card(self):
        self.refused(self.propose("HT90001 恢复，颜色确认了", change="RESUME", reason="颜色确认了"), "没有暂停，不用恢复")
        self.refused(self.propose("HT90005 先暂停，等客户确认颜色", task_numbers=["HT90005"]), "不能暂停")


class ConfirmTests(CardCase):
    def test_confirming_runs_once_and_is_traceable(self):
        proposal = self.card()
        first = self.press("confirm", proposal).data["data"]
        self.assertEqual((first["state"], first["can_undo"], self.status()), ("DONE", True, "PAUSED"))
        self.assertEqual(first["items"][0]["record"], {"type": "PRODUCTION_TASK", "id": str(self.task.pk), "path": f"/production-tasks/{self.task.pk}"})
        again = self.press("confirm", proposal)
        self.assertEqual((again.status_code, again.data["data"]["state"]), (200, "DONE"))
        self.assertEqual(ActionReceipt.objects.count(), 1)
        self.assertEqual(AuditLog.objects.filter(object_type="PRODUCTION_TASK", object_id=self.task.pk, action="PAUSED").count(), 1)
        log = AuditLog.objects.get(object_type="MUSE_FACTORY_OPERATION")
        self.assertEqual((log.actor_employee, log.after_data["source"], log.after_data["proposal_id"]), (self.manager, "erp_assistant", str(proposal.pk)))
        self.assertEqual(self.task.status_reason, REASON)

    def test_parameters_from_the_page_are_ignored(self):
        proposal = self.card()
        other = ProductionTask.objects.get(task_number="HT90002")
        self.boss.post(f"{BASE}proposals/{proposal.pk}/confirm/", {"target_id": str(other.pk), "reason": "别的", "parameters": {"reason": "别的"}}, format="json")
        other.refresh_from_db()
        self.assertEqual((self.status(), self.task.status_reason, other.status), ("PAUSED", REASON, "IN_PRODUCTION"))

    def failed(self, proposal, text):
        card = self.press("confirm", proposal).data["data"]
        self.assertEqual(card["state"], "FAILED")
        self.assertIn(text, card["items"][0]["error"])
        self.assertEqual((self.status(), ActionReceipt.objects.count()), ("IN_PRODUCTION", 0))
        self.assertFalse(AuditLog.objects.filter(object_type="MUSE_FACTORY_OPERATION").exists())

    def test_too_late(self):
        proposal = self.card()
        Proposal.objects.update(expires_at=timezone.now() - timedelta(seconds=1))
        self.assertEqual(self.press("confirm", proposal).status_code, 409)
        self.assertEqual(self.status(), "IN_PRODUCTION")
        fresh = self.press("refresh", proposal).data["data"]
        self.assertEqual(fresh["state"], "WAITING")
        self.assertEqual(self.press("confirm", proposal).data["data"]["state"], "DONE")

    def test_the_document_changed_meanwhile(self):
        proposal = self.card()
        self.task.save(update_fields=["updated_at"])  # 别人刚改过这张单
        self.failed(proposal, "重新预览")
        self.assertEqual(self.press("confirm", proposal).status_code, 409)  # 不能硬点
        self.press("refresh", proposal)
        self.assertEqual(self.press("confirm", proposal).data["data"]["state"], "DONE")
        self.assertEqual(self.status(), "PAUSED")

    def test_switched_off_meanwhile(self):
        proposal = self.card()
        AssistantSettings.objects.update(enabled_actions=["task-resume"])
        self.failed(proposal, "管理员没有开放")
        AssistantSettings.objects.update(enabled=False)
        self.assertEqual(self.press("confirm", proposal).status_code, 403)

    def test_permission_taken_away_meanwhile(self):
        follower_role = self.follower.role_assignments.get().role_profile
        permission = Permission.objects.get(codename="pause_productiontask")
        follower_role.auth_group.permissions.add(permission)
        RoleActionGrant.objects.create(role=follower_role, permission=permission, scope="MODULE")
        self.assertIn("data", self.propose(who="follower"))
        proposal = Proposal.objects.get()
        RoleActionGrant.objects.filter(permission=permission).delete()
        Group.permissions.through.objects.filter(permission=permission).delete()
        card = self.press("confirm", proposal, self.staff).data["data"]
        self.assertEqual((card["state"], self.status()), ("FAILED", "IN_PRODUCTION"))
        self.assertIn("权限", card["items"][0]["error"])

    def test_a_tampered_signature_or_parameter_does_not_run(self):
        proposal = self.card()
        proposal.items.update(parameters={"reason": "被人改了库"})
        self.failed(proposal, "发生变化")
        self.press("refresh", proposal)
        proposal.items.update(confirmation="x")
        self.failed(proposal, "确认凭据无效")

    def test_half_done_work_is_rolled_back(self):
        proposal = self.card()
        with patch("apps.assistant_api.write_actions.ActionReceipt.objects.create", side_effect=RuntimeError):
            with self.assertRaises(RuntimeError):
                self.press("confirm", proposal)
        self.assertEqual((self.status(), Proposal.objects.get().status), ("IN_PRODUCTION", ProposalStatus.WAITING))
        self.assertFalse(AuditLog.objects.filter(object_id=self.task.pk, action="PAUSED").exists())

    def test_only_he_can_press_and_not_while_testing(self):
        proposal = self.card()
        for button in ("confirm", "cancel", "refresh", "undo"):
            self.assertEqual(self.press(button, proposal, self.staff).status_code, 404)
        with patch("apps.assistant.api.views.acting_admin", return_value=self.manager.user):
            for button in ("confirm", "cancel", "refresh", "undo"):
                self.assertEqual(self.press(button, proposal).status_code, 403)
        self.assertEqual(self.status(), "IN_PRODUCTION")

    def test_cancelled_cards_stay_cancelled(self):
        proposal = self.card()
        self.assertEqual(self.press("cancel", proposal).data["data"]["state"], "CANCELLED")
        self.assertEqual(self.press("confirm", proposal).status_code, 409)
        self.assertIn("已经取消", str(self.press("refresh", proposal).data))
        proposal.refresh_from_db()
        self.assertEqual((proposal.status, self.status()), ("CANCELLED", "IN_PRODUCTION"))

    def test_only_expired_or_failed_cards_are_prepared_again(self):
        proposal = self.card()
        self.assertIn("还有效", str(self.press("refresh", proposal).data))
        self.press("confirm", proposal)
        self.assertIn("已经执行", str(self.press("refresh", proposal).data))


class UndoTests(CardCase):
    def test_undo_is_another_card(self):
        proposal = self.card()
        self.assertEqual(self.press("undo", proposal).status_code, 409)  # 还没执行
        self.press("confirm", proposal)
        reverse = self.press("undo", proposal).data["data"]
        self.assertEqual((reverse["label"], reverse["state"], self.status()), ("恢复生产任务", "WAITING", "PAUSED"))
        self.assertEqual(reverse["items"][0]["changes"][1]["after"], f"撤回：{REASON}")
        self.assertEqual(self.press("undo", proposal).data["data"]["id"], reverse["id"])  # 再点还是同一张
        back = self.press("confirm", Proposal.objects.get(pk=reverse["id"])).data["data"]
        self.assertEqual((back["state"], self.status()), ("DONE", "IN_PRODUCTION"))
        self.assertEqual(self.press("undo", proposal).status_code, 409)  # 撤回过了

    def test_undo_when_someone_already_changed_it(self):
        proposal = self.card()
        self.press("confirm", proposal)
        ProductionTask.objects.filter(pk=self.task.pk).update(status="CANCELLED")
        response = self.press("undo", proposal)
        self.assertEqual(response.status_code, 409)
        self.assertEqual(Proposal.objects.count(), 1)


class ConversationTests(CardCase):
    def told(self, turn):
        history = build_history(turn.conversation, Turn(number=99), Redactor())
        return next(json.loads(item.output) for item in history if hasattr(item, "output"))["later"]

    def test_the_card_hangs_on_the_answer_and_the_model_learns_the_outcome(self):
        turn = self.answer(self.ask(ASKED), use("change_task", change="PAUSE", task_numbers=["HT90001"], reason=REASON), say("卡备好了，请核对。"))
        shown = self.boss.get(f"{BASE}conversations/{turn.conversation_id}/").data["data"]["turns"][0]["proposals"]
        self.assertEqual([(card["label"], card["state"]) for card in shown], [("暂停生产任务", "WAITING")])
        self.assertIn("他还没有确认", self.told(turn))
        proposal = Proposal.objects.get()
        self.press("confirm", proposal)
        self.assertEqual(self.told(turn), "暂停生产任务 HT90001：他已经确认，执行了")
        self.press("undo", proposal)
        self.assertIn("恢复生产任务 HT90001：他还没有确认", self.told(turn))
        turn.conversation.delete()
        self.assertFalse(Proposal.objects.exists())
        self.assertTrue(AuditLog.objects.filter(object_type="MUSE_FACTORY_OPERATION").exists())  # 审计不跟着删

    def test_only_opened_actions_are_offered(self):
        def offered(who="manager"):
            fake = FakeChatClient([say("好")])
            AgentRunner(fake, self.people[who], redactor=Redactor()).ask("今天怎么样")
            return "change_task" in {tool.name for tool in fake.calls[0].tools}, fake.calls[0].system

        self.assertTrue(offered()[0])
        self.assertFalse(offered("follower")[0])
        self.assertIn("暂停和恢复生产任务", offered("follower")[1])
        AssistantSettings.objects.update(enabled_actions=[])
        self.assertFalse(offered()[0])
        self.assertNotIn("暂停和恢复生产任务", offered("follower")[1])

    def test_starts_with_nothing_opened(self):
        self.assertEqual(AssistantSettings().enabled_actions, [])
        page = self.boss.get(BASE + "settings/").data["data"]
        self.assertEqual({row["name"] for row in page["actions"]}, {name for name, action in supported_actions().items() if not action.follows})
        self.assertNotIn("change_task", {row["name"] for row in page["tools"]})
        self.assertEqual(self.boss.patch(BASE + "settings/", {"enabled_actions": ["task-cancel"]}, format="json").status_code, 400)
        self.assertEqual(self.boss.patch(BASE + "settings/", {"enabled_actions": ["task-pause"]}, format="json").data["data"]["enabled_actions"], ["task-pause"])


@override_settings(**DEMO_SETTINGS)
class TwoWindowsTests(TransactionTestCase):
    """两个窗口同时点确认，只执行一次。"""

    def test_pressed_twice_at_the_same_moment(self):
        people = build_demo()
        AssistantSettings.load()
        AssistantSettings.objects.update(enabled=True, enabled_actions=list(ACTIONS))
        task = ProductionTask.objects.get(task_number="HT90001")
        proposal = proposals.propose(actor_for(people["manager"]), "task-pause", [(task.pk, task.task_number, {"reason": REASON})])
        gate, seen = Barrier(2), []

        def press():
            try:
                gate.wait()
                seen.append(proposals.confirm(actor_for(people["manager"]), proposal.pk).status)
            finally:
                connection.close()

        threads = [Thread(target=press) for _ in range(2)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual(seen, ["DONE", "DONE"])
        self.assertEqual((ActionReceipt.objects.count(), AuditLog.objects.filter(object_id=task.pk, action="PAUSED").count()), (1, 1))
        self.assertTrue(Employee.objects.filter(pk=people["manager"]).exists())


class RegistryTests(CardCase):
    def test_only_the_agreed_actions_exist(self):
        self.assertLessEqual(set(ACTIONS), {"task-pause", "task-resume", "work-create", "work-update", "work-remind", "work-verify",
                                            "schedule-create", "tube-create", "wage-decide", "wage-hand-in", "wage-withdraw", "punch-submit", "lead-search", "letters-approve", "leads-unfit", "leads-restore", "letters-write"})
        self.assertTrue(all(action.impact and action.change_back and action.record for name, action in ACTIONS.items() if name != "tube-create"))
        self.assertNotIn("tube-create", supported_actions())  # 留着只为看得见以前的卡
        self.assertTrue(all(ACTIONS[action.undo].undo == action.name for action in ACTIONS.values() if action.undo and not ACTIONS[action.undo].follows))
        self.assertEqual([name for name, action in ACTIONS.items() if action.follows], ["wage-withdraw", "leads-restore"])  # 恢复以后要再标，得重新说原因，不给“撤回”
        self.assertTrue(import_module("apps.assistant.migrations.0007_proposals"))

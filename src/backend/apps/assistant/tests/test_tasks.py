"""后台长任务：中途重启不缺不重；到了上限、点了停止、停用了账号都要停，并把已经查到的给他。"""
import json
import threading
from datetime import timedelta
from decimal import Decimal
from unittest.mock import Mock, patch
from uuid import uuid4

from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.ai_gateway.llm.base import LLMError
from apps.ai_gateway.llm.chat import FakeChatClient
from apps.assistant import services, task_runner, tasks
from apps.assistant.history import build_history
from apps.assistant.models import AssistantFile, AssistantSettings, BackgroundTask, DailyUsage, Draft, Memory, Proposal, Turn, default_disabled_tools
from apps.assistant.redactor import Redactor
from apps.assistant.runner import AgentRunner
from apps.assistant.tools import TOOLS
from apps.assistant.worker import Worker
from apps.organizations.models import Employee
from apps.wecom.models import NotificationDelivery, NotificationRecipient
from apps.wecom.notification_selectors import recipient_payload

from .test_api import BASE, ApiCase
from .test_runner import say, use
from .test_service import LiveCase

STEPS = ["查 HT90001 的进度和外发", "查 HT90002 的料", "查 HT90003 的料"]


class TaskCase(LiveCase):
    def start(self, employee=None, steps=STEPS, goal="把这三张单都过一遍，看缺什么") -> BackgroundTask:
        self.answer(self.ask("三张单都细看一遍，后台慢慢跑", employee=employee), use("start_task", goal=goal, steps=steps), say("已经转到后台，做完通知你。"))
        return BackgroundTask.objects.get()

    def work(self, *answers, stopping=None):
        self.client_used = FakeChatClient(answers)
        task = tasks.claim(self.owner)
        with patch("apps.assistant.task_runner.estimate_cost", return_value=Decimal("0.01")):
            task_runner.run(task, self.owner, stopping or threading.Event(), client=self.client_used)
        task.refresh_from_db()
        return task

    def asked(self):
        """每次问模型时的那句话。"""
        return [next(item.text for item in reversed(call.messages) if hasattr(item, "text") and not hasattr(item, "tool_calls")) for call in self.client_used.calls]


class DoingTests(TaskCase):
    def test_step_by_step_then_a_summary(self):
        self.start()
        before = DailyUsage.objects.get(employee=self.manager)
        task = self.work(use("find_tasks", keyword="HT90001"), say("HT90001 外发还差 200 支。"), say("HT90002 缺坐垫布 600 米。"), say("HT90003-1 缺桌腿。"),
                         say("三张单都有缺：HT90001 差 200 支，HT90002 缺坐垫布，HT90003-1 缺桌腿。"))
        self.assertEqual((task.status, task.error, [step["state"] for step in task.steps]), ("DONE", "", ["DONE"] * 3))
        self.assertIn("HT90001 差 200 支", task.answer)
        self.assertEqual(list(task.links), ["HT90001"])  # 只有查到过的单号能点
        self.assertEqual((task.calls, task.cost_usd), (1, Decimal("0.05")))
        asked = self.asked()
        self.assertIn("第 2 步", asked[2])
        self.assertIn("外发还差 200 支", asked[2])  # 后面的步骤看得到前面查到的
        self.assertIn("缺坐垫布 600 米", asked[-1])
        self.assertEqual(self.client_used.calls[-1].tools, ())  # 汇总时不给再查
        after = DailyUsage.objects.get(employee=self.manager)
        self.assertEqual((after.cost_usd - before.cost_usd, after.questions), (Decimal("0.05"), before.questions))  # 花的钱算他的，不算他又问了几次

    def test_restart_goes_on_where_it_stopped(self):
        """第 2 步做到一半后台程序没了：第 1 步不重做，第 2 步重来，结果不缺不重。"""
        self.start()
        stopping = threading.Event()

        class Leaving(FakeChatClient):
            def chat(self, request, on_text=None):
                if len(self.calls) == 1:
                    stopping.set()  # 第二次问模型时，后台程序被叫停
                return super().chat(request, on_text)

        leaving = Leaving([say("HT90001 外发还差 200 支。"), say("说到一半")])
        with patch.object(task_runner, "KEEP_EVERY", 0):
            task_runner.run(tasks.claim(self.owner), self.owner, stopping, client=leaving)
        task = BackgroundTask.objects.get()
        self.assertEqual((task.status, [step["state"] for step in task.steps], task.attempts), ("QUEUED", ["DONE", "WAITING", "WAITING"], 0))
        self.owner = uuid4()  # 新的后台程序
        task = self.work(say("HT90002 缺坐垫布。"), say("HT90003-1 缺桌腿。"), say("汇总好了。"))
        self.assertEqual(task.status, "DONE")
        self.assertEqual([step["note"] for step in task.steps], ["HT90001 外发还差 200 支。", "HT90002 缺坐垫布。", "HT90003-1 缺桌腿。"])
        self.assertEqual(NotificationRecipient.objects.filter(event__event_code="ASSISTANT_TASK").count(), 1)

    def test_killed_without_a_word_is_taken_back(self):
        """程序被直接杀掉：租约到期，或新程序拿到唯一锁，就放回去接着做；中断太多次才算了。"""
        self.start()
        tasks.claim(self.owner)
        self.assertEqual(tasks.take_back(), 0)  # 租约没到期，不抢
        BackgroundTask.objects.update(lease_expires_at=timezone.now() - timedelta(seconds=1))
        self.assertEqual(tasks.take_back(), 1)
        tasks.claim(self.owner)
        self.assertEqual(tasks.take_back(left_by_others_than=uuid4()), 1)
        BackgroundTask.objects.update(attempts=tasks.MOST_ATTEMPTS, status="RUNNING", lease_owner=self.owner)
        tasks.take_back(left_by_others_than=uuid4())
        self.assertEqual((BackgroundTask.objects.get().status, "中断了好几次" in BackgroundTask.objects.get().error), ("FAILED", True))
        self.assertEqual(NotificationRecipient.objects.get(event__event_code="ASSISTANT_TASK").event.rendered_title, "企业智能体：你交代的事没有做完")

    def test_one_that_lost_its_lease_writes_nothing(self):
        self.start()
        task = tasks.claim(self.owner)
        BackgroundTask.objects.update(lease_owner=uuid4())  # 已经给别的程序领走了
        task_runner.run(task, self.owner, threading.Event(), client=FakeChatClient([say("第一步")] * 4))
        saved = BackgroundTask.objects.get()
        self.assertEqual((saved.status, saved.answer, {step["state"] for step in saved.steps}), ("RUNNING", "", {"WAITING"}))

    def test_chat_is_not_held_up_by_tasks(self):
        """后台任务占满了自己的两个线程，聊天照常接；两边各数各的。"""
        self.start()
        turn = self.ask("圆管还有多少？")
        pool = Mock()
        busy = Worker(threads=6)
        busy._tasks = tasks.THREADS
        self.assertEqual((busy.dispatch_tasks(pool), busy.dispatch(pool)), (0, 1))
        self.assertEqual(pool.submit.call_args.args[1].pk, turn.pk)
        full = Worker(threads=1)
        full._busy = 1
        self.assertEqual((full.dispatch(pool), full.dispatch_tasks(pool)), (0, 1))

    def test_nothing_is_changed_and_no_page_is_opened(self):
        self.start()
        names = {spec.name for call in (self.work(*[say("查过了")] * 4), self.client_used)[1].calls for spec in call.tools}
        self.assertIn("find_tasks", names)
        self.assertFalse(names & set(task_runner.NOT_HERE))
        self.assertTrue({name for name, tool in TOOLS.items() if tool.makes_card and tool.actions} <= set(task_runner.NOT_HERE))
        self.assertFalse(Proposal.objects.exists() or Draft.objects.exists() or Memory.objects.exists())
        self.assertNotIn("还没有开通的：打开", self.client_used.calls[0].system)


class StoppingTests(TaskCase):
    def test_he_presses_stop(self):
        task = self.start()
        tasks.stop(task)
        self.assertEqual(BackgroundTask.objects.get().status, "STOPPED")  # 还在排队，马上停
        BackgroundTask.objects.update(status="QUEUED", stop_requested=False)
        running = tasks.claim(self.owner)
        BackgroundTask.objects.update(steps=[{"title": STEPS[0], "state": "DONE", "note": "HT90001 差 200 支。"}, *running.steps[1:]])
        running.refresh_from_db()
        tasks.stop(running)
        with patch.object(task_runner, "KEEP_EVERY", 0):
            task_runner.run(running, self.owner, threading.Event(), client=FakeChatClient([say("不该问到")]))
        saved = BackgroundTask.objects.get()
        self.assertEqual((saved.status, saved.error), ("STOPPED", "你点了停止。"))
        self.assertIn("HT90001 差 200 支", saved.answer)  # 已经查到的照给
        self.assertFalse(NotificationRecipient.objects.filter(event__event_code="ASSISTANT_TASK").exists())

    def test_limits_stop_the_search_but_not_the_answer(self):
        for values, reason in (({"started_at": timezone.now() - timedelta(minutes=31)}, "30 分钟"), ({"calls": 200}, "200 次"), ({"cost_usd": Decimal(1)}, "花费上限")):
            with self.subTest(reason), transaction.atomic():
                task = self.start()
                BackgroundTask.objects.update(steps=[{**task.steps[0], "state": "DONE", "note": "HT90001 差 200 支。"}, *task.steps[1:]], **values)
                task = self.work(say("HT90001 差 200 支，后面两张没有查。"))
                self.assertEqual(task.status, "DONE")
                self.assertIn(reason, task.error)
                self.assertIn(STEPS[2], self.asked()[0])  # 没做完哪几步，要告诉他
                transaction.set_rollback(True)

    def test_daily_limit_and_switched_off(self):
        self.start()
        AssistantSettings.objects.update(daily_limit_usd=0)
        task = self.work(say("不该问到"))
        self.assertEqual((task.status, len(self.client_used.calls)), ("FAILED", 0))
        self.assertIn("额度用完了", task.error)
        BackgroundTask.objects.all().delete()
        AssistantSettings.objects.update(daily_limit_usd=2)
        self.start()
        AssistantSettings.objects.update(disabled_tools=["start_task"])
        self.assertIn("关掉了", self.work(say("不该问到")).error)

    def test_left_the_company_half_way(self):
        self.start()
        Employee.objects.filter(pk=self.manager.pk).update(status="LEFT")
        task = self.work(say("不该问到"))
        self.assertEqual((task.status, len(self.client_used.calls)), ("FAILED", 0))
        self.assertTrue(task.error)

    def test_model_trouble_is_explained(self):
        class Broken(FakeChatClient):
            def chat(self, request, on_text=None):
                raise LLMError("TIMEOUT", "超时")

        self.start()
        task_runner.run(tasks.claim(self.owner), self.owner, threading.Event(), client=Broken([]))
        self.assertEqual((BackgroundTask.objects.get().status, BackgroundTask.objects.get().error), ("FAILED", "AI 没有答完，请再试一次。"))
        BackgroundTask.objects.all().delete()
        self.start()
        with patch("apps.assistant.task_runner.model_config", side_effect=LLMError("", "没有写原因")):
            task_runner.run(tasks.claim(self.owner), self.owner, threading.Event())
        self.assertIn("请联系管理员", BackgroundTask.objects.get().error)  # 不能只写“没有做成”，不写为什么

    def test_closed_queries_stay_closed_in_the_background(self):
        self.start()
        AssistantSettings.objects.update(disabled_tools=["purchase_arrivals", "purchase_needs"])
        task = self.work(use("run_flow", flow="缺料跟催"), say("这部分管理员没有开放。"), say("没有查到。"), say("没有查到。"), say("管理员没有开放采购的查询。"))
        self.assertEqual(task.status, "DONE")
        given = [item.output for call in self.client_used.calls for item in call.messages if hasattr(item, "output")]
        self.assertTrue(given)
        self.assertTrue(all("管理员没有开放" in output or "没有 run_flow" in output for output in given), given)

    def test_a_table_made_in_the_background_hangs_under_the_question(self):
        """后台里可以导出表格：他不在跟前也用得上，下载按钮就在那一问下面。"""
        self.start()
        self.work(use("export_excel", query="find_tasks"), say("导好了。"), *[say("查过了")] * 2, say("都查过了，表在下面。"))
        file = AssistantFile.objects.get(kind="EXPORT")
        self.assertEqual((file.turn_id, file.employee_id), (Turn.objects.get().pk, self.manager.pk))


class StartingTests(TaskCase):
    def test_one_at_a_time(self):
        task = self.start()
        turn = self.answer(self.ask("再转一个"), use("start_task", goal="再看三张单", steps=STEPS), say("已经有一个在做。"))
        self.assertIn("已经有一个后台任务", turn.steps.get().result["error"])
        with self.assertRaises(IntegrityError), transaction.atomic():
            BackgroundTask.objects.create(employee=self.manager, turn=turn, goal="x")
        tasks.stop(task)
        self.answer(self.ask("现在转"), use("start_task", goal="再看三张单", steps=STEPS), say("转了。"))
        self.assertEqual(BackgroundTask.objects.filter(status="QUEUED").count(), 1)

    def test_off_by_default_and_not_while_testing(self):
        self.assertIn("start_task", default_disabled_tools())
        turn = self.answer(self.ask("后台跑", employee=self.follower, tester=self.manager.user), use("start_task", goal="看三张单", steps=STEPS), say("不行。"))
        self.assertIn("测试", turn.steps.get().result["error"])

    def test_the_next_question_knows_the_result(self):
        self.start()
        conversation = Turn.objects.get().conversation

        def told():
            return next(json.loads(item.output) for item in build_history(conversation, Turn(number=99), Redactor()) if hasattr(item, "output"))["later"]

        self.assertIn("0/3 步", told())
        self.work(*[say("查过了")] * 3, say("HT90002 缺坐垫布 600 米。"))
        self.assertIn("做完了", told())
        self.assertIn("HT90002 缺坐垫布 600 米", told())
        Turn.objects.update(finished_at=timezone.now() - timedelta(hours=2))
        self.assertIn("HT90002 缺坐垫布 600 米", told())  # 隔久了也还知道转过后台

    def test_old_conversations_with_a_running_task_are_kept(self):
        self.start()
        conversation = Turn.objects.get().conversation
        type(conversation).objects.update(last_turn_at=timezone.now() - timedelta(days=400))
        services.clean_up()
        self.assertTrue(BackgroundTask.objects.exists())
        BackgroundTask.objects.update(status="DONE")
        services.clean_up()
        self.assertFalse(BackgroundTask.objects.exists())

    def test_summary_runner_never_searches(self):
        fake = FakeChatClient([say("只写不查")])
        result = AgentRunner(fake, self.manager.pk, redactor=Redactor(), limits=task_runner.SUMMARY).ask("汇总")
        self.assertEqual((result.text, fake.calls[0].tools, len(fake.calls)), ("只写不查", (), 1))


class NoticeTests(TaskCase):
    def test_only_he_gets_it_and_only_in_the_erp(self):
        self.start()
        task = self.work(*[say("查过了")] * 3, say("HT90002 缺坐垫布。"))
        recipient = NotificationRecipient.objects.get(event__event_code="ASSISTANT_TASK")
        self.assertEqual(recipient.employee_id, self.manager.pk)
        self.assertEqual(list(NotificationDelivery.objects.filter(recipient=recipient).values_list("channel", flat=True)), ["IN_APP"])
        shown = recipient_payload(recipient, self.manager.user)
        self.assertEqual((shown["event_name"], shown["title"], shown["target_accessible"]), ("企业智能体", "企业智能体：你交代的事做完了", True))
        self.assertEqual((shown["target"]["route_name"], shown["target"]["object_id"]), ("assistant-mine", str(task.turn.conversation_id)))
        self.assertNotIn("坐垫布", shown["body"])  # 通知里不写查到的内容
        self.assertFalse(recipient_payload(recipient, self.follower.user)["target_accessible"])
        task.turn.conversation.delete()
        self.assertEqual(recipient_payload(recipient, self.manager.user)["title"], "通知内容不可访问")


class TaskApiTests(ApiCase):
    def make(self, employee):
        conversation = services.Conversation.objects.create(employee=employee, title="t", last_turn_at=timezone.now())
        turn = Turn.objects.create(conversation=conversation, number=1, question="q", status="DONE", stop_reason="limit")
        return BackgroundTask.objects.create(employee=employee, turn=turn, goal="看三张单", steps=[{"title": "一", "state": "DONE", "note": "里面查到的"}, {"title": "二", "state": "WAITING", "note": ""}])

    def test_progress_comes_with_the_turn_and_only_he_can_stop_it(self):
        task = self.make(Employee.objects.get(pk=self.people["manager"]))
        shown = self.boss.get(f"{BASE}poll/", {"turn": task.turn_id}).data["data"]
        self.assertEqual((shown["unfinished"], shown["tasks"][0]["active"], [step["state"] for step in shown["tasks"][0]["steps"]]), (True, True, ["DONE", "WAITING"]))
        self.assertNotIn("里面查到的", json.dumps(shown, ensure_ascii=False, default=str))
        self.assertEqual(self.staff.post(f"{BASE}tasks/{task.pk}/stop/").status_code, 404)
        self.assertEqual(self.boss.post(f"{BASE}tasks/{task.pk}/stop/").data["data"]["status"], "STOPPED")

    def test_the_button_only_when_it_is_open(self):
        AssistantSettings.objects.update(enabled=True, disabled_tools=["start_task"])
        self.assertFalse(self.boss.get(f"{BASE}status/").data["data"]["runs_tasks"])
        AssistantSettings.objects.update(disabled_tools=[])
        self.assertTrue(self.boss.get(f"{BASE}status/").data["data"]["runs_tasks"])

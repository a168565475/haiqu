"""盯单：五种条件由程序判断；满足了通知一次就结束；盯不了了也要说，不能悄悄停。"""
import json
import threading
import time
from datetime import timedelta
from decimal import Decimal
from unittest.mock import Mock, patch

from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.assistant import watch_runner, watches
from apps.assistant.actor import ToolTimeout, actor_for
from apps.assistant.evaluation.scoring import own_numbers
from apps.assistant.history import build_history
from apps.assistant.models import AssistantSettings, Turn, Watch, default_disabled_tools
from apps.assistant.redactor import Redactor
from apps.assistant.tools import TOOLS, available_tools, execute_tool
from apps.assistant.worker import Worker
from apps.outsourcing.models import TubeOutsourcingOrder
from apps.procurement.models import PurchaseOrder
from apps.production_tasks.models import ProductionTask
from apps.wecom.models import NotificationDelivery, NotificationEvent
from apps.wecom.notification_selectors import recipient_payload

from .test_api import BASE, ApiCase, allow
from .test_runner import say, use

ARRIVAL, RETURN, STATUS, DUE, MATERIAL = "ARRIVAL", "RETURN", "STATUS", "DUE", "MATERIAL"


class WatchCase(ApiCase):
    def setUp(self):
        """钟固定从当天中午走起：这些测试会往后拨几十分钟，夜里跑会跨过半夜，“今天要交”变成“超期 1 天”。"""
        super().setUp()
        real = timezone.now
        shift = timezone.localtime().replace(hour=12, minute=0, second=0, microsecond=0) - real()
        clock = patch("django.utils.timezone.now", lambda: real() + shift)
        clock.start()
        self.addCleanup(clock.stop)

    def start(self, kind=ARRIVAL, number="HT90002", who="manager", **args):
        turn = self.ask("到了告诉我", employee=self.person(who))
        result = execute_tool(self.people[who], "watch", json.dumps({"action": "START", "kind": kind, "task_number": number, **args}), turn_id=turn.pk)
        turn.status = "DONE"
        turn.save(update_fields=["status"])
        return result.result

    def person(self, who):
        from apps.organizations.models import Employee

        employee = Employee.objects.get(pk=self.people[who])
        allow(employee, "use_assistant")
        return employee

    def watch(self, *args, **options) -> Watch:
        result = self.start(*args, **options)
        self.assertIn("data", result, result)
        return Watch.objects.latest("created_at")

    def later(self, minutes=11):
        """过一会儿，后台再看一遍。"""
        now = timezone.now() + timedelta(minutes=minutes)
        with patch("apps.assistant.watch_runner.timezone.now", return_value=now):
            watch_runner.run_due(threading.Event())

    def settled(self, watch):
        watch.refresh_from_db()
        return watch.status, watch.result

    def notices(self):
        return list(NotificationEvent.objects.filter(object_type="assistant.Watch").order_by("created_at").values_list("rendered_title", "rendered_body"))

    def arrive(self, number, quantity=None):
        rows = watches.queries.arrival_rows

        def arrived(**options):
            found = rows(**options)
            for row in found:
                if row["task_number"] == number:
                    row["received_quantity"] = quantity or row["ordered_quantity"]
                    row["unreceived_quantity"] = "0" if quantity is None else str(float(row["ordered_quantity"]) - float(quantity))
            return found

        return patch.object(watches.queries, "arrival_rows", arrived)


class FiveKindsTests(WatchCase):
    def test_goods_arrive(self):
        watch = self.watch(ARRIVAL, material="布")
        self.assertEqual(watch.what, "HT90002 的坐垫布到齐")
        self.later()
        self.assertEqual(self.settled(watch), ("ACTIVE", ""))
        with self.arrive("HT90002", "300"):  # 只到一半，不算
            self.later(22)
        self.assertEqual(self.settled(watch), ("ACTIVE", ""))
        with self.arrive("HT90002"):
            self.later(33)
        status, text = self.settled(watch)
        self.assertEqual((status, text), ("DONE", "HT90002 的坐垫布到齐了，一共 600 米"))
        day = timezone.localdate()
        self.assertEqual(self.notices(), [(f"企业智能体：{text}", f"你 {day.month} 月 {day.day} 日让我盯的。")])  # 标题直接说结果

    def test_outsourced_parts_come_back(self):
        watch = self.watch(RETURN, "HT90001")
        self.assertEqual(watch.what, "HT90001 的示例喷塑回齐")
        self.later()
        self.assertEqual(self.settled(watch)[0], "ACTIVE")
        with patch.object(watches.queries, "outside", return_value=([], {"all_outside": 0}, ())):
            TubeOutsourcingOrder.objects.update(status="PENDING_DISPATCH")  # 发货数被更正，退回待外发：不在“没回齐”里，但没有回齐
            self.later(22)
            self.assertEqual(self.settled(watch), ("ACTIVE", ""))
            TubeOutsourcingOrder.objects.update(status="COMPLETED")
            self.later(33)
        self.assertEqual(self.settled(watch), ("DONE", "HT90001 的示例喷塑回齐了（示例明亮喷塑厂）"))

    def test_a_task_changes(self):
        watch, target = self.watch(STATUS, "HT90001"), self.watch(STATUS, "HT90003-1", status="COMPLETED")
        self.assertEqual((watch.what, target.what), ("HT90001 的状态有变化", "HT90003-1 变成已完成"))
        self.later()
        self.assertEqual({row.status for row in Watch.objects.all()}, {"ACTIVE"})
        ProductionTask.objects.filter(task_number__in=["HT90001", "HT90003-1"]).update(status="PAUSED")
        self.later(22)
        self.assertEqual(self.settled(watch), ("DONE", "HT90001 从生产中变成了已暂停"))
        self.assertEqual(self.settled(target)[0], "ACTIVE")  # 等的是完成，暂停不算
        ProductionTask.objects.filter(task_number="HT90003-1").update(status="CANCELLED")
        self.later(33)
        self.assertEqual(self.settled(target), ("ENDED", "HT90003-1 已取消，等不到“已完成”了"))

    def test_the_delivery_date_comes_near(self):
        watch = self.watch(DUE, "HT90003-1", days=3)
        day = ProductionTask.objects.get(task_number="HT90003-1").delivery_date
        self.assertEqual(watch.what, "HT90003-1 交期前 3 天还没完工")
        self.later()
        self.assertEqual(self.settled(watch)[0], "ACTIVE")
        ProductionTask.objects.filter(task_number="HT90003-1").update(delivery_date=timezone.localdate() + timedelta(days=2))
        self.later(22)
        self.assertEqual(self.settled(watch)[0], "DONE")
        self.assertRegex(self.settled(watch)[1], r"^HT90003-1 还有 2 天要交（\d{4}-\d\d-\d\d），还没完工，现在是生产中$")
        today = self.watch(DUE, "HT90003-2", days=3)
        ProductionTask.objects.filter(task_number="HT90003-2").update(delivery_date=timezone.localdate())
        self.later(33)
        self.assertTrue(self.settled(today)[1].startswith("HT90003-2 今天要交"))
        ProductionTask.objects.filter(task_number="HT90003-1").update(delivery_date=day)
        done = self.watch(DUE, "HT90003-1", days=5)
        ProductionTask.objects.filter(task_number="HT90003-1").update(status="COMPLETED")
        self.later(44)
        self.assertEqual(self.settled(done), ("DONE", "HT90003-1 已完成，不用再盯交期了"))

    def test_shortages_are_gone(self):
        watch = self.watch(MATERIAL, "HT90001")
        self.assertEqual(watch.what, "HT90001 缺的料领齐")
        self.later()
        self.assertEqual(self.settled(watch)[0], "ACTIVE")
        with patch.object(watches.queries, "_section", return_value=({"shortages": {"items": []}}, ())), patch.object(watches, "_issued", return_value={pk: Decimal(need) for pk, need in watch.state["needs"].items()}):
            self.later(22)
        self.assertEqual(self.settled(watch), ("DONE", "HT90001 缺的料领齐了：圆管"))

    def test_a_shortage_that_cannot_be_worked_out_is_not_issued(self):
        """BOM 改了还没确认，缺的那几行会消失。没有真的领够，不能说领齐了。"""
        watch = self.watch(MATERIAL, "HT90001")
        gone = ({"shortages": {"items": []}}, ("HT90001：部分物料缺少已确认的 BOM 或换算依据，缺口只含可核算行。",))
        need, = watch.state["needs"].items()
        with patch.object(watches.queries, "_section", return_value=gone):
            self.later()
            self.assertEqual(self.settled(watch), ("ACTIVE", ""))
            with patch.object(watches, "_issued", return_value={need[0]: Decimal(need[1])}):
                self.later(22)
        self.assertEqual(self.settled(watch)[0], "DONE")

    def test_no_longer_needed_is_not_issued(self):
        """BOM 里删了这种料、用量改小了，也不缺了，但不是领齐。"""
        watch = self.watch(MATERIAL, "HT90001")
        with patch.object(watches.queries, "_section", return_value=({"shortages": {"items": []}}, ())):
            self.later()
        self.assertEqual(self.settled(watch), ("DONE", "HT90001 原来缺的圆管现在不缺了：不是领齐了，是用量改了，或这种料不用了"))

    def test_a_paused_order_is_said_to_be_paused(self):
        watch = self.watch(ARRIVAL, "HT90002")
        ProductionTask.objects.filter(task_number="HT90002").update(status="PAUSED")
        with self.arrive("HT90002"):
            self.later()
        self.assertEqual(self.settled(watch)[1], "HT90002 的坐垫布到齐了，一共 600 米。这张单现在暂停中")


class NothingToWatchTests(WatchCase):
    def test_what_cannot_be_watched_is_said(self):
        for args, reason in (((ARRIVAL, "HT90003-2"), "还没有下过这样的采购单"), ((ARRIVAL, "HT99999"), "没有查到"), ((RETURN, "HT90002"), "没有还没回齐的外发"), ((STATUS, "HT99999"), "没有查到"),
                             ((STATUS, "HT90005"), "已经完成或取消"), ((MATERIAL, "HT90005"), "没有查到能核算的缺料"), ((DUE, "HT90001"), "已经到了要提醒的时候")):
            with self.subTest(args=args):
                self.assertIn(reason, self.start(*args).get("error", ""))
        with self.arrive("HT90002"):  # 布已经到了，直接告诉他
            self.assertIn("HT90002 的坐垫布已经到齐了", self.start(ARRIVAL, "HT90002", material="布")["error"])
        self.assertIn("没有查到", self.start(STATUS, "HT90002", who="follower")["error"])  # 不是他跟的单，看不到就不建
        TubeOutsourcingOrder.objects.update(status="PENDING_DISPATCH")
        with patch.object(watches.queries, "outside", return_value=([], {"all_outside": 0}, ())):
            self.assertIn("还没发出去", self.start(RETURN, "HT90001")["error"])
        self.assertIn("已经是生产中", self.start(STATUS, "HT90001", status="IN_PRODUCTION")["error"])
        self.assertFalse(Watch.objects.exists())

    def test_only_with_the_right_to_look(self):
        self.assertIn("没有权限", self.start(ARRIVAL, "HT90002", who="outsourcer")["error"])
        self.assertIn("没有权限", self.start(RETURN, "HT90001", who="buyer")["error"])
        AssistantSettings.objects.update(disabled_tools=["purchase_arrivals"])
        turn = self.ask()
        result = execute_tool(self.people["manager"], "watch", json.dumps({"action": "START", "kind": ARRIVAL, "task_number": "HT90002"}), turn_id=turn.pk, disabled=["purchase_arrivals"])
        self.assertIn("管理员没有开放", result.result["error"])

    def test_not_for_someone_else(self):
        turn = self.ask()
        result = execute_tool(self.people["manager"], "watch", json.dumps({"action": "START", "kind": STATUS, "task_number": "HT90001"}), turn_id=turn.pk, tester_id=self.people["director"])
        self.assertIn("测试", result.result["error"])

    def test_twenty_at_most_and_not_twice(self):
        self.watch(STATUS, "HT90001")
        self.assertIn("已经在盯", self.start(STATUS, "HT90001")["error"])
        with self.assertRaises(IntegrityError), transaction.atomic():
            Watch.objects.create(employee=self.manager, kind=STATUS, task_number="HT90001", what="HT90001 的状态有变化", next_at=timezone.now(), expires_at=timezone.now())
        Watch.objects.bulk_create([Watch(employee=self.manager, kind=STATUS, task_number=f"HT8{index}", what=str(index), next_at=timezone.now(), expires_at=timezone.now() + timedelta(days=9)) for index in range(19)])
        self.assertIn("最多同时盯 20 件", self.start(STATUS, "HT90003-1")["error"])


class NeverSilentTests(WatchCase):
    def test_told_once_even_if_the_worker_dies(self):
        """通知和“盯完了”是同一次存盘：中途没了就都没有，下次重来，不漏也不重复。"""
        watch = self.watch(ARRIVAL)
        with self.arrive("HT90002"):
            with patch("apps.assistant.watch_runner.tell_about", side_effect=SystemExit), self.assertRaises(SystemExit):
                self.later()
            self.assertEqual((self.settled(watch)[0], self.notices()), ("ACTIVE", []))
            for minutes in (12, 23, 34):
                self.later(minutes)
        self.assertEqual((self.settled(watch)[0], len(self.notices())), ("DONE", 1))
        self.assertEqual(NotificationDelivery.objects.filter(recipient__event__object_type="assistant.Watch").values_list("channel", flat=True).get(), "IN_APP")  # 不发企业微信

    def test_a_round_does_not_go_on_for_ever(self):
        """看太久就先停，剩下的下一轮接着看：同一个线程还要出简报。"""
        self.watch(STATUS, "HT90001")
        self.watch(STATUS, "HT90003-1")
        Watch.objects.update(next_at=timezone.now())
        with patch("apps.assistant.watch_runner.time", Mock(monotonic=Mock(side_effect=[0, 1, 1, 1, 500]))):
            self.assertEqual(watch_runner.run_due(threading.Event()), 1)
        self.assertEqual(watch_runner.due().count(), 1)
        self.assertEqual(watch_runner.run_due(threading.Event()), 1)

    def test_nothing_goes_to_wecom(self):
        self.watch(ARRIVAL)
        self.watch(STATUS, "HT90001")
        ProductionTask.objects.filter(task_number="HT90001").update(status="PAUSED")
        self.later()
        self.later(29 * 24 * 60 + 60)  # 快到期的提醒也一样
        self.assertEqual(len(self.notices()), 2)
        self.assertEqual(list(NotificationDelivery.objects.filter(recipient__event__object_type="assistant.Watch").values_list("channel", flat=True)), ["IN_APP"] * 2)

    def test_gone_documents_and_lost_rights_are_told(self):
        bought, returned, changed = self.watch(ARRIVAL), self.watch(RETURN, "HT90001"), self.watch(STATUS, "HT90001", who="planner")
        PurchaseOrder.objects.filter(production_task__task_number="HT90002").update(status="DRAFT")
        TubeOutsourcingOrder.objects.update(status="CANCELLED")
        ProductionTask.objects.filter(task_number="HT90001").update(archived_at=timezone.now())
        self.later()
        for watch, reason in ((bought, "查不到了"), (returned, "取消了"), (changed, "查不到了")):
            status, text = self.settled(watch)
            self.assertEqual(status, "ENDED")
            self.assertIn(reason, text)
        self.assertEqual(len(self.notices()), 3)

    def test_what_he_may_no_longer_see_is_not_taken_for_done(self):
        """外发单从他看得到的范围里消失了，不能说成“回齐了”。"""
        watch = self.watch(RETURN, "HT90001")
        with patch.object(watches.queries, "outside", return_value=([], {"all_outside": 0}, ())), patch.object(watches, "_visible_outsourcing", return_value=TubeOutsourcingOrder.objects.none()):
            self.later()
        self.assertEqual(self.settled(watch)[0], "ENDED")
        self.assertNotIn("回齐了", self.settled(watch)[1])

    def test_closed_queries_end_it_and_the_main_switch_only_pauses(self):
        watch = self.watch(ARRIVAL)
        AssistantSettings.objects.update(enabled=False)
        self.later()
        self.assertEqual(self.settled(watch)[0], "ACTIVE")
        AssistantSettings.objects.update(enabled=True, disabled_tools=["purchase_arrivals"])
        self.later(22)
        self.assertEqual(self.settled(watch)[0], "ENDED")
        self.assertIn("管理员", self.settled(watch)[1])

    def test_trouble_is_tried_again_and_given_up_after_a_day(self):
        watch, other = self.watch(ARRIVAL), self.watch(STATUS, "HT90001")
        ProductionTask.objects.filter(task_number="HT90001").update(status="PAUSED")
        with patch.object(watches.queries, "arrivals", side_effect=ToolTimeout("太久")):
            self.later()
            self.assertEqual((self.settled(watch)[0], self.settled(other)[0]), ("ACTIVE", "DONE"))  # 一件查不了，不耽误别的
            self.later(12 * 60)
            self.assertEqual(self.settled(watch)[0], "ACTIVE")
            self.later(25 * 60)
        self.assertEqual(self.settled(watch)[0], "ENDED")
        self.assertIn("一直查不了", self.settled(watch)[1])

    def test_reminded_a_day_before_and_told_when_it_runs_out(self):
        watch = self.watch(ARRIVAL)
        for _ in range(2):  # 只提醒一次
            self.later(29 * 24 * 60 + 60)
            self.later(29 * 24 * 60 + 80)
        self.assertEqual([title for title, _ in self.notices()], ["企业智能体：HT90002 的坐垫布到齐，还没等到"])
        self.boss.post(f"{BASE}watches/{watch.pk}/renew/")
        watch.refresh_from_db()
        self.assertLess(watch.expires_at - timezone.now(), timedelta(days=30, minutes=1))  # 从现在起 30 天，点几次都一样，不会越叠越长
        self.later(31 * 24 * 60)
        self.assertEqual(self.settled(watch), ("EXPIRED", "盯了这么久还没等到，已经到期，不再盯了"))

    def test_pressing_renew_while_it_is_being_looked_at_counts(self):
        watch = self.watch(ARRIVAL)
        Watch.objects.update(expires_at=timezone.now() - timedelta(minutes=1))
        looked = watches.look

        def look(actor, row):
            watches.renew(row)
            return looked(actor, row)

        with patch.object(watch_runner, "look", look):
            self.later()
        self.assertEqual((self.settled(watch)[0], self.notices()), ("ACTIVE", []))

    def test_someone_who_may_no_longer_use_it(self):
        watch = self.watch(ARRIVAL, who="buyer")
        self.person("buyer").user.user_permissions.clear()
        self.later()
        self.assertEqual((self.settled(watch)[0], self.notices()), ("ENDED", []))
        self.assertIn("不能使用", self.settled(watch)[1])

    def test_someone_who_left_is_not_watched_for(self):
        watch = self.watch(ARRIVAL)
        self.manager.user.is_active = False
        self.manager.user.save(update_fields=["is_active"])
        self.later()
        self.assertEqual((self.settled(watch)[0], self.notices()), ("ENDED", []))


class WorkerTests(WatchCase):
    def test_one_round_at_a_time_and_only_when_something_is_due(self):
        worker, pool = Worker(client=object()), Mock()
        self.assertFalse(worker.look_at_watches(pool))
        self.watch(ARRIVAL)
        self.assertFalse(worker.look_at_watches(pool))  # 还没到时间
        Watch.objects.update(next_at=timezone.now())
        AssistantSettings.objects.update(enabled=False)
        self.assertFalse(worker.look_at_watches(pool))
        AssistantSettings.objects.update(enabled=True)
        self.assertTrue(worker.look_at_watches(pool))
        self.assertFalse(worker.look_at_watches(pool))  # 上一轮没看完
        pool.submit.assert_called_once()
        with patch("apps.assistant.worker.watch_runner.run_due", side_effect=ValueError), patch("apps.assistant.worker.connection"), patch("apps.assistant.worker.close_old_connections"):
            worker._look()  # 出错也要让出位子
        worker._rest_until = 0.0
        self.assertTrue(worker.look_at_watches(pool))
        worker._looking, worker._rest_until = False, time.monotonic() + 60
        self.assertFalse(worker.look_at_watches(pool))  # 上一轮看得久，先歇一会儿


class TalkingAndPageTests(WatchCase):
    def test_he_is_told_which_orders_are_meant(self):
        self.assertIn("以后新下的采购单不算", self.start(ARRIVAL)["data"]["how"])
        self.assertNotIn("采购单", self.start(STATUS, "HT90001")["data"]["how"])

    def test_list_and_stop_in_the_conversation(self):
        self.watch(ARRIVAL)
        self.watch(STATUS, "HT90001")
        listed = execute_tool(self.people["manager"], "watch", json.dumps({"action": "LIST"})).result["data"]
        self.assertEqual({row["watching"] for row in listed}, {"HT90002 的坐垫布到齐", "HT90001 的状态有变化"})
        self.assertEqual(execute_tool(self.people["follower"], "watch", json.dumps({"action": "LIST"})).result["data"], [])
        stopped = execute_tool(self.people["manager"], "watch", json.dumps({"action": "STOP", "task_number": "HT90002"})).result["data"]
        self.assertEqual(stopped["stopped"], ["HT90002 的坐垫布到齐"])
        self.assertIn("没有在盯", execute_tool(self.people["manager"], "watch", json.dumps({"action": "STOP", "task_number": "HT90002"})).result["error"])
        self.assertEqual(Watch.objects.filter(status="ACTIVE").count(), 1)

    def test_the_next_question_knows_what_came_of_it(self):
        turn = self.answer(self.ask("布到了告诉我"), use("watch", action="START", kind=ARRIVAL, task_number="HT90002"), say("好，替你盯着。"))
        with self.arrive("HT90002"):
            self.later()
        told = next(json.loads(item.output) for item in build_history(turn.conversation, Turn(number=99), Redactor()) if hasattr(item, "output"))["later"]
        self.assertRegex(told, r"等到了：HT90002 的坐垫布到齐了，一共 600 米$")

    def test_the_page_shows_and_stops_only_his_own(self):
        watch = self.watch(ARRIVAL)
        shown = self.boss.get(BASE + "watches/").data["data"]
        self.assertEqual([(row["what"], row["active"]) for row in shown], [("HT90002 的坐垫布到齐", True)])
        self.assertEqual(self.boss.get(BASE + "poll/", {"turn": watch.turn_id}).data["data"]["watches"][0]["id"], str(watch.pk))
        self.assertEqual(self.staff.get(BASE + "watches/").data["data"], [])
        self.assertEqual(self.staff.post(f"{BASE}watches/{watch.pk}/stop/").status_code, 404)
        self.assertEqual(self.boss.post(f"{BASE}watches/{watch.pk}/stop/").data["data"]["status"], "CANCELLED")
        self.later()
        self.assertEqual(self.notices(), [])

    def test_the_notice_opens_the_conversation_for_him_alone(self):
        watch = self.watch(ARRIVAL)
        with self.arrive("HT90002"):
            self.later()
        recipient = NotificationEvent.objects.get(object_type="assistant.Watch").recipients.get()
        self.assertEqual(recipient.event.target["object_id"], str(watch.turn.conversation_id))
        self.assertIn("到齐了", json.dumps(recipient_payload(recipient, self.manager.user), ensure_ascii=False, default=str))
        self.assertNotIn("到齐了", json.dumps(recipient_payload(recipient, self.follower.user), ensure_ascii=False, default=str))

    def test_it_goes_on_after_the_conversation_is_deleted(self):
        watch = self.watch(ARRIVAL)
        self.assertEqual(self.boss.delete(f"{BASE}conversations/{watch.turn.conversation_id}/").status_code, 204)
        with self.arrive("HT90002"):
            self.later()
        self.assertEqual(self.settled(watch)[0], "DONE")
        self.assertEqual(NotificationEvent.objects.get(object_type="assistant.Watch").target["object_id"], "00000000-0000-0000-0000-000000000000")

    def test_no_prices_and_no_erp_numbers(self):
        for args in ((ARRIVAL, "HT90002"), (RETURN, "HT90001"), (MATERIAL, "HT90001")):
            text = json.dumps(self.start(*args), ensure_ascii=False)
            self.assertEqual(own_numbers(text), [])
            self.assertNotIn("3.17", text)

    def test_off_until_the_manager_opens_it(self):
        self.assertIn("watch", default_disabled_tools())
        self.assertNotIn("watch", available_tools(actor_for(self.people["manager"]), default_disabled_tools()))
        self.assertNotIn("watch", available_tools(actor_for(self.people["nobody"])))
        self.assertTrue(TOOLS["watch"].topic)

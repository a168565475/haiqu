"""每日简报和定时：到点报一次；和上次一样的不逐条重复；停了几天不一口气补；都由程序写，不问模型。"""
import json
import threading
from datetime import datetime, time, timedelta
from types import SimpleNamespace
from unittest.mock import patch

from django.test import SimpleTestCase
from django.utils import timezone

from apps.assistant import schedule_runner, schedules, services
from apps.assistant.actor import ToolTimeout, actor_for
from apps.assistant.evaluation.scoring import own_numbers
from apps.assistant.flows import FLOWS
from apps.assistant.models import AssistantSettings, Conversation, Schedule, Turn, default_disabled_tools
from apps.assistant.tools import available_tools, execute_tool
from apps.production_tasks.models import ProductionTask
from apps.wecom.models import NotificationDelivery, NotificationEvent
from apps.wecom.notification_selectors import recipient_payload

from .test_api import BASE, ApiCase, allow
from .test_runner import say

BRIEF, BUY, OUT = "BRIEF", "MATERIALS", "OUTSOURCING"
DAY = timedelta(days=1)


def at(day, hour, minute=0):
    return timezone.make_aware(datetime.combine(day, time(hour, minute)))


class NextTimeTests(SimpleTestCase):
    def test_only_the_days_he_said(self):
        monday = datetime(2026, 12, 28).date()
        for days, now, expected in (
            ([], at(monday, 7), at(monday, 8)), ([], at(monday, 8), at(monday + DAY, 8)), ([1], at(monday, 9), at(monday + 7 * DAY, 8)),
            ([3, 6], at(monday, 9), at(monday + 2 * DAY, 8)), ([3, 6], at(monday + 2 * DAY, 9), at(monday + 5 * DAY, 8))):
            with self.subTest(days=days, now=now):
                self.assertEqual(schedules.next_time(time(8), days, now), expected)


class ScheduleCase(ApiCase):
    def setUp(self):
        super().setUp()
        self.today = timezone.localdate()

    def set(self, what=BRIEF, who="manager", clock="08:00", **args):
        turn = self.ask("每天早上八点报一下", employee=self.person(who))
        result = execute_tool(self.people[who], "schedule", json.dumps({"action": "SET", "what": what, "time": clock, **args}), turn_id=turn.pk).result
        Turn.objects.filter(pk=turn.pk).update(status="DONE")
        return result

    def person(self, who):
        from apps.organizations.models import Employee

        employee = Employee.objects.get(pk=self.people[who])
        allow(employee, "use_assistant")
        return employee

    def schedule(self, *args, **options) -> Schedule:
        result = self.set(*args, **options)
        self.assertIn("data", result, result)
        row = Schedule.objects.latest("created_at")
        Schedule.objects.filter(pk=row.pk).update(next_at=at(self.today + DAY, 8))  # 不管现在几点，都从明天早上开始
        row.refresh_from_db()
        return row

    def clock(self, days=1, hour=8, minute=1):
        """到了那天那个时候，后台看一遍。只有排时间的那部分觉得过了几天，单子还是今天的样子。"""
        now = at(self.today + days * DAY, hour, minute)
        with patch("apps.assistant.schedule_runner.timezone", SimpleNamespace(now=lambda: now, localtime=timezone.localtime, localdate=timezone.localdate)):
            schedule_runner.run_due(threading.Event())

    def reports(self):
        return [turn.answer for turn in Turn.objects.filter(question__in=[label for label in schedules.LABELS.values()]).order_by("created_at")]


class ReportTests(ScheduleCase):
    def test_a_briefing_says_what_the_pages_say(self):
        self.schedule()
        self.clock()
        text, = self.reports()
        todos = execute_tool(self.people["manager"], "my_todos", "{}").result["data"]["summary"]
        self.assertIn(todos, text)
        for flow in FLOWS:
            summary = execute_tool(self.people["manager"], "run_flow", json.dumps({"flow": flow})).result["data"]["summary"]
            self.assertIn(summary, text, flow)
        self.assertIn("HT90001", text)
        advice = [line for line in text.splitlines() if line.startswith(("- 催", "- 给 "))]
        self.assertEqual(len(advice), len(set(advice)))  # 几个检查都提到的，只说一遍
        self.assertEqual(own_numbers(text), [])
        for word in ("3.17", "88.66", "示例咖啡"):
            self.assertNotIn(word, text)

    def test_only_what_he_may_see(self):
        self.schedule(who="buyer")
        self.clock()
        text, = self.reports()
        self.assertIn("还有料没到或没买", text)
        self.assertNotIn("明亮喷塑", text)
        self.assertNotIn("超期没回的外发", text)

    def test_the_same_things_are_not_read_out_again(self):
        self.schedule(BUY)
        with patch("apps.assistant.schedules.timezone.localdate", return_value=self.today):  # 数据没动、日子也不算过去：连报 5 天
            for days in range(1, 6):
                self.clock(days)
        first, second, *others = self.reports()
        self.assertIn("HT90001", first)
        self.assertEqual({second}, set(others))
        self.assertRegex(second, r"^和上次一样，没有新情况。一共 \d+ 张生产任务单还有料没到或没买")
        self.assertNotIn("建议", second)

    def test_goods_that_become_late_are_a_change(self):
        """单子没人动，日子到了，“快到了”变成“逾期没到”，这是新情况。"""
        self.schedule(BUY)
        self.clock(1)
        with patch("django.utils.timezone.now", return_value=at(self.today + 4 * DAY, 8, 1)):
            schedule_runner.run_due(threading.Event())
        self.assertRegex(self.reports()[1], r"有变化：.*HT90002（原来.*快到了 1 笔.*，现在逾期没到 1 笔")

    def test_what_is_new_and_what_is_gone(self):
        self.schedule(BUY)
        self.clock(1)
        ProductionTask.objects.filter(task_number="HT90002").update(status="PAUSED")  # 暂停的不算进来
        self.clock(2)
        ProductionTask.objects.filter(task_number="HT90002").update(status="IN_PRODUCTION")
        self.clock(3)
        _, less, more = self.reports()
        self.assertIn("上次有、这次没有了：HT90002", less)
        self.assertIn("新的：HT90002", more)
        self.assertIn("和上次一样的", more)

    def test_closed_todos_are_left_out(self):
        self.schedule()
        AssistantSettings.objects.update(disabled_tools=["my_todos"])
        self.clock()
        self.assertNotIn("等着你办的", self.reports()[0])
        self.assertIn("缺料跟催", self.reports()[0])

    def test_reports_nobody_went_on_with_are_cleared_after_two_weeks(self):
        self.schedule(BUY)
        self.clock(1)
        self.clock(2)
        asked, silent = Conversation.objects.filter(turns__question="缺料跟催").order_by("created_at")
        self.answer(self.ask("第一张单缺什么？", conversation_id=asked.pk), say("缺六角螺丝。"))
        Conversation.objects.update(last_turn_at=timezone.now() - timedelta(days=15))
        services.clean_up()
        self.assertTrue(Conversation.objects.filter(pk=asked.pk).exists())
        self.assertFalse(Conversation.objects.filter(pk=silent.pk).exists())

    def test_he_can_go_on_asking(self):
        self.schedule(BUY)
        self.clock()
        turn = Turn.objects.get(question="缺料跟催")
        self.assertEqual((turn.status, turn.conversation.employee_id, turn.cost_usd or 0), ("DONE", self.manager.pk, 0))
        self.assertIn("HT90001", turn.links)
        again = self.answer(self.ask("第一张单缺什么？", conversation_id=turn.conversation_id), say("缺六角螺丝。"))
        self.assertIn(turn.answer[:20], str(self.fake.calls[0].messages))
        self.assertEqual(again.number, 2)


class OnTimeTests(ScheduleCase):
    def test_once_a_day_for_five_days(self):
        row = self.schedule()
        for day in range(1, 6):
            self.clock(day, 7, 50)
            self.clock(day, 8, 1)
            self.clock(day, 8, 20)
        self.assertEqual(len(self.reports()), 5)
        self.assertEqual(NotificationEvent.objects.filter(object_type="assistant.Schedule").count(), 5)
        row.refresh_from_db()
        self.assertEqual(row.next_at, at(self.today + 6 * DAY, 8))

    def test_after_a_stop_only_today_is_made_up(self):
        self.schedule()
        self.clock(4, 9)  # 停了三天，今天 9 点才起来
        self.assertEqual(len(self.reports()), 1)
        self.clock(6, 7)  # 又停了一天，还没到今天的点：昨天的不补
        self.assertEqual(len(self.reports()), 1)
        self.clock(6, 8, 1)
        self.assertEqual(len(self.reports()), 2)

    def test_a_worker_that_dies_leaves_nothing_half_done(self):
        self.schedule()
        before = Conversation.objects.count()
        with patch("apps.assistant.schedule_runner.tell_about", side_effect=SystemExit), self.assertRaises(SystemExit):
            self.clock()
        self.assertEqual((Conversation.objects.count(), self.reports()), (before, []))
        self.clock(1, 8, 5)
        self.assertEqual(len(self.reports()), 1)

    def test_trouble_is_tried_again_then_said(self):
        self.schedule(BUY)
        with patch.object(schedules, "write", side_effect=ToolTimeout("太久")):
            self.clock(1, 8, 1)
            self.assertEqual(NotificationEvent.objects.filter(object_type="assistant.Schedule").count(), 0)
            for minutes in (12, 23, 45):
                self.clock(1, 8, minutes)
            self.clock(1, 10, 30)
        event = NotificationEvent.objects.get(object_type="assistant.Schedule")
        self.assertIn("没有做成", event.rendered_body)
        self.clock(1, 10, 45)  # 今天不再试
        self.assertEqual(self.reports(), [])
        self.clock(2)
        self.assertEqual(len(self.reports()), 1)

    def test_it_stops_when_he_may_no_longer_look(self):
        row = self.schedule(OUT)
        AssistantSettings.objects.update(enabled=False)
        self.clock()
        row.refresh_from_db()
        self.assertTrue(row.active)  # 总开关关着只是先不跑
        AssistantSettings.objects.update(enabled=True, disabled_tools=["outsourcing_status"])
        self.clock(2)
        row.refresh_from_db()
        self.assertFalse(row.active)
        self.assertIn("停了", NotificationEvent.objects.get(object_type="assistant.Schedule").rendered_title)

    def test_it_ends_when_he_may_no_longer_use_it(self):
        row = self.schedule(BUY, who="buyer")
        self.person("buyer").user.user_permissions.clear()
        self.clock()
        row.refresh_from_db()
        self.assertEqual((row.active, self.reports()), (False, []))

    def test_nobody_is_told_after_he_left(self):
        row = self.schedule()
        self.manager.user.is_active = False
        self.manager.user.save(update_fields=["is_active"])
        self.clock()
        row.refresh_from_db()
        self.assertEqual((row.active, self.reports(), NotificationEvent.objects.filter(object_type="assistant.Schedule").count()), (False, [], 0))


class TalkingAndPageTests(ScheduleCase):
    def test_set_change_list_and_stop(self):
        first = self.schedule(BUY, days=["周一", "周四"])
        self.assertEqual((first.weekdays, first.at), ([1, 4], time(8)))
        changed = self.set(BUY, clock="17:30")["data"]
        self.assertEqual((changed["what"], changed["when"]), ("缺料跟催", "每天 17:30"))
        self.assertEqual(Schedule.objects.filter(active=True).count(), 1)  # 同一样只留一个，改时间不会变成两份
        listed = execute_tool(self.people["manager"], "schedule", json.dumps({"action": "LIST"})).result["data"]
        self.assertEqual(listed, [{"what": "缺料跟催", "when": "每天 17:30"}])
        self.assertEqual(execute_tool(self.people["manager"], "schedule", json.dumps({"action": "STOP", "what": BUY})).result["data"], {"stopped": "缺料跟催"})
        self.assertIn("没有", execute_tool(self.people["manager"], "schedule", json.dumps({"action": "STOP", "what": BUY})).result["error"])

    def test_what_cannot_be_set(self):
        self.assertIn("整点或半点", self.set(clock="07:45")["error"])
        self.assertIn("time", self.set(clock="早上八点")["error"])
        self.assertIn("没有权限", self.set(OUT, who="buyer")["error"])
        turn = self.ask()
        result = execute_tool(self.people["manager"], "schedule", json.dumps({"action": "SET", "what": BRIEF, "time": "08:00"}), turn_id=turn.pk, tester_id=self.people["director"])
        self.assertIn("测试", result.result["error"])
        self.assertFalse(Schedule.objects.exists())

    def test_the_page_shows_and_stops_only_his_own(self):
        row = self.schedule(BUY)
        shown, = self.boss.get(BASE + "schedules/").data["data"]
        self.assertEqual((shown["label"], shown["when"], shown["active"]), ("缺料跟催", "每天 08:00", True))
        self.assertEqual(self.boss.get(BASE + "poll/", {"turn": row.turn_id}).data["data"]["schedules"][0]["id"], str(row.pk))
        self.assertEqual(self.staff.get(BASE + "schedules/").data["data"], [])
        self.assertEqual(self.staff.post(f"{BASE}schedules/{row.pk}/stop/").status_code, 404)
        self.assertFalse(self.boss.post(f"{BASE}schedules/{row.pk}/stop/").data["data"]["active"])
        self.clock()
        self.assertEqual(self.reports(), [])

    def test_the_notice_opens_the_report_for_him_alone(self):
        self.schedule(BUY)
        self.clock()
        recipient = NotificationEvent.objects.get(object_type="assistant.Schedule").recipients.get()
        self.assertEqual(recipient.event.target["object_id"], str(Turn.objects.get(question="缺料跟催").conversation_id))
        self.assertEqual(list(NotificationDelivery.objects.filter(recipient=recipient).values_list("channel", flat=True)), ["IN_APP"])  # 不发企业微信
        self.assertIn("缺料跟催", json.dumps(recipient_payload(recipient, self.manager.user), ensure_ascii=False, default=str))
        self.assertNotIn("缺料跟催", json.dumps(recipient_payload(recipient, self.follower.user), ensure_ascii=False, default=str))

    def test_off_until_the_manager_opens_it(self):
        self.assertIn("schedule", default_disabled_tools())
        self.assertNotIn("schedule", available_tools(actor_for(self.people["nobody"])))

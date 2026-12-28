import json
from threading import Barrier, Thread
from unittest.mock import patch

from django.db import connection
from django.test import SimpleTestCase, TransactionTestCase, override_settings

from apps.assistant import proposals
from apps.assistant.actions import ACTIONS
from apps.assistant.actor import actor_for
from apps.assistant.batch import names_number
from apps.assistant.evaluation.demo_data import DEMO_SETTINGS, build_demo
from apps.assistant.memory import Said
from apps.assistant.models import AssistantSettings, Proposal
from apps.assistant.tools import TOOLS, execute_tool
from apps.assistant_api.models import ActionReceipt
from apps.audit.models import AuditLog
from apps.production_tasks.models import ProductionTask

from .test_api import BASE, ApiCase
from .test_work_cards import WorkCase

BOTH = ["HT90001", "HT90003-1"]
ASKED = "HT90001 和 HT90003-1 都先暂停，等客户确认颜色"
REASON = "等客户确认颜色"


class BatchCase(ApiCase):
    def setUp(self):
        super().setUp()
        AssistantSettings.objects.update(enabled_actions=list(ACTIONS))

    def pause(self, asked=ASKED, numbers=BOTH, *, shown="", listed=(), reason=REASON, change="PAUSE"):
        asked = (asked,) if isinstance(asked, str) else asked
        return execute_tool(self.people["manager"], "change_task", json.dumps({"change": change, "task_numbers": numbers, "reason": reason}),
                            said=Said(lambda text: text, asked, shown, listed=tuple(listed))).result

    def card(self, **args):
        self.assertNotIn("error", self.pause(**args))
        return Proposal.objects.latest("created_at")

    def press(self, button, proposal, items=None):
        return self.boss.post(f"{BASE}proposals/{proposal.pk}/{button}/", None if items is None else {"items": items}, format="json")

    def statuses(self, *numbers):
        found = dict(ProductionTask.objects.values_list("task_number", "status"))
        return [found[number] for number in numbers or BOTH]

    def refused(self, result, text):
        self.assertIn(text, result.get("error", ""), result)
        self.assertFalse(Proposal.objects.exists())


class WhichOnesTests(BatchCase):
    """几条一起时，名单要对得上他的话。"""

    def test_the_ones_he_named(self):
        result = self.pause()
        self.assertEqual(result["data"]["card"], "暂停生产任务 HT90001、HT90003-1")
        self.assertTrue(Proposal.objects.get().by_request)
        self.assertEqual(self.statuses(), ["IN_PRODUCTION"] * 2)

    def test_the_model_cannot_add_one(self):
        shown = "北岸花园在生产的有 HT90001、HT90003-1，另外 HT90002 是别家的。"
        self.refused(self.pause(numbers=[*BOTH, "HT90002"], shown=shown), "他没有说到：HT90002")
        self.refused(self.pause("HT90003-10 和 HT90001 都先暂停，等客户确认颜色"), "他没有说到：HT90003-1")

    def test_the_ones_just_listed(self):
        shown = "北岸花园在生产的有两张：HT90001、HT90003-1。"
        asked = "这些都先暂停，等客户确认颜色"
        self.refused(self.pause(asked), "还没有列给他看过：HT90001、HT90003-1")
        self.refused(self.pause(asked, numbers=[*BOTH, "HT90002"], shown=shown), "还没有列给他看过：HT90002")
        self.refused(self.pause("先暂停吧，等客户确认颜色", shown=shown), "没有说是哪几条")
        self.assertIn("data", self.pause(asked, shown=shown))

    def test_which_ones_by_position(self):
        shown = "在生产的有 HT90001、HT90002、HT90003-1。"
        first, second, third = "HT90001", "HT90002", "HT90003-1"
        for asked, right, wrong in (("前两张", [first, second], [second, third]), ("第一张和第三张", [first, third], [first, second]), ("后两张", [second, third], [first, second]),
                                    ("最后两张", [second, third], [first, third]), ("第一、第三张", [first, third], [first, second]), ("前两张", [first, second], [first, second, third])):
            with self.subTest(f"{asked} {wrong}"):
                self.assertIn("他说的是：", self.pause(f"{asked}先暂停，等客户确认颜色", numbers=wrong, shown=shown).get("error", ""))
                self.assertIn("data", self.pause(f"{asked}先暂停，等客户确认颜色", numbers=right, shown=shown))
        self.assertIn("他说的是 2 条", self.pause("这两张先暂停，等客户确认颜色", numbers=[first, second, third], shown=shown)["error"])

    def test_one_by_position(self):
        """只有一条也要数对：说第二张，不能报第一张。"""
        shown = "在生产的有 HT90001、HT90002、HT90003-1。"
        self.refused(self.pause("第二张先暂停，等客户确认颜色", numbers=["HT90001"], shown=shown), "他说的是：HT90002")
        self.refused(self.pause("第五张先暂停，等客户确认颜色", numbers=["HT90001"], shown=shown), "上一次只列了 3 条")
        self.assertIn("data", self.pause("第二张先暂停，等客户确认颜色", numbers=["HT90002"], shown=shown))
        self.assertIn("data", self.pause("HT90001 第一个产品颜色没定，先暂停，等客户确认颜色", numbers=["HT90001"], shown=shown))  # 点了名的不用数

    def test_position_that_cannot_be_told(self):
        asked = "前两张先暂停，等客户确认颜色"
        twice = "最急的是 HT90003-1。在生产的有 HT90001、HT90002、HT90003-1。"
        self.refused(self.pause(asked, numbers=["HT90001", "HT90002"], shown=twice), "先后列得不一样")
        self.refused(self.pause("第一张先暂停，等客户确认颜色", numbers=["HT90001"], shown="今天没有到期的单。"), "没有说过 HT90001")
        shown, card = "有 HT90001、HT90002、HT90003-1。", ("HT90003-1 休闲桌", "HT90001 折叠椅", "HT90002 沙发")
        self.refused(self.pause(asked, numbers=["HT90001", "HT90002"], shown=shown, listed=card), "列了两处、先后不一样")
        self.assertIn("data", self.pause("前两张先暂停，等客户确认颜色", numbers=["HT90001", "HT90003-1"], shown="今天要办的都在卡片上。", listed=card))

    def test_the_todo_card_counts_as_listed_but_not_as_a_request(self):
        card = ("HT90001 折叠椅 逾期", "HT90003-1 休闲桌 要暂停")
        self.assertIn("data", self.pause("这两张都先暂停，等客户确认颜色", shown="今天要办的都在卡片上。", listed=card))
        self.assertIn("没有明说要暂停", self.pause(("今天有哪些事要办，等客户确认颜色的呢", "好的"), shown="今天要办的都在卡片上。", listed=card)["error"])

    def test_the_reason_or_a_yes_comes_next(self):
        listed = "HT90001、HT90003-1 都暂停的话，原因写什么？"
        self.assertIn("data", self.pause(("HT90001 和 HT90003-1 先暂停", REASON), shown=listed))
        self.assertIn("error", self.pause(("HT90001 先暂停", REASON), shown=listed))  # 上一问只说了一张
        yes = "HT90001、HT90003-1 都在等客户确认颜色，要把这两张都暂停吗？"
        self.assertIn("data", self.pause(("HT90001 等客户确认颜色，怎么办", "好"), shown=yes))
        self.assertIn("error", self.pause(("HT90001 等客户确认颜色，怎么办", "好"), numbers=[*BOTH, "HT90002"], shown=yes))

    def test_twenty_at_most(self):
        many = [f"HT9{number:04d}" for number in range(21)]
        self.assertIn("error", self.pause("、".join(many) + " 都先暂停，等客户确认颜色", numbers=many))
        self.assertEqual(TOOLS["change_task"].parameters["properties"]["task_numbers"]["maxItems"], 20)
        actor, task = actor_for(self.people["manager"]), ProductionTask.objects.get(task_number="HT90001")
        with self.assertRaisesMessage(Exception, "最多 20 条"):
            proposals.propose(actor, "task-pause", [(task.pk, "HT90001", {"reason": REASON})] * 21)
        self.assertFalse(Proposal.objects.exists())

    def test_said_twice_is_one(self):
        self.pause("HT90001 先暂停，等客户确认颜色", numbers=["HT90001", "ht90001 "])
        self.assertEqual(Proposal.objects.get().items.count(), 1)


class OneByOneTests(BatchCase):
    def test_what_cannot_be_done_stays_on_the_card(self):
        result = self.pause("HT90001、HT90003-1 和 HT90005 都先暂停，等客户确认颜色", numbers=[*BOTH, "HT90005"])
        self.assertEqual(result["data"]["card"], "暂停生产任务 HT90001、HT90003-1")
        self.assertEqual(result["data"]["cannot"], [{"number": "HT90005", "why": "只有已接单或生产中的任务可以暂停。"}])
        proposal = Proposal.objects.get()
        self.assertEqual(self.press("confirm", proposal, [1, 3]).status_code, 400)
        self.assertEqual(self.statuses(), ["IN_PRODUCTION"] * 2)
        done = self.press("confirm", proposal, [1, 2]).data["data"]
        self.assertEqual([item["status"] for item in done["items"]], ["DONE", "DONE", "FAILED"])

    def test_nothing_can_be_done(self):
        self.refused(self.pause("HT90004 和 HT90005 都先暂停，等客户确认颜色", numbers=["HT90004", "HT90005"]), "HT90005 现在是“已完成”，不能暂停")

    def test_only_what_he_ticked(self):
        proposal = self.card()
        done = self.press("confirm", proposal, [2]).data["data"]
        self.assertEqual((done["state"], [item["status"] for item in done["items"]]), ("DONE", ["CANCELLED", "DONE"]))
        self.assertEqual(self.statuses(), ["IN_PRODUCTION", "PAUSED"])
        proposal.refresh_from_db()
        self.assertEqual(proposals.told_later(proposal), "暂停生产任务，他点了确认：HT90001 他没有选，没有执行；HT90003-1 执行了")
        # 换个勾法再点一次：看到同一个结果，不会补办
        again = self.press("confirm", proposal, [1]).data["data"]
        self.assertEqual([item["status"] for item in again["items"]], ["CANCELLED", "DONE"])
        self.assertEqual(self.statuses(), ["IN_PRODUCTION", "PAUSED"])

    def test_bad_ticks(self):
        proposal = self.card()
        for items in ([], [3], [0], ["x"], [1, 99], None):
            with self.subTest(str(items)):
                self.assertEqual(self.press("confirm", proposal, items).status_code, 400)
        self.assertEqual(self.statuses(), ["IN_PRODUCTION"] * 2)
        ignored = self.boss.post(f"{BASE}proposals/{proposal.pk}/confirm/", {"items": [1], "task_numbers": ["HT90002"], "reason": "别的"}, format="json")
        self.assertEqual(ignored.data["data"]["state"], "DONE")
        self.assertEqual(self.statuses("HT90001", "HT90002", "HT90003-1"), ["PAUSED", "IN_PRODUCTION", "IN_PRODUCTION"])
        self.assertEqual(AuditLog.objects.get(object_type="MUSE_FACTORY_OPERATION").after_data["parameters"], {"reason": REASON})

    def test_one_failure_does_not_touch_the_others(self):
        proposal = self.card()
        first = ProductionTask.objects.get(task_number="HT90001")
        ProductionTask.objects.filter(pk=first.pk).update(status="COMPLETED")
        done = self.press("confirm", proposal, [1, 2]).data["data"]
        self.assertEqual((done["state"], [item["status"] for item in done["items"]]), ("DONE", ["FAILED", "DONE"]))
        self.assertTrue(done["items"][0]["error"])
        self.assertEqual(self.statuses(), ["COMPLETED", "PAUSED"])
        proposal.refresh_from_db()
        self.assertIn("HT90001 没有执行成：", proposals.told_later(proposal))

    def test_a_crash_in_the_middle_rolls_back_only_that_one(self):
        from rest_framework.exceptions import APIException
        real, seen = ActionReceipt.objects.create, []

        def second_breaks(**values):
            seen.append(values["key"])
            if len(seen) == 2:
                raise APIException("写到一半断了")
            return real(**values)

        proposal = self.card(asked="HT90001、HT90002 和 HT90003-1 都先暂停，等客户确认颜色", numbers=["HT90001", "HT90002", "HT90003-1"])
        with patch("apps.assistant_api.write_actions.ActionReceipt.objects.create", side_effect=second_breaks):
            self.press("confirm", proposal, [1, 2, 3])
        self.assertEqual(self.statuses("HT90001", "HT90002", "HT90003-1"), ["PAUSED", "IN_PRODUCTION", "PAUSED"])
        self.assertEqual(seen, [f"assistant:{proposal.pk}:{number}" for number in (1, 2, 3)])  # 每条自己的防重复键
        logs = AuditLog.objects.filter(object_type="MUSE_FACTORY_OPERATION", after_data__proposal_id=str(proposal.pk))
        self.assertEqual(logs.count(), 2)

    def test_all_failed_then_prepared_again(self):
        proposal = self.card()
        AssistantSettings.objects.update(enabled_actions=[])
        self.assertEqual(self.press("confirm", proposal, [1, 2]).data["data"]["state"], "FAILED")
        AssistantSettings.objects.update(enabled_actions=list(ACTIONS))
        fresh = self.press("refresh", proposal).data["data"]
        self.assertEqual((fresh["state"], [item["status"] for item in fresh["items"]]), ("WAITING", ["WAITING", "WAITING"]))
        self.press("confirm", proposal, [1, 2])
        self.assertEqual(self.statuses(), ["PAUSED", "PAUSED"])

    def test_undo_only_what_was_done(self):
        proposal = self.card(asked="HT90001、HT90002 和 HT90003-1 都先暂停，等客户确认颜色", numbers=["HT90001", "HT90002", "HT90003-1"])
        self.press("confirm", proposal, [1, 3])
        reverse = self.press("undo", proposal).data["data"]
        self.assertEqual((reverse["by_request"], [item["title"] for item in reverse["items"]]), (True, BOTH))
        # 其中一张已经被别人恢复了：另一张照样能撤
        ProductionTask.objects.filter(task_number="HT90001").update(status="IN_PRODUCTION")
        done = self.boss.post(f"{BASE}proposals/{reverse['id']}/confirm/", {"items": [1, 2]}, format="json").data["data"]
        self.assertEqual([item["status"] for item in done["items"]], ["FAILED", "DONE"])
        self.assertEqual(self.statuses("HT90001", "HT90002", "HT90003-1"), ["IN_PRODUCTION"] * 3)

    def test_suggestions_are_not_ticked(self):
        """不是本人明说要办的，卡上默认不选。"""
        task = ProductionTask.objects.get(task_number="HT90001")
        self.assertFalse(proposals.propose(actor_for(self.people["manager"]), "task-pause", [(task.pk, "HT90001", {"reason": REASON})]).by_request)


class WorkBatchTests(WorkCase):
    def together(self, change, titles, asked, **args):
        return self.call("change_work", asked, change=change, numbers=[self.number(title) for title in titles], **args)

    def listed(self, *titles):
        return "；".join(f"{self.number(title)} {title}" for title in titles)

    def test_remind_the_listed_ones(self):
        titles = ("喷塑厂", "排 HT90002")
        self.refused(self.together("REMIND", titles, "还没接单的都催一下，今天必须接", words="今天必须接"), "还没有列给他看过")
        result = self.together("REMIND", titles, "这些都催一下，今天必须接", shown=self.listed(*titles), words="今天必须接")
        self.assertEqual(len(result["data"]["changes"]), 2)
        done = self.press_all([1, 2])
        self.assertEqual([item["status"] for item in done["items"]], ["DONE", "DONE"])

    def press_all(self, items):
        return self.chief.post(f"{BASE}proposals/{Proposal.objects.latest('created_at').pk}/confirm/", {"items": items}, format="json").data["data"]

    def test_by_name(self):
        self.assertIn("data", self.together("REMIND", ("沙发布", "喷塑厂"), "催一下王示例和郑示例"))
        self.assertIn("他没有说到", self.together("REMIND", ("沙发布", "喷塑厂"), "催一下王示例，还有别的")["error"])

    def test_not_someone_elses(self):
        titles = ("盘点 A 区", "下周要交的单")
        shown = self.listed(*titles)
        self.refused(self.together("APPROVE", titles, "吴示例的这些都验收通过", shown=shown), "下周要交的单")

    def test_approving_together_needs_the_word(self):
        titles = ("盘点 A 区", "下周要交的单")
        shown = "交上来的有两项：" + self.listed(*titles) + "。要都验收通过吗？"
        for now in ("好的", "行", "嗯，都行"):
            self.refused(self.together("APPROVE", titles, ("交上来的有哪些", now), shown=shown), "")
            self.assertIn("error", self.together("APPROVE", titles, ("交上来的有哪些", now), shown=shown))
        self.refused(self.together("APPROVE", titles, "这三项都验收通过", shown=shown), "他说的是 3 条")
        result = self.together("APPROVE", titles, "这两项我都看过了，都验收通过", shown=shown)
        self.assertEqual(result["data"]["change_back"], "验收通过后不能改回。")
        self.assertEqual([item["status"] for item in self.press_all([1])["items"]], ["DONE", "CANCELLED"])
        states = {name: work.task.__class__.objects.get(pk=work.pk).status for name, work in self.works.items()}
        self.assertEqual((states["盘点 A 区圆管"], states["核对下周要交的单"]), ("COMPLETED", "IN_PROGRESS"))

    def test_move_everything_of_one_person(self):
        self.assign("安排王示例后天把 B 区的六角螺丝盘点一遍，盘完报数", assignee="王示例")
        self.press()
        self.works = {work.task.title: work for work in type(next(iter(self.works.values()))).objects.select_related("task")}
        titles = ("沙发布", "六角螺丝")
        shown = "王示例手上有两项：" + self.listed(*titles)
        result = self.together("UPDATE", titles, "王示例请假了，他手上的都转给吴示例", shown=shown, assignee="吴示例", words="王示例请假了")
        self.assertEqual([row["changes"][0] for row in result["data"]["changes"]], [{"name": "负责人", "before": "王示例", "after": "吴示例"}] * 2)

    def test_returning_goes_one_at_a_time(self):
        titles = ("盘点 A 区", "下周要交的单")
        self.refused(self.together("RETURN", titles, "这两项都退回去，明天重新交，数字不对", shown=self.listed(*titles), words="数字不对", due_date=self.day(1)), "一次只能一项")


@override_settings(**DEMO_SETTINGS)
class TwoWindowsTests(TransactionTestCase):
    def test_different_ticks_at_the_same_moment(self):
        """两个窗口勾的不一样：先到的算数，每张最多执行一次。"""
        people = build_demo()
        AssistantSettings.load()
        AssistantSettings.objects.update(enabled=True, enabled_actions=list(ACTIONS))
        tasks = [ProductionTask.objects.get(task_number=number) for number in BOTH]
        proposal = proposals.propose(actor_for(people["manager"]), "task-pause", [(task.pk, task.task_number, {"reason": REASON}) for task in tasks])
        gate, seen = Barrier(2), []

        def press(chosen):
            try:
                gate.wait()
                seen.append([item.status for item in proposals.confirm(actor_for(people["manager"]), proposal.pk, chosen).items.all()])
            finally:
                connection.close()

        threads = [Thread(target=press, args=(chosen,)) for chosen in ([1], [2])]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual(seen[0], seen[1])
        self.assertEqual(sorted(seen[0]), ["CANCELLED", "DONE"])
        self.assertEqual(ActionReceipt.objects.count(), 1)


class NumberTests(SimpleTestCase):
    def test_whole_numbers_only(self):
        for text, number, expected in (("HT90003-1 停一下", "HT90003-1", True), ("90003-1 停一下", "HT90003-1", True), ("HT90003-10 停", "HT90003-1", False),
                                       ("HT90003-1 停", "HT90003", False), ("HT900031 停", "HT90003", False), ("ｈｔ90001 停", "HT90001", True), ("停 190001", "HT90001", False)):
            with self.subTest(f"{text} {number}"):
                self.assertEqual(names_number(text, number), expected)

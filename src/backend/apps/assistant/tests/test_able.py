"""办不了的事一开始就说清楚，不要让他选完、填完才知道。"""
import json

from apps.assistant.memory import Said
from apps.assistant.models import Pick
from apps.assistant.tools import execute_tool
from apps.production_tasks.models import ProductionTask

from .test_asks import PickCase


class AbleTests(PickCase):
    def go(self, tool, words, who="manager", **args):
        return execute_tool(self.people[who], tool, json.dumps(args, ensure_ascii=False), said=Said(lambda text: text, (words,)), picks=True)

    def refused(self, outcome, *texts):
        for text in texts:
            self.assertIn(text, outcome.result.get("error", ""), outcome.result)
        self.assertFalse(Pick.objects.exists())  # 没有放选项卡问别的

    def test_production_orders(self):
        """都没说原因：先说办不了，不问原因。"""
        self.refused(self.go("change_task", "HT90002 恢复生产", change="RESUME", task_numbers=["HT90002"]), "HT90002", "没有暂停")
        self.refused(self.go("change_task", "HT90004 先暂停", change="PAUSE", task_numbers=["HT90004"]), "HT90004", "已经暂停")
        ProductionTask.objects.filter(task_number="HT90002").update(status="COMPLETED")
        self.refused(self.go("change_task", "HT90002 先暂停", change="PAUSE", task_numbers=["HT90002"]), "已完成", "不能暂停")
        self.assertIn("pick", self.go("change_task", "HT90001 先暂停", change="PAUSE", task_numbers=["HT90001"]).result["data"])

    def test_some_of_several(self):
        """几张里有办得了的，照旧往下走，办不了的写在卡上。"""
        result = self.go("change_task", "HT90001、HT90004 都暂停，等客户确认颜色", change="PAUSE", task_numbers=["HT90001", "HT90004"], reason="等客户确认颜色").result["data"]
        self.assertEqual([row["number"] for row in result["cannot"]], ["HT90004"])

    def test_scheduling(self):
        outcome = self.go("create_schedule", "HT90001 排产，走装配", task_number="HT90001", crafts=["装配"])
        self.refused(outcome, "HT90001 已经排过产了", "生产中")
        self.assertEqual(outcome.action["title"], "计划排产")
        self.refused(self.go("create_schedule", "HT90004 排产", task_number="HT90004"), "已暂停", "不能排产")

    def test_spraying(self):
        """建喷塑单带去页面填；开过的说开过了，不再带着开一次。"""
        outcome = self.go("open_page", "HT90001 发喷塑，帮我建单", page="委外加工", guide="新建喷塑外发单", search="90001", now=True)
        self.assertIn("已经办过了", outcome.result["data"]["done"])
        self.assertEqual((outcome.action["path"], outcome.action.get("guide")), ("/workshop/outsourcing?search=HT90001", None))
        outcome = self.go("open_page", "HT90008 发喷塑，帮我建单", page="委外加工", guide="新建喷塑外发单", search="HT90008", now=True)
        self.assertEqual(outcome.action["guide"], {"name": "新建喷塑外发单", "key": "powder-order", "keyword": "HT90008"})

    def test_work_given_out(self):
        rows = {row["status"]: row["number"] for row in execute_tool(self.people["director"], "factory_work", "{}").result["data"]["work"]}
        done, doing = rows["待厂长验收"], rows["进行中"]
        for words, change, number, text in ((f"催一下 {done}", "REMIND", done, "已经交上来"), (f"{done} 改到后天", "UPDATE", done, "已经交上来"),
                                            (f"{doing} 验收通过", "APPROVE", doing, "还没交上来"), (f"{doing} 不合格，退回", "RETURN", doing, "还没交上来")):
            with self.subTest(change):
                self.refused(self.go("change_work", words, "director", change=change, numbers=[number]), text)

    def test_buying_what_has_to_be_checked_first(self):
        """表填不了：说清哪几行、核对什么、谁能改，带他去这张单的采购页面。"""
        outcome = self.go("prepare_form", "HT90008 的采购单帮我开出来", "buyer", form="PURCHASE", task_number="HT90008")
        self.refused(outcome, "前脚管", "后脚管", "原管长度", "BOM")
        self.assertEqual(outcome.result["error"].count("请核对管材采购根数"), 1)  # 两行一样的话只说一遍
        self.assertEqual(outcome.action["title"], "采购单 HT90008")
        self.assertTrue(outcome.action["path"].startswith("/purchase-orders/tasks/"))


class PausedReasonTests(PickCase):
    def test_why_it_is_paused(self):
        row, = execute_tool(self.people["manager"], "find_tasks", json.dumps({"status": "PAUSED"})).result["data"]
        self.assertEqual((row["task_number"], row["paused_because"]), ("HT90004", "<资料>客户在改颜色</资料>"))
        for row in execute_tool(self.people["manager"], "find_tasks", "{}").result["data"]:
            self.assertEqual("paused_because" in row, row["task_number"] == "HT90004", row)  # 恢复以后写的那句不是停的原因，不给

    def test_only_those_who_can_see_the_order(self):
        for who in ("keeper", "follower", "outsourcer", "buyer", "sales" if "sales" in self.people else "nobody"):
            with self.subTest(who):
                self.assertNotIn("客户在改颜色", json.dumps(execute_tool(self.people[who], "find_tasks", json.dumps({"keyword": "HT90004"})).result, ensure_ascii=False))

    def test_customer_names_in_the_reason_are_covered(self):
        from apps.assistant.redactor import Redactor
        from apps.assistant.runner import AgentRunner
        from apps.ai_gateway.llm.chat import FakeChatClient

        from .test_runner import say, use

        ProductionTask.objects.filter(task_number="HT90004").update(status_reason="Lakeview 说先等等")
        fake = FakeChatClient([use("find_tasks", status="PAUSED"), say("停着一张。")])
        AgentRunner(fake, self.people["manager"], redactor=Redactor.from_database()).ask("哪张单停着，为什么？")
        self.assertNotIn("Lakeview", " ".join(getattr(item, "output", "") for item in fake.calls[1].messages))

"""“看不了、办不了”的名单和他其实能办的事打架时，说明里要接一句照样能办什么。

谁和谁打架从工具、流程的登记表里算，这里不另写对照表：以后加了流程，忘了说明白就在这里报错。
"""
import json
import re
from dataclasses import replace
from unittest.mock import patch

from apps.assistant import asks, schedules, watches
from apps.assistant.actions import ACTIONS
from apps.assistant.actor import actor_for
from apps.assistant.evaluation.demo_sales import build_sales
from apps.assistant.flows import FLOWS
from apps.assistant.models import AssistantSettings
from apps.assistant.prompts import SCHEDULE_RULES, WATCH_RULES, system_prompt
from apps.assistant.tools import TOOLS, available_tools, blocked_topics, execute_tool, still_able
from apps.production_tasks.dashboard import source_permissions

from .test_api import ApiCase


class StillAbleTests(ApiCase):
    with_actions = True

    def setUp(self):
        super().setUp()
        AssistantSettings.load()
        AssistantSettings.objects.update(enabled_actions=list(ACTIONS), disabled_tools=[])
        self.everyone = build_sales(self.people)

    def told(self, who, disabled=()):
        """（本人，说明里“当前情况”那一段，看不了的，办不了的，他有的工具）"""
        actor = actor_for(self.everyone[who])
        tools = available_tools(actor, disabled)
        topics, deeds = blocked_topics(tools, disabled), blocked_topics(tools, disabled, deeds=True)
        text = system_prompt(actor, blocked=topics, undoable=deeds, still=still_able(actor, tools, topics, deeds), tools=tools)
        return actor, text.split("当前情况", 1)[1], topics, deeds, tools

    def clashes(self, who):
        """这个人看不了的那一类，字面上又出现在他能整批过、能定时的流程里。"""
        actor, text, topics, _, _ = self.told(who)
        granted, _ = source_permissions(actor)
        return text, [(topic, flow) for flow in FLOWS.values() if flow.allowed(actor, granted) for topic in topics if topic in flow.name + flow.when]

    def test_every_flow_that_sounds_blocked_is_explained(self):
        found = set()
        for who in self.everyone:
            text, clashes = self.clashes(who)
            for topic, flow in clashes:
                with self.subTest(f"{who} {topic} {flow.name}"):
                    self.assertIn(f"“{flow.name}”照样能办", text)
                    self.assertIn(flow.covers, text)
                found.add(who)
        self.assertEqual(found, {"follower", "buyer", "planner"})  # 看不了缺料、看得了采购的三个

    def test_a_new_flow_is_picked_up_by_itself(self):
        new = replace(FLOWS["缺料跟催"], name="库存盘一遍", when="把库存整批过一遍", covers="看的是编出来的一样", allowed=lambda actor, granted: True)
        with patch.dict(FLOWS, {new.name: new}):
            self.assertIn("“库存盘一遍”照样能办", self.told("buyer")[1])
            self.assertNotIn("“库存盘一遍”照样能办", self.told("planner")[1])  # 他看得了库存，不打架

    def test_a_deed_that_points_to_another_way_of_looking_says_so(self):
        """办不了的事，工具说明里又指到一个查的办法：这个办法他有，就要说明白。"""
        # 整批过一遍（run_flow）不在这里管，看不看得了跟着流程走，上面已经逐个比过
        pairs = {(name, other) for name, tool in TOOLS.items() if tool.topic and not tool.way
                 for other in re.findall(r"[a-z]+_[a-z_]+", tool.description) if other in TOOLS and TOOLS[other].way and other != "run_flow"}
        self.assertEqual(pairs, {("start_search", "search_web"), ("start_search", "find_leads"), ("factory_work", "my_work")})
        for name, other in pairs:
            self.assertIn(other, TOOLS[name].still)
        _, text, _, deeds, tools = self.told("sales")
        self.assertIn("搜索客户", deeds)
        for other, words in TOOLS["start_search"].still.items():
            self.assertIn(other, tools)
            self.assertIn(words, text)
        self.assertNotIn(TOOLS["start_search"].still["search_web"], self.told("seller")[1])  # 他能搜索，用不着说
        self.assertNotIn("search_web", self.told("buyer")[1])  # 没有上网查的人不提

    def test_what_he_can_watch_or_schedule_is_never_listed_as_blocked(self):
        for who in self.everyone:
            actor, text, topics, _, _ = self.told(who)
            for key, kind in watches.KINDS.items():
                if not watches.barred(actor, kind):
                    self.assertNotIn(TOOLS[kind.query].topic, topics, f"{who} {key}")
            for what, label in schedules.LABELS.items():
                if label in FLOWS and not schedules.barred(actor, what):
                    for topic in topics:
                        if topic in label:
                            self.assertIn(f"“{label}”照样能办", text)

    def test_nothing_extra_for_the_others(self):
        for who in ("manager", "keeper", "nobody", "outsourcer", "director", "seller"):
            self.assertNotIn("照样能办", self.told(who)[1], who)

    def test_flows_switched_off_are_not_promised(self):
        self.assertNotIn("照样能办", self.told("planner", ("run_flow", "schedule"))[1])
        self.assertNotIn("照样能办", self.told("planner", ("purchase_arrivals", "purchase_needs"))[1])
        text = self.told("planner", ("schedule",))[1]
        self.assertIn("“缺料跟催”照样能办", text)
        self.assertNotIn("定时报", text)

    def test_only_the_tool_may_say_he_cannot_watch_or_schedule(self):
        for rules in (WATCH_RULES, SCHEDULE_RULES):
            self.assertIn("没有调用过，不要说他没有权限", rules)

    def test_a_schedule_says_which_side_it_looks_at(self):
        """定时报缺料看的是没到的和没下单的料，不是车间还差多少没领；要在回答里讲明，所以工具自己带上。"""
        result = execute_tool(self.people["planner"], "schedule", json.dumps({"action": "SET", "what": "MATERIALS", "time": "07:30"})).result
        self.assertEqual(result["data"]["covers"], FLOWS["缺料跟催"].covers)
        self.assertIn("没领", FLOWS["缺料跟催"].covers)
        self.assertIn("covers", result["data"]["how"])
        self.assertNotIn("covers", execute_tool(self.people["planner"], "schedule", json.dumps({"action": "SET", "what": "BRIEF", "time": "07:30"})).result["data"])
        refused = execute_tool(self.people["planner"], "schedule", json.dumps({"action": "SET", "what": "OUTSOURCING", "time": "16:00"})).result
        self.assertIn("没有权限", refused["error"])  # 该拒的照样拒

    def test_what_he_picks_on_the_card_says_so_too(self):
        """没说几点，点了选项卡才定好的，办好以后那一句也要讲明。"""
        self.assertIn(FLOWS["缺料跟催"].covers, asks._told({"data": {"what": "缺料跟催", "when": "每天 08:00", "covers": FLOWS["缺料跟催"].covers}}, None))
        self.assertEqual(asks._told({"data": {"what": "每日简报", "when": "每天 08:00"}}, None), "定好了：每日简报，每天 08:00")

    def test_watching_one_suppliers_goods_goes_by_order_and_material(self):
        self.assertIn("不分供应商和批次", TOOLS["watch"].description)

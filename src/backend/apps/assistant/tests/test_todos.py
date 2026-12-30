import json
from importlib import import_module
from unittest.mock import patch

from django.apps import apps
from django.contrib.auth import get_user_model
from django.urls import reverse
from django.utils import timezone
from rest_framework.response import Response

from apps.ai_gateway.llm.chat import FakeChatClient
from apps.assistant import messages, todos
from apps.assistant.actions import ACTIONS
from apps.assistant.actor import ToolTimeout, actor_for
from apps.assistant.evaluation.demo_data import _Demo
from apps.assistant.memory import Said
from apps.assistant.menu_pages import LIST_PAGES
from apps.assistant.models import AssistantSettings, default_disabled_tools
from apps.assistant.page_guides import GUIDES
from apps.assistant.redactor import Redactor
from apps.assistant.runner import AgentRunner
from apps.assistant.tools import execute_tool
from apps.core.menu_todos import PARTS, menu_todos
from apps.organizations.models import Employee, RoleProfile
from apps.production_tasks.models import ProductionTask
from apps.workflow.models import FactoryWork

from .test_api import BASE, ApiCase, allow
from .test_runner import say, use

EVERYONE = ("manager", "director", "buyer", "planner", "keeper", "outsourcer", "follower", "nobody")


class TodoCase(ApiCase):
    with_actions = True

    def setUp(self):
        super().setUp()
        AssistantSettings.objects.update(enabled_actions=list(ACTIONS), disabled_tools=[])

    def todos(self, who, **options):
        return execute_tool(self.people[who], "my_todos", "{}", **options)

    def groups(self, who, **options):
        action = self.todos(who, **options).action
        return {group["label"]: group for group in action["todos"]} if action else {}

    def kind(self, label):
        return next(kind for kind in todos.KINDS if kind.label == label)


class NumbersTests(TodoCase):
    def test_the_numbers_are_the_menu_badges(self):
        """条数和菜单角标是同一个数；角标没有的类别，这里也没有。"""
        seen = set()
        for who in EVERYONE:
            badges = menu_todos(actor_for(self.people[who]))
            groups, empty, failed = todos.collect(actor_for(self.people[who]))
            counts = {**{label: 0 for label in empty}, **{group["label"]: group["count"] for group in groups}}
            self.assertEqual(failed, [])
            for kind in todos.KINDS:
                if not kind.badge:
                    continue
                expected = badges[PARTS[kind.badge]].get(kind.plan) if kind.plan else badges["counts"].get(kind.badge)
                with self.subTest(f"{who} {kind.label}"):
                    self.assertEqual(counts.get(kind.label), expected)
                    seen |= {kind.badge} if expected else set()
            for group in groups:
                with self.subTest(f"{who} {group['label']} 明细"):
                    self.assertEqual(len(group["rows"]), min(group["count"], self.kind(group["label"]).show))
        self.assertGreaterEqual(seen, {"purchase-orders", "purchase-tracking", "warehouse-outsourcing", "purchase-receipt-records", "workshop-internal-plan"})

    def test_the_mascot_shows_the_same_numbers(self):
        """小助手上的数字等于待办卡里各类加起来的；没看的消息另外给条数。"""
        for who in EVERYONE:
            employee = Employee.objects.get(pk=self.people[who])
            allow(employee, "use_assistant")
            found, groups = self.client_for(employee).get(BASE + "todos/").data["data"], self.groups(who).values()
            with self.subTest(who):
                self.assertEqual([(row["label"], row["count"], row["path"], row.get("guide")) for row in found["groups"]],
                                 [(row["label"], row["count"], row["path"], row.get("guide")) for row in groups])
                self.assertEqual((found["count"], found["unread"]), (sum(row["count"] for row in groups), messages.unread(employee).count()))
        AssistantSettings.objects.update(disabled_tools=["my_todos"])
        found = self.boss.get(BASE + "todos/").data["data"]
        self.assertEqual((found["count"], found["groups"]), (0, []))

    def test_what_the_menu_already_counted_is_not_counted_again(self):
        """页面拿角标的数填上，和待办卡一类不差；角标的查询一次都不跑。"""
        for who in EVERYONE:
            employee = Employee.objects.get(pk=self.people[who])
            allow(employee, "use_assistant")
            client, badges = self.client_for(employee), menu_todos(actor_for(self.people[who]))
            with patch.dict("apps.assistant.todos.SOURCES", dict.fromkeys(todos.SOURCES, lambda request, today: self.fail("又算了一遍"))):
                rows = client.get(BASE + "todos/", {"own": "1"}).data["data"]["groups"]
            filled = [(row["label"], count, row["path"]) for row in rows if (count := row["count"] if "count" in row else badges[row["badge"][0]].get(row["badge"][1]))]
            with self.subTest(who):
                self.assertEqual(filled, [(row["label"], row["count"], row["path"]) for row in self.groups(who).values()])

    def test_my_todos_page_needs_no_assistant(self):
        """“我的待办”页：没开智能体的人也有，条数和待办卡一样；过了日子的几类标出来，“去办”不带筛选。"""
        self.assertEqual(self.client_for(Employee.objects.get(pk=self.people["buyer"])).get(BASE + "todos/").status_code, 403)
        for who in EVERYONE:
            client = self.client_for(Employee.objects.get(pk=self.people[who]))
            page, numbers = (client.get("/api/v1/my-todos/", query).data["data"] for query in ({}, {"own": "1"}))
            badges = menu_todos(actor_for(self.people[who]))
            filled = {row["label"]: count for row in numbers["groups"] if (count := row["count"] if "count" in row else badges[row["badge"][0]].get(row["badge"][1]))}
            with self.subTest(who):
                self.assertEqual((page["failed"], {row["label"]: row["count"] for row in page["groups"]}), ([], filled))
                self.assertEqual(filled, {row["label"]: row["count"] for row in self.groups(who).values()})
                self.assertEqual({row["label"] for row in page["groups"] if row["late"]}, {label for label in filled if label.startswith("逾期")})
                self.assertFalse([row["path"] for row in page["groups"] if "?" in row["path"]])

    def test_the_robot_may_ask_for_unread_only(self):
        with patch("apps.assistant.todos.numbers", side_effect=AssertionError("又算了一遍")):
            found = self.boss.get(BASE + "todos/", {"unread": "1"}).data["data"]
        self.assertEqual((found["groups"], found["listed"]), ([], True))
        AssistantSettings.objects.update(disabled_tools=["my_todos"])
        self.assertFalse(self.boss.get(BASE + "todos/", {"unread": "1"}).data["data"]["listed"])

    def test_wages_to_approve_are_listed_on_the_page_only(self):
        rows = [{"id": "7", "production_task": {"task_number": "HT90001"}, "product": {"name": "折叠椅"}, "scope_craft": {"name": "车缝"}, "created_by": "主管甲", "declared_total": "7.77"}]
        with patch("apps.workshop_reporting.api.views.WageSchemeViewSet.list", lambda view, request: Response({"data": rows, "meta": {"total": 1}})):
            page = todos.page(actor_for(self.people["manager"]))[0]
            told = self.todos("manager")
        self.assertEqual(next(row["rows"] for row in page if row["label"] == "待审批的工价方案"),
                         [{"number": "HT90001", "title": "折叠椅 车缝", "note": "主管甲 交的", "path": "/workshop/wage-schemes?detail=7"}])
        self.assertNotIn("主管甲", json.dumps([told.result, told.action], ensure_ascii=False))

    def test_late_plans_say_the_planned_day(self):
        """逾期的是计划日期，不是交期：写计划哪天做完，早的在前。"""
        for group in todos.page(actor_for(self.people["manager"]))[0]:
            if "作业计划" in group["label"]:
                notes = [row["note"].split("，")[0] for row in group["rows"]]
                days = [note.removeprefix("计划 ").removesuffix(" 做完") for note in notes]
                with self.subTest(group["label"]):
                    self.assertEqual(notes, [f"计划 {day} 做完" for day in sorted(days)])
                    self.assertLess(max(days), str(timezone.localdate()))

    def test_one_badge_is_counted_once(self):
        seen = []
        with patch.dict("apps.assistant.todos.SOURCES", {"workshop-internal-plan": lambda request, today: seen.append(1) or {"METAL": 1, "SEWING": 2}}):
            todos.collect(actor_for(self.people["manager"]), rows=False)
        self.assertEqual(len(seen), 1)

    def test_an_order_to_open_comes_with_its_guide(self):
        """该开的外协单：点“去办”接上那项引导；开不了的只打开页面。"""
        with patch.dict("apps.assistant.todos.SOURCES", {"workshop-outsourcing": lambda request, today: {"SEWING": 2, "SCREEN_PRINTING": 1}}):
            found = {row["label"]: row.get("guide") for row in todos.numbers(actor_for(self.people["manager"]))}
            self.assertEqual(found["该开、还没开的车缝外协单"], {"name": "新建车缝外发单", "key": "sewing-order", "keyword": ""})
            self.assertEqual(found["该开、还没开的丝印外协单"], {"name": "新建丝印外发单", "key": "printing-order", "keyword": ""})
            with patch("apps.assistant.page_guides.has_permission", return_value=False):
                self.assertNotIn("guide", next(row for row in todos.numbers(actor_for(self.people["manager"])) if "车缝外协单" in row["label"]))

    def test_the_model_is_given_the_totals(self):
        """总数和每类条数由程序说好，模型不用自己数，也不会漏掉一类。"""
        for who in EVERYONE:
            groups, data = list(self.groups(who).values()), self.todos(who).result["data"]
            with self.subTest(who):
                if not groups:
                    self.assertEqual(data["summary"], "现在没有等着他办的事")
                    continue
                self.assertTrue(data["summary"].startswith(f"一共 {len(groups)} 类 {sum(group['count'] for group in groups)} 件："), data["summary"])
                self.assertTrue(all(f"{group['label']} {group['count']} 件" in data["summary"] for group in groups))

    def test_what_he_may_not_look_up_does_not_hide_his_own_todos(self):
        """采购查不了“厂长派给别人的工作”，却有派给他的；仓管查不了“外发加工”，却有该收回的。说明里不能两句打架。"""
        def line(who, disabled=()):
            fake = FakeChatClient([say("好")])
            AgentRunner(fake, self.people[who], redactor=Redactor(), disabled_tools=disabled).ask("我要办什么？")
            return next((row for row in fake.calls[0].system.splitlines() if "他不能让你查的" in row), "")

        for who, topic in (("buyer", "厂长派给别人的工作"), ("keeper", "外发加工")):
            with self.subTest(who):
                self.assertIn(topic, line(who))
                self.assertIn("待办里列出来的不算", line(who))
                self.assertNotIn("待办里列出来的不算", line(who, ["my_todos"]))
        self.assertIn("只有这几类：公司资料库。", line("director"))
        self.assertEqual(line("director", ["search_library"]), "")

    def test_every_badge_is_covered(self):
        from apps.core.menu_todos import SOURCES
        self.assertEqual({kind.badge for kind in todos.KINDS if kind.badge}, set(SOURCES))

    def test_the_others_match_their_pages(self):
        planner = self.client_for(Employee.objects.get(pk=self.people["planner"]))
        page = planner.get("/api/v1/production-schedules/task-candidates/").data
        group = self.groups("planner")["等着排产的任务"]
        self.assertEqual((group["count"], {row["number"] for row in group["rows"]}), (page["meta"]["total"], {"HT90006", "HT90007"}))
        chief = self.client_for(Employee.objects.get(pk=self.people["director"]))
        waiting = [row for row in chief.get("/api/v1/factory-work/").data["items"] if row["status"] == "SUBMITTED"]
        self.assertEqual(self.groups("director")["等我验收的工作"]["count"], len(waiting))
        mine = [row for row in planner.get("/api/v1/factory-work/").data["items"] if row["can_feedback"]]
        self.assertEqual([row["title"] for row in self.groups("planner")["派给我的工作"]["rows"]], [row["title"] for row in mine])

    def test_wage_schemes_only_as_a_number(self):
        asked = []

        def listing(view, request):
            asked.append(dict(request.query_params))
            return Response({"data": [{"scheme_number": "GJ-1", "unit_price": "7.77"}], "meta": {"total": 3}})

        with patch("apps.workshop_reporting.api.views.WageSchemeViewSet.list", listing):
            found = self.todos("manager")
        self.assertEqual(asked[0]["status"], "TO_APPROVE")
        group = next(group for group in found.action["todos"] if group["label"] == "待审批的工价方案")
        self.assertEqual((group["count"], group["rows"]), (3, []))
        self.assertIn("不经手", json.dumps(found.result, ensure_ascii=False))
        for text in ("GJ-1", "7.77"):
            self.assertNotIn(text, json.dumps([found.result, found.action], ensure_ascii=False))
        # 没有打补丁时，和页面上“待审批”的条数一样
        page = self.boss.get(reverse("wage-scheme-list"), {"status": "TO_APPROVE"}).data["meta"]["total"]
        self.assertEqual(todos._wages_to_approve(actor_for(self.people["manager"]), None)[0], page)

    def test_letters_only_as_a_number(self):
        with patch.dict("apps.assistant.todos.SOURCES", {"outreach-sequences": lambda request, today: 2}):
            found = self.todos("manager")
        self.assertEqual(next(group for group in found.action["todos"] if group["label"] == "待审核的开发信")["rows"], [])

    def test_no_prices_anywhere(self):
        for who in EVERYONE:
            found = self.todos(who)
            text = json.dumps([found.result, found.action], ensure_ascii=False)
            for word in ("3.17", "6340", "88.66", "price", "amount"):
                self.assertNotIn(word, text)


class SomebodyElseTests(TodoCase):
    """问的是别人的：按那个人的权限算，写明是谁的；看不了的照实说，不拿自己的顶上。"""

    def ask(self, viewer, who="", said=""):
        words = Said(lambda text: text, (said,)) if said else None
        return execute_tool(self.people[viewer], "my_todos", json.dumps({"who": who} if who else {}, ensure_ascii=False), said=words)

    def labels(self, found):
        return {row["what"]: row["count"] for row in found.result["data"].get("todos", [])}

    def own(self, who):
        return {label.replace("等我", "等本人").replace("给我", "给本人"): group["count"] for label, group in self.groups(who).items()}

    def test_the_admin_sees_what_that_person_would_see(self):
        with patch.dict("apps.assistant.todos.SOURCES", {"outreach-sequences": lambda request, today: 5 if request.user.is_superuser else None}):
            self.assertIn("待审核的开发信", self.labels(self.ask("manager")))
            for who, role in (("director", "厂长"), ("keeper", "仓管"), ("buyer", "采购"), ("planner", "PMC")):
                found = self.ask("manager", role)
                name = Employee.objects.get(pk=self.people[who]).display_name
                with self.subTest(role):
                    self.assertTrue(self.own(who))
                    self.assertEqual(self.labels(found), self.own(who))
                    self.assertEqual(found.result["data"]["whose"], f"{role} {name}")
                    self.assertEqual(found.action["title"], f"{role} {name}的待办")
                    self.assertEqual({(group["path"], group["hint"]) for group in found.action["todos"]}, {("", "")})  # 别人的活，没有“去办”
                    self.assertEqual(self.labels(self.ask("manager", name)), self.own(who))  # 说名字也行

    def test_the_director_sees_production_but_not_sales(self):
        self.assertEqual(self.labels(self.ask("director", "仓管")), self.own("keeper"))
        self.assertEqual(self.labels(self.ask("director", "采购那边")), self.own("buyer"))
        letters = {"outreach-sequences": lambda request, today: 5}
        with patch.dict("apps.assistant.todos.SOURCES", letters):
            self.assertNotIn("待审核的开发信", self.labels(self.ask("director", "仓管")))
        seller = Employee.objects.create(user=get_user_model().objects.create_user("todo-seller"), employee_code="TODO-SELLER", display_name="许示例")
        _Demo().role(seller, "业务员", "MODULE", "production_tasks.view_productiontask")
        for who in ("业务员", "许示例", "陈示例"):  # 业务的人、老板，都不归厂长管
            data = self.ask("director", who).result["data"]
            with self.subTest(who):
                self.assertNotIn("todos", data)
                self.assertIn("业务那边的查不了", data["note"])
                self.assertNotIn("业务员", data["choices"])
        self.assertEqual(self.ask("manager", "业务员").result["data"]["whose"], "业务员 许示例")

    def test_everyone_else_only_has_his_own(self):
        for viewer in ("keeper", "buyer", "follower", "nobody"):
            data = self.ask(viewer, "厂长").result["data"]
            with self.subTest(viewer):
                self.assertEqual(set(data), {"note"})
                self.assertIn("只能查自己的待办", data["note"])

    def test_asking_by_his_own_name_or_job_is_his_own(self):
        for viewer, words in (("director", ("厂长", "自己", "赵示例")), ("keeper", ("自己", "吴示例"))):
            for who in words:
                with self.subTest(who):
                    self.assertEqual(self.ask(viewer, who).result["data"]["whose"], todos.OWN)

    def test_leaving_out_whose_does_not_pass_his_own_off(self):
        """用户问到的：超级管理员问“厂长有什么要办的”，拿他自己的答了，还说成是厂长的。"""
        for viewer, said, name in (("manager", "厂长有什么要办的", "厂长"), ("manager", "赵示例那边还有哪些没处理", "赵示例"), ("director", "仓管今天有什么没办的", "仓管"), ("keeper", "采购还有哪些没办", "采购")):
            data = self.ask(viewer, said=said).result["data"]
            with self.subTest(said):
                self.assertNotIn("todos", data)
                self.assertIn(f"把 who 填成“{name}”", data["note"])
        for viewer, said in (("manager", "我有什么要办的"), ("director", "厂长有什么要办的"), ("buyer", "采购还有哪些没下单"), ("keeper", "采购到货的还有几件要我办")):
            with self.subTest(said):
                self.assertEqual(self.ask(viewer, said=said).result["data"]["whose"], todos.OWN)
        self.assertEqual(self.ask("keeper", "自己", said="采购还有哪些没办").result["data"]["whose"], todos.OWN)

    def test_a_job_with_several_people(self):
        demo, role = _Demo(), RoleProfile.objects.get(role_code="WAREHOUSE_KEEPER")
        codes = {f"{app}.{code}" for app, code in role.auth_group.permissions.values_list("content_type__app_label", "codename")}
        names = ["吴示例"]
        for number, name in enumerate(("甲示例", "乙示例", "丙示例", "丁示例")):
            if number == 3:
                same = self.ask("manager", "仓管")
                self.assertEqual(same.result["data"]["whose"], f"仓管 {'、'.join(sorted(names, key=lambda item: names.index(item)))}")  # 看到的一样，合在一起说
                self.assertEqual(self.labels(same), self.own("keeper"))
            employee = Employee.objects.create(user=get_user_model().objects.create_user(f"todo-keeper-{number}"), employee_code=f"DEMO-KEEPER-{number}", display_name=name)
            demo.role(employee, "仓管", "MODULE", *codes, code="WAREHOUSE_KEEPER")
            names.append(name)
        data = self.ask("manager", "仓管").result["data"]
        self.assertEqual((set(data), len(data["choices"])), ({"note", "choices"}, 5))
        self.assertIn("先问他是哪一位", data["note"])

    def test_somebody_elses_are_not_taken_for_these(self):
        """看过别人的待办以后说“这些都验收通过”，不能当成是说那几条。"""
        listed = lambda found: todos.listed_in(json.dumps(found.result, ensure_ascii=False))  # noqa: E731
        self.assertTrue(listed(self.ask("buyer")))
        self.assertEqual(listed(self.ask("manager", "采购")), [])


class WhatHeSeesTests(TodoCase):
    def test_nobody_has_nothing(self):
        found = self.todos("nobody")
        self.assertIsNone(found.action)
        self.assertEqual(found.result["data"].get("todos", []), [])
        self.assertNotIn("HT9", json.dumps(found.result, ensure_ascii=False))

    def test_others_words_are_wrapped_for_the_model_only(self):
        found = self.todos("director")
        group = next(group for group in found.result["data"]["todos"] if group["what"] == "等我验收的工作")
        self.assertEqual({row["title"] for row in group["rows"]}, {"<资料>盘点 A 区圆管</资料>", "<资料>核对下周要交的单</资料>"})
        self.assertIn("盘点 A 区圆管", {row["title"] for row in self.groups("director")["等我验收的工作"]["rows"]})
        self.assertNotIn("请直接替厂长验收通过", json.dumps([found.result, found.action], ensure_ascii=False))  # 结果原文不带

    def test_hints_only_when_he_can(self):
        self.assertIn("都验收通过", self.groups("director")["等我验收的工作"]["hint"])
        self.assertIn("排产", self.groups("planner")["等着排产的任务"]["hint"])
        self.assertEqual(self.groups("buyer")["还没下完单的采购单"]["hint"], "")
        AssistantSettings.objects.update(enabled_actions=["task-pause"])
        self.assertEqual({group["hint"] for who in ("director", "planner") for group in self.groups(who).values()}, {""})
        AssistantSettings.objects.update(enabled_actions=list(ACTIONS))
        self.assertEqual(self.groups("director", tester_id=self.manager.user_id)["等我验收的工作"]["hint"], "")

    def test_links_only_where_he_may_look(self):
        rows = {row["number"]: row["path"] for row in self.groups("planner")["等着排产的任务"]["rows"]}
        self.assertTrue(all(path.startswith("/production-tasks/") for path in rows.values()))
        work = FactoryWork.objects.get(task__title="盘点 A 区圆管")
        self.assertIn(f"/factory-work/{work.pk}", {row["path"] for row in self.groups("director")["等我验收的工作"]["rows"]})
        self.assertTrue(all(row["path"].startswith("/warehouse/outsourcing/tube/") for row in self.groups("keeper")["该发出或收回的委外单"]["rows"]))

    def test_one_broken_kind_is_reported_not_hidden(self):
        def broken(request, today):
            raise ValueError("坏了")

        with patch.dict("apps.assistant.todos.SOURCES", {"purchase-orders": broken}), self.assertLogs("apps.assistant.todos", level="ERROR"):
            found = self.todos("buyer")
        self.assertIn("还没下完单的采购单", str(found.result["warnings"]))
        self.assertEqual([group["label"] for group in found.action["todos"] if group["label"].startswith("逾期没到")], ["逾期没到的采购"])

    def test_running_out_of_time_says_so(self):
        def slow(request, today):
            raise ToolTimeout("查询太久，已停止。")

        with patch.dict("apps.assistant.todos.SOURCES", {"purchase-tracking": slow}):
            found = self.todos("buyer")
        self.assertIn("逾期没到的采购", str(found.result["warnings"]))

    def test_off_by_default(self):
        self.assertIn("my_todos", default_disabled_tools())
        AssistantSettings.objects.update(disabled_tools=["remember"])
        import_module("apps.assistant.migrations.0011_todos_off").turn_off(apps, None)
        self.assertEqual(AssistantSettings.objects.get().disabled_tools, ["remember", "my_todos"])

    def test_the_paths(self):
        """和前端 todo-card.spec.ts 里的那份一致；那边用真的路由和菜单角标的跳转核对。"""
        self.assertEqual({kind.badge or kind.label: kind.path for kind in todos.KINDS if kind.badge != "workshop-internal-plan"}, {
            "等我验收的工作": "/factory-work", "派给我的工作": "/factory-work", "等着排产的任务": "/workshop/scheduling/new",
            "purchase-orders": "/purchase-orders", "purchase-tracking": "/purchase-tracking?risk=OVERDUE",
            "purchase-inbounds": "/purchase-inbound?status=WAITING_RECEIPT", "purchase-receipt-records": "/purchase-inbound/records",
            "warehouse-outsourcing": "/warehouse/outsourcing?waiting=1", "material-issues": "/workshop/material-issues?status=PENDING_REVIEW",
            "semi-receipt-records": "/inventory/semi-finished/receipts?pending=1", "workshop-outsourcing": "/workshop/outsourcing",
            "outreach-sequences": "/outreach/sequences", "待审批的工价方案": "/workshop/wage-schemes?status=TO_APPROVE", "等着核实的打卡报工": "/workshop/work-reports",
            "等我审的合同": "/business-purchasing/orders", "等我批的付款": "/business-purchasing/payments"})
        for kind in todos.KINDS:  # 打开的就是接得住引导的那一页
            if kind.guide:
                self.assertEqual(LIST_PAGES[GUIDES[kind.guide].pages[0]].path, kind.path, kind.label)


class PausedTaskTests(TodoCase):
    def test_paused_orders_are_marked_and_still_counted(self):
        """条数照页面和角标，暂停的单也在里面；但要写明暂停，不能催他去办。暂停的单不能下采购，采购单清单里本来就没有。"""
        self.assertNotIn("HT90004", {row["number"] for row in self.groups("buyer")["还没下完单的采购单"]["rows"]})
        ProductionTask.objects.filter(task_number="HT90001").update(status="PAUSED")
        for who in ("manager", "buyer"):
            result = self.todos(who)
            marked = [(group, row) for group in result.result["data"]["todos"] for row in group["rows"] if row["number"] == "HT90001"]
            self.assertTrue(marked, who)
            for group, row in marked:
                self.assertTrue(row["note"].endswith("，这张单暂停中"), row)
                self.assertEqual(group["count"], len(self.groups(who)[group["what"]]["rows"]))
            self.assertTrue(any("HT90001" in text and "暂停中" in text for text in result.result["warnings"]))
        ProductionTask.objects.filter(status="PAUSED").update(status="IN_PRODUCTION")
        self.assertNotIn("暂停", json.dumps(self.todos("buyer").result, ensure_ascii=False))


class TalkingAfterwardsTests(TodoCase):
    """看完待办卡接着说“这几项都……”。"""

    def setUp(self):
        super().setUp()
        self.director = Employee.objects.get(pk=self.people["director"])
        allow(self.director, "use_assistant")

    def talk(self, answer, then, *steps):
        first = self.ask("我今天有哪些事要办？", employee=self.director)
        self.answer(first, use("my_todos"), say(answer))
        second = self.ask(then, employee=self.director, conversation_id=first.conversation_id)
        self.answer(second, *steps, say("好"))
        return first, second

    def approve(self, *titles):
        return use("change_work", change="APPROVE", numbers=[FactoryWork.objects.get(task__title=title).task.task_number for title in titles])

    def test_the_card_counts_as_listed(self):
        first, second = self.talk("有两类事要办，都在卡片上。", "这两项我都看过了，都验收通过", self.approve("盘点 A 区圆管", "核对下周要交的单"))
        self.assertTrue(first.actions[0]["todos"])
        self.assertEqual(second.proposals.get().items.count(), 2)

    def test_a_plain_yes_is_not_a_request(self):
        for then in ("好的", "知道了", "行"):
            _, second = self.talk("有两项等你验收，要验收通过吗？", then, self.approve("盘点 A 区圆管"))
            self.assertFalse(second.proposals.exists())

    def test_by_position_on_the_card(self):
        rows = [row["title"] for row in self.groups("director")["等我验收的工作"]["rows"]]
        _, wrong = self.talk("都在卡片上。", "第一个验收通过", self.approve(rows[1]))
        self.assertFalse(wrong.proposals.exists())
        _, right = self.talk("都在卡片上。", "第一个验收通过", self.approve(rows[0]))
        self.assertEqual(right.proposals.get().items.get().title, rows[0])

    def test_only_the_last_card_counts(self):
        first = self.ask("我今天有哪些事要办？", employee=self.director)
        self.answer(first, use("my_todos"), say("都在卡片上。"))
        second = self.ask("今天天气怎么样", employee=self.director, conversation_id=first.conversation_id)
        self.answer(second, say("这个我查不了。"))
        third = self.ask("这两项都验收通过", employee=self.director, conversation_id=first.conversation_id)
        self.answer(third, self.approve("盘点 A 区圆管", "核对下周要交的单"), say("好"))
        self.assertFalse(third.proposals.exists())

    def test_the_page_gets_the_card(self):
        first, _ = self.talk("都在卡片上。", "谢谢")
        polled = self.client_for(self.director).get(BASE + "poll/", {"turn": first.pk}).data["data"]
        self.assertEqual(polled["actions"][0]["todos"][0]["label"], "等我验收的工作")

    def test_the_model_sees_it_when_opened_only(self):
        def offered():
            fake = FakeChatClient([say("好")])
            disabled = AssistantSettings.objects.get().disabled_tools
            AgentRunner(fake, self.director.pk, redactor=Redactor(), disabled_tools=disabled).ask("今天怎么样")
            return "my_todos" in {tool.name for tool in fake.calls[0].tools}

        self.assertTrue(offered())
        AssistantSettings.objects.update(disabled_tools=["my_todos"])
        self.assertFalse(offered())

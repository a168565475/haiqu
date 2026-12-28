import json
import re
from dataclasses import replace
from importlib import import_module
from pathlib import Path
from unittest.mock import patch

from django.apps import apps
from django.contrib.auth.models import Permission
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from apps.assistant import flow_tools
from apps.assistant.actor import ActorDenied, actor_for
from apps.assistant.evaluation import demo_data
from apps.assistant.evaluation.demo_data import DEMO_SETTINGS, build_demo
from apps.assistant.features import FEATURES
from apps.assistant.models import AssistantSettings, default_disabled_tools
from apps.assistant.prompts import FOR_SOME, RULES
from apps.assistant.redactor import Redactor
from apps.assistant.tool_queries import Found, _lines
from apps.assistant.tools import TOOLS, available_tools, call_tool, clean
from apps.boms.models import BomLine
from apps.material_issues.requirements import build_requirement_specs
from apps.organizations.models import Employee
from apps.outsourcing.models import OutsourcingFactory
from apps.procurement.models import PurchaseGroupLine, PurchaseOrderLine
from apps.procurement.tracking_selectors import arrival_rows
from apps.production_tasks.models import ProductionTask

BANKS = Path(demo_data.__file__).parent


@override_settings(**DEMO_SETTINGS)
class DemoCase(TestCase):
    with_actions = False  # 考办事才要的几张单

    @classmethod
    def setUpTestData(cls):
        with override_settings(**DEMO_SETTINGS):
            cls.people = build_demo(actions=cls.with_actions)

    def call(self, name, who="manager", **args):
        return call_tool(self.people[who], name, json.dumps(args, ensure_ascii=False))

    def rows(self, name, who="manager", **args):
        result = self.call(name, who, **args)
        self.assertNotIn("error", result)
        return result["data"]["rows"] if isinstance(result["data"], dict) else result["data"]


class ToolDataTests(DemoCase):
    def test_find_tasks_by_words_status_and_dates(self):
        self.assertEqual([row["task_number"] for row in self.rows("find_tasks", keyword="休闲桌 白")], ["HT90003-2"])
        self.assertEqual([row["task_number"] for row in self.rows("find_tasks", keyword="northshore", status="OPEN")],
                         ["HT90001", "HT90003-1", "HT90003-2"])
        overdue = self.rows("find_tasks", keyword="折叠椅")
        self.assertEqual([(row["task_number"], row["overdue_days"]) for row in overdue], [("HT90005", 0), ("HT90001", 3)])
        self.assertEqual(self.rows("find_tasks", due_from="2099-01-01"), [])

    def test_progress_lists_outsourced_steps_and_reports_missing_numbers(self):
        result = self.call("production_progress", task_numbers=["ht90001", "HT99999"])
        row, = result["data"]
        steps = {step["craft"]: step for step in row["products"][0]["operations"]}
        self.assertEqual(steps["示例喷塑"]["orders"][0]["status"], "加工中")
        self.assertEqual((steps["示例装配"]["required"], steps["示例装配"]["cumulative"]), ("250", "0"))
        self.assertTrue(any("HT99999" in text for text in result["warnings"]))
        everything = self.rows("production_progress")
        self.assertEqual(len(everything), 3)
        self.assertIn("示例喷塑 外发加工中", everything[0]["products"][0]["operations"])  # 列全部时每道工序只有一句话

    def test_planned_dates_are_not_taken_for_a_schedule(self):
        def scheduled(who="manager", **args):
            return {row["task_number"]: row["products"][0]["scheduled"] for row in self.rows("production_progress", who, **args)}

        expected = {"HT90001": "已排产", "HT90002": "没有排产", "HT90003-1": "已排产"}
        self.assertEqual(scheduled(), expected)
        self.assertEqual(scheduled(task_numbers=list(expected)), expected)
        self.assertEqual(scheduled("follower"), {"HT90001": "本人没有看排产的权限"})

    def test_risks_shortages_and_outsourcing_have_computed_gaps(self):
        self.assertEqual([row["task_number"] for row in self.rows("delivery_risks", days=7)], ["HT90001", "HT90002"])
        shortages = self.call("material_shortages", keyword="圆管")["data"]
        self.assertEqual(shortages["by_material"], [{"material": "圆管", "unit": "支", "quantity": 510}])
        order, = self.rows("outsourcing_status", factory="明亮", due="OVERDUE")
        self.assertEqual((order["overdue_days"], order["not_returned"]), (2, [{"unit": "支", "quantity": 200}]))
        self.assertEqual(self.rows("outsourcing_status", factory="别的厂"), [])

    def test_stock_matches_every_word_and_adds_only_same_unit(self):
        data = self.call("find_stock", keyword="黑色 圆管", kind="RAW")["data"]
        self.assertEqual(data["total_by_unit"], [{"kind": "原料", "unit": "根", "quantity": 320}])
        self.assertEqual({row["zone"]: row["quantity"] for row in data["rows"]}, {"A区": 260, "B区": 60})
        self.assertEqual(self.call("find_stock", keyword="圆管")["data"]["total_by_unit"],
                         [{"kind": "半成品", "unit": "支", "quantity": 300}, {"kind": "原料", "unit": "根", "quantity": 365}])

    def test_stock_is_found_when_the_material_is_inside_the_name(self):
        """BOM 里连着说“铁圆管、方铁管”，库存里名称是圆管、方管，材质另有一栏是铁。"""
        for keyword, many in (("黑色 铁圆管", 320), ("黑色 铁圆管 20×1.0", 320), ("方铁管 25 1.2", 80), ("铁管 25×25", 80)):
            with self.subTest(keyword=keyword):
                self.assertEqual(self.call("find_stock", keyword=keyword, kind="RAW")["data"]["total_by_unit"], [{"kind": "原料", "unit": "根", "quantity": many}])
        for keyword in ("铝圆管", "不锈钢方管"):  # 材质对不上的不能算
            self.assertEqual(self.call("find_stock", keyword=keyword, kind="RAW")["total"], 0, keyword)

    def test_stock_is_found_by_the_size_written_in_a_bom(self):
        """BOM 写的是下料长度，库存是原管长度；整串去查不能变成“0 根”。"""
        for keyword in ("25*25*1.2*700", "25×25×1.2×700", "方管 25x25x1.2"):
            with self.subTest(keyword=keyword):
                result = self.call("find_stock", keyword=keyword, kind="RAW")
                self.assertEqual([row["quantity"] for row in result["data"]["rows"]], [80])
        self.assertIn("按 25*25*1.2 查的", self.call("find_stock", keyword="25*25*1.2*700")["warnings"][0])
        self.assertNotIn("warnings", self.call("find_stock", keyword="方管 25*25*1.2"))
        self.assertIn("才能说没有库存", self.call("find_stock", keyword="不锈钢管 50*50")["warnings"][0])

    def test_purchases_filter_by_status_supplier_and_number(self):
        row, = self.rows("purchase_arrivals", status="OVERDUE")
        self.assertEqual((row["task_number"], row["not_received"], row["overdue_days"]), ("HT90001", 2000, 5))
        self.assertEqual([row["task_number"] for row in self.rows("purchase_arrivals", supplier="蓝海")], ["HT90002"])
        self.assertEqual([row["task_number"] for row in self.rows("purchase_arrivals", task_numbers=["HT90003"])], ["HT90003-1"])

    def test_bom_by_task_and_by_material(self):
        result = self.call("bom_lines", task_numbers=["HT90003"])
        self.assertEqual({row["task_number"] for row in result["data"]["rows"]}, {"HT90003-1", "HT90003-2"})
        self.assertTrue(any("HT90003-2" in text and "没有确认" in text for text in result["warnings"]))
        self.assertEqual(self.call("bom_lines", keyword="螺丝")["data"]["used_by_tasks"],
                         ["HT90001", "HT90002", "HT90003-1", "HT90003-2"])

    def test_no_money_or_contacts_in_any_result(self):
        arguments = {"open_page": {"page": "生产订单"}, "search_history": {"keyword": "圆管"}, "find_stock": {"keyword": "圆管"}, "bom_lines": {"keyword": "螺丝"}, "purchase_arrivals": {"status": "ALL"}, "purchase_needs": {"task_numbers": ["HT90001"]}}
        for name in TOOLS:
            with self.subTest(tool=name):
                text = json.dumps(self.call(name, **arguments.get(name, {})), ensure_ascii=False)
                for secret in ("88.66", "3.17", "1.25", "13800000000", "13900000000", "price", "amount", "phone"):
                    self.assertNotIn(secret, text)


class MissingNumberTests(DemoCase):
    """打错的单号不能让模型答成“不缺料”“都到齐了”。"""

    def test_unknown_finished_and_clean_tasks_are_told_apart(self):
        for name in ("material_shortages", "purchase_arrivals", "outsourcing_status"):
            with self.subTest(tool=name):
                text = " ".join(self.call(name, task_numbers=["HT95555", "HT90005", "HT90004"]).get("warnings", []))
                self.assertIn("没有查到生产任务 HT95555", text)
                self.assertIn("HT90005 已经完成或取消", text)
                self.assertRegex(text, "HT90004 没有")

    def test_shortage_notes_are_only_about_the_asked_tasks(self):
        notes = self.call("material_shortages", task_numbers=["HT90003"])["warnings"]
        self.assertTrue(any(note.startswith("HT90003-1：") for note in notes))
        self.assertFalse(any(note.startswith(("HT90001", "HT90002", "HT90004")) for note in notes))

    def test_only_the_asked_tasks_are_calculated_with_the_same_result(self):
        everything = self.rows("material_shortages")
        self.assertEqual({row["task_number"] for row in everything}, {"HT90001", "HT90002", "HT90003-1"})
        with patch("apps.assistant_api.brief.build_requirement_specs", wraps=build_requirement_specs) as calculate:
            asked = self.rows("material_shortages", task_numbers=["ht90003"])
        self.assertEqual(asked, [row for row in everything if row["task_number"].startswith("HT90003")])
        self.assertEqual(calculate.call_count, 2)  # HT90003-1 和 HT90003-2，别的单不算
        with patch("apps.assistant_api.brief.build_requirement_specs", wraps=build_requirement_specs) as calculate:
            self.assertEqual(self.rows("material_shortages", task_numbers=["HT9000"]), [])
        self.assertEqual(calculate.call_count, 0)  # 不能把 HT90001 当成 HT9000 的分单

    def test_attendance_only_people_are_not_told_nobody_came(self):
        nobody = Employee.objects.get(pk=self.people["nobody"])
        nobody.user.user_permissions.add(Permission.objects.get(content_type__app_label="attendance", codename="view_attendance"))
        result = self.call("workforce_today", "nobody")
        self.assertIsNone(result["data"])
        self.assertIn("算不出来", result["warnings"][0])


class PurchaseAndBomTests(DemoCase):
    def test_one_tasks_bom_is_listed_in_full(self):
        result = self.call("bom_lines", task_numbers=["HT90004"])
        self.assertEqual((len(result["data"]["rows"]), result["total"]), (45, 45))
        self.assertNotIn("truncated", result)
        self.assertEqual(result["data"]["same_in_every_row"]["task_number"], "HT90004")  # 每行一样的只写一次
        self.assertNotIn("task_number", result["data"]["rows"][0])

    def test_the_longest_real_bom_fits(self):
        """正式站最长的一张单有 128 行。"""
        rows = [{"task_number": "HT90004", "product": "吊篮椅" if n % 2 else "配套茶几", "color": "灰色", "bom_status": "已确认", "section": "五金件",
                 "part": f"示例配件{n:03d}", "material": "碳钢", "specification": "M6*20*1.5 镀锌", "per_product": "4", "total": "3200", "unit": "个"} for n in range(128)]
        found = replace(TOOLS["bom_lines"], run=lambda actor, args: _lines(rows))
        with patch.dict(TOOLS, {"bom_lines": found}):
            result = self.call("bom_lines", task_numbers=["HT90004"])
        self.assertEqual(len(result["data"]["rows"]), 128)
        self.assertNotIn("truncated", result)

    def test_bom_by_material_stays_short_and_counts_every_task(self):
        with patch("apps.assistant.tool_queries.MAX_ROWS", 2):
            result = self.call("bom_lines", keyword="六角螺丝")
        self.assertEqual((len(result["data"]["rows"]), result["total"], result["data"]["used_by_task_count"]), (2, 4, 4))
        self.assertIn("一共 4 条", result["truncated"])

    def test_arrivals_add_up_by_unit_and_supplier(self):
        data = self.call("purchase_arrivals")["data"]
        self.assertEqual(data["total_by_unit"], [
            {"unit": "个", "ordered": 5200, "received": 0, "not_received": 5200},
            {"unit": "米", "ordered": 600, "received": 0, "not_received": 600}])
        self.assertEqual(data["by_supplier"], [{"supplier": "示例永固五金", "lines": 2, "overdue_lines": 1},
                                               {"supplier": "示例蓝海纺织", "lines": 1, "overdue_lines": 0}])

    def test_unknown_quantities_are_not_added_up(self):
        from apps.assistant import tool_queries

        def rows(**options):
            found = arrival_rows(**options)
            for row in found:
                if row["unit"] == "米":
                    row["unreceived_quantity"] = None
            return found

        with patch.object(tool_queries, "arrival_rows", rows):
            result = self.call("purchase_arrivals")
        self.assertEqual([row["unit"] for row in result["data"]["total_by_unit"]], ["个"])
        self.assertTrue(any("1 行" in text and "核对" in text for text in result["warnings"]))

    def test_needs_without_a_number_are_one_row_per_task(self):
        result = self.call("purchase_needs")
        rows = {row["task_number"]: row for row in result["data"]}
        self.assertEqual({number: (row["materials"], row["to_check"]) for number, row in rows.items()},
                         {"HT90001": (1, 0), "HT90002": (1, 0), "HT90003-1": (1, 0), "HT90003-2": (0, 1), "HT90004": (45, 0)})
        self.assertEqual(result["data"][0]["task_number"], "HT90001")  # 最迟采购日最早的排最前
        self.assertGreater(result["data"][0]["buy_overdue_days"], 0)
        self.assertTrue(any("库存" in text for text in result["warnings"]))

    def test_needs_of_one_task_list_every_material(self):
        result = self.call("purchase_needs", task_numbers=["HT90004"])
        self.assertEqual((len(result["data"]["rows"]), result["total"]), (45, 45))
        row, = self.rows("purchase_needs", task_numbers=["HT90002"])
        self.assertEqual((row["material"], row["required"], row["ordered"], row["not_ordered"], row["unit"], row["status"]),
                         ("六角螺丝", 1440, 0, 1440, "个", "还没下单"))

    def test_needs_that_cannot_be_checked_say_so(self):
        row, = self.rows("purchase_needs", task_numbers=["HT90003-2"])
        self.assertEqual(row["status"], "待核对")
        self.assertNotIn("not_ordered", {key for key, value in row.items() if value is not None})
        self.assertIn("BOM", row["check_why"])

    def test_needs_by_material_add_up(self):
        data = self.call("purchase_needs", keyword="螺丝")["data"]
        self.assertEqual(data["total_by_unit"], [{"unit": "个", "not_ordered": 1440}])
        self.assertEqual([row["task_number"] for row in data["rows"]], ["HT90002"])

    def test_lines_marked_as_not_to_buy_are_not_missing(self):
        """采购单里标了“不买”的（有库存、客供、线下已买），采购单页面不算没下单，这里也不能说还没买。"""
        self.assertEqual(PurchaseGroupLine.objects.filter(source_snapshot__part_name_snapshot="六角螺丝").update(skip_reason="IN_STOCK"), 1)
        self.assertEqual(self.call("purchase_needs", keyword="螺丝")["total"], 0)
        self.assertNotIn("HT90002", {row["task_number"] for row in self.call("purchase_needs")["data"]})

    def test_asking_by_material_points_to_what_was_already_bought(self):
        self.assertTrue(any("purchase_arrivals" in text for text in self.call("purchase_needs", keyword="螺丝")["warnings"]))

    def test_needs_explain_a_number_with_nothing_left(self):
        result = self.call("purchase_needs", task_numbers=["HT99999", "HT90005"])
        self.assertIn("没有查到生产任务 HT99999", result["warnings"][0])
        self.assertIn("HT90005 已经完成或取消", result["warnings"][1])

    def test_needs_are_the_same_rows_as_the_page(self):
        for who in ("manager", "follower", "buyer", "planner"):
            with self.subTest(who=who):
                client = APIClient()
                client.force_authenticate(Employee.objects.get(pk=self.people[who]).user)
                page = client.get("/api/v1/purchase-tracking/coverage/", {"purchase_scope": "ALL", "page_size": 100})
                self.assertEqual(page.status_code, 200)
                expected = sorted((row["task_number"], row["material_name"]) for row in page.data["data"])
                numbers = sorted({number for number, _ in expected})
                rows = self.rows("purchase_needs", who, task_numbers=numbers)
                self.assertEqual(sorted((row["task_number"], row["material"]) for row in rows), expected)


class PausedTaskTests(DemoCase):
    """暂停的单先不用买、不用催：直接查也要看得出来，不能和固定流程两个说法。演示数据里 HT90004 是暂停的。"""

    def pause(self, *numbers):
        ProductionTask.objects.filter(task_number__in=numbers).update(status="PAUSED")

    def marked(self, result):
        data = result["data"]
        shared = data.get("same_in_every_row", {}) if isinstance(data, dict) else {}
        rows = data["rows"] if isinstance(data, dict) else data
        return {(row | shared)["task_number"] for row in rows if (row | shared).get("task_status") == "暂停中"}

    def note(self, result):
        found = [text for text in result.get("warnings", []) if "暂停中" in text]
        self.assertLessEqual(len(found), 1)
        return found[0] if found else ""

    def test_what_is_left_to_buy(self):
        whole = self.call("purchase_needs")  # 每张单一行
        self.assertEqual((self.marked(whole), len(whole["data"])), ({"HT90004"}, 5))
        self.assertIn("一共 5 张生产任务单，其中 1 张暂停中：HT90004", self.note(whole))
        named = self.call("purchase_needs", task_numbers=["HT90004"])  # 点名的一张，每种料一行，照样列全
        self.assertEqual((self.marked(named), len(named["data"]["rows"])), ({"HT90004"}, 45))
        self.assertIn("HT90004 现在暂停中", self.note(named))
        mixed = self.call("purchase_needs", task_numbers=["HT90004", "HT90002"])  # 只有暂停的那些行才标
        self.assertEqual((self.marked(mixed), len(mixed["data"]["rows"])), ({"HT90004"}, 46))
        self.assertIn("一共 2 张生产任务单，其中 1 张暂停中：HT90004，占 45 行", self.note(mixed))
        self.pause("HT90002")
        self.assertEqual(self.marked(self.call("purchase_needs", keyword="螺丝")), {"HT90002"})

    def test_arrivals_outsourcing_and_shortages(self):
        for name in ("purchase_arrivals", "outsourcing_status", "material_shortages"):
            with self.subTest(name):
                before = self.call(name)
                self.assertEqual((self.marked(before), self.note(before)), (set(), ""))
        self.pause("HT90001")
        for name, tasks in (("purchase_arrivals", 3), ("outsourcing_status", 1), ("material_shortages", 3)):
            with self.subTest(name):
                result = self.call(name)
                self.assertEqual(self.marked(result), {"HT90001"})
                self.assertIn("HT90001 现在暂停中" if tasks == 1 else f"一共 {tasks} 张生产任务单，其中 1 张暂停中：HT90001", self.note(result))
                self.assertEqual(self.marked(self.call(name, task_numbers=["HT90001"])), {"HT90001"})

    def test_queries_that_already_say_so(self):
        self.pause("HT90001")
        self.assertEqual({row["task_number"]: row["stage"] for row in self.rows("delivery_risks")}["HT90001"], "已暂停")
        self.assertEqual(self.rows("production_progress", task_numbers=["HT90001"])[0]["status"], "已暂停")
        self.assertEqual([row["status"] for row in self.rows("find_tasks", keyword="HT90001")], ["已暂停"])

    def test_nothing_changes_for_the_others(self):
        """没有暂停的单时，一行、一句都不多。"""
        ProductionTask.objects.filter(status="PAUSED").update(status="IN_PRODUCTION")
        for name in ("purchase_needs", "purchase_arrivals", "outsourcing_status", "material_shortages"):
            result = self.call(name)
            self.assertNotIn("task_status", json.dumps(result, ensure_ascii=False))
            self.assertEqual(self.note(result), "")


class ToolAccessTests(DemoCase):
    def test_old_grants_do_not_widen_through_other_modules(self):
        """旧的单独授权只能看自己的单；另有库存模块权限时，页面不会因此多给，智能体也不能。"""
        keeper = Employee.objects.get(pk=self.people["keeper"])
        keeper.user.user_permissions.add(*Permission.objects.filter(codename__in=["view_productiontask", "view_bom"]))
        client = APIClient()
        client.force_authenticate(keeper.user)
        self.assertEqual(client.get("/api/v1/production-tasks/", {"page_size": 100}).data["data"], [])
        self.assertEqual(self.rows("find_tasks", "keeper"), [])
        self.assertEqual(self.rows("bom_lines", "keeper", keyword="螺丝"), [])
        self.assertIn("error", self.call("open_page", "keeper", page="生产任务单", number="HT90001"))

    def test_sales_access_switch_gives_the_same_answer(self):
        for enabled in (True, False):
            with self.subTest(enabled=enabled), override_settings(SALES_ACCESS_ENABLED=enabled):
                self.assertEqual([row["task_number"] for row in self.rows("find_tasks", "follower")], ["HT90001"])
                self.assertEqual(self.call("find_tasks", "nobody")["error"], "本人在 ERP 里没有查看这类内容的权限。")
                self.assertEqual(self.call("find_stock", "keeper", keyword="黑色 圆管", kind="RAW")["data"]["total_by_unit"][0]["quantity"], 320)

    def test_a_task_number_in_the_material_keyword_is_pointed_out(self):
        for name in ("purchase_needs", "purchase_arrivals", "material_shortages", "bom_lines"):
            result = self.call(name, keyword="HT90004")
            self.assertIn("HT90004 像是单号，请放到 task_numbers", " ".join(result["warnings"]), name)
        self.assertNotIn("像是单号", str(self.call("purchase_needs", keyword="M6*20")))
        self.assertNotIn("像是单号", str(self.call("purchase_needs", task_numbers=["HT90004"])))

    def test_materials_can_be_named_by_their_kind(self):
        rows = self.rows("purchase_needs", task_numbers=["HT90003-1"], keyword="管材")
        self.assertEqual([row["material"] for row in rows], ["桌腿"])

    def test_tool_list_follows_permissions(self):
        self.assertEqual(set(available_tools(actor_for(self.people["manager"]))), {name for name, tool in TOOLS.items() if not tool.actions})
        self.assertEqual(set(available_tools(actor_for(self.people["follower"]))),
                         {"find_tasks", "production_progress", "production_overview", "delivery_risks", "purchase_arrivals", "purchase_needs",
                          "bom_lines", "open_page", "search_history", "remember", "read_file",
                          "export_excel", "my_todos", "my_work", "run_flow", "start_task", "watch", "schedule"})
        self.assertEqual(set(available_tools(actor_for(self.people["nobody"]))), {"open_page", "search_history", "remember", "read_file",
                          "export_excel", "my_todos", "my_work"})  # 一样都查不了的，不给流程和后台任务

    def test_calling_a_tool_without_permission_is_refused(self):
        for who, name in (("follower", "find_stock"), ("follower", "outsourcing_status"), ("nobody", "find_tasks")):
            args = {"keyword": "圆管"} if name == "find_stock" else {}
            self.assertEqual(self.call(name, who, **args), {"error": "本人在 ERP 里没有查看这类内容的权限。"})

    def test_follower_sees_only_followed_tasks(self):
        self.assertEqual([row["task_number"] for row in self.rows("find_tasks", "follower")], ["HT90001"])
        self.assertEqual({row["task_number"] for row in self.rows("purchase_arrivals", "follower", status="ALL")}, {"HT90001"})
        self.assertEqual(self.call("bom_lines", "follower", keyword="螺丝")["data"]["used_by_tasks"], ["HT90001"])
        self.assertEqual(self.rows("production_progress", "follower", task_numbers=["HT90003-1"]), [])

    def test_same_records_as_the_pages(self):
        for who in ("manager", "follower"):
            client = APIClient()
            client.force_authenticate(Employee.objects.get(pk=self.people[who]).user)
            tasks = client.get("/api/v1/production-tasks/", {"page_size": 100}).data["data"]
            self.assertEqual({row["task_number"] for row in tasks}, {row["task_number"] for row in self.rows("find_tasks", who)})
            arrivals = client.get("/api/v1/purchase-tracking/arrivals/", {"purchase_scope": "ALL"}).data["data"]
            self.assertEqual({row["purchase_order_no"] for row in arrivals},
                             {row["purchase_order"] for row in self.rows("purchase_arrivals", who, with_numbers=True)})

    def test_disabled_employee_is_denied(self):
        Employee.objects.filter(pk=self.people["manager"]).update(status="LEFT")
        with self.assertRaises(ActorDenied):
            self.call("find_tasks")


class ToolContractTests(DemoCase):
    def test_what_the_model_is_told_gives_no_answers_away(self):
        """说明和工具描述里举的例子，不能是考试数据里的料名、厂家、产品、数量和日期，也不能是题目原话：不然分不清它是查到的，还是照着例子说的。"""
        told = {"说明": RULES, "用得上的人才给的": "\n".join(text for _, text in FOR_SOME), "流程": flow_tools.HOW, **{name: json.dumps([tool.description, tool.parameters], ensure_ascii=False) for name, tool in TOOLS.items()}}
        names = set(PurchaseOrderLine.objects.values_list("part_name_snapshot", flat=True)) | set(PurchaseOrderLine.objects.values_list("supplier_name_snapshot", flat=True))
        names |= set(BomLine.objects.values_list("part_name", flat=True)) | set(OutsourcingFactory.objects.values_list("name", flat=True))
        names |= {name for task in ProductionTask.objects.prefetch_related("products") for name in (task.task_number, *(line.product_name_snapshot for line in task.products.all()))}
        names |= {"圆管", "方管", "坐垫布", "螺丝", "蓝海", "永固", "明亮喷塑"}
        cases = [case for path in BANKS.glob("demo_*bank.json") if "nav" not in path.name for case in json.loads(path.read_text("utf-8"))["cases"]]
        numbers = {word for case in cases for key in ("contains", "card", "form") for group in case["expect"].get(key, ()) for word in group if re.fullmatch(r"[\d.,]{3,}", word)}
        nav = json.loads((BANKS / "demo_nav_bank.json").read_text("utf-8"))
        asked = {text for case in cases for text in case["turns"]} | {say for page in nav["pages"].values() for say in page["asks"] + page["names"]}
        asked = {re.sub(r"\W", "", say) for say in asked | {row["say"] for key in ("others", "fresh", "denied", "nowhere") for row in nav[key]}}
        self.assertGreater(len(names), 10)
        for where, text in told.items():
            limits = re.sub(r'"(?:min|max)\w+": [\d.]+', "", text)  # 参数的上下限不算例子
            self.assertEqual([name for name in names if name and name in text], [], where)
            self.assertEqual([number for number in numbers if re.search(rf"(?<![\d.]){re.escape(number)}(?![\d.])", limits)], [], where)
            self.assertEqual(re.findall(r"\d{4}-\d{2}-\d{2}|\d{1,2} ?[号日]|\d{1,2}:\d{2}", text), [], where)
            self.assertEqual([quote for quote in re.findall(r"“([^”]+)”", text) if len(quote) > 4 and re.sub(r"\W", "", quote) in asked], [], where)

    def test_bad_input_is_returned_as_an_error(self):
        manager = self.people["manager"]
        self.assertIn("JSON", call_tool(manager, "find_tasks", "{坏的")["error"])
        self.assertIn("没有 drop_table", call_tool(manager, "drop_table", "{}")["error"])
        self.assertIn("error", self.call("find_tasks", status="随便"))
        self.assertIn("error", self.call("find_stock"))
        self.assertIn("error", self.call("find_tasks", due_from="2026-02-31"))

    def test_long_lists_are_cut_with_the_real_total(self):
        with patch("apps.assistant.tool_queries.MAX_ROWS", 2):
            result = self.call("find_tasks")
        self.assertEqual((len(result["data"]), result["total"]), (2, 6))
        self.assertIn("一共 6 条", result["truncated"])

    def test_huge_results_are_cut_and_say_so(self):
        rows = [{"task_number": f"HT{i:05d}", "text": "字" * 900} for i in range(30)]
        tool = replace(TOOLS["find_tasks"], run=lambda actor, args: Found(list(rows), 30))
        with patch.dict(TOOLS, {"find_tasks": tool}):
            result = self.call("find_tasks")
        self.assertLess(len(json.dumps(result, ensure_ascii=False)), 21_000)
        self.assertLess(len(result["data"]), 30)
        self.assertEqual(result["truncated"], f"一共 30 条，只列出前 {len(result['data'])} 条，请缩小范围。")

    def test_write_attempts_inside_a_tool_are_blocked(self):
        def bad(actor, args):
            Employee.objects.filter(pk=actor.employee.pk).update(display_name="被改了")
            return Found([])

        tool = TOOLS["find_tasks"]
        with patch.dict(TOOLS, {"find_tasks": replace(tool, run=bad)}):
            self.assertEqual(self.call("find_tasks"), {"error": "这类数据暂时查不了。"})
        self.assertEqual(Employee.objects.get(pk=self.people["manager"]).display_name, "陈示例")

    def test_clean_values(self):
        self.assertEqual(clean({"id": 1, "quantity": "320.0000", "unit_price": 5, "code": "0012", "note": "", "rows": [{"href": "/x", "n": 1.0}]}),
                         {"quantity": 320, "code": "0012", "rows": [{"n": 1.0}]})

    def test_redactor_reads_real_customer_records(self):
        redactor = Redactor.from_database()
        self.assertEqual(redactor.mask("北岸花园和 Lakeview Patio 的单"), "客户#1和 客户#2 的单")


class UpgradeTests(TestCase):
    def test_new_query_is_off_in_settings_saved_before_it_existed(self):
        migration = import_module("apps.assistant.migrations.0002_purchase_needs_off")
        config = AssistantSettings.load()
        AssistantSettings.objects.filter(pk=config.pk).update(enabled=True, disabled_tools=["find_stock"])
        migration.turn_off(apps, None)
        migration.turn_off(apps, None)
        config.refresh_from_db()
        self.assertEqual((config.enabled, config.disabled_tools), (True, ["find_stock", "purchase_needs"]))
        migration.forget(apps, None)
        config.refresh_from_db()
        self.assertEqual(config.disabled_tools, ["find_stock"])

    def test_everything_of_this_step_is_off_after_the_upgrade(self):
        """从上一版升级上来的设置：这一步的新功能一样都不能自己打开，原来开着的不动。"""
        steps = [import_module(f"apps.assistant.migrations.{name}") for name in ("0017_step3_off", "0019_next_steps", "0020_pick_cards", "0022_learned_ways", "0023_my_work_off")]
        added = [name for step in steps for name in step.NAMES]
        before = ["remember"]
        AssistantSettings.load()
        AssistantSettings.objects.update(enabled=True, disabled_tools=before)
        for step in (*steps, *steps):
            step.turn_off(apps, None)
        self.assertEqual(AssistantSettings.objects.get().disabled_tools, [*before, *added])
        # 新装时默认关的，和升级时补关的是同一批；以后再加工具忘了写迁移，这里会过不去
        known = {"find_stock", "purchase_arrivals", "purchase_needs", "bom_lines", "remember", "read_file", "export_excel", "prepare_form", "my_todos", "run_flow", "start_task"}
        self.assertEqual(set(default_disabled_tools()) - known, set(added))
        self.assertLessEqual(set(added), TOOLS.keys() | FEATURES.keys())
        for step in steps:
            step.forget(apps, None)
        self.assertEqual(AssistantSettings.objects.get().disabled_tools, before)

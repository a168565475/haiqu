import json
from dataclasses import replace
from unittest.mock import patch

from django.contrib.auth.models import Permission
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from apps.assistant.actor import ActorDenied, actor_for
from apps.assistant.evaluation.demo_data import DEMO_SETTINGS, build_demo
from apps.assistant.redactor import Redactor
from apps.assistant.tool_queries import Found
from apps.assistant.tools import TOOLS, available_tools, call_tool, clean
from apps.material_issues.requirements import build_requirement_specs
from apps.organizations.models import Employee


@override_settings(**DEMO_SETTINGS)
class DemoCase(TestCase):
    @classmethod
    def setUpTestData(cls):
        with override_settings(**DEMO_SETTINGS):
            cls.people = build_demo()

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
        self.assertIn("示例喷塑 WF", everything[0]["products"][0]["operations"])  # 列全部时每道工序只有一句话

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
        arguments = {"open_page": {"page": "生产订单"}, "search_history": {"keyword": "圆管"}, "find_stock": {"keyword": "圆管"}, "bom_lines": {"keyword": "螺丝"}, "purchase_arrivals": {"status": "ALL"}}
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
        self.assertEqual({row["task_number"] for row in everything}, {"HT90001", "HT90003-1"})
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

    def test_tool_list_follows_permissions(self):
        self.assertEqual(set(available_tools(actor_for(self.people["manager"]))), set(TOOLS))
        self.assertEqual(set(available_tools(actor_for(self.people["follower"]))),
                         {"find_tasks", "production_progress", "production_overview", "delivery_risks", "purchase_arrivals", "bom_lines",
                          "open_page", "search_history"})
        self.assertEqual(set(available_tools(actor_for(self.people["nobody"]))), {"open_page", "search_history"})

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
                             {row["purchase_order"] for row in self.rows("purchase_arrivals", who)})

    def test_disabled_employee_is_denied(self):
        Employee.objects.filter(pk=self.people["manager"]).update(status="LEFT")
        with self.assertRaises(ActorDenied):
            self.call("find_tasks")


class ToolContractTests(DemoCase):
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

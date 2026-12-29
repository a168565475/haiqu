"""查谁报了多少：已提交的和等着核实的分开，各看各车间的，不带工钱。"""
import json
from datetime import timedelta

from django.utils import timezone

from apps.assistant import exports
from apps.assistant.tools import execute_tool
from apps.workshop_reporting.models import PendingWorkReport

from .test_punch_cards import PunchCase


class ReportQueryTests(PunchCase):
    def ask(self, who="metal", **args):
        result = execute_tool(self.people[who], "find_reports", json.dumps(args, ensure_ascii=False)).result
        self.assertNotRegex(json.dumps(result, ensure_ascii=False), "0\\.39|0\\.44|1\\.76|amount|price|工钱.{0,3}\\d")
        return result

    def rows(self, who="metal", **args):
        return [(row["employee"], row["task_number"], row["submitted"], row["waiting"]) for row in self.ask(who, **args)["data"]["rows"]]

    def test_today_unless_he_says_otherwise(self):
        self.assertEqual(self.rows(), [("工人乙", "HT90008", 0, 45), ("工人甲", "HT90008", 0, 60)])
        self.assertEqual(self.rows(employee="工人甲"), [("工人甲", "HT90008", 0, 60)])
        yesterday = (timezone.localdate() - timedelta(days=1)).isoformat()
        self.assertEqual(self.rows(employee="工人甲", date_from=yesterday, date_to=yesterday), [("工人甲", "HT90008", 0, 30)])
        both = self.ask(employee="工人甲", date_from=yesterday)
        self.assertEqual([row["waiting"] for row in both["data"]["rows"]], [60, 30])
        self.assertEqual([(row["employee"], row["waiting"]) for row in both["data"]["totals"]], [("工人甲", 90)])
        self.assertIn("一次最多查", self.ask(date_from="2020-01-01")["error"])

    def test_what_is_in_and_what_still_waits_are_apart(self):
        order = self.order()
        wrong = next(row for row in order["rows"] if row["employee_name"] == "工人乙")
        self.desk("metal").patch(f"/api/v1/workshop-reporting/pending-work-reports/{wrong['id']}/", {"quantity": 40}, format="json", HTTP_IF_MATCH=wrong["etag"])
        changed = self.ask(employee="工人乙")
        self.assertEqual((changed["data"]["rows"][0]["waiting"], changed["data"]["rows"][0]["reported_by_worker"]), (40, 45))
        self.press(self.card(), self.order()["etag"])
        self.assertEqual(self.rows(), [("工人乙", "HT90008", 40, 0), ("工人甲", "HT90008", 60, 0)])  # 核实过的不再算一遍

    def test_the_sheet_has_no_money_either(self):
        name, columns = exports.COLUMNS["find_reports"]
        row = self.ask()["data"]["rows"][0]
        self.assertEqual(name, "报工")
        self.assertLessEqual(set(columns), set(row))
        self.assertFalse([key for key in columns if any(word in key for word in ("price", "amount", "wage"))])

    def test_each_sees_his_own_workshop(self):
        self.assertEqual(self.rows("assembly"), [("工人丙", "HT90001", 0, 25)])
        nothing = self.ask("metal", employee="工人丙")
        self.assertEqual(nothing["data"]["rows"], [])
        self.assertIn("不是本人看得到的车间", nothing["warnings"][0])
        self.assertEqual(len(self.rows("director")), 3)
        self.assertEqual(self.rows("director", task_number="HT90001"), [("工人丙", "HT90001", 0, 25)])
        for who in ("buyer", "nobody"):
            self.assertIn("error", self.ask(who))
        self.assertEqual(PendingWorkReport.objects.exclude(confirmed_at=None).count(), 0)

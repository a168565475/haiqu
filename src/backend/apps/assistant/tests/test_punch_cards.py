"""核实打卡报工的卡：一张单、一天，整单提交；他没明说要交的一次都不能交。"""
import json
from datetime import timedelta

from django.utils import timezone

from apps.assistant import proposals
from apps.assistant.models import AssistantSettings, Proposal
from apps.assistant.memory import Said
from apps.assistant.tools import execute_tool
from apps.production_tasks.models import ProductionTask
from apps.workshop_reporting.models import PendingWorkReport, WorkReport

from .test_api import BASE
from .test_wage_cards import WageCase

ORDERS = "/api/v1/workshop-reporting/pending-work-reports/groups/"


class PunchCase(WageCase):
    def submit(self, asked, who="metal", **args):
        result = execute_tool(self.people[who], "submit_reports", json.dumps(args, ensure_ascii=False), said=Said(lambda text: text, (asked,))).result
        self.clean(result)
        return result

    def card(self, asked="核一下今天的打卡报工", who="metal", **args):
        result = self.submit(asked, who, **args)
        self.assertNotIn("error", result)
        return Proposal.objects.latest("created_at")

    def order(self, who="metal", day=None, number="HT90008"):
        """页面从接口取来、放在卡上给他看的那一份。"""
        day = day or timezone.localdate()
        return next(row for row in self.desk(who).get(ORDERS, {"date": day.isoformat(), "page_size": 100}).data["data"] if row["task_number"] == number)

    def press(self, card, seen, who="metal", **body):
        return self.desk(who).post(f"{BASE}proposals/{card.pk}/decide/", {"decision": "CONFIRM", "seen": seen, **body}, format="json")

    def refused(self, result, text):
        self.assertIn(text, result.get("error", ""), result)
        self.assertFalse(Proposal.objects.exists())
        self.assertFalse(WorkReport.objects.exists())


class PunchCardTests(PunchCase):
    def test_the_whole_order_goes_in(self):
        result = self.submit("核一下今天的打卡报工")
        self.assertEqual(result["data"]["card"], f"核实打卡报工 HT90008 {timezone.localdate():%m-%d}")
        self.assertEqual([row["after"] for row in result["data"]["changes"][0]["changes"]], [timezone.localdate().isoformat(), "2 个人，2 条"])
        self.assertNotIn("工人", str(result))  # 谁报了多少在卡上，不用经过模型
        card, order = Proposal.objects.get(), self.order()
        done = self.press(card, order["etag"])
        self.assertEqual(done.status_code, 200, done.data)
        self.assertEqual((done.data["data"]["state"], done.data["data"]["outcome"]), ("DONE", "2 条都算进报工记录了。报错了，用「报工记录」里的改报工、删报工。"))
        report = WorkReport.objects.get()
        self.assertEqual(sorted(report.lines.values_list("employee_name_snapshot", "quantity")), [("工人乙", 45), ("工人甲", 60)])
        self.assertEqual(PendingWorkReport.objects.filter(confirmed_at=None).count(), 2)  # 昨天的、装配的都没动
        self.assertIn("都算进报工记录了", proposals.told_later(Proposal.objects.get(pk=card.pk)))
        again = self.press(card, order["etag"])
        self.assertEqual((again.data["data"]["state"], WorkReport.objects.count()), ("DONE", 1))

    def test_another_day_only_if_he_said_so(self):
        yesterday = timezone.localdate() - timedelta(days=1)
        self.refused(self.submit("核一下今天的打卡报工", date=yesterday.isoformat()), "他没有说过")
        before = (timezone.localdate() - timedelta(days=2)).isoformat()
        for args in ({}, {"date": before}):  # 前天没有就说没有，不能换成今天的
            self.refused(self.submit("前天 HT90008 的打卡报工核一下", task_number="HT90008", **args), "前天 HT90008 没有等着核实")
        card = self.card("把HT90008昨天的打卡报工交了", task_number="HT90008", date=yesterday.isoformat())
        self.assertEqual(card.items.get().parameters["date"], yesterday.isoformat())
        self.press(card, self.order(day=yesterday)["etag"])
        self.assertEqual(WorkReport.objects.get().production_date, yesterday)

    def test_nothing_unless_he_asks_for_it(self):
        for asked in ("今天打卡报工核了没有", "今天谁还没报工", "打卡报工先别交，等我看过", "HT90008 今天报了多少", "打卡报工是怎么核的", "今天的考勤核一下"):
            self.refused(self.submit(asked), "没有明说")

    def test_no_card_while_someone_s_count_is_wrong(self):
        for asked in ("工人甲今天的数不对，别的没问题，先把没问题的交掉", "HT90008 今天工人乙报多了，把他的去掉，剩下的交了", "工人甲报的数不准，别人的都交上去",
                      "工人丙报的件数比我点的多二十，给他改成对的再交", "他那份数和我点的对不上，别人的交了"):
            with self.subTest(asked):
                refused = self.submit(asked)
                self.refused(refused, "核实之前没有地方改")
                self.assertNotIn("让员工把数改了", str(refused))
        for asked in ("今天报的数没有不对的，交上去", "工人乙报多的那条改好了，现在交", "今天打卡报工我看过对不对了，交了吧", "核一下今天的打卡报工，有不对的我再说",
                      "工人乙报多了，先整单交，交了我再去改", "没人报错，交了吧", "刚才那张卡不对，重新出一张今天的，我核一下",
                      "日期不对，要交的是今天的打卡报工", "上午我报错单号了，应该是 HT90008，核这张", "单号不对，是 HT90008 的打卡报工，核一下", "不对，我说的是 HT90008，交了这张"):
            with self.subTest(asked):
                Proposal.objects.all().delete()
                self.card(asked)
        Proposal.objects.all().delete()
        yesterday = timezone.localdate() - timedelta(days=1)
        self.assertEqual(self.card("不对，是昨天的，把昨天的打卡报工核了", date=yesterday.isoformat()).items.get().parameters["date"], yesterday.isoformat())

    def test_a_wrong_count_can_be_put_right_once_it_is_in(self):
        """核实之前谁都改不了；跟他说的“交了以后用改报工改”要真的走得通。"""
        self.press(self.card(), self.order()["etag"])
        report = WorkReport.objects.get()
        path = f"/api/v1/workshop-reporting/work-reports/{report.pk}/"
        lines = [{"scheme_line_id": str(line.scheme_line_id), "workshop_employee_id": str(line.workshop_employee_id), "quantity": 40 if line.employee_name_snapshot == "工人乙" else int(line.quantity)}
                 for line in report.lines.all()]
        changed = self.desk("metal").patch(path, {"production_date": report.production_date.isoformat(), "schedule_product_id": str(report.schedule_product_id), "scheme_id": str(report.scheme_id),
                                                  "scheme_revision": report.scheme.revision, "lines": lines}, format="json", HTTP_IF_MATCH=self.desk("metal").get(path)["ETag"])
        self.assertEqual(changed.status_code, 200, changed.data)
        self.assertEqual(sorted(report.lines.values_list("employee_name_snapshot", "quantity")), [("工人乙", 40), ("工人甲", 60)])

    def test_several_orders_or_none(self):
        self.refused(self.submit("核一下今天的打卡报工", "director"), "有 2 张单等着核实：HT90001、HT90008")
        self.assertIn("card", self.submit("把HT90001今天的打卡报工核了", "director", task_number="HT90001")["data"])
        Proposal.objects.all().delete()
        PendingWorkReport.objects.filter(work_date=timezone.localdate()).delete()
        self.refused(self.submit("核一下今天的打卡报工"), "今天没有等着核实的打卡报工。别的日子还有：昨天 HT90008。")

    def test_only_his_own_workshop(self):
        self.refused(self.submit("把HT90001今天的打卡报工核了", task_number="HT90001"), "请那个车间的主任来")  # 装配的，金工主管看不到
        self.assertIn("card", self.submit("核一下今天的打卡报工", "assembly")["data"])
        Proposal.objects.all().delete()
        for who in ("keeper", "outsourcer"):
            self.refused(self.submit("核一下今天的打卡报工", who), "没有")

    def test_what_he_saw_is_what_goes_in(self):
        card, seen = self.card(), self.order()["etag"]
        PendingWorkReport.objects.filter(quantity=60).update(quantity=70)  # 卡放出来以后数变了
        refused = self.press(card, seen)
        self.assertEqual(refused.status_code, 409)
        self.assertIn("刚有变化", str(refused.data))
        self.assertFalse(WorkReport.objects.exists())
        self.assertEqual(self.press(card, self.order()["etag"]).data["data"]["state"], "DONE")

    def test_too_many_is_refused_like_on_the_page(self):
        PendingWorkReport.objects.filter(quantity=60).update(quantity=9999)
        refused = self.press(self.card(), self.order()["etag"])
        self.assertEqual(refused.status_code, 400)
        self.assertFalse(WorkReport.objects.exists())
        self.assertEqual(Proposal.objects.get().status, "WAITING")

    def test_finishing_the_plan_takes_a_second_yes(self):
        """报完这一次所有工序都做完了：页面会再问一句，卡上也一样。"""
        required = ProductionTask.objects.get(task_number="HT90008").products.get().quantity * 2
        PendingWorkReport.objects.filter(quantity=45).delete()
        PendingWorkReport.objects.filter(quantity=60).update(quantity=required)
        card, seen = self.card(), self.order()["etag"]
        asked = self.press(card, seen)
        self.assertEqual(asked.status_code, 400)
        self.assertIn("confirm_plan_completion", asked.data["error"]["field_errors"])
        self.assertFalse(WorkReport.objects.exists())
        self.assertEqual(self.press(card, seen, finish=True).data["data"]["state"], "DONE")

    def test_it_is_on_his_list(self):
        """等着核的也算他的待办：各看各车间的，提交不了的不算。"""
        def waiting(who):
            found = execute_tool(self.people[who], "my_todos", "{}")
            return next(([(row["number"], row["title"], row["note"]) for row in group["rows"]] for group in (found.action or {}).get("todos", []) if group["label"] == "等着核实的打卡报工"), None)

        self.assertEqual(waiting("metal"), [("HT90008", "今天", "2 个人，2 条"), ("HT90008", "昨天", "1 个人，1 条")])
        self.assertEqual(waiting("assembly"), [("HT90001", "今天", "1 个人，1 条")])
        self.assertEqual(len(waiting("director")), 3)
        self.assertIsNone(waiting("keeper"))

    def test_closed_until_the_admin_opens_it(self):
        card = self.card()
        AssistantSettings.objects.update(enabled_actions=["wage-decide"])
        self.assertEqual(self.press(card, self.order()["etag"]).status_code, 403)
        self.assertFalse(WorkReport.objects.exists())

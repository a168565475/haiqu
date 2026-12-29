import json
from datetime import timedelta

from django.utils import timezone

from apps.assistant.api.serializers import ProposalSerializer
from apps.assistant.memory import Said
from apps.assistant.models import AssistantSettings, Proposal
from apps.assistant.tools import execute_tool
from apps.audit.models import AuditLog
from apps.boms.models import Bom
from apps.organizations.models import Employee
from apps.production_scheduling.models import ProductionSchedule
from apps.production_tasks.models import ProductionTask

from .test_api import BASE, ApiCase, allow

ASKED = "给 HT90006 排产，料明天到，金工 3 天后回，车缝 5 天后回，成品 8 天后入库，走金工、喷塑和装配"


class ScheduleCase(ApiCase):
    with_actions = True

    def setUp(self):
        super().setUp()
        AssistantSettings.objects.update(enabled_actions=["schedule-create"])
        self.planner = Employee.objects.get(pk=self.people["planner"])
        allow(self.planner, "use_assistant")
        self.desk = self.client_for(self.planner)
        self.task = ProductionTask.objects.get(task_number="HT90006")
        self.schedules = ProductionSchedule.objects.count()

    def day(self, days):
        return (timezone.localdate() + timedelta(days=days)).isoformat()

    def create(self, *asked, **options):
        return self.outcome(*asked, **options).result

    def outcome(self, asked=ASKED, who="planner", *, shown="", page="", tester_id=None, disabled=(), **args):
        asked = (asked,) if isinstance(asked, str) else asked
        args = {"task_number": "HT90006", "material_inbound_date": self.day(1), "metal_return_date": self.day(3), "sewing_return_date": self.day(5),
                "finished_inbound_date": self.day(8), "crafts": ["金工", "喷塑", "装配"], **args}
        return execute_tool(self.people[who], "create_schedule", json.dumps({key: value for key, value in args.items() if value is not None}),
                            tester_id=tester_id, disabled=disabled, said=Said(lambda text: text, asked, shown, page))

    def press(self, button="confirm"):
        return self.desk.post(f"{BASE}proposals/{Proposal.objects.latest('created_at').pk}/{button}/").data["data"]

    def refused(self, result, text):
        self.assertIn(text, result.get("error", ""), result)
        self.assertFalse(Proposal.objects.exists())
        self.assertEqual(ProductionSchedule.objects.count(), self.schedules)


class ScheduleCardTests(ScheduleCase):
    def test_the_card_then_the_schedule(self):
        logs = AuditLog.objects.count()
        result = self.create()
        rows = [(row["name"], row.get("before", ""), row["after"]) for row in result["data"]["changes"][0]["changes"]]
        self.assertEqual(rows, [
            ("任务状态", "已接单", "生产中"), ("产品", "", "户外长凳 1200*400*450 灰色：90张"), ("材料入库", "", self.day(1)), ("金工回货", "", self.day(3)),
            ("车缝回货", "", self.day(5)), ("成品入库", "", self.day(8)), ("交期", "", self.day(12)), ("工艺", "", "示例金工、示例装配、示例喷塑")])
        self.assertIn("整单作废", result["data"]["change_back"])
        self.task.refresh_from_db()
        self.assertEqual((ProductionSchedule.objects.count(), AuditLog.objects.count(), self.task.status), (self.schedules, logs, "READY"))
        done = self.press()
        self.task.refresh_from_db()
        schedule = ProductionSchedule.objects.get(production_task=self.task)
        line = schedule.products.get()
        self.assertEqual((done["state"], done["can_undo"], self.task.status), ("DONE", False, "IN_PRODUCTION"))
        self.assertEqual(done["items"][0]["record"], {"type": "PRODUCTION_TASK", "id": str(self.task.pk), "path": f"/workshop/scheduling/{schedule.pk}"})
        self.assertEqual((line.planned_quantity, line.finished_inbound_date.isoformat(), line.crafts.count()), (90, self.day(8), 3))
        self.assertEqual((schedule.created_by_employee_id, self.task.start_waiver_reason), (self.planner.pk, ""))
        self.assertEqual(AuditLog.objects.get(object_id=self.task.pk, action="schedule-create").after_data["source"], "erp_assistant")
        self.press()
        self.assertEqual(ProductionSchedule.objects.count(), self.schedules + 1)

    def test_what_he_must_say(self):
        self.refused(self.create("HT90006 排产了吗，料明天到"), "没有明说要建排产")
        self.refused(self.create(ASKED.replace("给 HT90006 排产", "HT90006 先不排产")), "没有明说要建排产")
        self.refused(self.create(task_number="HT90001"), "没有说过 HT90001")
        self.refused(self.create("给 HT90006 排产，金工 3 天后回，成品 8 天后入库，走金工、喷塑和装配", material_inbound_date=None, sewing_return_date=None),
                     "还缺材料入库、车缝回货的日期")
        self.refused(self.create(sewing_return_date=self.day(4)), "没有说过车缝回货是")
        self.refused(self.create(crafts=["金工", "裁剪"]), "没有说过工艺“裁剪”")
        self.refused(self.create(ASKED + "，还有抛光", crafts=["金工", "抛光"]), "没有找到")
        self.refused(self.create(quantity=50), "没有说过排 50")

    def test_every_craft_unless_he_says_otherwise(self):
        """工艺一般都全走：不说就全选，不再问；说了不走哪道的照他说的；卡上确认之前还能勾掉。"""
        asked = "给 HT90006 排产，料明天到，金工 3 天后回，车缝 5 天后回，成品 8 天后入库"
        self.create(asked, crafts=None)
        rows = self.picks()
        self.assertEqual((len(rows), {row["on"] for row in rows.values()}), (3, {True}))
        self.create(asked + "，不走喷塑", crafts=None, without=["喷塑"])
        self.assertEqual([name for name, row in self.picks().items() if not row["on"]], ["示例喷塑"])
        self.create()
        self.assertEqual({name for name, row in self.picks().items() if row["on"]}, {"示例金工", "示例喷塑", "示例装配"})
        keep = [self.picks()[name]["value"] for name in ("示例金工", "示例装配")]
        card = Proposal.objects.latest("created_at")
        path = f"{BASE}proposals/{card.pk}/confirm/"
        self.assertEqual(self.desk.post(path, {"picks": []}, format="json").status_code, 400)
        self.assertEqual(self.desk.post(path, {"picks": ["x"]}, format="json").status_code, 400)
        done = self.desk.post(path, {"picks": keep}, format="json").data["data"]
        self.assertEqual(done["state"], "DONE", done)
        self.assertIn({"name": "工艺", "before": "", "after": "示例金工、示例装配"}, done["items"][0]["changes"])
        line = ProductionSchedule.objects.get(production_task=self.task).products.get()
        self.assertEqual({str(pk) for pk in line.crafts.values_list("craft_id", flat=True)}, set(keep))

    def picks(self):
        card = Proposal.objects.latest("created_at")
        return {row["label"]: row for row in ProposalSerializer(card).data["picks"]["rows"]}

    def test_a_card_made_before_the_change(self):
        """上线那一刻还开着的旧卡：参数里没有单独的工艺，照原来的办。"""
        self.create()
        item = Proposal.objects.get().items.get()
        crafts = [row["value"] for row in item.parameters["crafts"] if row["on"]]
        item.parameters = {"items": [{**row, "craft_ids": crafts} for row in item.parameters["items"]]}
        item.save()
        self.assertEqual(self.press("confirm")["state"], "DONE")
        self.assertIsNone(ProposalSerializer(Proposal.objects.get()).data["picks"])

    def test_he_fills_in_the_rest_next_time(self):
        shown = "给 HT90006 建排产还缺材料入库、车缝回货的日期，分别是哪天？"
        first = "给 HT90006 排产，金工 3 天后回，成品 8 天后入库，走金工、喷塑和装配"
        self.assertIn("data", self.create((first, "料明天到，车缝 5 天后"), shown=shown))

    def test_part_of_the_quantity_and_late(self):
        result = self.create(ASKED.replace("成品 8 天后", "成品 14 天后") + "，先排 50 张", quantity=50, finished_inbound_date=self.day(14))
        rows = {row["name"]: row["after"] for row in result["data"]["changes"][0]["changes"]}
        self.assertEqual(rows["产品"], "户外长凳 1200*400*450 灰色：50张（订单 90张）")
        self.assertEqual(rows["交期"], self.day(12) + "，成品入库比交期晚 2 天")

    def test_no_deposit_no_card(self):
        asked = ASKED.replace("HT90006", "HT90007")
        self.refused(self.create(asked, task_number="HT90007"), "定金还没有登记到账")
        for disabled, action in (((), {"title": "计划排产", "path": "/workshop/scheduling", "now": False}), (("open_page",), None)):
            found = self.outcome(asked, disabled=disabled, task_number="HT90007")
            self.assertEqual(found.action, action)  # 入口由程序放，不靠模型再去开
            self.assertEqual("按钮已经放在回答下面" in found.result["error"], bool(action))
            self.assertIn("计划排产", found.result["error"])
        self.assertIn("error", self.create(asked + "，老板同意先生产", task_number="HT90007", waiver_reason="老板同意先生产"))
        self.assertFalse(Proposal.objects.exists())

    def test_who_may(self):
        self.refused(self.create(who="follower"), "没有查看这类内容的权限")
        self.refused(self.create(tester_id=self.manager.user_id), "测试")
        AssistantSettings.objects.update(enabled_actions=["task-pause"])
        self.refused(self.create(), "没有查看这类内容的权限")

    def test_what_the_page_refuses(self):
        self.refused(self.create(ASKED.replace("HT90006", "HT90003-2"), task_number="HT90003-2"), "BOM 必须已确认")
        self.refused(self.create(ASKED.replace("HT90006", "HT90001"), task_number="HT90001"), "已经排过产了")


class ScheduleChangedTests(ScheduleCase):
    def test_someone_scheduled_it_first(self):
        self.create()
        first = Proposal.objects.get()
        self.create()
        self.assertEqual(self.press()["state"], "DONE")
        late = self.desk.post(f"{BASE}proposals/{first.pk}/confirm/").data["data"]
        self.assertEqual(late["state"], "FAILED")
        self.assertEqual(ProductionSchedule.objects.filter(production_task=self.task).count(), 1)

    def test_the_bom_went_back_to_pending(self):
        self.create()
        Bom.objects.filter(production_task=self.task).update(status="PENDING_CONFIRMATION")
        failed = self.press()
        self.assertEqual(failed["state"], "FAILED")
        self.assertIn("BOM", failed["items"][0]["error"])
        self.assertEqual(ProductionSchedule.objects.count(), self.schedules)

    def test_the_deposit_rule_is_checked_again(self):
        from apps.sales_orders.models import SalesOrder
        self.create()
        ProductionTask.objects.filter(pk=self.task.pk).update(sales_order=SalesOrder.objects.get(order_number="DEMO-SO-7"))
        self.assertEqual(self.press()["state"], "FAILED")
        self.assertEqual(ProductionSchedule.objects.count(), self.schedules)

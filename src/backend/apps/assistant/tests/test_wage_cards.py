"""审核工价的卡：看过内容点批准或退回，两级照走；单价一个字都不能给模型看到。"""
import json
from datetime import timedelta

from django.test import override_settings
from django.utils import timezone

from apps.assistant import proposals
from apps.assistant.actions import ACTIONS
from apps.assistant.evaluation.demo_data import DEMO_SETTINGS, build_demo
from apps.assistant.evaluation.demo_wages import PRICES, build_wages
from apps.assistant.history import build_history
from apps.assistant.memory import Said
from apps.assistant.models import AssistantSettings, Pick, Proposal, Turn
from apps.assistant.redactor import Redactor
from apps.assistant.tools import execute_tool
from apps.audit.models import AuditLog
from apps.organizations.models import Employee
from apps.workshop_reporting.models import WageFinalApprover, WageScheme

from .test_api import BASE, ApiCase, allow
from .test_runner import say, use


class WageCase(ApiCase):
    @classmethod
    def setUpTestData(cls):
        with override_settings(**DEMO_SETTINGS):
            cls.people = build_wages(build_demo(actions=True, directors=True))

    def setUp(self):
        super().setUp()
        AssistantSettings.objects.update(enabled_actions=["wage-decide"], disabled_tools=[])
        for name in ("director", "general", "metal"):
            allow(Employee.objects.get(pk=self.people[name]), "use_assistant")

    def desk(self, who):
        return self.client_for(Employee.objects.get(pk=self.people[who]))

    def review(self, asked, who="director", *, shown="", turn_id=None, picks=False, tester_id=None, **args):
        outcome = execute_tool(self.people[who], "review_wage", json.dumps(args, ensure_ascii=False), said=Said(lambda text: text, (asked,), shown), turn_id=turn_id, picks=picks, tester_id=tester_id)
        self.clean(outcome.result)
        return outcome.result

    def card(self, number="HT90001", who="director", **args):
        result = self.review(f"审核{number}工价", who, task_number=number, **args)
        self.assertNotIn("error", result)
        return Proposal.objects.latest("created_at")

    def scheme(self, number, craft="示例金工", **extra):
        return WageScheme.objects.filter(product_line__production_task__task_number=number, scope_craft__name=craft, **extra).order_by("-version").first()

    def decide(self, card, decision="APPROVE", who="director", *, comment="", revision=None):
        revision = revision or WageScheme.objects.get(pk=card.items.get().target_id).revision
        return self.desk(who).post(f"{BASE}proposals/{card.pk}/decide/", {"decision": decision, "comment": comment, "revision": revision}, format="json")

    def refused(self, result, text):
        self.assertIn(text, result.get("error", ""), result)
        self.assertFalse(Proposal.objects.exists())

    def clean(self, *texts):
        for text in texts:
            text = text if isinstance(text, str) else json.dumps(text, ensure_ascii=False, default=str)
            for price in PRICES:
                self.assertNotIn(price, text)


class FindingTheSchemeTests(WageCase):
    def test_the_card_names_the_scheme_without_any_price(self):
        result = self.review("审核HT90001工价", task_number="HT90001")
        self.assertEqual(result["data"]["card"], "审核工价 HT90001")
        rows = {row["name"]: row["after"] for row in result["data"]["changes"][0]["changes"]}
        self.assertEqual(rows, {"产品": "铝合金折叠椅", "工艺": "示例金工（金工车间）", "提交": "钱示例，新工价"})
        self.assertEqual(self.scheme("HT90001").status, "PENDING_APPROVAL")

    def test_a_number_said_in_digits(self):
        self.assertEqual(self.review("把90001的工价批了", task_number="90001")["data"]["card"], "审核工价 HT90001")

    def test_only_when_he_asks_for_it(self):
        for asked in ("HT90001 的工价批了没有", "HT90001 的工价到谁那里了", "HT90001 的工价先别批", "看看 HT90001 的工价"):
            self.refused(self.review(asked, task_number="HT90001"), "审核工价")

    def test_several_on_one_order_are_picked_one_at_a_time(self):
        self.refused(self.review("审核HT90003-1工价", task_number="HT90003-1"), "有 2 份等他批")
        self.assertEqual(self.review("审核HT90003-1装配的工价", task_number="HT90003-1", scheme="装配")["data"]["changes"][0]["changes"][1]["after"], "示例装配（装配车间）")
        Proposal.objects.all().delete()
        self.refused(self.review("审核HT90003-1喷塑的工价", task_number="HT90003-1", scheme="喷塑"), "没有“喷塑”的")

    def test_whose_turn_it_is(self):
        self.refused(self.review("审核HT90003-2工价", task_number="HT90003-2"), "示例装配 等总经理批")
        self.refused(self.review("审核HT90001工价", "general", task_number="HT90001"), "示例金工 等厂长批")
        self.assertIn("card", self.review("审核HT90003-2工价", "general", task_number="HT90003-2")["data"])

    def test_nothing_waiting(self):
        self.refused(self.review("审核HT90002工价", task_number="HT90002"), "HT90002 没有工价方案")
        self.refused(self.review("审核HT99999工价", task_number="HT99999"), "没有工价方案，或本人看不到")

    def test_people_who_may_not_approve(self):
        for who in ("metal", "keeper", "outsourcer"):
            self.refused(self.review("审核HT90001工价", who, task_number="HT90001"), "没有")

    def test_closed_until_the_admin_opens_it(self):
        AssistantSettings.objects.update(enabled_actions=[])
        self.refused(self.review("审核HT90001工价", task_number="HT90001"), "没有")

    def test_not_for_an_admin_looking_as_someone(self):
        self.refused(self.review("审核HT90001工价", task_number="HT90001", tester_id=self.manager.pk), "测试")

    def test_picking_first_the_order_then_the_scheme(self):
        AssistantSettings.objects.update(disabled_tools=[])
        turn = self.ask("把工价审一下", employee=Employee.objects.get(pk=self.people["director"]))
        self.answer(turn, use("review_wage", task_number="", his_words="把工价审一下"), say("请在下面选是哪张单。"))
        pick = Pick.objects.get()
        self.assertEqual({row["value"] for row in pick.fields[0]["rows"]}, {"HT90001", "HT90003-1", "HT90008"})
        self.clean(pick.fields)
        desk = self.desk("director")
        chosen = desk.post(f"{BASE}picks/{pick.pk}/choose/", {"values": {"task_number": {"values": ["HT90003-1"]}}}, format="json")
        self.assertEqual(chosen.status_code, 200, chosen.data)
        second = Pick.objects.latest("created_at")
        rows = {row["label"]: row for row in second.fields[0]["rows"]}
        self.assertEqual(set(rows), {"休闲桌 · 示例金工", "休闲桌 · 示例装配"})
        self.clean(second.fields)
        chosen = desk.post(f"{BASE}picks/{second.pk}/choose/", {"values": {"scheme": {"values": [rows["休闲桌 · 示例装配"]["value"]]}}}, format="json")
        self.assertEqual(chosen.status_code, 200, chosen.data)
        self.assertEqual(Proposal.objects.get().items.get().target_id, self.scheme("HT90003-1", "示例装配").pk)


class DecidingTests(WageCase):
    def test_the_two_levels(self):
        card = self.card()
        done = self.decide(card)
        self.assertEqual(done.status_code, 200, done.data)
        data = done.data["data"]
        self.assertEqual((data["state"], data["outcome"]), ("DONE", "已批准，接下来等总经理（秦示例）批准，批准后才生效。"))
        self.assertEqual(self.scheme("HT90001").status, "PENDING_FINAL")
        last = self.decide(self.card(who="general"), who="general").data["data"]
        self.assertEqual(last["outcome"], f"已批准，{timezone.localdate()} 起生效。")
        scheme = self.scheme("HT90001")
        self.assertEqual((scheme.status, scheme.approved_by_employee.display_name), ("APPROVED", "秦示例"))
        self.assertEqual(list(scheme.events.order_by("scheme_revision").values_list("action", flat=True)), ["CREATED", "SUBMITTED", "FORWARDED", "APPROVED"])
        log = AuditLog.objects.filter(object_type="MUSE_FACTORY_OPERATION", action="wage-decide").latest("occurred_at")
        self.assertEqual(log.after_data["source"], "erp_assistant")

    def test_a_new_version_of_an_approved_scheme(self):
        """改已批准的工价出来的版本也是要批的，以前那条接口挡着不让办。"""
        old, new = self.scheme("HT90008", status="APPROVED"), self.scheme("HT90008")
        card = self.card("HT90008")
        self.assertIn({"name": "提交", "before": "", "after": "钱示例，改工价"}, ACTIONS["wage-decide"].rows(card.items.get().before, {}, {}))
        self.decide(card)
        self.decide(self.card("HT90008", "general"), who="general")
        old.refresh_from_db()
        new.refresh_from_db()
        self.assertEqual((old.status, new.status), ("SUPERSEDED", "APPROVED"))

    def test_without_a_second_level_it_takes_effect_at_once(self):
        WageFinalApprover.objects.all().delete()
        self.assertEqual(self.decide(self.card()).data["data"]["outcome"], f"已批准，{timezone.localdate()} 起生效。")

    def test_sending_it_back_needs_a_reason(self):
        card = self.card()
        for comment in ("", "  ", "贵 "):
            self.assertEqual(self.decide(card, "RETURN", comment=comment).status_code, 400)
        self.assertEqual(self.scheme("HT90001").status, "PENDING_APPROVAL")
        done = self.decide(card, "RETURN", comment="焊接定高了，照上一批的来").data["data"]
        self.assertEqual((done["state"], done["outcome"]), ("DONE", "已退回，车间会收到通知。"))
        scheme = self.scheme("HT90001")
        self.assertEqual((scheme.status, scheme.events.latest("created_at").comment), ("RETURNED", "焊接定高了，照上一批的来"))

    def test_the_reason_he_said_waits_on_the_card(self):
        said = "HT90001的工价退回去，焊接定高了"
        self.review(said, task_number="HT90001", reason="焊接定高了")
        card = Proposal.objects.get()
        shown = self.decide(card, "RETURN", revision=999)  # 版本不对，办不了；卡还在
        self.assertEqual(shown.status_code, 409)
        self.assertEqual(card.items.get().parameters, {"reason": "焊接定高了"})
        Proposal.objects.all().delete()
        self.review(said, task_number="HT90001", reason="单价比上个月贵")  # 他没这么说
        self.assertEqual(Proposal.objects.get().items.get().parameters, {})

    def test_what_he_saw_is_what_he_approves(self):
        card, scheme = self.card(), self.scheme("HT90001")
        seen = scheme.revision
        WageScheme.objects.filter(pk=scheme.pk).update(revision=seen + 1)  # 车间撤回去改了，又提交了一次
        refused = self.decide(card, revision=seen)
        self.assertEqual(refused.status_code, 409)
        self.assertIn("刚改过", str(refused.data))
        self.assertEqual(self.scheme("HT90001").status, "PENDING_APPROVAL")
        self.assertEqual(self.decide(card, revision=seen + 1).data["data"]["state"], "DONE")

    def test_confirm_does_not_approve(self):
        card = self.card()
        self.assertEqual(self.desk("director").post(f"{BASE}proposals/{card.pk}/confirm/", {}, format="json").status_code, 409)
        self.assertEqual(self.scheme("HT90001").status, "PENDING_APPROVAL")

    def test_pressing_twice_and_too_late(self):
        card = self.card()
        first = self.decide(card).data["data"]
        again = self.decide(card, "RETURN", comment="点错了要退回").data["data"]
        self.assertEqual((again["state"], again["outcome"]), ("DONE", first["outcome"]))
        self.assertEqual(self.scheme("HT90001").status, "PENDING_FINAL")
        late = self.card("HT90008")
        Proposal.objects.filter(pk=late.pk).update(expires_at=timezone.now() - timedelta(seconds=1))
        self.assertEqual(self.decide(late).status_code, 409)
        self.assertEqual(self.desk("director").post(f"{BASE}proposals/{late.pk}/refresh/", format="json").data["data"]["state"], "WAITING")
        self.assertEqual(self.decide(late).data["data"]["state"], "DONE")

    def test_someone_else_decided_first(self):
        card = self.card()
        self.decide(self.card(who="manager"), who="manager")
        refused = self.decide(card)
        self.assertEqual(refused.status_code, 409)
        self.assertIn("现在不用你审批", str(refused.data))
        self.assertEqual(self.scheme("HT90001").status, "PENDING_FINAL")

    def test_nobody_else_can_press_his_card(self):
        self.assertEqual(self.decide(self.card(), who="general").status_code, 404)

    def test_closed_meanwhile(self):
        card = self.card()
        AssistantSettings.objects.update(enabled_actions=[])
        self.assertEqual(self.decide(card).status_code, 403)
        self.assertEqual(self.scheme("HT90001").status, "PENDING_APPROVAL")


class PriceStaysOnTheCardTests(WageCase):
    def test_every_place_the_model_can_see(self):
        director = Employee.objects.get(pk=self.people["director"])
        turn = self.ask("审核HT90001工价", employee=director)
        answered = self.answer(turn, use("review_wage", task_number="HT90001"), say("放在下面了，请看过再点。"))
        self.clean([str(call.messages) for call in self.fake.calls])
        card = answered.proposals.get()
        self.assertIn("没有执行", proposals.told_later(card))
        self.decide(card)
        card = Proposal.objects.get(pk=card.pk)
        self.assertIn("接下来等总经理（秦示例）批准", proposals.told_later(card))
        item = card.items.get()
        self.clean(proposals.told_later(card), *(str(message) for message in build_history(answered.conversation, Turn(number=99), Redactor())),
                   item.parameters, item.before, item.after, item.receipt, item.title)
        polled = self.desk("director").get(BASE + "poll/", {"turn": turn.pk}).data["data"]
        self.clean(polled)  # 单价由页面自己从工价方案的接口取，这里也没有


class OpeningTheSchemeTests(WageCase):
    def open(self, who="director", **args):
        return execute_tool(self.people[who], "open_page", json.dumps({"page": "工价方案", "now": True, **args}, ensure_ascii=False)).action["path"]

    def test_straight_to_the_one_waiting_for_him(self):
        self.assertEqual(self.open(search="HT90001"), f"/workshop/wage-schemes/{self.scheme('HT90001').pk}")
        self.assertEqual(self.open(number="90001"), f"/workshop/wage-schemes/{self.scheme('HT90001').pk}")
        self.assertEqual(self.open(search="HT90003-1"), "/workshop/wage-schemes?status=TO_APPROVE&search=HT90003-1")
        self.assertEqual(self.open(search="HT90003-2"), "/workshop/wage-schemes?search=HT90003-2")  # 等总经理的，照常按单号搜
        self.assertEqual(self.open("metal", search="HT90001"), "/workshop/wage-schemes?search=HT90001")
        self.assertEqual(self.open(), "/workshop/wage-schemes")

    def test_which_step_it_is_at(self):
        """问“批了没有”，直接答到谁那里了。"""
        def now(who="director", **args):
            result = execute_tool(self.people[who], "open_page", json.dumps({"page": "工价方案", "now": False, **args}, ensure_ascii=False)).result
            self.clean(result)
            return result["data"].get("approval_now")

        self.assertEqual(now(search="HT90003-2"), "HT90003-2 的工价：示例装配 等总经理批")
        self.assertEqual(sorted(now("metal", search="HT90008").removeprefix("HT90008 的工价：").split("；")), ["示例金工 已批准", "示例金工 等厂长批"])
        self.assertIsNone(now(search="HT90002"))
        self.assertIsNone(now())

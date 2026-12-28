import json
import logging
from datetime import timedelta
from threading import Barrier, Thread
from unittest.mock import patch

from django.db import connection
from django.test import TransactionTestCase, override_settings
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.assistant import proposals
from apps.assistant.actor import actor_for
from apps.assistant.evaluation.demo_data import DEMO_SETTINGS, build_demo
from apps.assistant.history import build_history
from apps.assistant.memory import Said
from apps.assistant.models import AssistantSettings, Proposal, ProposalItem, Turn
from apps.assistant.redactor import Redactor
from apps.assistant.tools import TOOLS, execute_tool
from apps.assistant.tube_orders import price_lines
from apps.audit.models import AuditLog
from apps.boms.models import Bom, BomLine
from apps.organizations.models import Employee, EmployeeRoleAssignment
from apps.outsourcing.models import TubeOutsourcingOrder

from .test_api import BASE, ApiCase, allow
from .test_runner import say, use

ASKED = "HT90008 前脚管发 200 支去示例明亮喷塑厂，明天发，5 天后回"
SECRET = "7.77"  # 单价；不该出现在任何给模型的内容里
AMOUNT = "1554"  # 200 支的金额


def day(days):
    return (timezone.localdate() + timedelta(days=days)).isoformat()


def arguments(**args):
    args = {"task_number": "HT90008", "parts": [{"name": "前脚管", "quantity": 200}], "factory": "示例明亮喷塑厂", "dispatch_date": day(1), "return_date": day(5), **args}
    return json.dumps({key: value for key, value in args.items() if value is not None})


class TubeCase(ApiCase):
    with_actions = True

    def setUp(self):
        super().setUp()
        AssistantSettings.objects.update(enabled_actions=["tube-create"])
        self.agent = Employee.objects.get(pk=self.people["outsourcer"])
        allow(self.agent, "use_assistant")
        self.desk = self.client_for(self.agent)
        self.orders = TubeOutsourcingOrder.objects.count()

    def create(self, asked=ASKED, who="outsourcer", *, shown="", tester_id=None, turn_id=None, **args):
        asked = (asked,) if isinstance(asked, str) else asked
        return execute_tool(self.people[who], "create_tube_order", arguments(**args), tester_id=tester_id, turn_id=turn_id,
                            said=Said(lambda text: text, asked, shown)).result

    def card(self, **args):
        self.assertNotIn("error", self.create(**args))
        return Proposal.objects.latest("created_at")

    def press(self, button, proposal, body=None, client=None):
        return (client or self.desk).post(f"{BASE}proposals/{proposal.pk}/{button}/", body, format="json")

    def fill(self, proposal, price=SECRET, unit="PIECE", **options):
        lines = proposal.items.get().after["lines"]
        return self.press("price", proposal, {"prices": [{"id": line["component_identity"], "unit_price": price, "price_unit": unit} for line in lines]}, **options)

    def refused(self, result, text):
        self.assertIn(text, result.get("error", ""), result)
        self.assertFalse(Proposal.objects.exists())
        self.assertEqual(TubeOutsourcingOrder.objects.count(), self.orders)


class TubeCardTests(TubeCase):
    def test_he_fills_the_price_then_confirms(self):
        result = self.create()
        rows = [(row["name"], row["after"]) for row in result["data"]["changes"][0]["changes"]]
        self.assertEqual(rows, [("产品", "铝合金躺椅"), ("部位", "前脚管 黑色：200 支（订单要 240 支）"), ("加工厂", "示例明亮喷塑厂"), ("工艺", "示例喷塑"),
                                ("计划发出", day(1)), ("预计回货", day(5)), ("没选的部位", "后脚管。建好后不能再加，要取消重建")])
        self.assertIn("单价由他在卡片上填", result["data"]["state"])
        self.assertIn("取消委外总单", result["data"]["change_back"])
        proposal = Proposal.objects.get()
        self.assertEqual(proposal.status, "PRICING")
        self.assertIn("还没有填单价", str(self.press("confirm", proposal).data))
        self.assertEqual(TubeOutsourcingOrder.objects.count(), self.orders)
        card = self.fill(proposal).data["data"]
        self.assertEqual((card["state"], card["items"][0]["prices"]["total"]), ("WAITING", AMOUNT + ".00"))
        self.assertEqual({key: card["items"][0]["prices"]["lines"][0][key] for key in ("name", "quantity", "unit_price", "price_unit", "amount", "by_area")},
                         {"name": "前脚管", "quantity": 200, "unit_price": SECRET, "price_unit": "PIECE", "amount": AMOUNT + ".00", "by_area": True})
        done = self.press("confirm", proposal).data["data"]
        order = TubeOutsourcingOrder.objects.latest("created_at")
        self.assertEqual((done["state"], done["can_undo"], done["items"][0]["record"]),
                         ("DONE", False, {"type": "OUTSOURCING", "id": str(order.pk), "path": f"/workshop/outsourcing/tube/{order.pk}"}))
        line = order.lines.get()
        self.assertEqual((str(line.unit_price), line.quantity, line.price_unit, order.created_by_employee_id, order.status),
                         ("7.7700", 200, "PIECE", self.agent.pk, "PENDING_DISPATCH"))
        log = AuditLog.objects.get(object_id=order.pk, action="ASSISTANT_PLAN_CREATED")
        self.assertEqual((log.after_data["source"], log.after_data["proposal_id"]), ("erp_assistant", str(proposal.pk)))

    def test_what_he_must_say(self):
        self.refused(self.create("HT90008 的前脚管回来了吗"), "没有明说要建喷塑外发单")
        self.refused(self.create("HT90008 前脚管先别发示例明亮喷塑厂"), "没有明说要建喷塑外发单")
        self.refused(self.create(factory=""), "还缺发去哪家加工厂")
        self.refused(self.create(factory="示例光亮厂"), "没有说过加工厂")
        self.refused(self.create(ASKED.replace("示例明亮喷塑厂", "光亮喷塑厂"), factory="光亮喷塑厂"), "没有找到")
        self.refused(self.create(parts=[{"name": "后脚管"}]), "没有说过部位")
        self.refused(self.create("HT90008 发去示例明亮喷塑厂，明天发，5 天后回", parts=[]), "还缺发哪些部位")
        self.refused(self.create(parts=[{"name": "前脚管", "quantity": 150}]), "没有说过 150 支")
        self.refused(self.create("HT90008 前脚管发 200 支去示例明亮喷塑厂", dispatch_date=None, return_date=None), "还缺计划发出、预计回货的日期")
        self.refused(self.create(return_date=day(6)), "没有说过预计回货是")

    def test_all_parts_and_default_quantity(self):
        result = self.create("HT90008 的脚管全部发去示例明亮喷塑厂，明天发，5 天后回", parts=None)
        parts = [row["after"] for row in result["data"]["changes"][0]["changes"] if row["name"] == "部位"]
        self.assertEqual(sorted(parts), ["前脚管 黑色：240 支", "后脚管 黑色：240 支"])
        self.assertNotIn("没选的部位", str(result))

    def parts_of(self, words, *names, quantity=None):
        result = self.create(f"HT90008 {words}，发去示例明亮喷塑厂，明天发，5 天后回", parts=[{"name": name, **({"quantity": quantity} if quantity else {})} for name in names])
        return sorted(row["after"] for row in result["data"]["changes"][0]["changes"] if row["name"] == "部位") if "data" in result and "changes" in result["data"] else result

    def test_front_and_back_said_in_one_word(self):
        """“前后脚管”是前脚管和后脚管：照抄的、模型自己拆开的都认。"""
        both = ["前脚管 黑色：240 支", "后脚管 黑色：240 支"]
        for words in ("前后脚管一起", "前后的脚管", "前、后脚管", "把前后脚管发出去"):
            for names in (("前后脚管",), ("前脚管", "后脚管"), ("前后脚管", "前脚管")):
                with self.subTest(f"{words} {names}"):
                    self.assertEqual(self.parts_of(words, *names), sorted(both))

    def test_front_and_back_with_a_number(self):
        two_hundred = sorted(["前脚管 黑色：200 支（订单要 240 支）", "后脚管 黑色：200 支（订单要 240 支）"])
        for words in ("前后脚管各 200 支", "前后脚管每样 200 支", "前后脚管分别 200 支"):
            with self.subTest(words):
                self.assertEqual(self.parts_of(words, "前后脚管", quantity=200), two_hundred)
                self.assertEqual(self.parts_of(words, "前脚管", "后脚管", quantity=200), two_hundred)
        self.assertEqual(self.parts_of("前脚管 200 支，后脚管 200 支", "前脚管", "后脚管", quantity=200), two_hundred)
        for names in (("前后脚管",), ("前脚管", "后脚管")):
            self.assertIn("前脚管、后脚管是合起来说的，分不清是各 200 支，还是一共 200 支", self.parts_of("前后脚管 200 支", *names, quantity=200)["error"])
        self.assertIn("分不清", self.parts_of("前后脚管 200 支", "后脚管", quantity=200)["error"])

    def test_one_of_the_pair_brings_the_other(self):
        """他合着说的，模型只给了一个：另一个补上，不能只发一半。"""
        both, words = sorted(["前脚管 黑色：240 支", "后脚管 黑色：240 支"]), "建喷塑外发单，前后脚管"
        for name in ("前脚管", "后脚管"):
            self.assertEqual(self.parts_of(words, name), both)
            self.assertEqual(self.parts_of("前后脚管各 200 支", name, quantity=200), sorted(["前脚管 黑色：200 支（订单要 240 支）", "后脚管 黑色：200 支（订单要 240 支）"]))
        self.assertEqual(self.parts_of("前后脚管都做好了，先把前脚管", "前脚管"), ["前脚管 黑色：240 支"])  # 后面又单独说了一个，就只发这个
        self.assertEqual(self.parts_of("后脚管", "后脚管"), ["后脚管 黑色：240 支"])

    def test_only_what_is_really_there_is_taken_apart(self):
        self.assertIn("没有说过部位“后脚管”", self.parts_of("前脚管", "前脚管", "后脚管")["error"])  # 他只说了一个
        self.assertIn("“左右脚管”没有找到", self.parts_of("左右脚管", "左右脚管")["error"])
        BomLine.objects.filter(part_name="后脚管").update(part_name="扶手管")
        self.assertIn("“前后脚管”没有找到", self.parts_of("前后脚管", "前后脚管")["error"])  # 只有前脚管的单，不能只发一半
        self.assertIn("没有说过部位“前脚管”", self.parts_of("前后脚管", "前脚管")["error"])
        BomLine.objects.filter(part_name="扶手管").update(part_name="后脚管")
        BomLine.objects.filter(part_name="前脚管").update(part_name="扶手管")
        self.assertIn("没有说过部位“后脚管”", self.parts_of("前后脚管", "后脚管")["error"])  # “前后脚管”里有“后脚管”三个字，不算单独说了

    def test_wrong_things_are_refused_before_the_price(self):
        self.refused(self.create(ASKED.replace("HT90008", "HT90001"), task_number="HT90001"), "外发单已经建过了")
        self.refused(self.create(ASKED.replace("HT90008", "HT90003-1"), task_number="HT90003-1"), "没有喷塑工艺")
        self.refused(self.create(dispatch_date=day(5), return_date=day(1)), "不能早于计划发出日期")
        self.refused(self.create(who="follower"), "没有查看这类内容的权限")
        self.refused(self.create(tester_id=self.manager.user_id), "测试")

    def test_the_model_cannot_give_a_price(self):
        self.assertNotIn("price", json.dumps(TOOLS["create_tube_order"].parameters))
        for args in ({"unit_price": SECRET}, {"parts": [{"name": "前脚管", "quantity": 200, "unit_price": SECRET}]}):
            self.assertIn("error", self.create(ASKED + "，单价 7.77", **args))
        self.assertFalse(Proposal.objects.exists())


class PlaceholderTests(TubeCase):
    """拟卡时用占位单价校验其他各项：不写库、不留金额、不让模型去问单价。"""

    def test_nothing_of_it_is_kept(self):
        item = self.card().items.get()
        self.assertEqual((item.confirmation, item.prices), ("", []))
        kept = json.dumps([item.parameters, item.before, item.after], ensure_ascii=False)
        for word in ("price", "amount", "PIECE", "SQUARE_METER", "单价", "金额"):
            self.assertNotIn(word, kept)

    def test_the_usual_way_of_pricing_is_the_pages(self):
        def units(proposal):
            return [line["price_unit"] for line in price_lines(proposal.items.get())["lines"]]

        self.assertEqual(units(self.card()), ["SQUARE_METER"])  # 建单页面对管材默认按平方米
        self.assertEqual(units(self.card(asked=ASKED.replace("前脚管", "后脚管"), parts=[{"name": "后脚管"}])), ["PIECE"])  # 没有面积，只能按支

    def test_previewing_may_not_write(self):
        def writes(actor, *args):
            Employee.objects.filter(pk=actor.employee.pk).update(display_name="被改了")

        with patch("apps.assistant.tube_orders.orders.preview", side_effect=writes):
            self.refused(self.create(), "缺少只读预览")
        proposal = self.card()
        with patch("apps.assistant.tube_orders.orders.preview", side_effect=writes):
            self.assertEqual(self.fill(proposal).status_code, 409)
        self.agent.refresh_from_db()
        self.assertEqual(self.agent.display_name, "郑示例")
        self.assertEqual(proposal.items.get().prices, [])

    def test_the_model_never_hears_about_the_price(self):
        for detail in ({"lines": "每个委外计划部件都须填写加工单价。"}, {"lines": [{"unit_price": ["有效数字不对。"]}]}):
            with self.subTest(str(detail)), patch("apps.assistant.tube_orders.orders.preview", side_effect=ValidationError(detail)):
                self.refused(self.create(), "请到“委外加工”页面上办")
        # 他自己填的，原话给他看
        proposal = self.card()
        with patch("apps.assistant.tube_orders.orders.preview", side_effect=ValidationError({"lines": "单价太大。"})):
            self.assertIn("单价太大", str(self.fill(proposal).data))


class PriceTests(TubeCase):
    def test_switched_off_meanwhile(self):
        proposal = self.card()
        AssistantSettings.objects.update(enabled_actions=["task-pause"])
        self.assertEqual(self.fill(proposal).status_code, 403)
        AssistantSettings.objects.update(enabled_actions=["tube-create"])
        self.fill(proposal)
        AssistantSettings.objects.update(enabled_actions=[])
        failed = self.press("confirm", proposal).data["data"]
        self.assertEqual((failed["state"], failed["items"][0]["error"]), ("FAILED", "管理员没有开放这个操作。"))
        self.assertEqual(TubeOutsourcingOrder.objects.count(), self.orders)

    def test_changing_the_price_previews_again(self):
        proposal = self.card()
        first = self.fill(proposal, "1.20").data["data"]
        signed = proposal.items.get().confirmation
        second = self.fill(proposal, SECRET).data["data"]
        self.assertEqual([card["items"][0]["prices"]["total"] for card in (first, second)], ["240.00", AMOUNT + ".00"])
        self.assertNotEqual(proposal.items.get().confirmation, signed)
        self.press("confirm", proposal)
        self.assertEqual(str(TubeOutsourcingOrder.objects.latest("created_at").lines.get().unit_price), "7.7700")

    def test_confirm_does_not_take_a_price(self):
        proposal = self.card()
        self.fill(proposal)
        line = proposal.items.get().after["lines"][0]["component_identity"]
        self.press("confirm", proposal, {"prices": [{"id": line, "unit_price": "0.01", "price_unit": "PIECE"}]})
        self.assertEqual(str(TubeOutsourcingOrder.objects.latest("created_at").lines.get().unit_price), "7.7700")

    def test_a_changed_price_without_a_new_preview_does_not_run(self):
        proposal = self.card()
        self.fill(proposal)
        item = proposal.items.get()
        ProposalItem.objects.filter(pk=item.pk).update(prices=[{**item.prices[0], "unit_price": "0.01"}])
        self.assertEqual(self.press("confirm", proposal).data["data"]["state"], "FAILED")
        self.assertEqual(TubeOutsourcingOrder.objects.count(), self.orders)

    def test_bad_prices(self):
        proposal = self.card()
        for price in ("", "-1", "1.234", "abc", "99999999999999999"):
            with self.subTest(price):
                self.assertEqual(self.fill(proposal, price).status_code, 400)
        self.assertEqual(self.press("price", proposal, {"prices": []}).status_code, 400)
        other = self.press("price", proposal, {"prices": [{"id": "11111111-1111-1111-1111-111111111111", "unit_price": "1", "price_unit": "PIECE"}]})
        self.assertIn("每个部位都要填单价", str(other.data))
        proposal.refresh_from_db()
        self.assertEqual((proposal.status, proposal.items.get().prices), ("PRICING", []))

    def test_by_area_needs_an_area(self):
        proposal = self.card()
        prices = self.fill(proposal, "10", "SQUARE_METER").data["data"]["items"][0]["prices"]
        self.assertEqual((prices["lines"][0]["area"], prices["total"]), ("7.4200", "74.20"))  # 200 × 0.0371 × 10
        other = self.card(asked="HT90008 后脚管发去示例明亮喷塑厂，明天发，5 天后回", parts=[{"name": "后脚管"}])
        self.assertIn("喷塑面积", str(self.fill(other, "10", "SQUARE_METER").data))
        other.refresh_from_db()
        self.assertEqual(other.status, "PRICING")

    def test_only_he_himself(self):
        proposal = self.card()
        self.assertEqual(self.fill(proposal, client=self.boss).status_code, 404)
        with patch("apps.assistant.api.views.acting_admin", return_value=self.manager.user):  # 管理员切换成他来测试
            self.assertEqual(self.fill(proposal).status_code, 403)
            self.assertEqual(self.press("confirm", proposal).status_code, 403)
        proposal.refresh_from_db()
        self.assertEqual((proposal.status, proposal.items.get().prices), ("PRICING", []))

    def test_expired_and_prepared_again(self):
        proposal = self.card()
        Proposal.objects.update(expires_at=timezone.now() - timedelta(seconds=1))
        self.assertEqual(self.fill(proposal).status_code, 409)
        self.assertEqual(self.press("refresh", proposal).data["data"]["state"], "PRICING")
        self.fill(proposal)
        Proposal.objects.update(expires_at=timezone.now() - timedelta(seconds=1))
        again = self.press("refresh", proposal).data["data"]
        self.assertEqual((again["state"], again["items"][0]["prices"]["total"]), ("WAITING", AMOUNT + ".00"))  # 填过的单价还在
        self.press("cancel", proposal)
        self.assertEqual((self.fill(proposal).status_code, self.press("refresh", proposal).status_code), (409, 409))

    def test_things_changed_meanwhile(self):
        proposal = self.card()
        self.fill(proposal)
        bom = Bom.objects.get(production_task__task_number="HT90008")
        BomLine.objects.filter(section__bom=bom, part_name="前脚管").update(pieces_per_product=3)
        self.assertEqual(self.press("confirm", proposal).data["data"]["state"], "FAILED")
        self.assertEqual(TubeOutsourcingOrder.objects.count(), self.orders)

    def test_permission_taken_away_meanwhile(self):
        proposal = self.card()
        self.fill(proposal)
        EmployeeRoleAssignment.objects.filter(employee=self.agent, role_profile__role_code="OUTSOURCING").update(effective_to=timezone.now())
        allow(self.agent, "use_assistant")
        self.press("confirm", proposal)
        self.assertEqual(TubeOutsourcingOrder.objects.count(), self.orders)

    def test_someone_built_one_first(self):
        first, second = self.card(), self.card()
        self.fill(first)
        self.fill(second)
        self.assertEqual(self.press("confirm", first).data["data"]["state"], "DONE")
        self.assertEqual(self.press("confirm", second).data["data"]["state"], "FAILED")
        self.assertEqual(TubeOutsourcingOrder.objects.count(), self.orders + 1)

    def test_the_order_itself_stops_a_second_run(self):
        """就算卡片的状态被改回去，单据上的提交标识也挡得住第二张。"""
        proposal = self.card()
        self.fill(proposal)
        self.press("confirm", proposal)
        Proposal.objects.filter(pk=proposal.pk).update(status="WAITING")
        self.assertEqual(self.press("confirm", proposal).data["data"]["state"], "DONE")
        self.assertEqual(TubeOutsourcingOrder.objects.count(), self.orders + 1)


class PriceStaysOnTheCardTests(TubeCase):
    """单价和金额只到页面。模型看得到的每一处都查一遍。"""

    def clean(self, *texts):
        for text in texts:
            text = text if isinstance(text, str) else json.dumps(text, ensure_ascii=False, default=str)
            self.assertNotIn(SECRET, text)
            self.assertNotIn(AMOUNT, text)

    def asked_turn(self):
        turn = self.ask(ASKED, employee=self.agent)
        answered = self.answer(turn, use("create_tube_order", **json.loads(arguments())), say("卡片备好了，请填单价再确认。"))
        self.clean([str(call.messages) for call in self.fake.calls])
        return answered, answered.proposals.get()

    def test_every_place_the_model_can_see(self):
        turn, proposal = self.asked_turn()
        self.fill(proposal)

        def seen():
            return [str(message) for message in build_history(turn.conversation, Turn(number=99), Redactor())]

        self.clean(proposals.told_later(Proposal.objects.get(pk=proposal.pk)), *seen())
        self.press("confirm", proposal)
        proposal.refresh_from_db()
        item = proposal.items.get()
        self.assertEqual(proposal.status, "DONE")
        self.assertIn("他已经确认，执行了", proposals.told_later(proposal))
        self.clean(proposals.told_later(proposal), *seen(), item.parameters, item.before, item.after, item.receipt, item.error, item.title)
        self.assertEqual(item.prices[0]["unit_price"], SECRET)  # 只在这一处
        for step in turn.steps.all():
            self.clean(step.result, step.arguments)
        # 接着问：历史、翻旧对话、查外发、导出
        follow = self.ask("刚才那张外发单怎么样了", employee=self.agent, conversation_id=turn.conversation_id)
        self.answer(follow, use("search_history", keyword="前脚管"), use("outsourcing_status", task_numbers=["HT90008"]),
                    use("export_excel", source="outsourcing_status", arguments="{}"), say("单子建好了，还没发货。"))
        self.clean([str(call.messages) for call in self.fake.calls])

    def test_a_failed_card_does_not_tell_the_price(self):
        turn, proposal = self.asked_turn()
        self.fill(proposal)
        Bom.objects.filter(production_task__task_number="HT90008").update(status="PENDING_CONFIRMATION")
        self.press("confirm", proposal)
        proposal.refresh_from_db()
        self.assertEqual(proposal.status, "FAILED")
        self.clean(proposals.told_later(proposal), proposal.items.get().error)

    def test_the_logs(self):
        _, proposal = self.asked_turn()
        with self.assertLogs(level="DEBUG") as logs:
            self.fill(proposal)
            self.fill(proposal, "7.777")
            self.press("confirm", proposal)
            logging.getLogger("done").info("done")
        self.clean([record.getMessage() for record in logs.records if not record.name.startswith("django.db")])

    def test_the_page_does_get_it(self):
        turn, proposal = self.asked_turn()
        self.fill(proposal)
        polled = self.desk.get(BASE + "poll/", {"turn": turn.pk}).data["data"]
        self.assertEqual(polled["proposals"][0]["items"][0]["prices"]["lines"][0]["unit_price"], SECRET)
        self.assertNotIn(SECRET, polled["answer"])


@override_settings(**DEMO_SETTINGS)
class TwoWindowsTests(TransactionTestCase):
    def race(self, *actions):
        gate, seen = Barrier(len(actions)), []

        def run(action):
            try:
                gate.wait()
                seen.append(action(actor_for(self.people["outsourcer"])))
            except Exception as exc:  # 另一个窗口已经办完，这边被拒也算对
                seen.append(exc)
            finally:
                connection.close()

        threads = [Thread(target=run, args=(action,)) for action in actions]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        return seen

    def setUp(self):
        self.people = build_demo(actions=True)
        AssistantSettings.load()
        AssistantSettings.objects.update(enabled=True, enabled_actions=["tube-create"])
        self.assertNotIn("error", execute_tool(self.people["outsourcer"], "create_tube_order", arguments(), said=Said(lambda text: text, (ASKED,))).result)
        self.proposal = Proposal.objects.get()
        self.orders = TubeOutsourcingOrder.objects.count()
        self.price("7.77")(actor_for(self.people["outsourcer"]))

    def price(self, value):
        line = self.proposal.items.get().after["lines"][0]["component_identity"]
        return lambda actor: proposals.price(actor, self.proposal.pk, [{"id": line, "unit_price": value, "price_unit": "PIECE"}])

    def confirm(self, actor):
        return proposals.confirm(actor, self.proposal.pk)

    def test_two_confirms_build_one_order(self):
        seen = self.race(self.confirm, self.confirm)
        self.assertEqual([proposal.status for proposal in seen], ["DONE", "DONE"])
        self.assertEqual(TubeOutsourcingOrder.objects.count(), self.orders + 1)

    def test_changing_the_price_while_confirming(self):
        """先改的按新单价；先确认的就不能再改。建出来的单价一定是卡上最后那个。"""
        self.race(self.confirm, self.price("8.88"))
        self.confirm(actor_for(self.people["outsourcer"]))
        self.assertEqual(TubeOutsourcingOrder.objects.count(), self.orders + 1)
        built = TubeOutsourcingOrder.objects.latest("created_at").lines.get().unit_price
        self.assertEqual(f"{built:.2f}", self.proposal.items.get().prices[0]["unit_price"])

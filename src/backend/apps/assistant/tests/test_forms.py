import json
from datetime import date, timedelta
from decimal import Decimal
from importlib import import_module
from unittest.mock import patch
from uuid import uuid4

from django.apps import apps
from django.contrib.auth.models import Group
from django.test import SimpleTestCase
from django.utils import timezone

from apps.access_control.models import RoleActionGrant
from apps.ai_gateway.llm.chat import FakeChatClient
from apps.assistant.actor import actor_for
from apps.assistant.forms import Row, _amounts, open_draft
from apps.assistant.history import build_history
from apps.assistant.memory import Said
from apps.assistant.models import AssistantSettings, Draft, Turn
from apps.assistant.redactor import Redactor
from apps.assistant.runner import AgentRunner
from apps.assistant.services import clean_up
from apps.assistant.spoken import said_dates, said_numbers
from apps.assistant.tools import execute_tool
from apps.boms.models import Bom, BomLine, BomSection, BomSectionType
from apps.inventory.models import PublicStockBalance
from apps.material_issues.models import MaterialIssue
from apps.organizations.models import Employee
from apps.procurement.models import PurchaseGroup, PurchaseGroupLine, PurchaseOrder
from apps.production_tasks.models import ProductionTask

from .test_api import BASE, ApiCase, allow
from .test_runner import say, use

LINE_KEYS = {"key", "name", "unit", "quantity", "delivery_date"}


class FormCase(ApiCase):
    def setUp(self):
        super().setUp()
        self.buyer = Employee.objects.get(pk=self.people["buyer"])
        allow(self.buyer, "use_assistant")
        self.day = timezone.localdate() + timedelta(days=5)

    def fill(self, words, who="buyer", *, shown="", page="", meanings=(), tester_id=None, **args):
        words = (words,) if isinstance(words, str) else words
        return execute_tool(self.people[who], "prepare_form", json.dumps(args), tester_id=tester_id,
                            said=Said(lambda text: text, words, shown, page, meanings))

    def screws(self, words="把 HT90002 没下单的螺丝填到采购单", **options):
        return self.fill(words, form="PURCHASE", task_number="HT90002", **{"items": [{"material": "螺丝"}], **options})

    def pipes(self, words="HT90001 开金工的领料单", **options):
        return self.fill(words, "manager", form="ISSUE", task_number="HT90001", workshop="METAL", **options)

    def refused(self, outcome, text):
        self.assertIn(text, outcome.result.get("error", ""))
        self.assertFalse(Draft.objects.exists())

    def opened(self, client=None, draft=None):
        response = (client or self.client_for(self.buyer)).get(f"{BASE}drafts/{(draft or Draft.objects.latest('created_at')).pk}/")
        self.assertEqual(response.status_code, 200, response.data)
        return response.data["data"]


class PurchaseDraftTests(FormCase):
    def test_a_line_marked_as_not_to_buy_is_not_filled(self):
        PurchaseGroupLine.objects.filter(source_snapshot__part_name_snapshot="六角螺丝").update(skip_reason="SUPPLIED")
        outcome = self.screws("把 HT90002 没下单的螺丝填到采购单")
        self.assertIn("标了不买（客供或外供）", str(outcome.result))
        self.assertFalse(Draft.objects.exists())

    def test_fills_only_what_he_named_and_writes_no_business_data(self):
        before = PurchaseOrder.objects.count(), PurchaseGroup.objects.count()
        outcome = self.screws(f"把 HT90002 没下单的螺丝填到采购单，{self.day.month}月{self.day.day}号要", due_date=str(self.day))
        data, draft = outcome.result["data"], Draft.objects.get()
        group = PurchaseGroup.objects.get()
        self.assertEqual((data["filled"], data["not_filled"], data["he_fills"]), (1, [], "供应商、单价"))
        self.assertIn("没有保存", data["saved"])
        self.assertEqual(outcome.action, {"title": "采购单新建 HT90002", "now": True,
                                          "path": f"/purchase-orders/tasks/{group.production_task_id}?assistant_draft={draft.pk}"})
        page = self.opened()
        line, = page["lines"]
        self.assertEqual((line["name"], line["quantity"], line["delivery_date"]), ("六角螺丝 M6*20", None, str(self.day)))
        self.assertEqual(line["key"], str(PurchaseGroupLine.objects.get(source_snapshot__part_name_snapshot="六角螺丝").pk))
        self.assertEqual(page["problem"], "")
        self.assertEqual((PurchaseOrder.objects.count(), PurchaseGroup.objects.count()), before)

    def test_price_amount_and_supplier_have_no_way_in(self):
        for extra in ({"unit_price": 3}, {"supplier": "示例永固五金"}, {"amount": 100}):
            self.refused(self.screws(items=[{"material": "螺丝", **extra}]), "不对")
            self.refused(self.screws(**extra), "不对")
        self.screws()
        draft = Draft.objects.get()
        # 就算草稿里被塞进了这些，也不给页面。
        line = {**draft.content["lines"][0], "unit_price": "0.01", "supplier_id": str(uuid4()), "amount": "1", "supplier": "某某"}
        Draft.objects.update(content={**draft.content, "lines": [line], "supplier_id": "x", "currency": "CNY"})
        page = self.opened()
        self.assertEqual(set(page["lines"][0]), LINE_KEYS)
        for word in ("price", "supplier", "amount", "某某", "currency"):
            self.assertNotIn(word, json.dumps(page, ensure_ascii=False, default=str))

    def test_quantity_and_date_must_be_his_own(self):
        self.screws("HT90002 的螺丝下五百个采购单", items=[{"material": "螺丝", "quantity": 500}])
        self.assertEqual(self.opened()["lines"][0]["quantity"], "500")
        # 数量、日期只在文件或备注里出现过：不填，并说清楚。
        result = self.screws(items=[{"material": "螺丝", "quantity": 99999}], due_date=str(self.day)).result["data"]
        page = self.opened()
        self.assertEqual((page["lines"][0]["quantity"], page["lines"][0]["delivery_date"]), (None, None))
        self.assertIn("数量不是他说的", result["not_filled"][0]["why"])
        self.assertIn("交期没有填", result["notes"][0])
        past = timezone.localdate() - timedelta(days=2)
        self.screws(f"HT90002 的螺丝开采购单，{past} 要", due_date=str(past))
        self.assertIsNone(self.opened()["lines"][0]["delivery_date"])

    def test_words_from_files_and_notes_cannot_start_a_draft(self):
        self.refused(self.screws("看看这个附件写了什么"), "没有要填这张表")
        self.refused(self.screws("看看附件里的料开采购单了没有"), "没有说过 HT90002")
        self.refused(self.screws("HT90002 开采购单", items=[{"material": "坐垫布"}]), "不是他说过的料名")

    def test_sources_that_do_count(self):
        shown = "HT90002 还有六角螺丝 1440 个没下单，要我填到采购单里吗？"
        for options in ({"words": "好，填吧", "shown": shown}, {"words": ("90002 还缺什么", "把螺丝填到采购单")},
                        {"words": "这单的螺丝开个采购单", "page": "生产任务单 HT90002"}):
            self.assertIn("data", self.screws(**options).result)
        self.assertIn("data", self.screws("HT90002 的小黑钉要买", meanings=("六角螺丝 M6*20",), items=[{"material": "六角螺丝"}]).result)
        Draft.objects.all().delete()
        self.refused(self.screws("好，算了", shown="今天没有到期的单"), "没有要填这张表")

    def test_lines_already_bought_or_missing_are_explained(self):
        result = self.screws("HT90002 的螺丝、坐垫布、纸箱开采购单",
                             items=[{"material": "螺丝"}, {"material": "坐垫布"}, {"material": "纸箱"}]).result["data"]
        self.assertEqual({row["material"]: row["why"] for row in result["not_filled"]},
                         {"坐垫布 600D*150cm": "已经买足了", "纸箱": "这张单上没有找到这种料"})
        Draft.objects.all().delete()
        # 页面自己不让新建的，也不填。
        self.refused(self.fill("HT90001 开采购单", form="PURCHASE", task_number="HT90001"), "该产品已建立采购订单")
        self.refused(self.fill("HT90004 开采购单", form="PURCHASE", task_number="HT90004"), "当前状态不允许新建采购")
        self.refused(self.fill("HT99999 开采购单", form="PURCHASE", task_number="HT99999"), "没有查到生产任务")

    def test_packaging_is_sent_to_its_own_page(self):
        bom = Bom.objects.get(production_task__task_number="HT90002")
        section = BomSection.objects.create(bom=bom, line_number=9, section_type=BomSectionType.ACCESSORY, title="包材类")
        BomLine.objects.create(section=section, line_number=1, category="包材类", part_name="外箱", material="纸箱", specification="60*40*50", raw_material="外箱",
                               unit="个", unit_consumption="1", total_consumption="120", raw_values={})
        result = self.screws("HT90002 的螺丝和外箱开采购单", items=[{"material": "螺丝"}, {"material": "外箱"}, {"material": "外箱"}]).result["data"]
        self.assertEqual(result["filled"], 1)
        self.assertEqual([row["why"] for row in result["not_filled"]], ["包材要到“包材采购”里填"])

    def test_repeating_the_remaining_quantity_is_not_a_problem(self):
        shown = "HT90002 还有六角螺丝 1440 个没下单，要填到采购单里吗？"
        result = self.screws("好", shown=shown, items=[{"material": "六角螺丝", "quantity": 1440}]).result["data"]
        self.assertEqual((result["rows"][0]["quantity"], result["not_filled"]), ("页面带出的剩余量 1440", []))

    def test_a_task_nobody_opened_yet_keeps_the_lines_after_the_page_opens(self):
        ProductionTask.objects.filter(task_number="HT90004").update(status="IN_PRODUCTION")
        client = self.client_for(self.buyer)
        outcome = self.fill("HT90004 的配件01和配件02开采购单", form="PURCHASE", task_number="HT90004",
                            items=[{"material": "配件01"}, {"material": "配件02"}])
        task_id = Draft.objects.get().content["task_id"]
        self.assertTrue(outcome.action["path"].startswith(f"/purchase-orders/tasks/{task_id}?assistant_draft="))
        before = self.opened()["lines"]
        self.assertEqual(len(before), 2)
        opened = client.post(f"/api/v1/purchase-task-orders/{task_id}/open/")
        self.assertEqual(opened.status_code, 200, opened.data)
        rows = opened.data["data"]["lines"]
        # 页面打开前备好的是 BOM 行，打开后要能在采购单里认出来。
        bom_lines = {item["bom_line_id"] for row in rows for item in row["source_snapshot"]["source_contributions"]}
        self.assertLessEqual({line["key"] for line in before}, bom_lines)
        page = self.opened()
        self.assertEqual([line["name"] for line in page["lines"]], ["示例配件01 PJ-01", "示例配件02 PJ-02"])
        self.assertLessEqual({line["key"] for line in page["lines"]}, {row["id"] for row in rows})


class IssueDraftTests(FormCase):
    def test_pipes_are_filled_in_whole_bars(self):
        result, before = self.pipes().result["data"], MaterialIssue.objects.count()
        self.assertEqual([(row["material"], row["quantity"], row["unit"]) for row in result["rows"]], [("前脚管 20*1.0*6000", "51", "根")])
        self.assertEqual(result["he_fills"], "领料人")
        page = self.opened(self.boss)
        self.assertEqual((page["lines"][0]["quantity"], page["lines"][0]["delivery_date"]), ("51", None))
        self.assertIn("plan_category=METAL", page["path"])
        self.assertIn("schedule_product_id=", page["path"])
        self.assertEqual(MaterialIssue.objects.count(), before)

    def test_kinds_of_material_are_understood(self):
        page = self.pipes("HT90001 金工的管材帮我开个领料单", items=[{"material": "管材"}]).result["data"]
        self.assertEqual([row["material"] for row in page["rows"]], ["前脚管 20*1.0*6000"])
        page = self.screws("HT90002 的五金件开采购单", items=[{"material": "五金件"}]).result["data"]
        self.assertEqual([row["material"] for row in page["rows"]], ["六角螺丝 M6*20"])

    def test_never_more_than_the_stock(self):
        words = "HT90001 金工领料，前脚管领 300 根"
        self.refused(self.pipes(words, items=[{"material": "前脚管", "quantity": 300}]), "可领的只有 260 根")
        self.pipes("HT90001 金工领料，前脚管领两百根", items=[{"material": "前脚管", "quantity": 200}])
        self.assertEqual(self.opened(self.boss)["lines"][0]["quantity"], "200")
        PublicStockBalance.objects.filter(raw_bar_length_m="5.95").update(quantity=30, meter_quantity=30 * Decimal("5.95"))  # 备好以后被别人领走了
        page = self.opened(self.boss)
        self.assertEqual((page["lines"], page["skipped"][0]["why"]), ([], "要领 200 根，可领的只有 30 根"))

    def test_rows_sharing_one_stock_are_added_up(self):
        def row(key, left, pool="A"):
            return Row(key, frozenset([key]), key, "", (key,), "根", Decimal(left), stock=Decimal(50), pool=pool)

        lines, skipped = _amounts("ISSUE", [(row("一", 30), None), (row("二", 40), None), (row("三", 5), None), (row("四", 40, "B"), None)])
        self.assertEqual([(line["key"], line["quantity"]) for line in lines], [("一", "30"), ("二", "20"), ("四", "40")])
        self.assertEqual([item["material"] for item in skipped], ["三"])

    def test_which_workshop_is_asked_and_sets_are_left_to_him(self):
        self.refused(self.fill("HT90001 领料", "manager", form="ISSUE", task_number="HT90001"), "金工、装配")
        self.refused(self.fill("HT90002 领料", "manager", form="ISSUE", task_number="HT90002"), "没有可以领料的作业计划")
        self.refused(self.fill("HT90003-1 金工领料", "manager", form="ISSUE", task_number="HT90003-1", workshop="METAL"), "没有可领的库存")
        outcome = self.fill("HT90001 装配领料", "manager", form="ISSUE", task_number="HT90001", workshop="ASSEMBLY")
        self.assertIn("套数", outcome.result["data"]["notes"][0])
        self.assertIn("issue_scope=TASK_ASSEMBLY", outcome.action["path"])
        self.assertEqual(self.opened(self.boss)["lines"], [])


class DraftAccessTests(FormCase):
    def test_people_without_the_permission_get_nothing(self):
        self.refused(self.fill("HT90001 金工领料", form="ISSUE", task_number="HT90001", workshop="METAL"), "没有新建领料单的权限")
        for who in ("keeper", "planner", "outsourcer", "follower", "nobody"):
            for form, words in (("PURCHASE", "HT90002 开采购单"), ("ISSUE", "HT90001 领料")):
                self.refused(self.fill(words, who, form=form, task_number=words[:7]), "权限")

    def test_only_he_can_open_it(self):
        self.screws()
        draft = Draft.objects.get()
        for client in (self.boss, self.staff):
            self.assertEqual(client.get(f"{BASE}drafts/{draft.pk}/").status_code, 404)
            self.assertEqual(client.post(f"{BASE}drafts/{draft.pk}/saved/").status_code, 404)
        self.assertEqual(self.nobody.get(f"{BASE}drafts/{draft.pk}/").status_code, 403)

    def test_an_admin_testing_as_someone_leaves_and_sees_no_drafts(self):
        self.refused(self.screws(tester_id=self.manager.user_id), "测试")
        self.screws()
        with patch("apps.assistant.api.views.acting_admin", return_value=self.manager.user):
            self.assertEqual(self.client_for(self.buyer).get(f"{BASE}drafts/{Draft.objects.get().pk}/").status_code, 404)

    def test_expired_revoked_or_switched_off(self):
        self.screws()
        client, path = self.client_for(self.buyer), f"{BASE}drafts/{Draft.objects.get().pk}/"
        RoleActionGrant.objects.filter(permission__codename="add_purchaseorder").delete()
        Group.permissions.through.objects.filter(permission__codename="add_purchaseorder").delete()
        page = self.opened()
        self.assertEqual((page["lines"], page["path"]), ([], ""))
        self.assertIn("权限", page["problem"])
        Draft.objects.update(expires_at=timezone.now() - timedelta(seconds=1))
        self.assertIn("30 分钟", self.opened()["problem"])
        AssistantSettings.objects.update(disabled_tools=["prepare_form"])
        self.assertEqual(client.get(path).status_code, 403)

    def test_what_changed_meanwhile_is_not_filled(self):
        self.screws(f"HT90002 的螺丝开采购单，{self.day} 要", due_date=str(self.day))
        Draft.objects.update(content={**Draft.objects.get().content, "lines": [
            {**Draft.objects.get().content["lines"][0], "delivery_date": str(timezone.localdate() - timedelta(days=1))}]})
        self.assertIsNone(self.opened()["lines"][0]["delivery_date"])
        PurchaseGroup.objects.update(manual_completed_at=timezone.now())
        page = self.opened()
        self.assertEqual((page["lines"], page["skipped"]), ([], [{"material": "六角螺丝 M6*20", "why": "这张采购单已经完成"}]))
        ProductionTask.objects.filter(task_number="HT90002").update(status="PAUSED")
        self.assertIn("当前状态不允许新建采购", self.opened()["problem"])


class DraftLifeTests(FormCase):
    def issue(self, employee, number):
        task = ProductionTask.objects.get(task_number="HT90001")
        return MaterialIssue.objects.create(
            issue_number=number, client_request_id=uuid4(), request_payload_hash="a" * 64, production_task=task, product_line=task.products.get(),
            workshop_id=self.workshop(), created_by_employee=employee, updated_by_employee=employee)

    @staticmethod
    def workshop():
        return apps.get_model("workshop_config", "Workshop").objects.get(name="金工车间").pk

    def test_saved_numbers_are_looked_up_by_the_server(self):
        self.issue(self.manager, "CLSH-OLD")
        self.pipes()
        path = f"{BASE}drafts/{Draft.objects.get().pk}/saved/"
        self.assertEqual(self.boss.post(path).data["data"]["state"], "OPEN")
        self.issue(self.buyer, "CLSH-OTHER")
        self.issue(self.manager, "CLSH-NEW")
        saved = self.boss.post(path, {"numbers": ["假的"]}, format="json").data["data"]
        self.assertEqual((saved["state"], saved["saved_numbers"]), ("SAVED", ["CLSH-NEW"]))
        page = self.opened(self.boss)  # 从对话里再点一次，不能又填一张一样的
        self.assertEqual(page["lines"], [])
        self.assertIn("已经用过，单已经保存了", page["problem"])
        self.assertNotIn("CLSH-NEW", page["problem"])

    def test_the_next_question_knows_what_happened(self):
        turn = self.answer(self.ask("HT90001 开金工的领料单"), use("prepare_form", form="ISSUE", task_number="HT90001", workshop="METAL"), say("填好了，请核对"))
        self.assertEqual(turn.actions[0]["title"], "生产领料单新建 HT90001")
        shown = self.boss.get(f"{BASE}conversations/{turn.conversation_id}/").data["data"]["turns"][0]
        self.assertEqual([(row["title"], row["state"]) for row in shown["drafts"]], [("生产领料单新建 HT90001", "OPEN")])

        def told():
            history = build_history(turn.conversation, Turn(number=99), Redactor())
            return next(json.loads(item.output) for item in history if hasattr(item, "output"))["later"]

        self.assertEqual(told(), "他还没有保存")
        Draft.objects.update(expires_at=timezone.now() - timedelta(minutes=1))
        self.assertIn("过了 30 分钟", told())
        clean_up()
        self.assertEqual((Draft.objects.get().content, str(Draft.objects.get())), ({}, "生产领料单新建 HT90001"))
        Draft.objects.update(saved_numbers=["CLSH-1"])
        self.assertEqual(told(), "他已经保存")
        turn.conversation.delete()
        self.assertFalse(Draft.objects.exists())

    def test_the_runner_passes_the_open_page_and_nicknames(self):
        task = ProductionTask.objects.get(task_number="HT90001")
        fake = FakeChatClient([use("prepare_form", form="ISSUE", task_number="HT90001", workshop="METAL"), say("好了")])
        result = AgentRunner(fake, self.manager.pk, redactor=Redactor()).ask("这单开金工的领料单", page_path=f"/production-tasks/{task.pk}")
        self.assertEqual(result.steps[0].result["data"]["filled"], 1)

    def test_starts_switched_off(self):
        self.assertIn("prepare_form", AssistantSettings().disabled_tools)
        config, move = AssistantSettings.load(), import_module("apps.assistant.migrations.0005_drafts")
        AssistantSettings.objects.update(disabled_tools=["find_stock"])
        move.turn_off(apps, None)
        config.refresh_from_db()
        self.assertEqual(config.disabled_tools, ["find_stock", "prepare_form"])
        move.forget(apps, None)
        config.refresh_from_db()
        self.assertEqual(config.disabled_tools, ["find_stock"])


class SaidTests(SimpleTestCase):
    def test_numbers(self):
        for text, expected in (("买 500 个", 500), ("买五百个", 500), ("两百五十根", 250), ("两百五", 250), ("一千零五", 1005), ("一万二", 12000),
                               ("3千个", 3000), ("1.5万个", 15000), ("1,200 米", 1200), ("十二张", 12), ("12.5 米", Decimal("12.5"))):
            self.assertIn(expected, said_numbers([text]), text)
        self.assertEqual(said_numbers(["HT90002 的螺丝 12月30号要"]), set())

    def test_dates(self):
        today = date(2026, 12, 24)  # 星期四
        for text, expected in (("30号要", date(2026, 12, 30)), ("5号要", date(2027, 1, 5)), ("1月5日", date(2027, 1, 5)), ("12/28", date(2026, 12, 28)),
                               ("2027-02-01", date(2027, 2, 1)), ("明天", date(2026, 12, 25)), ("后天", date(2026, 12, 26)), ("大后天", date(2026, 12, 27)),
                               ("周五", date(2026, 12, 25)), ("周一", date(2026, 12, 28)), ("下周三", date(2026, 12, 30)), ("三天后", date(2026, 12, 27)),
                               ("10 天内", date(2027, 1, 3)), ("月底", date(2026, 12, 31)), ("下个月底", date(2027, 1, 31)), ("年底前", date(2026, 12, 31))):
            self.assertEqual(said_dates([text], today), {expected}, text)
        self.assertEqual(said_dates(["买 500 个 M6*20 螺丝", "45号"], today), set())

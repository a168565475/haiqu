"""员工只认生产任务单号：采购单号、外发单号这些 ERP 自己编的号，不给模型、不写进回答，点开单据靠按钮。"""
import json
from unittest.mock import patch
from uuid import uuid4

from django.test import SimpleTestCase
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied, ValidationError

from apps.assistant import todos
from apps.assistant.actions import ACTIONS
from apps.assistant.actor import actor_for
from apps.assistant.evaluation.scoring import own_numbers
from apps.assistant.models import AssistantSettings, Turn
from apps.assistant.pages import PAGE_NAMES, describe_page, purchase_path, resolve_page, task_purchase_path
from apps.assistant.records import Record, buttons, title
from apps.assistant.tools import TOOLS, execute_tool
from apps.inventory.models import MaterialInbound, MaterialInboundLine, WarehouseZone
from apps.material_issues.models import MaterialIssue
from apps.organizations.models import Employee
from apps.procurement.models import PurchaseOrder
from apps.production_tasks.models import ProductionTask
from apps.workshop_config.models import Workshop

from .test_runner import say, use
from .test_service import LiveCase
from .test_todos import EVERYONE, TodoCase


def purchase(path, task="HT90002", what="坐垫布", who="蓝海纺织", day="2026-12-27", more=("采购跟踪", "/purchase-tracking")):
    return Record("采购单", path, task, what, who, day, more)


class ButtonTests(SimpleTestCase):
    def test_only_what_the_answer_talks_about(self):
        rows = [purchase("/a"), purchase("/b", "HT90001", "六角螺丝", "示例五金")]
        self.assertEqual(buttons("HT90002 的坐垫布约定 27 日到。", rows), [{"title": "打开 HT90002 坐垫布的采购单", "path": "/a", "now": False}])
        self.assertEqual(buttons("HT90002 还没排产。", rows), [])  # 说到了单，没说到这张单上的料
        self.assertEqual(buttons("HT90002-1 的坐垫布约定 27 日到。", rows), [])  # 另一张单
        self.assertEqual(buttons("没有查到。", []), [])

    def test_one_order_with_several_materials_is_one_button(self):
        rows = [purchase("/a", what=name) for name in ("坐垫布", "拉链", "织带", "坐垫布")]
        self.assertEqual([row["title"] for row in buttons("HT90002 的坐垫布、拉链、织带都没到。", rows)], ["打开 HT90002 坐垫布等 3 种料的采购单"])

    def test_same_name_is_told_apart(self):
        text = "HT90002 的坐垫布分几次到。"
        self.assertEqual([row["title"] for row in buttons(text, [purchase("/a"), purchase("/b", who="示例布行")])],
                         ["打开 HT90002 坐垫布的采购单（蓝海纺织）", "打开 HT90002 坐垫布的采购单（示例布行）"])
        self.assertEqual([row["title"] for row in buttons(text, [purchase("/a"), purchase("/b", day="2026-12-30")])],
                         ["打开 HT90002 坐垫布的采购单（蓝海纺织）（2026-12-27 到）", "打开 HT90002 坐垫布的采购单（蓝海纺织）（2026-12-30 到）"])

    def test_more_than_three_give_the_list_instead(self):
        rows = [purchase(f"/{number}", f"HT9000{number}") for number in range(1, 5)]
        text = "HT90001、HT90002、HT90003、HT90004 的坐垫布都没到。"
        self.assertEqual(buttons(text, rows[:3])[-1]["path"], "/3")
        self.assertEqual(buttons(text, rows), [{"title": "采购跟踪", "path": "/purchase-tracking", "now": False}])
        # 打不开清单的人，给前三张
        self.assertEqual([row["path"] for row in buttons(text, [purchase(f"/{n}", f"HT9000{n}", more=None) for n in range(1, 5)])], ["/1", "/2", "/3"])

    def test_names_without_a_production_task(self):
        self.assertEqual(title("采购单", "", "包装胶带", "示例耗材店"), "打开 示例耗材店 包装胶带的采购单")
        self.assertEqual(buttons("示例耗材店的包装胶带 27 日到。", [purchase("/a", "", "包装胶带", "示例耗材店")])[0]["title"], "打开 示例耗材店 包装胶带的采购单")
        self.assertEqual(buttons("盘点 A 区圆管还没交。", [Record("工作", "/w", what="盘点 A 区圆管")])[0]["title"], "打开 盘点 A 区圆管")


class ModelSeesTests(TodoCase):
    QUERIES = (("find_tasks", {}), ("production_progress", {}), ("production_progress", {"task_numbers": ["HT90001"]}), ("outsourcing_status", {}),
               ("purchase_arrivals", {"status": "ALL"}), ("purchase_needs", {}), ("material_shortages", {}), ("delivery_risks", {}), ("bom_lines", {"task_numbers": ["HT90002"]}))

    def text(self, who, name, args):
        return json.dumps(execute_tool(self.people[who], name, json.dumps(args)).result, ensure_ascii=False)

    def test_no_query_hands_over_the_numbers(self):
        for name, args in self.QUERIES:
            for who in ("manager", "follower"):
                with self.subTest(f"{name} {who}"):
                    self.assertEqual(own_numbers(self.text(who, name, args)), [])

    def test_todos_use_the_production_task_number(self):
        """工作编号只给模型办事用，卡上也不列。"""
        for who in EVERYONE:
            found = execute_tool(self.people[who], "my_todos", "{}")
            with self.subTest(who):
                self.assertEqual([number for number in own_numbers(json.dumps(found.result, ensure_ascii=False)) if not number.startswith("TASK-")], [])
                self.assertEqual(own_numbers(json.dumps(found.action, ensure_ascii=False)), [])
        late = self.groups("buyer")["逾期没到的采购"]["rows"][0]
        self.assertEqual((late["number"], late["title"]), ("HT90001", "六角螺丝"))
        self.assertEqual({row["number"] for row in self.groups("keeper")["该发出或收回的委外单"]["rows"]}, {"HT90001"})

    def test_arrivals_and_issues_are_told_by_what_they_are(self):
        """到货、领料单只有自己的编号时，用生产任务单号、料名、厂家、车间来说。"""
        order, person = PurchaseOrder.objects.get(order_number="CGDD2099010102"), Employee.objects.get(pk=self.people["keeper"])
        record = MaterialInbound.objects.create(inbound_number="CLRK-209901-000001", purchase_order=order, inbound_date="2099-01-02", received_by_employee=person)
        for name in ("坐垫布", "拉链"):
            MaterialInboundLine.objects.create(
                inbound=record, purchase_order_line=order.lines.get(), zone=WarehouseZone.objects.first(), received_quantity=5, accepted_quantity=5, purchased_quantity_snapshot=5,
                purchase_order_number_snapshot=order.order_number, production_task_number_snapshot="HT90002", supplier_name_snapshot="蓝海纺织", bom_number_snapshot="B",
                product_name_snapshot="沙发", section_type_snapshot="FABRIC", section_title_snapshot="面料类", part_name_snapshot=name, source_unit_text_snapshot="米")
        self.assertEqual(todos._arrived(record), {"number": "HT90002", "title": "坐垫布、拉链 蓝海纺织", "note": "2099-01-02 到，采购到货待检", "path": ""})
        with patch("apps.inventory.purchase_receipt_records.purchase_receipt_scope", lambda *args: (MaterialInbound.objects.all(), None, None)):
            self.assertIn("HT90002", [row["number"] for row in todos._checks(actor_for(self.people["manager"]), None)])
        task = ProductionTask.objects.get(task_number="HT90001")
        MaterialIssue.objects.create(
            issue_number="LL990101001", client_request_id=uuid4(), request_payload_hash="a" * 64, production_task=task, product_line=task.products.get(), status="PENDING_REVIEW",
            workshop=Workshop.objects.get(name="金工车间"), created_by_employee=person, updated_by_employee=person, submitted_at=timezone.now())
        with patch("apps.material_issues.selectors.accessible_material_issues", lambda *args: MaterialIssue.objects.all()):
            self.assertEqual(todos._issues(actor_for(self.people["keeper"]), None)[0],
                             {"number": "HT90001", "title": "金工车间领料", "note": f"{timezone.localdate()} 提交", "path": ""})

    def test_asked_by_name_he_gets_it(self):
        for name, number in (("find_tasks", "PO-HT90001"), ("outsourcing_status", "WF"), ("purchase_arrivals", "CGDD2099010102")):
            with self.subTest(name):
                self.assertIn("with_numbers", TOOLS[name].parameters["properties"])
                self.assertIn(number, self.text("manager", name, {"with_numbers": True}))


class OpenTests(LiveCase):
    with_actions = True

    def setUp(self):
        super().setUp()
        AssistantSettings.objects.update(enabled_actions=list(ACTIONS))

    def test_an_answer_gets_the_button_not_the_number(self):
        turn = self.answer(self.ask("HT90002 的坐垫布到了没？"), use("purchase_arrivals", task_numbers=["HT90002"]), say("HT90002 的坐垫布还没到，差 600 米。"))
        order = PurchaseOrder.objects.get(order_number="CGDD2099010102")
        self.assertEqual(Turn.objects.get(pk=turn.pk).actions, [{"title": "打开 HT90002 坐垫布的采购单", "path": purchase_path(order.pk), "now": False}])
        self.assertEqual(list(turn.links), ["HT90002"])

    def test_opened_by_the_model_is_not_repeated(self):
        turn = self.answer(self.ask("打开 HT90002 坐垫布的采购单"), use("purchase_arrivals", task_numbers=["HT90002"]),
                           use("open_page", page="采购单", number="HT90002", now=True), say("打开了 HT90002 坐垫布的采购单。"))
        self.assertEqual([(row["title"], row["now"]) for row in turn.actions], [("采购单 HT90002", True)])

    def test_a_card_already_has_its_own_link(self):
        turn = self.answer(self.ask("HT90001 停一下，等客户改图纸", employee=self.manager), use("outsourcing_status", task_numbers=["HT90001"]),
                           use("change_task", "b", change="PAUSE", task_numbers=["HT90001"], reason="等客户改图纸"), say("HT90001 的外发还没回齐，请点确认。"))
        self.assertEqual(turn.proposals.count(), 1)
        self.assertEqual(turn.actions, [])

    def test_orders_are_found_by_the_production_task_number(self):
        manager, order = actor_for(self.manager.pk), PurchaseOrder.objects.get(order_number="CGDD2099010101")
        self.assertEqual(resolve_page(manager, "采购单", number="ht90001", search="螺丝"), ("打开 HT90001 六角螺丝的采购单", purchase_path(order.pk)))  # 说了料名：那一次下单的明细
        self.assertEqual(resolve_page(manager, "采购单", number="CGDD2099010101")[0], "打开 HT90001 六角螺丝的采购单")  # 给的就是它自己的号，也认
        self.assertRegex(resolve_page(manager, "外发单", number="HT90001")[0], "^打开 HT90001 .+的外发单$")
        with self.assertRaisesMessage(ValidationError, "没有查到 HT99999 的采购单"):
            resolve_page(manager, "采购单", number="HT99999")
        with self.assertRaisesMessage(ValidationError, "没有查到 HT90001 的采购单（坐垫布）"):
            resolve_page(manager, "采购单", number="HT90001", search="坐垫布")
        with self.assertRaises(PermissionDenied):
            resolve_page(actor_for(self.follower.pk), "外发单", number="HT90001")

    def test_one_production_task_is_one_purchase_page(self):
        """采购的人多半看不了生产订单，还没下过单的也要打得开：这正是他最常办的。"""
        self.assertEqual(len(PAGE_NAMES), len(set(PAGE_NAMES)))
        for who in ("buyer", "planner", "manager"):
            actor = actor_for(self.people[who])
            self.assertEqual(resolve_page(actor, "采购单"), ("采购单", "/purchase-orders"))  # 没说哪张：清单
            for number in ("HT90001", "HT90002", "HT90003-2", "HT90004"):
                with self.subTest(who=who, number=number):
                    title, path = resolve_page(actor, "采购单", number=number.lower())
                    self.assertEqual((title, path), (f"采购单 {number}", task_purchase_path(ProductionTask.objects.get(task_number=number).pk)))
                    self.assertEqual(describe_page(actor, path), f"生产任务单 {number} 的采购单")
            self.assertEqual(resolve_page(actor, "采购单", number="HT90003"), ("采购单 HT90003", "/purchase-orders?search=HT90003"))  # 有几张分单
        with self.assertRaises(ValidationError):  # 不归他跟的单
            resolve_page(actor_for(self.follower.pk), "采购单", number="HT90002")
        with self.assertRaises(PermissionDenied):
            resolve_page(actor_for(self.people["nobody"]), "采购单", number="HT90001")

    def test_several_orders_are_listed_to_choose(self):
        manager, first = actor_for(self.manager.pk), PurchaseOrder.objects.get(order_number="CGDD2099010101")
        second = PurchaseOrder.objects.get(order_number="CGDD2099010102")
        PurchaseOrder.objects.filter(pk=second.pk).update(production_task=first.production_task)
        with self.assertRaises(ValidationError) as caught:
            resolve_page(manager, "采购单", number="HT90001", search="示例")
        text = str(caught.exception.detail)
        for part in ("HT90001 有 2 张采购单", "六角螺丝", "坐垫布", "蓝海"):
            self.assertIn(part, text)
        self.assertEqual(own_numbers(text), [])
        self.assertEqual(resolve_page(manager, "采购单", number="HT90001", search="坐垫布")[1], purchase_path(second.pk))
        self.assertEqual(resolve_page(manager, "采购单", number="HT90001", search="蓝海")[1], purchase_path(second.pk))

    def test_the_open_page_is_told_by_the_production_task(self):
        manager = actor_for(self.manager.pk)
        self.assertEqual(describe_page(manager, purchase_path(PurchaseOrder.objects.get(order_number="CGDD2099010102").pk)), "生产任务单 HT90002 的采购单")
        self.assertEqual(describe_page(manager, resolve_page(manager, "外发单", number="HT90001")[1]), "生产任务单 HT90001 的外发单")

"""到货登记的卡片：写哪张生产任务单、到了什么材料、哪家供应商，不用一张张点进去看。"""
from types import SimpleNamespace
from unittest.mock import patch

from django.test import SimpleTestCase, override_settings
from rest_framework.test import APITestCase

from apps.wecom.models import NotificationEvent, NotificationRule
from apps.wecom.notification_catalog import SUPERSEDED_DEFAULT_BODIES, get_event
from apps.wecom.notification_display import saved_notification_body
from apps.wecom.notification_services import _render_event, _validate_rule
from apps.wecom.receipt_notifications import receipt_facts

from .test_notifications import SETTINGS
from .test_production_notifications import ProcurementInventoryNotificationTests as Receiving

EVENT = "MATERIAL_RECEIPT_RECORDED"
OLD_BODY = "到货单号：{{document_no}}\n登记人：{{operator}}\n登记时间：{{occurred_at}}\n检验状态：等待检验"


def line(name="扶手管", material="铁", supplier="示例管材厂", section="管材类", specification="20*1.0", task="SC-2612-0147"):
    order = SimpleNamespace(production_task=SimpleNamespace(task_number=task) if task else None)
    return SimpleNamespace(part_name_snapshot=name, material_snapshot=material, supplier_name_snapshot=supplier,
                           section_title_snapshot=section, specification_snapshot=specification,
                           material_attributes_snapshot={}, purchase_order_line=SimpleNamespace(purchase_order=order))


def card(*lines, body=None):
    event = get_event(EVENT)
    context = {"document_no": "RK-1", "operator": "仓管甲", "occurred_at": "2026-12-30T01:20:00+00:00", **receipt_facts(lines)}
    return _render_event(event, event["default_title"], body or event["default_body"], context)[1].split("\n")


class ReceiptCardTests(SimpleTestCase):
    def test_it_says_the_task_the_material_and_the_supplier(self):
        self.assertEqual(card(line()), ["生产任务单号：SC-2612-0147", "材料：管材类：扶手管", "供应商：示例管材厂",
                                        "登记人：仓管甲", "登记时间：2026-12-30 09:20:00", "检验状态：等待检验"])

    def test_without_a_task_it_keeps_the_receipt_number(self):
        self.assertEqual(card(line(task=None))[:2], ["到货单号：RK-1", "材料：管材类：扶手管"])

    def test_many_materials_are_cut_short_with_a_count(self):
        names = ["扶手管", "靠背管", "交叉管", "座管", "前脚管"]
        self.assertEqual(card(*map(line, names))[1], "材料：管材类：扶手管、靠背管、交叉管等，共 5 样")
        self.assertEqual(card(*map(line, names[:3]))[1], "材料：管材类：扶手管、靠背管、交叉管")
        # 同一个品名、几种规格也算几样；同一样分几个库位收的只算一样
        self.assertEqual(card(line("布料", section="面料类"), line("布料", section="面料类", specification="1.5米"))[1], "材料：面料类：布料，共 2 样")
        self.assertEqual(card(line("布料", section="面料类"), line("布料", section="面料类"))[1], "材料：面料类：布料")

    def test_several_suppliers(self):
        self.assertEqual(card(line(supplier="甲厂"), line("座管", supplier="乙厂"))[2], "供应商：甲厂、乙厂")
        self.assertEqual(card(*(line(supplier=name) for name in ("甲厂", "乙厂", "丙厂")))[2], "供应商：甲厂、乙厂等 3 家")

    def test_a_missing_or_odd_value_leaves_no_blank_row_and_never_stops_the_receipt(self):
        rows = card(line(name="", material="", supplier=" ", section=""))
        self.assertEqual([row.split("：")[0] for row in rows], ["生产任务单号", "登记人", "登记时间", "检验状态"])
        self.assertEqual(card(line(name="", material="丙纶"))[1], "材料：管材类：丙纶")
        self.assertEqual(card(line(name="扶手\x00\n管"))[1], "材料：管材类：扶手 管")
        self.assertLessEqual(len("\n".join(card(*(line(name=f"{n}" + "长" * 200, supplier=f"{n}" + "厂" * 200) for n in range(9))))), 200)

    def test_the_rules_page_accepts_the_new_default_and_what_people_wrote_themselves(self):
        event = get_event(EVENT)
        rule = {"name": "到货登记", "title_template": "到货登记", "recipient_scope": "ROLE_MEMBERS", "recipient_role_codes": [], "enabled": False}
        with patch("apps.wecom.notification_services.RoleProfile.objects.filter") as roles:
            roles.return_value.count.return_value = 0
            for body in (event["default_body"], OLD_BODY):
                _validate_rule(event, {**rule, "body_template": body})
        self.assertEqual(card(line(), body="我写的 {{document_no}}，{{operator}}，{{occurred_at}}"), ["我写的 RK-1，仓管甲，2026-12-30 09:20:00"])
        self.assertEqual(card(line(task=None), body="{{task_number}} 到货，{{operator}} {{occurred_at}}"), [" 到货，仓管甲 2026-12-30 09:20:00"])
        self.assertIn(OLD_BODY, SUPERSEDED_DEFAULT_BODIES[EVENT])


    def test_a_card_sent_before_the_change_still_shows_local_time(self):
        context = {"document_no": "RK-1", "operator": "仓管甲", "occurred_at": "2026-12-28T01:20:00+00:00"}
        saved = OLD_BODY.replace("{{document_no}}", "RK-1").replace("{{operator}}", "仓管甲").replace("{{occurred_at}}", context["occurred_at"])
        self.assertIn("登记时间：2026-12-28 09:20:00", saved_notification_body(saved, get_event(EVENT), context))


@override_settings(**SETTINGS)
class RealReceiptTests(APITestCase):
    setUp = Receiving.setUp

    def body(self):
        return NotificationEvent.objects.get(event_code=EVENT).rendered_body

    def test_a_rule_saved_with_the_old_default_sends_the_new_card(self):
        """正式站存的就是旧默认模板，没有人改过：换了代码就是新卡片，不用改库。"""
        NotificationRule.objects.filter(event_code=EVENT).update(body_template=OLD_BODY)
        self.f.receive("4.0000")
        bought = self.f.purchase_line
        self.assertEqual(self.body().split("\n")[:3], [
            f"生产任务单号：{bought.purchase_order.production_task.task_number}",
            f"材料：配件：{bought.part_name_snapshot or bought.material_snapshot}", f"供应商：{bought.supplier_name_snapshot}"])
        self.assertNotIn("到货单号", self.body())

    def test_a_rule_someone_rewrote_is_left_alone(self):
        NotificationRule.objects.filter(event_code=EVENT).update(body_template="到了：{{document_no}} {{operator}} {{occurred_at}}")
        self.f.receive("4.0000")
        self.assertTrue(self.body().startswith("到了："))

    def test_a_receipt_without_a_task_still_goes_out(self):
        """现在的收货都挂着任务单；以后有不挂的，照旧写到货单号，不能因为少一样就登记不上。"""
        with patch("apps.wecom.receipt_notifications._task_numbers", return_value=""):
            self.f.receive("4.0000")
        event = NotificationEvent.objects.get(event_code=EVENT)
        self.assertEqual((event.status, event.rendered_body.split("\n")[0]), ("CREATED", f"到货单号：{event.context['document_no']}"))
        self.assertNotIn("生产任务单号", event.rendered_body)

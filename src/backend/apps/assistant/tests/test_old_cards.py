"""以前在对话里建喷塑外发单的卡：不再出新的，翻旧对话还看得见，点了告诉他改到页面上填。"""
from datetime import timedelta

from django.utils import timezone

from apps.assistant.models import AssistantSettings, Proposal, ProposalItem
from apps.assistant.tools import TOOLS

from .test_api import BASE, ApiCase

LINE = {"part_name": "前脚管", "spray_color": "黑色", "quantity": 200, "needed": 240, "factory": "示例明亮喷塑厂"}
AFTER = {"product": "铝合金躺椅", "lines": [LINE], "craft": "示例喷塑", "planned_dispatch_date": "2026-12-27", "expected_return_date": "2026-12-31", "left_out": []}


class OldSprayCardTests(ApiCase):
    def card(self, status):
        now = timezone.now()
        turn = self.ask("HT90008 前脚管发喷塑")
        self.turn = turn
        card = Proposal.objects.create(employee=self.manager, turn=turn, action="tube-create", status=status, prepared_at=now, expires_at=now - timedelta(minutes=1))
        ProposalItem.objects.create(proposal=card, number=1, title="HT90008", parameters={"lines": []}, prices=[{"id": "x", "unit_price": "7.77", "price_unit": "PIECE"}], after=AFTER, status=status)
        return card

    def test_still_there_but_nothing_to_press(self):
        AssistantSettings.objects.update(enabled_actions=["tube-create"])  # 正式站现在开着它
        self.assertNotIn("create_tube_order", TOOLS)
        card = self.card("PRICING")
        shown = self.boss.get(BASE + "poll/", {"turn": self.turn.pk}).data["data"]["proposals"][0]
        self.assertEqual((shown["label"], shown["state"], shown["decides"]), ("建喷塑外发单", "EXPIRED", False))
        self.assertIn("前脚管 黑色：200 支（订单要 240 支）", [row["after"] for row in shown["items"][0]["changes"]])
        self.assertNotIn("7.77", str(shown["items"]))
        again = self.boss.post(f"{BASE}proposals/{card.pk}/refresh/", format="json")
        self.assertEqual(again.status_code, 400)
        self.assertIn("委外加工", str(again.data))
        self.assertEqual(self.boss.post(f"{BASE}proposals/{card.pk}/confirm/", {}, format="json").status_code, 409)
        self.assertEqual(self.boss.get(BASE + "settings/").status_code, 200)

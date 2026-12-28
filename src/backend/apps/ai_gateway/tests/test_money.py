"""花费按人民币看：换算、DeepSeek 的高峰和半价、余额。"""
from datetime import datetime
from decimal import Decimal
from unittest.mock import patch
from zoneinfo import ZoneInfo

from cryptography.fernet import Fernet
from django.test import SimpleTestCase, TestCase, override_settings

from apps.ai_gateway import services as ai
from apps.ai_gateway.api.common import model_options
from apps.ai_gateway.models import AIModule, LLMProvider
from apps.ai_gateway.money import deepseek_is_peak, dollars, yuan

from .test_deepseek import OPEN, Wire
from .test_openai import http_error


def china(*parts):
    return datetime(*parts, tzinfo=ZoneInfo("Asia/Shanghai"))


class MoneyTests(SimpleTestCase):
    def test_what_he_types_comes_back_the_same(self):
        for typed in ("0", "0.01", "13.42", "15", "2013", "999999.99"):
            self.assertEqual(round(yuan(dollars(typed)), 2), Decimal(typed))
        self.assertIsNone(yuan(None))

    def test_peak_hours(self):
        """官方：周一到周五 9 到 12 点、14 到 18 点，法定节假日除外；调休上班的周末不算高峰。"""
        for when, peak in ((china(2026, 12, 28, 9), True), (china(2026, 12, 28, 8, 59), False), (china(2026, 12, 28, 11, 59), True), (china(2026, 12, 28, 12), False),
                           (china(2026, 12, 28, 14), True), (china(2026, 12, 28, 18), False), (china(2026, 12, 27, 10), False), (china(2027, 1, 1, 10), False),
                           (china(2027, 2, 12, 10), False), (china(2027, 2, 14, 10), False), (china(2027, 2, 15, 10), True)):
            with self.subTest(str(when)):
                self.assertIs(deepseek_is_peak(when), peak)
        self.assertTrue(deepseek_is_peak(china(2026, 12, 28, 10).astimezone(ZoneInfo("America/Chicago"))))  # 服务器在哪个时区都按北京时间

    def test_prices_shown_are_yuan(self):
        flash, pro = model_options(ai.DEEPSEEK_MODELS)
        self.assertEqual((flash["input_price_cny"], flash["cached_price_cny"], flash["output_price_cny"]), (2, Decimal("0.04"), 8))
        self.assertEqual((pro["input_price_cny"], pro["cached_price_cny"], pro["output_price_cny"]), (9, Decimal("0.30"), 27))
        sol = next(row for row in model_options() if row["id"] == "gpt-6.2-sol")
        self.assertEqual((sol["input_price_per_m"], sol["input_price_cny"], sol["output_price_cny"]), (2, Decimal("13.42"), Decimal("67.10")))


@override_settings(OUTREACH_MAILBOX_FERNET_KEYS=[Fernet.generate_key().decode()])
class DeepSeekCostTests(TestCase):
    def cost(self, peak):
        with patch("apps.ai_gateway.services.deepseek_is_peak", return_value=peak):
            config = ai.chat_config(model="deepseek-flash")
        return yuan(ai.estimate_cost(config, 1_000_000, 500_000, 400_000))

    def test_cost_is_what_deepseek_charges(self):
        # 0.6M × 2 + 0.4M × 0.04 + 0.5M × 8 = 5.216 元
        self.assertEqual(round(self.cost(True), 6), Decimal("5.216"))
        self.assertEqual(round(self.cost(False), 6), Decimal("2.608"))

    def test_balance(self):
        deep = ai.create_key(name="甲", api_key="sk-" + "a" * 30, module=AIModule.ASSISTANT, provider=LLMProvider.DEEPSEEK)
        other = ai.create_key(name="乙", api_key="sk-" + "b" * 30, module=AIModule.ASSISTANT)
        wire = Wire({"balance_infos": [{"currency": "CNY", "total_balance": "366.02"}]})
        with patch(OPEN, wire):
            self.assertEqual((ai.key_balance(deep), ai.key_balance(other)), ("¥366.02", ""))
        self.assertEqual(len(wire.requests), 1)  # OpenAI 的查不到，不去问
        with patch(OPEN, Wire(http_error(500))):
            self.assertEqual(ai.key_balance(deep), "")

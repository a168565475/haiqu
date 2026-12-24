from django.test import SimpleTestCase

from apps.assistant.redactor import Redactor

CUSTOMERS = [
    ("a", ("北岸花园", "宁波北岸花园用品有限公司", "Northshore Garden Co., Ltd.")),
    ("b", ("Patio", "Patio Living GmbH")),
    ("c", ("大", "大黑有限公司", "AB")),
]


class RedactorTests(SimpleTestCase):
    def setUp(self):
        self.redactor = Redactor(CUSTOMERS)

    def test_every_spelling_of_a_customer_gets_the_same_code(self):
        for text in ("北岸花园", "宁波北岸花园用品有限公司", "宁波北岸花园用品", "Northshore Garden Co., Ltd.",
                     "NORTHSHORE GARDEN", "northshore garden"):
            with self.subTest(text=text):
                self.assertEqual(self.redactor.mask(f"查一下{text}的单"), "查一下客户#1的单")
        self.assertEqual(self.redactor.unmask("客户#1 有 2 张单"), "北岸花园 有 2 张单")

    def test_longest_name_wins_and_ascii_needs_word_boundary(self):
        self.assertEqual(self.redactor.mask("Patio Living GmbH / patio / Patios / 客户Patio的单"),
                         "客户#1 / 客户#1 / Patios / 客户客户#1的单")

    def test_names_glued_to_numbers_and_letters_are_caught(self):
        for text in ("NORTHSHORE GARDEN2601", "PONorthshore Garden-01", "Patio2601", "PO-Patio-01", "北岸花园2人沙发"):
            with self.subTest(text=text):
                self.assertIn("客户#1", Redactor(CUSTOMERS).mask(text))

    def test_very_short_names(self):
        self.assertEqual(self.redactor.mask("大黑管 AB12 CAB M6*20"), "大黑管 AB12 CAB M6*20")
        self.assertEqual(self.redactor.mask("AB 的单，大黑有限公司的单"), "客户#1 的单，客户#1的单")
        # 写在客户字段里的，一个字、纯数字也要换
        short = Redactor([("x", ("蓝",)), ("y", ("1688",)), ("z", ("3M",))])
        self.assertEqual(short.mask({"rows": [{"customer": "蓝"}, {"customer": "1688", "quantity": "1688"}, {"customer": "3m"}, {"customer": "没登记的"}]}),
                         {"rows": [{"customer": "客户#1"}, {"customer": "客户#2", "quantity": "1688"}, {"customer": "客户#3"}, {"customer": "没登记的"}]})

    def test_phone_spellings(self):
        for text in ("138 0013 8000", "138-0013-8000", "0755-88886666", "021 62345678"):
            with self.subTest(text=text):
                self.assertEqual(self.redactor.mask(f"电话{text}，"), "电话[电话]，")

    def test_contacts_are_hidden_but_business_numbers_stay(self):
        self.assertEqual(self.redactor.mask("找 a.b@mail.example.com 或 13800138000，+49 30 1234567，330206199001011234"),
                         "找 [邮箱] 或 [电话]，[电话]，[证件号]")
        kept = "HT26001-2 TASK-2026-0001 2026-12-24 14:32 数量 1,320 / 13800.5 0b6b0c1e-1380-4138-8000-13800138000a"
        self.assertEqual(self.redactor.mask(kept), kept)

    def test_nested_values_and_unknown_codes(self):
        masked = self.redactor.mask({"rows": [{"customer": "Patio", "quantity": 5, "due": None}]})
        self.assertEqual(masked, {"rows": [{"customer": "客户#1", "quantity": 5, "due": None}]})
        self.assertEqual(self.redactor.unmask({"keyword": "客户# 1", "x": "客户#9"}), {"keyword": "Patio", "x": "客户#9"})

    def test_codes_survive_a_new_session(self):
        self.redactor.mask("Patio")
        again = Redactor(CUSTOMERS, self.redactor.codes)
        self.assertEqual(again.mask("北岸花园 和 Patio"), "客户#2 和 客户#1")

    def test_large_customer_list_stays_fast(self):
        import time
        many = Redactor([(str(i), (f"客户公司{i:05d}", f"Buyer {i:05d} Trading Ltd")) for i in range(8000)])
        text = "生产任务 HT26001 圆管 320 支，Buyer 04321 Trading 催货。" * 3000
        started = time.monotonic()
        self.assertIn("客户#1", many.mask(text))
        self.assertLess(time.monotonic() - started, 3)

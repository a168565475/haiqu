import json
import tempfile
from io import StringIO

from django.core.management import call_command

from apps.business_purchasing.models import BizOrder

from .support import FOLLOWER, ROOT, BusinessPurchasingCase


class ContractImportTests(BusinessPurchasingCase):
    def setUp(self):
        super().setUp()
        self.base()
        self.boss = self.person("主管", FOLLOWER)
        self.sales = self.person("业务甲 Amy")

    def row(self, **changes):
        return {
            "file": "旧1.xls", "order_no": "OLD1", "signed_on": "2026-03-01", "buyer": "甲公司", "supplier": "一号工厂有限公司", "salesperson": "业务甲",
            "taxed": True, "payment_term": "D20_MONTHLY", "payment_text": "", "delivery_kind": "BATCHES", "delivery_on": None, "delivery_text": "",
            "batches": [{"delivery_on": "2026-05-01", "index": 0}, {"delivery_on": "2026-04-01", "index": 2}], "packing": "五层纸箱",
            "products": [{"name": "旧椅子", "note": "", "specs": [{"label": "布料", "value": "600D"}], "lines": [
                {"color": "灰", "quantity": 30, "unit_price": "10.5000", "cartons": 3, "batches": [10, 0, 20]}]}], "problems": [], **changes}

    def run_import(self, rows, execute=True):
        out = StringIO()
        with tempfile.NamedTemporaryFile("w", suffix=".json") as file:
            json.dump(rows, file)
            file.flush()
            call_command("import_biz_contracts", file=file.name, execute=execute, stdout=out)
        return out.getvalue()

    def test_preview_writes_nothing_and_running_twice_adds_nothing(self):
        self.assertIn("能导 1 份", self.run_import([self.row()], execute=False))
        self.assertFalse(BizOrder.objects.exists())
        self.run_import([self.row()])
        self.assertIn("以前导过", self.run_import([self.row()]))
        self.assertEqual(BizOrder.objects.count(), 1)

    def test_problem_rows_are_listed_not_guessed(self):
        self.create_order(self.boss, order_no="OLD2")
        text = self.run_import([self.row(file="a", supplier="没有的工厂"), self.row(file="b", problems=["总额对不上"]), self.row(file="c", order_no="OLD2"),
                                self.row(file="d", salesperson="谁")])
        for word in ("没有这家供应商", "总额对不上", "已经有这张订单", "业务员对不上、会空着：谁", "能导 1 份"):
            self.assertIn(word, text)

    def test_imported_order_is_history(self):
        self.run_import([self.row()])
        order = BizOrder.objects.get()
        detail = self.order(self.boss, order.pk)
        self.assertEqual((detail["status"], detail["row"]["historic"], detail["row"]["owing"], detail["row"]["amount"], detail["deposit_amount"]),
                         ("COMPLETED", True, "0.00", "315.00", "63.00"))
        self.assertEqual((order.salesperson, str(order.delivery_on), order.created_at.date().isoformat()), (self.sales.employee, "2026-04-01", "2026-03-01"))
        for query in ("payment=OWING", "invoice=MISSING", "original=MISSING"):
            self.assertEqual(self.boss.get(f"{ROOT}orders/?{query}").data["data"], [], query)
        self.assertEqual(self.boss.get(f"{ROOT}orders/workbench/").data["data"]["originals"]["count"], 0)
        prices = self.boss.get(f"{ROOT}orders/last-prices/?product_name=旧椅子").data["data"]["others"]
        self.assertEqual(prices[0]["order_no"], "OLD1")

    def test_copying_it_uses_todays_clauses(self):
        self.run_import([self.row()])
        copy = self.boss.get(f"{ROOT}orders/{BizOrder.objects.get().pk}/copy/").data["data"]
        self.assertEqual([row["body"] for row in copy["clauses"]], [row["body"] for row in self.template.content["clauses"]])
        self.assertEqual((copy["products"][0]["name"], copy["order_no"], copy["batches"]), ("旧椅子", "", []))

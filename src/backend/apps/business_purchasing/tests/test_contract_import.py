import json
import tempfile
from datetime import timedelta
from io import StringIO

from django.core.management import call_command
from django.utils import timezone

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
        self.assertEqual(self.boss.get(f"{ROOT}orders/workbench/").data["data"]["orders"], [])
        prices = self.boss.get(f"{ROOT}orders/last-prices/?product_name=旧椅子").data["data"]["others"]
        self.assertEqual(prices[0]["order_no"], "OLD1")

    def test_copying_it_uses_todays_clauses(self):
        self.run_import([self.row()])
        copy = self.boss.get(f"{ROOT}orders/{BizOrder.objects.get().pk}/copy/").data["data"]
        self.assertEqual([row["body"] for row in copy["clauses"]], [row["body"] for row in self.template.content["clauses"]])
        self.assertEqual((copy["products"][0]["name"], copy["order_no"], copy["batches"]), ("旧椅子", "", []))

    def one(self, **changes):
        """一批交货的旧合同。"""
        lines = self.row()["products"]
        products = [{**lines[0], "lines": [{**lines[0]["lines"][0], "batches": []}]}]
        return self.row(**{"delivery_kind": "DATE", "batches": [], "products": products, **changes})

    def test_status_follows_the_delivery_date(self):
        today = timezone.localdate()
        signed = str(today - timedelta(days=30))
        rows = {
            "没到": self.one(signed_on=signed, delivery_on=str(today + timedelta(days=5))),
            "今天": self.one(signed_on=signed, delivery_on=str(today)),
            "过了": self.one(signed_on=signed, delivery_on=str(today - timedelta(days=1))),
            "写了几月": self.one(signed_on=signed, delivery_kind="TEXT", delivery_text=f"{today.year + 1}年12月中旬发货"),
            "写了几天": self.one(signed_on=signed, delivery_kind="TEXT", delivery_text="收到定金，15天内交货"),
            "看不出": self.one(signed_on=signed, delivery_kind="TEXT", delivery_text="如上要求"),
        }
        self.run_import([{**row, "file": name, "order_no": name} for name, row in rows.items()])
        self.assertEqual(dict(BizOrder.objects.values_list("order_no", "status")), {
            "没到": "ACTIVE", "今天": "ACTIVE", "过了": "COMPLETED", "写了几月": "ACTIVE", "写了几天": "COMPLETED", "看不出": "ACTIVE"})
        rows = self.boss.get(f"{ROOT}orders/?stage=RUNNING").data["data"]
        self.assertEqual({row["order_no"] for row in rows}, {"没到", "今天", "写了几月", "看不出"})
        self.assertEqual({row["stage_label"] for row in rows}, {"进行中"})

    def test_a_year_typed_wrong_is_put_right_but_not_guessed_far(self):
        self.run_import([self.one(file="a", order_no="A", signed_on="2026-11-11", delivery_on="2026-01-05"),
                         self.one(file="b", order_no="B", signed_on="2026-10-14", delivery_on="2025-08-31")])
        near, far = BizOrder.objects.get(order_no="A"), BizOrder.objects.get(order_no="B")
        self.assertEqual((str(near.delivery_on), str(far.delivery_on), far.internal_note), ("2027-01-05", "2025-08-31", ""))
        self.assertIn("年份改成了 2027", near.internal_note)

    def test_settling_the_ones_already_in(self):
        today = timezone.localdate()
        self.run_import([self.one(file=name, order_no=name, signed_on=str(today), delivery_on=str(today + timedelta(days=9))) for name in ("A", "B")])
        BizOrder.objects.update(status="COMPLETED")
        self.post(self.boss, f"orders/{BizOrder.objects.get(order_no='B').pk}/records/shipment/", {"shipped_on": str(today), "quantity": 30})
        out = StringIO()
        call_command("settle_old_contracts", stdout=out)
        self.assertIn("进行中 1 张", out.getvalue())
        self.assertEqual(BizOrder.objects.filter(status="ACTIVE").count(), 0)
        call_command("settle_old_contracts", execute=True, stdout=out)
        self.assertEqual(dict(BizOrder.objects.values_list("order_no", "status")), {"A": "ACTIVE", "B": "COMPLETED"})

    def test_old_contracts_take_signed_pictures_and_invoices_without_review(self):
        self.run_import([self.row()])
        pk = BizOrder.objects.get().pk
        self.assertIn("submit_review", self.order(self.boss, pk)["allowed_actions"])
        picture = self.upload(self.boss).data["data"]["id"]
        etag = self.boss.get(f"{ROOT}orders/{pk}/")["ETag"]
        done = self.post(self.boss, f"orders/{pk}/signed-contract/", {"file_ids": [picture]}, etag=etag)
        self.assertEqual((done.status_code, len(done.data["data"]["review"]["files"]), done.data["data"]["review"]["status"]), (200, 1, ""))
        emptied = self.post(self.boss, f"orders/{pk}/signed-contract/", {"file_ids": []}, etag=done["ETag"])
        self.assertEqual(emptied.data["data"]["review"]["files"], [])
        self.assertEqual(self.post(self.boss, f"orders/{pk}/records/invoice/", {"received_on": "2026-06-01", "amount": "315"}).status_code, 200)
        self.assertEqual(self.post(self.boss, f"orders/{pk}/records/adjustment/", {"happened_on": "2026-06-01", "amount": "-1", "reason": "扣"}).status_code, 409)

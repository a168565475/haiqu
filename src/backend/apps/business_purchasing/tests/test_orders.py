from decimal import Decimal

from django.test import SimpleTestCase

from apps.business_purchasing.models import BizOrder, BizSupplier, BuyerCompany
from apps.business_purchasing.order_checks import contract_problems
from apps.business_purchasing.orders import loaded
from apps.business_purchasing.payment_terms import payment_label
from apps.business_purchasing.pricing import line_amount
from apps.business_purchasing.settings_services import save_template

from .support import ALL_ORDER, FOLLOWER, OWN_ORDER, ROOT, SALES_ORDER, BusinessPurchasingCase, template_content


class PricingTests(SimpleTestCase):
    def test_line_amount(self):
        self.assertEqual(line_amount(3, Decimal("0.3333")), Decimal("1.00"))
        self.assertEqual(line_amount(None, None), Decimal("0.00"))

    def test_payment_label_shows_the_real_deposit(self):
        total = Decimal("49900")
        for term, deposit, label in (
            ("D30_ON_DELIVERY", "14970", "30% 定金 + 70% 尾款现结"),
            ("D20_ON_DELIVERY", "24950", "50% 定金 + 50% 尾款现结"),
            ("D20_MONTHLY", "10000", "定金 10,000.00 + 尾款月结"),
            ("D20_MONTHLY", "0", "全款月结"),
            ("FULL_ON_DELIVERY", None, "全款现结"),
            ("OTHER", "500", "其他"),
            ("", None, ""),
        ):
            self.assertEqual(payment_label(term, deposit=deposit, total=total), label)
        self.assertEqual(payment_label("D20_MONTHLY", deposit="100", total=Decimal(0)), "定金 100.00 + 尾款月结")


class OrderTests(BusinessPurchasingCase):
    def setUp(self):
        super().setUp()
        self.base()
        self.sales = self.person("业务甲", OWN_ORDER)

    def problems(self, response):
        order = loaded(BizOrder.objects).get(pk=response.data["data"]["id"])
        return " ".join(row["message"] for row in contract_problems(order))

    def test_round_trip(self):
        data = self.create_order(self.sales, order_no=" t26001 ").data["data"]
        self.assertEqual(data["order_no"], "T26001")
        self.assertEqual([[line["amount"] for line in product["lines"]] for product in data["products"]], [["2000.00", "3000.00"], ["1.00"]])
        self.assertEqual(data["totals"], {"quantity": 503, "cartons": "125.00", "amount": "5001.00"})
        self.assertEqual(data["deposit_amount"], "1000.20")
        self.assertEqual(data["status"], "DRAFT")
        self.assertEqual(data["changed_clauses"], [])

    def test_sample_line_does_not_count(self):
        products = self.order_data(self.sales)["products"]
        products[0]["lines"].append({"key": "s", "color": "产前样", "quantity": 1, "unit_price": "9", "is_sample": True})
        totals = self.create_order(self.sales, products=products).data["data"]["totals"]
        self.assertEqual((totals["quantity"], totals["amount"]), (503, "5001.00"))

    def test_client_amounts_are_ignored(self):
        products = self.order_data(self.sales)["products"]
        products[0]["lines"][0]["amount"] = "1"
        self.assertEqual(self.create_order(self.sales, products=products, totals={"amount": "1"}).data["data"]["totals"]["amount"], "5001.00")

    def test_rows_keep_their_ids_and_batches_follow(self):
        first = self.create_order(self.sales, delivery_kind="BATCHES", batches=[
            {"delivery_on": "2027-02-01", "quantities": {"a": 100, "b": 300, "c": 3}}, {"delivery_on": "2027-01-20", "quantities": {"a": 100}}])
        data = first.data["data"]
        self.assertEqual(data["delivery_on"].isoformat(), "2027-01-20")
        self.assertEqual(self.problems(first), "")
        products = [{**product, "image_ids": [], "lines": [{**line, "color_image_id": None} for line in product["lines"]]} for product in data["products"]]
        kept = [line["id"] for line in products[0]["lines"]]
        products[0]["lines"][0]["color"] = "浅灰"
        second = self.save(self.sales, first, products=products)
        self.assertEqual(second.status_code, 200, second.data)
        self.assertEqual([line["id"] for line in second.data["data"]["products"][0]["lines"]], kept)
        gone = products[0]["lines"].pop(0)["key"]
        batches = [{**batch, "quantities": {key: value for key, value in batch["quantities"].items() if key != gone}} for batch in data["batches"]]
        third = self.save(self.sales, second, products=products, batches=batches)
        self.assertEqual(third.status_code, 200, third.data)
        self.assertEqual([len(batch["quantities"]) for batch in third.data["data"]["batches"]], [2, 0])

    def test_rows_of_another_order_are_rejected(self):
        other = self.create_order(self.sales).data["data"]
        products = [{**product, "image_ids": [], "lines": []} for product in other["products"]]
        self.assertEqual(self.post(self.sales, "orders/", self.order_data(self.sales, products=products)).status_code, 400)

    def test_barely_started_draft_can_be_saved(self):
        response = self.post(self.sales, "orders/", {"order_no": "T1"})
        self.assertEqual(response.status_code, 201, response.data)
        for word in ("购货单位", "供应商", "业务", "付款方式", "还没有产品", "交期"):
            self.assertIn(word, self.problems(response))

    def test_checks_before_contract(self):
        def found(**changes):
            return self.problems(self.create_order(self.sales, **changes))
        self.assertEqual(found(), "")
        self.assertIn("比签约日期还早", found(delivery_on="2025-12-31"))
        self.assertIn("其他", found(payment_term="OTHER"))
        self.assertIn("几天", found(delivery_kind="AFTER_READY"))
        self.assertIn("预计日期", found(delivery_kind="TEXT", delivery_text="3月左右", delivery_on=None))
        self.assertIn("对不上", found(delivery_kind="BATCHES", batches=[{"delivery_on": "2027-01-20", "quantities": {"a": 1}}]))
        self.assertIn("定金比总金额还多", found(deposit_overridden=True, deposit_amount="6000"))
        self.assertIn("单价", found(products=[{"name": "椅", "lines": [{"key": "a", "quantity": 1}]}]))
        self.assertIn("数量", found(products=[{"name": "椅", "lines": [{"key": "a", "unit_price": "1"}]}]))
        response = self.create_order(self.sales)
        BizSupplier.objects.update(is_disabled=True)
        BuyerCompany.objects.update(is_disabled=True)
        self.assertEqual(self.problems(response).count("停用"), 2)

    def test_delivery_after_conditions(self):
        response = self.create_order(self.sales, delivery_kind="AFTER_READY", delivery_days=45, delivery_on=None)
        self.assertIsNone(response.data["data"]["delivery_on"])
        self.assertIn("45天内", response.data["data"]["delivery_label"])
        self.assertEqual(self.problems(response), "")
        ready = self.save(self.sales, response, delivery_ready_on="2026-12-10")
        self.assertEqual(ready.data["data"]["delivery_on"].isoformat(), "2027-01-24")

    def test_deposit_override_sticks(self):
        response = self.create_order(self.sales, deposit_overridden=True, deposit_amount="2000")
        self.assertEqual(response.data["data"]["deposit_amount"], "2000.00")
        self.assertEqual(self.save(self.sales, response, deposit_overridden=False).data["data"]["deposit_amount"], "1000.20")

    def test_changed_clause_is_visible(self):
        clauses = [dict(row) for row in self.template.content["clauses"]]
        clauses[3]["body"] = "另外约定。"
        self.assertEqual(self.create_order(self.sales, clauses=clauses).data["data"]["changed_clauses"], ["品质要求"])
        self.assertEqual(self.create_order(self.sales, clauses=clauses[:3]).data["data"]["changed_clauses"], ["品质要求"])

    def test_two_people_editing(self):
        response = self.create_order(self.sales)
        self.assertEqual(self.save(self.sales, response, internal_note="一").status_code, 200)
        self.assertEqual(self.save(self.sales, response, internal_note="二").status_code, 412)

    def test_blank_order_is_not_saved(self):
        for blank in ({}, {"order_no": "  ", "salesperson": str(self.sales.employee.pk), "products": [{"name": " "}]}):
            self.assertEqual(self.post(self.sales, "orders/", blank).status_code, 400)
        self.assertFalse(BizOrder.objects.exists())
        self.assertEqual(self.post(self.sales, "orders/", {"products": [{"name": "折叠椅"}]}).status_code, 201)

    def test_double_click_creates_one(self):
        key, data = "11111111-1111-4111-8111-111111111111", self.order_data(self.sales)
        ids = {self.post(self.sales, "orders/", data, key=key).data["data"]["id"] for _ in range(2)}
        self.assertEqual((len(ids), BizOrder.objects.count()), (1, 1))
        self.assertEqual(self.post(self.sales, "orders/", {**data, "order_no": "X"}, key=key).status_code, 409)

    def test_status_changes(self):
        response, boss = self.create_order(self.sales), self.person("跟单", FOLLOWER)
        path = f"orders/{response.data['data']['id']}/"
        self.assertEqual(self.post(self.sales, f"{path}cancel/", {"reason": "x"}, etag=response["ETag"]).status_code, 409)
        active = self.post(self.sales, f"{path}contracts/", etag=response["ETag"])
        self.assertEqual(active.data["data"]["status"], "ACTIVE")
        self.assertEqual(self.save(self.sales, active, supplier=None).status_code, 400)
        self.assertEqual(active.data["data"]["allowed_actions"], ["edit", "generate", "complete", "cancel", "delete", "choose_supplier", "submit_review", "record", "download"])
        self.assertEqual(self.post(self.person("业务丙", SALES_ORDER), f"{path}complete/", etag=active["ETag"]).status_code, 403)
        done = self.post(boss, f"{path}complete/", etag=active["ETag"])
        self.assertEqual(self.save(self.sales, done).status_code, 409)
        self.assertEqual(self.post(boss, f"{path}reopen/", etag=done["ETag"]).status_code, 400)
        again = self.post(boss, f"{path}reopen/", {"reason": "点错了"}, etag=done["ETag"])
        self.assertEqual(self.post(self.sales, f"{path}cancel/", etag=again["ETag"]).status_code, 400)
        cancelled = self.post(self.sales, f"{path}cancel/", {"reason": "客户取消"}, etag=again["ETag"])
        self.assertEqual((cancelled.data["data"]["status"], cancelled.data["data"]["allowed_actions"]), ("CANCELLED", ["delete", "download"]))

    def test_switching_from_other_to_a_percentage(self):
        for amount in (None, "9"):
            response = self.create_order(self.sales, payment_term="OTHER", payment_text="另议", deposit_amount=amount)
            self.assertFalse(response.data["data"]["deposit_overridden"])
            changed = self.save(self.sales, response, payment_term="D30_MONTHLY")
            self.assertEqual(changed.data["data"]["deposit_amount"], "1500.30")
        zero = self.save(self.sales, changed, deposit_overridden=True, deposit_amount="0")
        self.assertIn("定金却是 0", self.problems(zero))

    def test_handing_over_keeps_other_peoples_pictures(self):
        follower = self.person("跟单", ALL_ORDER)
        image = self.upload(follower).data["data"]["id"]
        products = self.order_data(follower)["products"]
        products[0]["image_ids"] = [image]
        self.create_order(follower, products=products, salesperson=str(self.sales.employee.pk))
        order = self.sales.get(f"{ROOT}orders/{BizOrder.objects.get().pk}/")
        other = self.person("业务乙", OWN_ORDER)
        body = self.save(self.sales, order, salesperson=str(other.employee.pk))
        self.assertEqual(body.status_code, 200, body.data)

    def test_blank_clause_can_be_saved_and_is_not_printed(self):
        clauses = [{**row, "body": ""} for row in self.template.content["clauses"]]
        found = self.problems(self.create_order(self.sales, clauses=clauses))
        self.assertIn("交货期限", found)
        self.assertNotIn("品质要求", found)

    def test_order_keeps_its_own_clause_version(self):
        order = self.create_order(self.sales)
        clauses = template_content()["clauses"]
        save_template(template_content(clauses=[*clauses[:3], {**clauses[3], "body": "新的写法。"}]), None)
        data = self.sales.get(f"{ROOT}orders/{order.data['data']['id']}/").data["data"]
        self.assertTrue(data["template_outdated"])
        self.assertEqual((data["template"]["clauses"][3]["body"], data["changed_clauses"]), ("按样品验收。", []))

    def test_delete_draft(self):
        response = self.create_order(self.sales)
        self.assertEqual(self.post(self.sales, f"orders/{response.data['data']['id']}/", etag=response["ETag"], method="delete").status_code, 204)
        self.assertFalse(BizOrder.objects.exists())

    def test_list_groups_same_order_number(self):
        for number in ("A1", "B1", "A1"):
            self.create_order(self.sales, order_no=number)
        rows = self.sales.get(f"{ROOT}orders/", {"q": "折叠椅"}).data["data"]
        self.assertEqual([row["order_no"] for row in rows], ["A1", "A1", "B1"])
        self.assertEqual((rows[0]["product_name"], rows[0]["unit_price"], rows[0]["supplier_name"]), ("折叠椅 等 2 个", "多个", "一号"))
        self.assertEqual(self.sales.get(f"{ROOT}orders/", {"status": "ACTIVE"}).data["meta"]["total"], 0)

    def test_duplicate_is_only_a_hint(self):
        self.create_order(self.sales)
        self.assertEqual(self.create_order(self.sales).data["data"]["duplicate_count"], 1)


class CopyAndPriceTests(BusinessPurchasingCase):
    def setUp(self):
        super().setUp()
        self.base()
        self.sales, self.other = self.person("业务甲", OWN_ORDER), self.person("业务乙", OWN_ORDER)

    def test_copy_leaves_out_what_differs_each_time(self):
        image = self.upload(self.sales).data["data"]["id"]
        products = self.order_data(self.sales)["products"]
        products[0] |= {"image_ids": [image], "internal_note": "上次谈的"}
        source = self.create_order(self.sales, products=products, deposit_overridden=True, deposit_amount="9",
                                   attachments=[{"file_id": image, "use": "APPENDIX"}]).data["data"]
        copy = self.sales.get(f"{ROOT}orders/{source['id']}/copy/").data["data"]
        for name, empty in (("order_no", ""), ("signed_on", None), ("delivery_on", None), ("batches", []), ("attachments", []), ("deposit_overridden", False)):
            self.assertEqual(copy[name], empty, name)
        self.assertEqual(copy["products"][0]["images"][0]["id"], image)
        self.assertEqual((copy["products"][0]["lines"][0]["unit_price"], copy["products"][0]["lines"][0]["id"]), ("10.0000", None))
        self.assertEqual((copy["supplier"], copy["payment_term"], copy["clauses"]), (source["supplier"], source["payment_term"], source["clauses"]))
        self.assertEqual(BizOrder.objects.count(), 1)

    def test_colleague_with_access_can_reuse_images(self):
        image = self.upload(self.sales).data["data"]["id"]
        products = self.order_data(self.sales)["products"]
        products[0]["image_ids"] = [image]
        self.create_order(self.sales, products=products)
        self.assertEqual(self.post(self.other, "orders/", self.order_data(self.other, products=products)).status_code, 400)
        follower = self.person("跟单", ALL_ORDER)
        self.assertEqual(self.post(follower, "orders/", self.order_data(follower, products=products)).status_code, 201)

    def test_last_price_hides_other_peoples_order_numbers(self):
        response = self.create_order(self.sales)
        query = {"product_name": " 折叠椅 ", "supplier": str(self.supplier.pk)}
        self.assertEqual(self.sales.get(f"{ROOT}orders/last-prices/", query).data["data"]["same_supplier"], [])
        self.post(self.sales, f"orders/{response.data['data']['id']}/contracts/", etag=response["ETag"])
        mine = self.sales.get(f"{ROOT}orders/last-prices/", query).data["data"]["same_supplier"][0]
        theirs = self.other.get(f"{ROOT}orders/last-prices/", query).data["data"]["same_supplier"][0]
        self.assertEqual((mine["unit_price"], mine["order_no"]), ("10.0000", "T26001"))
        self.assertEqual((theirs["unit_price"], theirs["order_no"]), ("10.0000", None))
        elsewhere = BizSupplier.objects.create(full_name="二号工厂")
        found = self.sales.get(f"{ROOT}orders/last-prices/", {**query, "supplier": str(elsewhere.pk)}).data["data"]
        self.assertEqual((len(found["same_supplier"]), found["others"][0]["supplier_name"]), (0, "一号"))

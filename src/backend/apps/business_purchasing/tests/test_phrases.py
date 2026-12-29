from apps.business_purchasing.models import BizPhrase

from .support import ALL_ORDER, ROOT, BusinessPurchasingCase, template_content


class PhraseTests(BusinessPurchasingCase):
    def setUp(self):
        super().setUp()
        self.base()
        self.sales = self.person("业务甲", ALL_ORDER)
        self.manager = self.person("主管", {"manage_bizsettings": "MODULE"})

    def used(self, **where):
        return dict(BizPhrase.objects.filter(**where).values_list("text", "used_count"))

    def test_what_is_typed_in_an_order_can_be_picked_next_time(self):
        clauses = [*template_content()["clauses"], {"key": "packing", "title": "包装", "body": "{包装}", "fill": "全盖纸箱"}]
        first = self.create_order(self.sales, clauses=clauses)
        self.assertEqual(self.used(kind="PRODUCT"), {"折叠椅": 1, "折叠桌": 1})
        self.assertEqual(self.used(kind="SPEC", label="布料"), {"600D": 1})
        self.assertEqual(self.used(kind="PACKING"), {"全盖纸箱": 1})
        again = self.save(self.sales, first)
        self.assertEqual(self.used(kind="PRODUCT")["折叠椅"], 1)
        clauses[-1]["fill"] = "五层纸箱"
        self.save(self.sales, again, clauses=clauses)
        self.assertEqual(self.used(kind="PACKING"), {"全盖纸箱": 1, "五层纸箱": 1})
        self.create_order(self.sales, order_no="T2", clauses=clauses)
        texts = [row["text"] for row in self.sales.get(f"{ROOT}options/").data["data"]["phrases"] if row["kind"] == "PACKING"]
        self.assertEqual(texts, ["五层纸箱", "全盖纸箱"])

    def test_marks_are_dropped_and_long_text_is_not_kept(self):
        products = self.order_data(self.sales)["products"]
        products[0]["specs"] = [{"label": "布料", "value": "[[红:900D]]加厚"}, {"label": "", "value": "没写是哪一项"}]
        products[0]["note"] = "长" * 501
        self.assertEqual(self.create_order(self.sales, products=products).status_code, 201)
        self.assertEqual(self.used(kind="SPEC"), {"900D加厚": 1})
        self.assertEqual(self.used(kind="NOTE"), {})

    def test_deleted_phrase_stays_deleted_when_the_order_is_saved_again(self):
        first = self.create_order(self.sales)
        BizPhrase.objects.all().delete()
        self.save(self.sales, first, internal_note="改备注")
        self.assertEqual(BizPhrase.objects.count(), 0)

    def test_managers_keep_the_list(self):
        def add(**data):
            return self.post(self.manager, "phrases/", {"kind": "PACKING", "text": "五层纸箱", **data})

        first = add(is_default=True)
        self.assertEqual(first.status_code, 201, first.data)
        self.assertEqual(add().status_code, 400)
        self.assertEqual(add(kind="SPEC", text="600D").status_code, 400)
        self.assertEqual(add(kind="SPEC", text="600D", label="布料").status_code, 201)
        self.assertEqual(add(text="全盖纸箱", is_default=True).status_code, 201)
        self.assertEqual(list(BizPhrase.objects.filter(is_default=True).values_list("text", flat=True)), ["全盖纸箱"])
        path = f"phrases/{first.data['data']['id']}/"
        self.assertEqual(self.post(self.manager, path, {"kind": "PACKING", "text": "七层纸箱"}, method="put").data["data"]["text"], "七层纸箱")
        self.assertEqual(self.post(self.sales, path, method="delete").status_code, 403)
        self.assertEqual(self.post(self.manager, path, method="delete").status_code, 204)
        self.assertEqual(self.post(self.manager, path, method="delete").status_code, 404)
        self.assertEqual(self.sales.get(f"{ROOT}settings/").status_code, 403)

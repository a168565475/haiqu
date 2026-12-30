from apps.audit.models import AuditLog
from apps.business_purchasing.models import BizSupplier

from .support import ROOT, SUPPLIER, BusinessPurchasingCase

NUMBER = "6222000011112222"


class SupplierTests(BusinessPurchasingCase):
    def setUp(self):
        super().setUp()
        self.sales = self.person("业务甲", SUPPLIER)

    def create(self, client=None, **data):
        return self.post(client or self.sales, "suppliers/", {"full_name": "一号工厂", **data})

    def patch(self, client, response, **data):
        return self.post(client, f"suppliers/{response.data['data']['id']}/", data, etag=response["ETag"], method="patch")

    def test_first_account_entry_allowed_then_locked(self):
        first = self.patch(self.sales, self.create(), account_number=NUMBER)
        self.assertEqual(first.status_code, 200, first.data)
        self.assertEqual(first.data["data"]["account"]["number"], "****2222")
        self.assertNotIn(NUMBER, str(first.data))
        self.assertTrue(first.data["data"]["account"]["exists"])
        self.assertFalse([row for row in AuditLog.objects.all() if NUMBER in str(row.after_data) + str(row.before_data)])
        self.assertEqual(self.patch(self.sales, first, account_number="1").status_code, 403)
        self.assertEqual(self.patch(self.sales, first, account_holder="").status_code, 403)
        self.assertEqual(self.patch(self.sales, first, phone="1").status_code, 200)
        buyer = self.person("采购", {**SUPPLIER, "view_bizsupplieraccount": "MODULE"})
        current = buyer.get(f"{ROOT}suppliers/{first.data['data']['id']}/")
        self.assertEqual(current.data["data"]["account"]["number"], NUMBER)
        self.assertEqual(self.patch(buyer, current, account_number="99").data["data"]["account"]["number"], "99")

    def test_holder_and_bank_are_hidden_too(self):
        data = self.patch(self.sales, self.create(), account_holder="甲某", account_bank="某银行").data["data"]["account"]
        self.assertEqual(data, {"holder": "", "bank": "", "number": "", "masked": True, "exists": True})

    def test_same_full_name_rejected(self):
        self.assertEqual(self.create().status_code, 201)
        self.assertEqual(self.create(full_name="  一号工厂 ").status_code, 400)
        self.assertEqual(self.create(full_name="   ").status_code, 400)

    def test_ratings_must_be_1_to_5_or_empty(self):
        response = self.create(quality=5)
        self.assertEqual(self.patch(self.sales, response, quality=0).status_code, 400)
        self.assertEqual(self.patch(self.sales, response, quality=6).status_code, 400)
        self.assertIsNone(self.patch(self.sales, response, quality=None).data["data"]["quality"])

    def test_stale_page_cannot_overwrite(self):
        response = self.create()
        self.assertEqual(self.patch(self.sales, response, phone="1").status_code, 200)
        self.assertEqual(self.patch(self.sales, response, phone="2").status_code, 412)

    def test_double_click_creates_one(self):
        key = "11111111-1111-4111-8111-111111111111"
        for _ in range(2):
            self.assertEqual(self.post(self.sales, "suppliers/", {"full_name": "二号"}, key=key).status_code, 201)
        self.assertEqual(BizSupplier.objects.count(), 1)

    def test_search_by_short_name_and_strengths(self):
        self.create(short_name="一号", strengths="折叠椅")
        for q, count in (("一号", 1), ("折叠椅", 1), ("没有", 0)):
            self.assertEqual(self.sales.get(f"{ROOT}suppliers/", {"q": q}).data["meta"]["total"], count)


class FileTests(BusinessPurchasingCase):
    def setUp(self):
        super().setUp()
        self.sales, self.other = self.person("业务甲", SUPPLIER), self.person("业务乙", SUPPLIER)

    def test_photo_visibility_and_ownership(self):
        file = self.upload(self.sales).data["data"]
        self.assertEqual(self.other.get(file["url"]).status_code, 404)
        stolen = self.post(self.other, "suppliers/", {"full_name": "二号", "photo_ids": [file["id"]]})
        self.assertEqual(stolen.status_code, 400)
        mine = self.post(self.sales, "suppliers/", {"full_name": "一号", "photo_ids": [file["id"]]})
        self.assertEqual(mine.data["data"]["photos"][0]["id"], file["id"])
        self.assertEqual(self.other.get(file["url"]).status_code, 200)
        self.assertEqual(self.person("财务", {"view_bizorder": "ALL"}).get(file["url"]).status_code, 404)

    def test_fake_image_rejected(self):
        self.assertEqual(self.upload(self.sales, content=b"MZ\x90\x00 not an image").status_code, 400)
        self.assertEqual(self.upload(self.sales, name="a.exe").status_code, 400)

    def test_sorted_by_overall_then_by_one_rating(self):
        for name, ratings in (("一般", (3, 3, 3, 3)), ("很好", (5, 5, 4, 5)), ("只打了价格", (None, 5, None, None)), ("没打过", (None,) * 4)):
            BizSupplier.objects.create(full_name=name, **dict(zip(("quality", "price", "delivery", "cooperation"), ratings)))

        def names(ordering=""):
            rows = self.sales.get(f"{ROOT}suppliers/?ordering={ordering}" if ordering else f"{ROOT}suppliers/").data["data"]
            return [row["full_name"] for row in rows if row["full_name"] in ("一般", "很好", "只打了价格", "没打过")]

        self.assertEqual(names(), ["很好", "一般", "只打了价格", "没打过"])
        self.assertEqual(names("-price"), ["很好", "只打了价格", "一般", "没打过"])
        self.assertEqual(names("price")[0], "一般")
        self.assertEqual(names("-quality"), ["很好", "一般", "只打了价格", "没打过"])
        self.assertEqual(self.sales.get(f"{ROOT}suppliers/?ordering=phone").status_code, 400)

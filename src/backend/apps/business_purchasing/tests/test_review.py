"""业务员建单 → 采购选供应商 → 盖章合同传上来 → 经理审核 → 才能申请付款。"""
from apps.business_purchasing import approval_form, review
from apps.business_purchasing.models import BizOrder, BizOrderAttachment, BizReviewer
from apps.wecom.models import NotificationEvent

from .support import OWN_ORDER, PNG, ROOT, SALES_ORDER, BusinessPurchasingCase

DEPOSIT = {"kind": "DEPOSIT", "amount": "1000.20"}


class ReviewTests(BusinessPurchasingCase):
    def setUp(self):
        super().setUp()
        self.base()
        self.sales, self.buyer_person = self.person("业务甲", SALES_ORDER), self.person("采购丙", OWN_ORDER)
        self.one, self.two = self.person("经理一", {"view_bizorder": "OWN"}), self.person("经理二", OWN_ORDER)
        for client in (self.one, self.two):
            BizReviewer.objects.create(employee=client.employee)

    def get(self, client, pk):
        return client.get(f"{ROOT}orders/{pk}/")

    def act(self, client, pk, path, data=None):
        return self.post(client, f"orders/{pk}/{path}/", data, etag=self.get(client, pk)["ETag"] if self.get(client, pk).status_code == 200 else '"x"')

    def handed_over(self, order_no="T1"):
        """业务员建好、采购已经选了供应商、出了合同的单子。"""
        made = self.create_order(self.sales, order_no=order_no, supplier=None, purchaser=str(self.buyer_person.employee.pk))
        pk = made.data["data"]["id"]
        chosen = self.save(self.buyer_person, self.get(self.buyer_person, pk), supplier=str(self.supplier.pk))
        self.assertEqual(chosen.status_code, 200, chosen.data)
        self.assertEqual(self.act(self.buyer_person, pk, "contracts").status_code, 200)
        return pk

    def picture(self, client, name="章.png"):
        return self.upload(client, name).data["data"]["id"]

    def hand_in(self, pk, client=None, files=None):
        client = client or self.buyer_person
        return self.act(client, pk, "signed-contract", {"file_ids": files if files is not None else [self.picture(client)]})

    def stage(self, pk):
        return self.get(self.buyer_person, pk).data["data"]["row"]["stage"]

    def titles(self, client):
        return [row["title"] for row in client.get("/api/v1/notifications/inbox/").data["data"]]

    def test_the_whole_way(self):
        refused = self.post(self.sales, "orders/", self.order_data(self.sales))
        self.assertIn("供应商由采购来选", str(refused.data))
        pk = self.handed_over()
        self.assertEqual(self.titles(self.buyer_person), ["T1 等你选供应商"])
        self.assertEqual((self.stage(pk), self.post(self.sales, f"orders/{pk}/payments/", DEPOSIT).status_code), ("TO_SIGN", 409))
        self.assertNotIn("apply", self.get(self.sales, pk).data["data"]["allowed_actions"])
        self.assertEqual(self.hand_in(pk, self.sales).status_code, 403)
        self.assertEqual(self.hand_in(pk, files=[]).status_code, 400)
        sent = self.hand_in(pk)
        self.assertEqual((sent.status_code, sent.data["data"]["row"]["stage"], len(sent.data["data"]["review"]["files"])), (200, "TO_REVIEW", 1))
        self.assertEqual(self.titles(self.one), ["T1 的盖章合同等你审核"])
        self.assertIn("review_approve", self.get(self.one, pk).data["data"]["allowed_actions"])
        self.assertEqual(self.act(self.buyer_person, pk, "review/approve").status_code, 403)
        self.assertEqual(self.act(self.one, pk, "review/reject", {"reason": ""}).status_code, 400)
        back = self.act(self.one, pk, "review/reject", {"reason": "章不清楚"})
        self.assertEqual((back.data["data"]["row"]["stage"], back.data["data"]["review"]["reason"]), ("REJECTED", "章不清楚"))
        self.assertIn("T1 的盖章合同被退回了", self.titles(self.buyer_person))
        self.assertEqual(self.hand_in(pk).status_code, 200)
        done = self.act(self.two, pk, "review/approve")
        self.assertEqual((done.data["data"]["row"]["stage"], done.data["data"]["review"]["by"]), ("PAYABLE", "经理二"))
        self.assertEqual(self.act(self.one, pk, "review/approve").status_code, 409)
        self.assertEqual([self.post(client, f"orders/{pk}/payments/", DEPOSIT).status_code for client in (self.sales, self.buyer_person)], [403, 200])
        self.assertEqual(self.act(self.one, pk, "review/reject", {"reason": "晚了"}).status_code, 409)

    def test_salespeople_keep_whatever_supplier_was_chosen(self):
        pk = self.handed_over()
        kept = self.save(self.sales, self.get(self.sales, pk), supplier=None, internal_note="备注")
        self.assertEqual((kept.status_code, kept.data["data"]["supplier"], BizOrder.objects.get().supplier_id), (200, None, self.supplier.pk))
        self.assertIsNone(self.sales.get(f"{ROOT}orders/{pk}/copy/").data["data"]["supplier"])

    def test_changing_the_contract_starts_over(self):
        pk = self.handed_over()
        self.hand_in(pk)
        self.act(self.one, pk, "review/approve")
        same = self.save(self.buyer_person, self.get(self.buyer_person, pk), internal_note="不进合同")
        self.assertEqual(same.data["data"]["row"]["stage"], "PAYABLE")
        changed = self.save(self.buyer_person, self.get(self.buyer_person, pk), signed_on="2026-12-02")
        self.assertEqual(changed.data["data"]["row"]["stage"], "TO_SIGN")
        self.assertEqual(self.post(self.sales, f"orders/{pk}/payments/", DEPOSIT).status_code, 409)
        self.assertEqual(self.hand_in(pk).status_code, 409)
        again = self.act(self.buyer_person, pk, "contracts").data["data"]
        self.assertEqual(([len(row["signed"]) for row in again["contracts"]], again["review"]["files"]), ([0, 1], []))
        self.assertEqual(self.hand_in(pk).status_code, 200)

    def test_signed_pictures_can_be_swapped_until_approved(self):
        pk = self.handed_over()
        first, second = self.picture(self.buyer_person), self.picture(self.buyer_person, "二.png")
        self.hand_in(pk, files=[first, second])
        left = self.hand_in(pk, files=[second])
        self.assertEqual([row["id"] for row in left.data["data"]["review"]["files"]], [second])
        paper = self.upload(self.buyer_person, "合同.pdf", b"%PDF-1.4\n%%EOF\n", kind="document")
        if paper.status_code == 201:
            self.assertIn("必须是图片", str(self.hand_in(pk, files=[paper.data["data"]["id"]]).data))
        self.act(self.one, pk, "review/approve")
        self.assertEqual(self.hand_in(pk, files=[first]).status_code, 409)

    def test_the_other_manager_reviews_what_i_handed_in(self):
        made = self.create_order(self.two, order_no="T5")
        pk = made.data["data"]["id"]
        self.act(self.two, pk, "contracts")
        self.hand_in(pk, self.two)
        self.assertNotIn("review_approve", self.get(self.two, pk).data["data"]["allowed_actions"])
        self.assertEqual(self.act(self.two, pk, "review/approve").status_code, 403)
        self.assertEqual(self.act(self.one, pk, "review/approve").status_code, 200)

    def test_nobody_to_review(self):
        pk = self.handed_over()
        BizReviewer.objects.all().delete()
        self.assertIn("还没分到团队", str(self.hand_in(pk).data))

    def test_stage_filter_says_the_same_as_the_label(self):
        ready, waiting = self.handed_over("A1"), self.handed_over("A2")
        self.hand_in(waiting)
        BizOrder.objects.filter(pk=ready).update(review="APPROVED")
        self.create_order(self.sales, order_no="A3", supplier=None)
        self.create_order(self.sales, order_no="A4", supplier=None, purchaser=str(self.buyer_person.employee.pk))
        self.create_order(self.buyer_person, order_no="A5")
        everyone = self.one.get(f"{ROOT}orders/").data["data"]
        self.assertEqual({row["order_no"]: row["stage"] for row in everyone}, {
            "A1": "PAYABLE", "A2": "TO_REVIEW", "A3": "DRAFT", "A4": "NO_SUPPLIER", "A5": "NO_CONTRACT"})
        for row in everyone:
            found = self.one.get(f"{ROOT}orders/?stage={row['stage']}").data["data"]
            self.assertEqual([item["order_no"] for item in found], [row["order_no"]])

    def test_old_contracts_need_no_review(self):
        pk = self.signed(self.buyer_person, reviewed=False)
        BizOrder.objects.filter(pk=pk).update(imported_from="旧.xls")
        self.assertEqual(self.post(self.buyer_person, f"orders/{pk}/payments/", DEPOSIT).status_code, 200)

    def test_reviewers_are_set_in_settings(self):
        manager, wanted = self.person("主管", {"manage_bizsettings": "MODULE"}), str(self.one.employee.pk)
        self.assertEqual(self.post(manager, "reviewers/", {"employee_ids": [wanted]}, method="put").status_code, 200)
        self.assertEqual(manager.get(f"{ROOT}settings/").data["data"]["reviewers"], [wanted])

    def test_pictures_for_dingtalk_open_without_logging_in(self):
        pk = self.handed_over()
        self.hand_in(pk)
        order = BizOrder.objects.get(pk=pk)
        attachment = review.signed_files(order)[0]
        url = approval_form.shared_url(attachment, "")
        self.client.logout()
        opened = self.client.get(url)
        self.assertEqual((opened.status_code, b"".join(opened.streaming_content), opened["X-Robots-Tag"]), (200, PNG, "noindex, nofollow"))
        self.assertEqual(self.client.get(url.replace(url[-6], "0" if url[-6] != "0" else "1")).status_code, 404)
        BizOrderAttachment.objects.filter(pk=attachment.pk).update(use="ARCHIVE")
        self.assertEqual(self.client.get(url).status_code, 404)

    def test_told_once_and_only_people_who_can_look(self):
        made = self.create_order(self.sales, order_no="T1", supplier=None, purchaser=str(self.person("没权限").employee.pk))
        self.assertFalse(NotificationEvent.objects.exists())
        saved = self.save(self.sales, made, purchaser=str(self.buyer_person.employee.pk))
        saved = self.save(self.sales, saved, purchaser=None)
        self.save(self.sales, saved, purchaser=str(self.buyer_person.employee.pk))
        self.assertEqual(NotificationEvent.objects.count(), 1)

    def test_my_todos_follow_whose_turn_it_is(self):
        """“我的待办”：交上来的在审的人那里，审完就没有；自己交的不算，业务员没有这一类。"""
        def todos(client):
            rows = client.get("/api/v1/my-todos/").data["data"]["groups"]
            return {row["label"]: row for row in rows}

        pk = self.handed_over()
        self.assertNotIn("等我审的合同", todos(self.one))
        self.assertEqual(self.hand_in(pk).status_code, 200)
        found = todos(self.one)["等我审的合同"]
        self.assertEqual((found["count"], found["late"], found["path"]), (1, False, "/business-purchasing/orders"))
        self.assertEqual((found["rows"][0]["number"], found["rows"][0]["path"]), ("T1", f"/business-purchasing/orders/{pk}"))
        for client in (self.sales, self.buyer_person):
            self.assertNotIn("等我审的合同", todos(client))
        self.assertEqual(self.act(self.one, pk, "review/approve").status_code, 200)
        self.assertNotIn("等我审的合同", todos(self.one))

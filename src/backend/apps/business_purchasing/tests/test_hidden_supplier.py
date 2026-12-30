"""业务员看不到供应商是哪家：哪个接口、哪种下载、哪条消息都不行；客户经理、采购、财务照样看得到。"""
from datetime import timedelta
from io import BytesIO

from django.utils import timezone
from openpyxl import load_workbook

from apps.access_control.models import SalesTeam, SalesTeamMembership
from apps.business_purchasing import reminders
from apps.business_purchasing.models import BizInvoice, BizOrder, BizPayment, BizReminderRule, BizSample
from apps.files.models import BusinessFile

from .support import OWN_ORDER, ROOT, SALES_ORDER, SUPPLIER, BusinessPurchasingCase

SECRETS = ("一号工厂", "一号", "0000111122223333", "****3333", "测试银行")


class HiddenSupplierTests(BusinessPurchasingCase):
    def setUp(self):
        super().setUp()
        self.base()
        self.buyer_person = self.person("采购丙", {**OWN_ORDER, **SUPPLIER})
        self.sales, self.manager = self.person("业务甲", SALES_ORDER), self.person("经理", {"view_bizorder": "TEAM", "change_bizorder": "TEAM"})
        self.finance = self.person("财务", {"pay_bizpayment": "MODULE", "view_bizorder": "ALL"})
        team = SalesTeam.objects.create(code="T1", name="团队", manager=self.manager.employee)
        SalesTeamMembership.objects.create(team=team, employee=self.sales.employee, created_by_employee=self.manager.employee)
        today = timezone.localdate()
        self.pk = self.signed(self.buyer_person, reviewed=False, order_no="T1", salesperson=str(self.sales.employee.pk), purchaser=str(self.buyer_person.employee.pk),
                              signed_on=str(today - timedelta(days=9)), delivery_on=str(today))
        self.picture = self.upload(self.buyer_person).data["data"]["id"]
        sent = self.post(self.buyer_person, f"orders/{self.pk}/signed-contract/", {"file_ids": [self.picture]}, etag=self.buyer_person.get(f"{ROOT}orders/{self.pk}/")["ETag"])
        self.assertEqual(sent.status_code, 200, sent.data)
        BizOrder.objects.update(review="APPROVED")
        self.assertEqual(self.post(self.buyer_person, f"orders/{self.pk}/payments/", {"kind": "DEPOSIT", "amount": "1000.20"}).status_code, 200)
        self.sample = BizSample.objects.create(sample_no="YP1", name="样椅", supplier=self.supplier, fee="50", salesperson=self.sales.employee, purchaser=self.buyer_person.employee,
                                               created_by=self.buyer_person.employee)

    def pages(self):
        return [f"{ROOT}{path}" for path in (
            "orders/", f"orders/{self.pk}/", f"orders/{self.pk}/copy/", "orders/workbench/", "orders/last-prices/?product_name=折叠椅",
            f"orders/last-prices/?product_name=折叠椅&supplier={self.supplier.pk}", "payments/?status=PENDING", "samples/", f"samples/{self.sample.pk}/", "options/")]

    def options_page(self):
        return next((path for path in ("options/", "settings/options/") if self.sales.get(ROOT + path).status_code == 200), None)

    def test_nothing_a_salesperson_reads_names_the_supplier(self):
        for url in self.pages():
            if url.endswith("options/"):
                url = ROOT + self.options_page()
            answer = self.sales.get(url)
            self.assertEqual(answer.status_code, 200, url)
            text = answer.content.decode()
            for secret in (*SECRETS, str(self.supplier.pk)):
                self.assertNotIn(secret, text, url)
        detail = self.order(self.sales, self.pk)
        self.assertEqual((detail["review"]["files"], detail["contracts"][0]["signed"], detail["steps"]["supplier"]["state"]), ([], [], "done"))
        self.assertFalse({"apply", "download"} & set(detail["allowed_actions"]))
        # 走到哪、每步几张，和看得到供应商的人看到的一样
        self.assertEqual(detail["steps"], self.order(self.buyer_person, self.pk)["steps"])
        boards = [client.get(f"{ROOT}orders/workbench/").data["data"]["waiting"] for client in (self.sales, self.manager)]
        self.assertEqual(boards[0], boards[1])

    def test_the_others_still_see_it(self):
        for client in (self.manager, self.buyer_person, self.finance):
            detail = self.order(client, self.pk)
            self.assertEqual((detail["supplier_name"], len(detail["review"]["files"])), ("一号工厂有限公司", 1))
            self.assertIn("download", detail["allowed_actions"])
            self.assertEqual(client.get(f"{ROOT}orders/{self.pk}/contracts/1/xlsx/").status_code, 200)
        self.assertIn("apply", self.order(self.manager, self.pk)["allowed_actions"])

    def test_searching_and_filtering_give_nothing_away(self):
        for query in ("q=一号工厂", "q=yhgc"):
            self.assertEqual([len(client.get(f"{ROOT}{path}?{query}").data["data"]) for client in (self.sales,) for path in ("orders/", "samples/")], [0, 0], query)
        self.assertEqual(self.sales.get(f"{ROOT}payments/?status=PENDING&q=一号").data["data"], [])
        self.assertEqual(self.buyer_person.get(f"{ROOT}orders/?q=一号工厂").data["meta"]["total"], 1)
        other = "00000000-0000-4000-8000-000000000001"
        self.assertEqual(self.sales.get(f"{ROOT}orders/?supplier={other}").data["meta"]["total"], 1)

    def test_files_with_the_supplier_on_them(self):
        invoice = BizInvoice.objects.create(order_id=self.pk, received_on=timezone.localdate(), amount="1", created_by=self.buyer_person.employee)
        paper = self.upload(self.buyer_person).data["data"]["id"]
        invoice.files.add(BusinessFile.objects.get(pk=paper))
        receipt = self.upload(self.buyer_person).data["data"]["id"]
        BizPayment.objects.get().receipts.add(BusinessFile.objects.get(pk=receipt))
        for name, file in (("盖章合同", self.picture), ("发票", paper), ("回单", receipt)):
            self.assertEqual([client.get(f"{ROOT}files/{file}/").status_code for client in (self.sales, self.manager)], [404, 200], name)
        for path in ("contracts/1/pdf/", "contracts/1/xlsx/"):
            self.assertEqual(self.sales.get(f"{ROOT}orders/{self.pk}/{path}").status_code, 403)

    def test_exports_leave_the_column_out(self):
        for path, title in (("orders/export/", "供应商"), ("samples/export/", "供应商名称")):
            sheets = [[[cell.value for cell in row] for row in load_workbook(BytesIO(client.get(ROOT + path).content)).active.rows] for client in (self.sales, self.buyer_person)]
            self.assertNotIn(title, sheets[0][0])
            self.assertFalse([value for row in sheets[0] for value in row if "一号" in str(value)])
            self.assertIn(title, sheets[1][0])

    def test_saving_keeps_what_the_buyer_filled_in(self):
        seen = self.sales.get(f"{ROOT}orders/{self.pk}/")
        BizPayment.objects.all().delete()
        saved = self.save(self.sales, seen, internal_note="备注")
        self.assertEqual((saved.status_code, BizOrder.objects.get().supplier_id), (200, self.supplier.pk))
        sample = self.sales.get(f"{ROOT}samples/{self.sample.pk}/")
        data = {**{key: value for key, value in sample.data["data"].items() if key not in ("images", "offset_order", "people")}, "purchaser": str(self.buyer_person.employee.pk),
                "salesperson": str(self.sales.employee.pk), "image_ids": [], "offset_order": None, "remark": "改过"}
        done = self.post(self.sales, f"samples/{self.sample.pk}/", data, etag=sample["ETag"], method="put")
        self.assertEqual(done.status_code, 200, done.data)
        self.sample.refresh_from_db()
        self.assertEqual((self.sample.supplier_id, self.sample.remark), (self.supplier.pk, "改过"))

    def test_only_those_who_see_it_apply_for_payment(self):
        BizPayment.objects.all().delete()
        body = {"kind": "DEPOSIT", "amount": "1000.20"}
        self.assertEqual([self.post(client, f"orders/{self.pk}/payments/", body).status_code for client in (self.sales, self.manager)], [403, 200])
        self.assertEqual(self.post(self.sales, f"samples/{self.sample.pk}/payments/", {}).status_code, 403)

    def test_reminders(self):
        BizOrder.objects.update(order_follower=self.buyer_person.employee)
        found = {person: body for person, _title, body in reminders.digests(timezone.localdate(), BizReminderRule())}
        self.assertEqual(found[self.sales.employee], "快到交期：T1 今天")
        self.assertIn("T1 一号 今天", found[self.buyer_person.employee])

    def test_old_contracts_keep_their_file_names_to_themselves(self):
        BizOrder.objects.update(imported_from="T1-1200个椅子-业务甲-一号.xls")
        self.assertEqual([self.order(client, self.pk)["imported_from"] for client in (self.sales, self.manager)], ["旧合同", "T1-1200个椅子-业务甲-一号.xls"])

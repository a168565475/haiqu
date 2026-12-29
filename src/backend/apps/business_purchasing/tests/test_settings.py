import json
import tempfile
from decimal import Decimal
from io import StringIO

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import SimpleTestCase

from apps.business_purchasing.models import BizPhrase, BuyerCompany, ContractTemplateVersion
from apps.business_purchasing.payment_terms import default_deposit, payment_clause

from .support import ALL_ORDER, ROOT, BusinessPurchasingCase, template_content


class PaymentTermTests(SimpleTestCase):
    def clause(self, term, **options):
        return payment_clause(term, **{"taxed": True, "content": template_content(), "deposit": None, "total": Decimal("88000"), **options})

    def test_default_deposit(self):
        for term, total, expected in (("D20_ON_DELIVERY", "88000.00", "17600.00"), ("D30_MONTHLY", "0.01", "0.00"), ("D30_MONTHLY", "100.05", "30.02")):
            self.assertEqual(default_deposit(term, Decimal(total)), Decimal(expected))
        self.assertIsNone(default_deposit("FULL_MONTHLY", Decimal(1)))
        self.assertIsNone(default_deposit("OTHER", Decimal(1)))

    def test_sentences(self):
        self.assertIn("20%", self.clause("D20_ON_DELIVERY", deposit=Decimal("17600")))
        self.assertNotIn("发票", self.clause("D20_ON_DELIVERY", deposit=Decimal("17600"), taxed=False))
        changed = self.clause("D20_ON_DELIVERY", deposit=Decimal("20000"))
        self.assertIn("20,000.00", changed)
        self.assertIn("68,000.00", changed)
        self.assertNotIn("20%", changed)
        self.assertIn("5,000.00", self.clause("FULL_MONTHLY", deposit=Decimal("5000")))
        self.assertEqual(self.clause("OTHER", custom=" 自己写 "), "自己写")


class SettingsTests(BusinessPurchasingCase):
    def setUp(self):
        super().setUp()
        self.manager = self.person("主管", {"manage_bizsettings": "MODULE"})

    def save(self, content):
        current = ContractTemplateVersion.objects.count()
        return self.post(self.manager, "template/", {"content": content, "base_version": current})

    def test_saving_makes_a_new_version_and_keeps_the_old(self):
        self.assertEqual(self.save(template_content()).data["data"]["version_number"], 1)
        self.assertEqual(self.save(template_content()).data["data"]["version_number"], 1)
        self.assertEqual(self.save(template_content(footer="改了")).data["data"]["version_number"], 2)
        self.assertEqual(ContractTemplateVersion.objects.get(version_number=1).content["footer"], "正本请寄：{寄回地址}")

    def test_two_people_editing_the_template(self):
        self.save(template_content())
        self.assertEqual(self.post(self.manager, "template/", {"content": template_content(footer="旧"), "base_version": 0}).status_code, 409)

    def test_saving_aliases_keeps_other_peoples(self):
        for name in ("甲", "乙"):
            employee = str(self.person(name).employee.pk)
            self.post(self.manager, "staff-aliases/", {"aliases": [{"employee_id": employee, "alias": name}]}, method="put")
        self.assertEqual(len(self.manager.get(f"{ROOT}settings/").data["data"]["aliases"]), 2)

    def test_bad_template_rejected(self):
        clauses = template_content()["clauses"]
        self.assertIn("交货期", str(self.save(template_content(clauses=[*clauses[:1], {**clauses[1], "body": "{交货期}"}, *clauses[2:]])).data))
        self.assertEqual(self.save(template_content(clauses=clauses[:2])).status_code, 400)
        self.assertEqual(self.save(template_content(payment_sentences={})).status_code, 400)
        self.assertEqual(self.save("x").status_code, 400)

    def test_template_does_not_keep_a_packing_choice(self):
        clauses = [*template_content()["clauses"], {"key": "packing", "title": "包装", "body": "{包装}，箱唛待定。", "fill": "五层纸箱"}]
        content = self.save(template_content(clauses=clauses, packing_options=["五层纸箱"])).data["data"]["content"]
        self.assertNotIn("packing_options", content)
        self.assertEqual(set(content["clauses"][-1]), {"key", "title", "body"})

    def test_only_managers_change_settings_but_everyone_reads_options(self):
        sales = self.person("业务甲", ALL_ORDER)
        self.assertEqual(self.post(sales, "template/", {"content": template_content()}).status_code, 403)
        self.assertEqual(sales.get(f"{ROOT}settings/").status_code, 403)
        self.assertEqual(sales.get(f"{ROOT}options/").status_code, 200)

    def test_buyers_and_aliases(self):
        self.assertEqual(self.post(self.manager, "buyers/", {"full_name": "甲公司"}).status_code, 201)
        self.assertEqual(self.post(self.manager, "buyers/", {"full_name": " 甲公司"}).status_code, 400)
        me = str(self.manager.employee.pk)
        self.assertEqual(self.post(self.manager, "staff-aliases/", {"aliases": [{"employee_id": me, "alias": "ZG"}]}, method="put").status_code, 200)
        self.assertEqual(self.manager.get(f"{ROOT}settings/").data["data"]["aliases"][0]["alias"], "ZG")
        self.post(self.manager, "staff-aliases/", {"aliases": [{"employee_id": me, "alias": ""}]}, method="put")
        self.assertEqual(self.manager.get(f"{ROOT}settings/").data["data"]["aliases"], [])

    def test_seal_picture_is_for_managers_only(self):
        manager = self.person("主管二", {"manage_bizsettings": "MODULE", "change_bizsupplier": "MODULE", "view_bizsupplier": "MODULE"})
        seal = self.upload(manager).data["data"]
        buyer = self.post(manager, "buyers/", {"full_name": "甲公司", "seal_id": seal["id"]})
        self.assertTrue(buyer.data["data"]["has_seal"])
        self.assertEqual(manager.get(f"{ROOT}settings/").data["data"]["buyers"][0]["seal"]["id"], seal["id"])
        self.assertEqual(manager.get(seal["url"]).status_code, 200)
        sales = self.person("业务甲", ALL_ORDER)
        self.assertEqual(sales.get(seal["url"]).status_code, 404)
        self.assertNotIn(seal["id"], str(sales.get(f"{ROOT}options/").data))
        kept = self.post(manager, f"buyers/{buyer.data['data']['id']}/", {"short_name": "甲"}, etag=buyer["ETag"], method="patch")
        self.assertTrue(kept.data["data"]["has_seal"])
        gone = self.post(manager, f"buyers/{buyer.data['data']['id']}/", {"seal_id": None}, etag=kept["ETag"], method="patch")
        self.assertFalse(gone.data["data"]["has_seal"])

    def test_import_command_previews_by_default(self):
        with tempfile.NamedTemporaryFile("w", suffix=".json") as file:
            json.dump({"buyers": [{"full_name": "甲公司"}], "content": template_content(),
                       "phrases": [{"kind": "SPEC", "label": "布料", "text": "600D", "used_count": 3}]}, file)
            file.flush()
            call_command("import_biz_template", file=file.name, stdout=StringIO())
            self.assertFalse(BuyerCompany.objects.exists() or ContractTemplateVersion.objects.exists())
            for _ in range(2):
                call_command("import_biz_template", file=file.name, execute=True, stdout=StringIO())
            self.assertEqual((BuyerCompany.objects.count(), ContractTemplateVersion.objects.count()), (1, 1))
            self.assertEqual(BizPhrase.objects.get().used_count, 3)
        with self.assertRaises(CommandError):
            call_command("import_biz_template", file="/nonexistent.json")

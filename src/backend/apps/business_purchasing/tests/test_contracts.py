import json
import re
from io import BytesIO
from pathlib import Path

from django.conf import settings
from django.test import SimpleTestCase
from openpyxl import load_workbook

from apps.business_purchasing.contract_pdf import _rich, build_contract_pdf
from apps.business_purchasing.contract_xlsx import _height, _pieces, build_contract_xlsx
from apps.business_purchasing.contracts import contract_filename, numeral
from apps.business_purchasing.emphasis import plain, runs
from apps.business_purchasing.models import BizContractVersion, BizSupplier, StaffAlias
from apps.files.models import BusinessFile

from .support import FOLLOWER, OWN_ORDER, ROOT, BusinessPurchasingCase


def pages(pdf):
    return len(re.findall(rb"/Type\s*/Page\b", pdf))


class LongTextInExcelTests(SimpleTestCase):
    def test_nothing_is_cut_or_repeated(self):
        """Excel 一行最高 409，长文字分几行写，一个字不少也不多。"""
        text = "".join(f"第{index}段很长的说明。" for index in range(500))
        line = {"color": "", "color_image": None, "quantity": 1, "cartons": "", "is_sample": False, "unit_price": "1", "amount": "1.00", "batches": []}
        snapshot = {
            "title": "购销合同", "order_no": "T1", "signed_on": "", "people": [], "buyer": "甲公司", "supplier": "一号", "taxed": True,
            "products": [{"name": "椅", "images": [], "specs": [{"label": "材质", "value": text}], "note": "", "lines": [line]}],
            "batches": [], "batch_notes": [], "totals": {"quantity": 1, "cartons": "0", "amount": "1.00"},
            "clauses": [{"key": "quality", "title": "一、品质要求", "body": text}], "footer": "", "appendix": [],
        }
        sheet = load_workbook(BytesIO(build_contract_xlsx(snapshot, {}))).active
        whole = "".join(str(cell.value) for row in sheet.iter_rows() for cell in row if cell.value is not None)
        found = [int(number) for number in re.findall(r"第(\d+)段", re.sub(r"材质(（续）)?", "", whole))]
        self.assertEqual(found, [*range(500), *range(500)])
        self.assertLessEqual(max(row.height or 0 for row in sheet.row_dimensions.values()), 409)


class ContractTests(BusinessPurchasingCase):
    def setUp(self):
        super().setUp()
        self.base()
        self.sales = self.person("业务甲", OWN_ORDER)

    def generate(self, response):
        return self.post(self.sales, f"orders/{response.data['data']['id']}/contracts/", etag=response["ETag"])

    def made(self, **changes):
        response = self.generate(self.create_order(self.sales, **changes))
        self.assertEqual(response.status_code, 200, response.data)
        return response, BizContractVersion.objects.filter(order_id=response.data["data"]["id"]).first().snapshot

    def cells(self, snapshot, **options):
        book = load_workbook(BytesIO(build_contract_xlsx(snapshot, {})), **options)
        return [cell for sheet in book for row in sheet.iter_rows() for cell in row if cell.value is not None]

    def test_nothing_internal_reaches_the_contract(self):
        BizSupplier.objects.update(account_number="SECRET-ACCOUNT", remark="SECRET-REMARK", quality=3)
        products = self.order_data(self.sales)["products"]
        products[0]["internal_note"] = "SECRET-LAST-PRICE"
        response, snapshot = self.made(products=products, internal_note="SECRET-NOTE")
        self.assertNotIn("SECRET", json.dumps(snapshot, ensure_ascii=False))
        self.assertNotIn("SECRET", " ".join(str(cell.value) for cell in self.cells(snapshot)))

    def test_refuses_incomplete_order(self):
        response = self.generate(self.create_order(self.sales, delivery_on="2020-01-01"))
        self.assertEqual(response.status_code, 400)
        self.assertIn("比签约日期还早", str(response.data))
        self.assertFalse(BizContractVersion.objects.exists())

    def test_versions(self):
        first, snapshot = self.made()
        path = f"orders/{first.data['data']['id']}/"
        self.assertEqual(self.generate(first).data["data"]["contracts"][0]["version_number"], 1)
        follower = self.person("跟单", FOLLOWER)
        self.assertEqual(self.post(self.sales, f"{path}original/", {"received_on": None}, etag='"x"').status_code, 403)
        received = self.post(follower, f"{path}original/", {"received_on": "2026-12-02"}, etag=self.sales.get(ROOT + path)["ETag"])
        self.assertEqual(received.data["data"]["original"]["version_number"], 1)
        changed = self.save(self.sales, received, order_no="T99")
        self.assertTrue(changed.data["data"]["contract_outdated"])
        again = self.generate(changed)
        self.assertEqual(([row["version_number"] for row in again.data["data"]["contracts"]], again.data["data"]["contract_outdated"]), ([2, 1], False))
        self.assertIsNone(again.data["data"]["original"]["received_on"])
        self.assertEqual(BizContractVersion.objects.get(version_number=1).snapshot, snapshot)

    def test_internal_note_and_alias_do_not_outdate(self):
        response, _ = self.made()
        changed = self.save(self.sales, response, internal_note="只给自己看")
        StaffAlias.objects.create(employee=self.sales.employee, alias="YWJ")
        BizSupplier.objects.update(short_name="改了简称")
        detail = self.sales.get(f"{ROOT}orders/{changed.data['data']['id']}/")
        self.assertFalse(detail.data["data"]["contract_outdated"])

    def test_text_on_the_contract(self):
        _, snapshot = self.made()
        self.assertEqual(snapshot["people"][0], {"label": "业务", "name": "业务甲"})
        self.assertEqual([row["label"] for row in snapshot["people"]], ["业务", "采购员", "跟单员", "验货员"])
        self.assertEqual([row["title"] for row in snapshot["clauses"]], ["一、供货说明", "二、交货期限", "三、付款方式", "四、品质要求"])
        self.assertEqual(snapshot["clauses"][1]["body"], "2027年1月15日前完货。逾期按约定处理。")
        self.assertIn("20%定金", snapshot["clauses"][2]["body"])
        self.assertEqual(snapshot["footer"], "正本请寄：测试路1号")
        StaffAlias.objects.create(employee=self.sales.employee, alias="YWJ")
        _, snapshot = self.made(taxed=False, deposit_overridden=True, deposit_amount="2000")
        self.assertEqual(snapshot["people"][0]["name"], "YWJ")
        self.assertEqual(snapshot["clauses"][2]["body"], "定金2,000.00元，余款3,001.00元。")
        self.assertEqual(contract_filename(snapshot, "pdf"), "T26001-503折叠椅等-YWJ-一号.pdf")
        self.assertEqual([numeral(value) for value in (1, 10, 11, 20, 21)], ["一", "十", "十一", "二十", "二十一"])

    def test_awkward_text_stays_text(self):
        products = [{"name": "=1+1", "specs": [{"label": "说明", "value": "<b>粗</b> & 换行\n二"}],
                     "lines": [{"key": "a", "color": "+cmd", "quantity": 1, "unit_price": "1"}]}]
        _, snapshot = self.made(products=products)
        cells = {cell.value: cell.data_type for cell in self.cells(snapshot)}
        for value in ("=1+1", "+cmd", "<b>粗</b> & 换行\n二"):
            self.assertEqual(cells[value], "s")
        self.assertTrue(build_contract_pdf(snapshot, {}).startswith(b"%PDF"))

    def test_red_and_big_words(self):
        body = "[[红大:{包装}]]，箱唛按要求。\n[[大:注意]]普通[[红:红字]]"
        clauses = [*self.template.content["clauses"], {"key": "packing", "title": "包装", "body": body, "fill": "五层纸箱]]，封牢"}]
        clauses[1] = {**clauses[1], "body": "[[红大:{交期}]]逾期按约定处理。"}
        products = [{"name": "椅", "specs": [{"label": "单个净重", "value": "[[红:2kg]]左右"}],
                     "lines": [{"key": "a", "quantity": 1, "unit_price": "1"}]}]
        _, snapshot = self.made(clauses=clauses, products=products, payment_term="FULL_MONTHLY")
        self.assertEqual(snapshot["clauses"][1]["body"], "[[红大:2027年1月15日前完货。]]逾期按约定处理。")
        self.assertEqual(snapshot["clauses"][4]["body"], "[[红大:五层纸箱]，封牢]]，箱唛按要求。\n[[大:注意]]普通[[红:红字]]")
        self.assertEqual(_rich(snapshot["clauses"][4]["body"]),
                         '<font color="#ff0000" size="11.5">五层纸箱]，封牢</font>，箱唛按要求。<br/><font size="11.5">注意</font>普通<font color="#ff0000">红字</font>')
        self.assertTrue(build_contract_pdf(snapshot, {}).startswith(b"%PDF"))
        cells = self.cells(snapshot, rich_text=True)
        packing = next(cell.value for cell in cells if "五层纸箱" in str(cell.value))
        self.assertEqual([(part.font.color.rgb, part.font.sz) for part in packing if hasattr(part, "font")][1], ("FFFF0000", 14))

    def test_marks_survive_long_text_and_bad_marks_stay_text(self):
        self.assertEqual(runs("[[红:甲]]乙[[紫:丙]][[红大:"), [("甲", True, False), ("乙[[紫:丙]][[红大:", False, False)])
        text = "头[[红大:" + "字" * 3000 + "\n尾]]完"
        pieces = _pieces(text, 100)
        self.assertGreater(len(pieces), 3)
        self.assertEqual("".join(plain(piece) for piece in pieces).replace("\n", ""), plain(text).replace("\n", ""))
        self.assertTrue(pieces[1].startswith("[[红大:") and pieces[-1].endswith("完"))
        self.assertLessEqual(max(_height(piece, 100) for piece in pieces), 409)

    def test_blank_clause_is_left_out(self):
        clauses = [dict(row) for row in self.template.content["clauses"]]
        clauses.append({"key": "extra", "title": "另外", "body": "补充。"})
        clauses[3]["body"] = ""
        _, snapshot = self.made(clauses=clauses)
        self.assertEqual([row["title"] for row in snapshot["clauses"]], ["一、供货说明", "二、交货期限", "三、付款方式", "四、另外"])

    def test_control_characters_from_office(self):
        products = [{"name": "椅\x0b二", "note": "a\x07b", "lines": [{"key": "a", "quantity": 1, "unit_price": "1"}]}]
        clauses = [{**row, "body": row["body"] + "\x0b\x01"} for row in self.template.content["clauses"]]
        _, snapshot = self.made(products=products, clauses=clauses)
        self.assertEqual((snapshot["products"][0]["name"], snapshot["products"][0]["note"]), ("椅 二", "ab"))
        self.assertTrue(self.cells(snapshot))

    def test_long_contract_breaks_into_pages(self):
        clauses = [{**row, "body": row["body"] + "条款很长。" * 600} for row in self.template.content["clauses"]]
        many = [{"name": f"产品{index}", "specs": [{"label": "材质", "value": "很长的说明" * 20}] * 3,
                 "lines": [{"key": f"{index}", "quantity": 1, "unit_price": "1"}]} for index in range(30)]
        one = [{"name": "大产品", "specs": [{"label": f"规格{index}", "value": "说明" * 200} for index in range(30)],
                "lines": [{"key": f"{index}", "color": f"颜色{index}", "quantity": 1, "unit_price": "1"} for index in range(40)]}]
        huge = [{"name": "一格特别长", "specs": [{"label": "说明", "value": "很长的一段说明。" * 600}],
                 "lines": [{"key": "a", "quantity": 1, "unit_price": "1"}]}]
        for products in (many, one, huge):
            _, snapshot = self.made(products=products, clauses=clauses)
            self.assertGreater(pages(build_contract_pdf(snapshot, {})), 2)
            self.assertTrue(build_contract_xlsx(snapshot, {}))

    def test_batches_fit_or_move_to_their_own_table(self):
        def snapshot(count):
            products = [{"name": "椅", "lines": [{"key": "a", "quantity": count, "unit_price": "1"}]}]
            batches = [{"delivery_on": f"2027-02-{index + 1:02d}", "quantities": {"a": 1}} for index in range(count)]
            return self.made(products=products, delivery_kind="BATCHES", batches=batches)[1]
        few, many = snapshot(2), snapshot(8)
        self.assertIn("第2批2027年2月2日前", few["clauses"][1]["body"])
        self.assertIn("第2批\n2月2日", [cell.value for cell in self.cells(few)])
        self.assertTrue([cell for cell in self.cells(many) if str(cell.value).startswith("第8批（2月8日）")])
        for item in (few, many):
            self.assertTrue(build_contract_pdf(item, {}))

    def test_seal_goes_on_the_pdf_and_old_contracts_keep_theirs(self):
        manager = self.person("主管", {"manage_bizsettings": "MODULE", "change_bizsupplier": "MODULE"})
        response, plain = self.made()
        self.assertIsNone(plain["seal"])
        seal = self.upload(manager).data["data"]["id"]
        self.buyer.seal_id = seal
        self.buyer.save()
        detail = self.sales.get(f"{ROOT}orders/{response.data['data']['id']}/")
        self.assertFalse(detail.data["data"]["contract_outdated"])
        response, sealed = self.made()
        self.assertEqual(sealed["seal"], seal)
        path = f"{ROOT}orders/{response.data['data']['id']}/contracts/1/"
        self.assertEqual((self.sales.get(f"{path}pdf/").status_code, self.sales.get(f"{path}xlsx/").status_code), (200, 200))
        self.assertEqual(self.sales.get(f"{ROOT}files/{seal}/").status_code, 404)

    def test_missing_image_does_not_stop_the_contract(self):
        image = self.upload(self.sales).data["data"]["id"]
        products = self.order_data(self.sales)["products"]
        products[0]["image_ids"] = [image]
        products[0]["lines"][0]["color_image_id"] = image
        response, _ = self.made(products=products, attachments=[{"file_id": image, "use": "APPENDIX"}])
        path = f"{ROOT}orders/{response.data['data']['id']}/contracts/1/"
        for broken in (False, True):
            if broken:
                (Path(settings.MEDIA_ROOT) / BusinessFile.objects.get(pk=image).storage_key).unlink()
            for kind in ("pdf", "xlsx"):
                self.assertEqual(self.sales.get(f"{path}{kind}/").status_code, 200)

    def test_downloads_follow_order_access(self):
        response, _ = self.made()
        path = f"{ROOT}orders/{response.data['data']['id']}/"
        other = self.person("业务乙", OWN_ORDER)
        for tail in ("contracts/1/pdf/", "contracts/1/xlsx/", "preview/"):
            self.assertEqual(self.sales.get(path + tail).status_code, 200, tail)
            self.assertEqual(other.get(path + tail).status_code, 404, tail)
        self.assertEqual(self.sales.get(f"{path}contracts/9/pdf/").status_code, 404)

    def test_preview_works_on_a_barely_started_draft(self):
        response = self.post(self.sales, "orders/", {"order_no": "T1"})
        self.assertEqual(self.sales.get(f"{ROOT}orders/{response.data['data']['id']}/preview/").status_code, 200)

    def test_original_needs_a_contract(self):
        response = self.create_order(self.sales)
        path = f"orders/{response.data['data']['id']}/original/"
        self.assertEqual(self.post(self.person("跟单", FOLLOWER), path, {"received_on": "2026-12-02"}, etag=response["ETag"]).status_code, 409)

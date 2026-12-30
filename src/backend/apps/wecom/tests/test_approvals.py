"""审批单批量打印：读过的加密存下来，不重复读；记下谁打了哪几张。人名、卡号都是编的。"""
import json
from datetime import date, datetime, timedelta
from datetime import timezone as dt_timezone
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from cryptography.fernet import Fernet
from django.test import SimpleTestCase, override_settings
from django.utils import timezone
from openpyxl import load_workbook
from PIL import Image
from reportlab.pdfgen.canvas import Canvas
from rest_framework.test import APIClient, APITestCase

from apps.access_control.catalog import catalog
from apps.access_control.tests.test_resource_scopes import ScopedActorMixin
from apps.audit.models import AuditLog
from apps.wecom.approval_client import ELSEWHERE, form_blocks, money_text, process
from apps.wecom.approval_files import prepared
from apps.wecom.approval_pdf import DETAIL_URL, _qr
from apps.wecom.approval_services import opened
from apps.wecom.client import WeComError
from apps.wecom.credentials import encrypt_secret
from apps.wecom.models import WeComApproval, WeComBinding, WeComConfig, WeComDepartmentMapping, WeComDirectorySnapshot

ROOT = "/api/v1/wecom/approvals/"
PRINT = ROOT + "print/"
EXPORT = ROOT + "export/"
CODE = "wecom.print_approval"
SUBMITTED = 1797004800


def named(text):
    return [{"text": text, "lang": "zh_CN"}]


def field(control, title, **value):
    return {"control": control, "id": f"{control}-{title}", "title": named(title), "value": value}


def choice(title, text):
    return field("Selector", title, selector={"type": "single", "options": [{"key": "a", "value": named(text)}]})


def expense_line(amount, note, files=2):
    return {"list": [field("Date", "发生时间", date={"type": "day", "s_timestamp": str(SUBMITTED)}),
                     field("Money", "费用金额", new_money=amount), field("Textarea", "费用说明", text=note),
                     field("File", "附件", files=[{"file_id": f"f{n}"} for n in range(files)])]}


EXPENSE = [choice("报销类型", "其他"), field("Textarea", "报销事由", text="购买材料"),
           field("Table", "报销明细", stat_field=[{"id": "x"}], children=[expense_line("659.00", "快递 109元 / 胶带 433元")])]
PAYMENT = [
    field("Textarea", "付款事由", text="临时工工资"), field("Money", "付款金额", new_money="5600"),
    choice("付款方式", "转账"), field("Date", "付款日期", date={"type": "day", "s_timestamp": str(SUBMITTED)}),
    field("BankAccount", "收款账户", bank_account={
        "account_type": 2, "account_name": "测试员工", "account_number": "6200000000000000", "remark": "代付",
        "bank": {"bank_alias": "测试银行", "province": "浙江省", "city": "金华市", "bank_branch_name": ""}}),
    field("Textarea", "备注说明", text=""), field("File", "附件", files=[{"file_id": "one"}]),
]


def step(user, status, at, kind=1, speech=""):
    return {"node_type": kind, "sp_status": status, "apv_rel": 2, "sub_node_list": [
        {"userid": user, "sp_yj": status, "sptime": at, "speech": speech, "media_ids": []},
        {"userid": "bystander", "sp_yj": 1, "sptime": 0, "speech": "", "media_ids": []}]}


def slip(number="202612010001", name="报销", contents=EXPENSE, **values):
    return {"errcode": 0, "info": {
        "sp_no": number, "sp_name": name, "sp_status": 2, "template_id": "t", "apply_time": SUBMITTED,
        "applyer": {"userid": "Worker.A", "partyid": "7"}, "apply_data": {"contents": contents},
        "process_list": {"node_list": [
            step("lead", 2, SUBMITTED + 60), step("cashier", 14, SUBMITTED + 3600, kind=3),
            {"node_type": 2, "sp_status": 2, "sub_node_list": [{"userid": "boss", "sptime": SUBMITTED + 3600}]}]},
        "comments": [{"commentUserInfo": {"userid": "cashier"}, "commenttime": SUBMITTED + 3600,
                      "commentcontent": "已付", "media_id": ["m"]}],
        **values}}


def picture(wide, high, kind="JPEG"):
    buffer = BytesIO()
    Image.new("RGB", (wide, high), "gray").save(buffer, kind)
    return buffer.getvalue()


def paper(count):
    buffer = BytesIO()
    canvas = Canvas(buffer, pagesize=(595, 397))
    for _ in range(count):
        canvas.drawString(50, 200, "invoice")
        canvas.showPage()
    canvas.save()
    return buffer.getvalue()


def pages(content):
    return content.count(b"/Type /Page\n") or content.count(b"/Type /Page ")


class ApprovalFormTests(SimpleTestCase):
    def test_amounts_read_like_the_wecom_print(self):
        from decimal import Decimal
        self.assertEqual(money_text(Decimal("659")), "659.00元（陆佰伍拾玖圆）")
        self.assertEqual(money_text(Decimal("5600")), "5600.00元（伍仟陆佰圆）")
        self.assertEqual(money_text(Decimal("100.05")), "100.05元（壹佰圆零伍分）")
        self.assertEqual(money_text(Decimal("0")), "0.00元")

    def test_detail_table_adds_every_line_into_the_total(self):
        blocks = form_blocks([field("Table", "报销明细", stat_field=[{"id": "x"}], children=[
            expense_line("10.10", "一"), expense_line("", "没填金额", files=0), expense_line("20.20", "三")])])
        table, total = blocks
        self.assertEqual(table["heads"], ["发生时间", "费用金额", "费用说明", "附件"])
        self.assertEqual(table["rows"][0], ["2026/12/12", "10.10元（壹拾圆壹角）", "一", "2个附件"])
        self.assertEqual(table["rows"][1][1:], ["", "没填金额", ""])
        self.assertEqual((total["title"], total["text"]), ("总费用金额", "30.30元（叁拾圆叁角）"))

    def test_table_without_a_total_in_the_template_is_not_added_up(self):
        one, = form_blocks([field("Table", "采购明细", children=[expense_line("12.00", "一")])])
        self.assertEqual(one["amount"], 12)
        two, = form_blocks([field("Table", "采购明细", children=[expense_line("12.00", "一"), expense_line("3.00", "二")])])
        self.assertNotIn("amount", two)

    def test_bank_account_keeps_the_whole_number(self):
        table = form_blocks(PAYMENT)[4]
        self.assertEqual(table["rows"], [["个人账户", "测试员工", "6200 0000 0000 0000", "测试银行", "浙江省/金华市", "", "代付"]])

    def test_bank_account_left_empty_is_not_an_error(self):
        empty, odd = form_blocks([field("BankAccount", "收款账户", tips=[]), field("BankAccount", "收款账户", bank_account="?")])
        self.assertEqual((empty["kind"], empty["text"], odd["text"]), ("field", "", ELSEWHERE))

    def test_pictures_are_turned_upright_and_shrunk(self):
        exif = Image.Exif()
        exif[274] = 6  # 手机竖着拍的：存成横的，另记要转 90 度
        buffer = BytesIO()
        Image.new("RGB", (4000, 3000), "gray").save(buffer, "JPEG", exif=exif)
        kind, content = prepared("a.jpg", buffer.getvalue())
        self.assertEqual((kind, Image.open(BytesIO(content)).size), ("picture", (1200, 1600)))
        buffer = BytesIO()
        Image.new("RGBA", (300, 200), (0, 0, 0, 0)).save(buffer, "PNG")  # 透明底印出来要是白的
        picture_, = [Image.open(BytesIO(prepared("a.png", buffer.getvalue())[1]))]
        self.assertGreater(min(picture_.getpixel((10, 10))), 250)
        self.assertEqual(prepared("a.zip", b"PK"), ("other", b""))

    def test_qr_code_opens_this_slip(self):
        code, = _qr("202612010001").contents
        self.assertEqual(code.value, DETAIL_URL + "202612010001")

    def test_one_unreadable_field_does_not_lose_the_slip(self):
        blocks = form_blocks([field("Attendance", "时长", attendance={}), {"control": "Date", "title": named("日期"), "value": {"date": 3}},
                              field("Text", "藏起来的", text="x") | {"hidden": 1}, field("Tips", "说明"), field("Text", "事由", text="好")])
        self.assertEqual([row["text"] for row in blocks], [ELSEWHERE, ELSEWHERE, "好"])

    def test_steps_show_who_acted_and_old_slips_still_have_steps(self):
        steps, copied = process(slip()["info"])
        self.assertEqual([(row["kind"], row["status"], [p["user_id"] for p in row["people"]]) for row in steps],
                         [("审批", "已同意", ["lead"]), ("办理", "已办理", ["cashier"])])
        self.assertEqual(copied, [{"user_id": "boss", "at": SUBMITTED + 3600}])
        old = {"sp_record": [{"sp_status": 2, "details": [
            {"approver": {"userid": "lead"}, "sp_status": 2, "sptime": SUBMITTED, "speech": "行", "media_id": []}]}],
            "notifyer": [{"userid": "boss"}]}
        steps, copied = process(old)
        self.assertEqual((steps[0]["people"][0]["speech"], copied[0]["user_id"]), ("行", "boss"))


@override_settings(MODULE_ACCESS_ENABLED=True, ACCESS_MANAGEMENT_ENABLED=True,
                   WECOM_FERNET_KEYS=[Fernet.generate_key().decode()])
class ApprovalApiTests(ScopedActorMixin, APITestCase):
    def setUp(self):
        self.scoped_actor()
        self.config = WeComConfig.objects.create(enabled=True, corp_id="test-corp", secret_ciphertext="test-encrypted")
        self.enterContext(patch("apps.wecom.client.WeComClient._access_token", return_value="test-token"))
        self.member = self.enterContext(patch("apps.wecom.client.WeComClient.get_member",
                                              side_effect=WeComError("MEMBER_REJECTED", "查不到")))
        self.post = self.enterContext(patch("apps.wecom.client.WeComClient._post_json", side_effect=self.answer))
        self.slips, self.sent = {}, []
        WeComBinding.objects.create(corp_id="test-corp", user_id="worker.a", employee=self.scope_employee,
                                    member_name="旧称", source="MANUAL")
        WeComDepartmentMapping.objects.create(corp_id="test-corp", wecom_department_id=7, wecom_department_name="品质部")
        self.query = {"start": "2026-12-10", "end": "2026-12-16"}
        self.enterContext(patch("apps.wecom.approval_views.timezone.localdate", return_value=date(2026, 12, 30)))

    def answer(self, endpoint, _token, payload):
        self.sent.append((endpoint, payload))
        if endpoint != "oa/getapprovalinfo":
            return self.slips[payload["sp_no"]]
        only = [row["value"] for row in payload.get("filters", [])]
        found = [n for n, row in self.slips.items() if not only or str(row["info"]["sp_status"]) in only]
        at = int(payload["new_cursor"] or 0)  # 每页两张
        return {"errcode": 0, "sp_no_list": found[at:at + 2], "new_next_cursor": str(at + 2) if len(found) > at + 2 else ""}

    def put(self, *slips):
        self.slips.update({row["info"]["sp_no"]: row for row in slips})

    def sync(self):
        """返回列表和这次向企业微信读了哪几张的内容。"""
        self.sent.clear()
        response = self.client.post(ROOT, self.query, format="json")
        self.assertEqual(response.status_code, 200, response.content)
        return response.json()["data"], [p["sp_no"] for e, p in self.sent if e == "oa/getapprovaldetail"]

    def test_needs_its_own_permission(self):
        self.grant("finance.view_supplierpayment")
        self.assertEqual(self.client.get(ROOT, self.query).status_code, 403)
        self.assertEqual(self.client.post(ROOT, self.query, format="json").status_code, 403)
        self.assertEqual(self.client.post(PRINT, {"numbers": ["1"]}, format="json").status_code, 403)
        self.assertEqual(self.client.post(EXPORT, {**self.query, "numbers": ["1"]}, format="json").status_code, 403)
        self.assertEqual(self.sent, [])
        entry = next(row for row in catalog() if row["code"] == CODE)
        self.assertEqual((entry["available"], entry["module"], entry["scopes"]), (True, "finance", ("MODULE",)))
        self.grant(CODE)
        self.assertEqual(self.client.get(ROOT, self.query).status_code, 200)

    def test_bad_dates_and_numbers_never_reach_wecom(self):
        self.grant(CODE)
        for change in ({"start": ""}, {"end": "2026-12-31"}, {"start": "2026-02-30"}, {"start": "2026-11-15"}, {"user": "x"}):
            self.assertEqual(self.client.get(ROOT, {**self.query, **change}).status_code, 400, change)
            self.assertEqual(self.client.post(ROOT, {**self.query, **change}, format="json").status_code, 400, change)
        for numbers in ([], ["a b"], [str(n) for n in range(101)]):
            self.assertEqual(self.client.post(PRINT, {"numbers": numbers}, format="json").status_code, 400)
        self.assertEqual(self.sent, [])
        self.query = {"start": "2026-11-30", "end": "2026-12-30"}
        self.sync()
        sent = self.sent[0][1]
        self.assertEqual(int(sent["endtime"]) - int(sent["starttime"]), 31 * 86400 - 1)

    def test_list_shows_every_status_of_expense_and_payment(self):
        self.grant(CODE)
        self.put(slip(), slip("202612010002", "请假", [field("Textarea", "请假事由", text="private-sick-leave")]),
                 slip("202612010003", "付款", PAYMENT, sp_status=1), slip("202612010004", sp_status=3))
        rows, _ = self.sync()
        self.assertNotIn("private-sick-leave", str(rows))
        self.assertNotIn("6200", str(rows))
        self.assertEqual([(row["id"], row["status"], row["printable"]) for row in rows], [
            ("202612010004", "已驳回", False), ("202612010003", "审批中", False), ("202612010001", "已通过", True)])
        self.assertEqual(rows[-1], {
            "id": "202612010001", "type": "报销", "applicant": self.scope_employee.display_name, "department": "品质部",
            "reason": "购买材料", "attachments": 3, "amount": "659.00", "submitted_at": SUBMITTED, "status": "已通过", "printable": True,
            "passed_at": SUBMITTED + 3600, "printed_at": None, "printed_by": ""})
        self.assertIsNone(rows[1]["passed_at"])

    def test_saved_slips_are_not_read_again(self):
        self.grant(CODE)
        self.put(slip(), slip("202612010002", "请假"), slip("202612010003", "付款", PAYMENT, sp_status=1))
        rows, read = self.sync()
        self.assertEqual(len(read), 3)
        self.sent.clear()
        saved = self.client.get(ROOT, self.query)
        self.assertIn("no-store", saved["Cache-Control"])
        self.assertEqual((saved.json()["data"], self.sent), (rows, []))
        # 只重读还没批完的，请假也不再读
        self.put(slip("202612010003", "付款", PAYMENT), slip("202612010005"))
        rows, read = self.sync()
        self.assertEqual(sorted(read), ["202612010003", "202612010005"])
        self.assertEqual({row["status"] for row in rows}, {"已通过"})
        self.assertEqual(self.sync()[1], [])
        # 通过以后又撤销的要跟着变，变过就不再读
        self.put(slip(sp_status=6))
        rows, read = self.sync()
        self.assertEqual((read, rows[-1]["status"], rows[-1]["printable"]), (["202612010001"], "通过后撤销", False))
        self.assertEqual(self.sync()[1], [])

    def test_remarks_added_after_passing_are_picked_up(self):
        self.grant(CODE)
        self.put(slip(comments=[]))
        self.sync()
        saved = WeComApproval.objects.filter(number="202612010001")
        finished = datetime.fromtimestamp(SUBMITTED + 3600, dt_timezone.utc)
        self.put(slip())
        # 批完一小时存的那份，备注还没补上；现在再查要重读一次
        saved.update(updated_at=finished + timedelta(hours=1))
        self.assertEqual(self.sync()[1], ["202612010001"])
        self.assertIn("已付", str(opened(saved.get())["comments"]))
        self.assertEqual(self.sync()[1], [])
        # 刚批完的，一小时里只读一次
        with patch("apps.wecom.approval_services.timezone") as clock:
            clock.now.return_value = finished + timedelta(hours=2)
            saved.update(updated_at=finished + timedelta(minutes=90))
            self.assertEqual(self.sync()[1], [])
            saved.update(updated_at=finished + timedelta(minutes=50))
            self.assertEqual(self.sync()[1], ["202612010001"])

    def test_saved_content_is_encrypted_and_leave_is_not_kept(self):
        self.grant(CODE)
        self.put(slip("202612010002", "请假", [field("Textarea", "请假事由", text="private")]), slip("202612010003", "付款", PAYMENT))
        self.sync()
        leave = WeComApproval.objects.get(number="202612010002")
        self.assertEqual((leave.type, leave.status, leave.submitted_at, leave.content_ciphertext), ("", None, None, ""))
        self.assertNotIn("6200", WeComApproval.objects.get(number="202612010003").content_ciphertext)
        # 换了密钥解不开的重读一次就好
        with override_settings(WECOM_FERNET_KEYS=[Fernet.generate_key().decode()]):
            self.assertEqual(self.client.get(ROOT, self.query).json()["data"], [])
            rows, read = self.sync()
            self.assertEqual((read, len(rows)), (["202612010003"], 1))

    def test_what_was_read_before_a_failure_is_kept(self):
        self.grant(CODE)
        self.put(slip(), slip("202612010003", "付款", PAYMENT))
        broken = self.slips["202612010003"]
        self.slips["202612010003"] = {"errcode": 45009}
        self.slips["202612010003"]["info"] = broken["info"]
        with patch("apps.wecom.approval_services.BATCH", 1):
            response = self.client.post(ROOT, self.query, format="json")
        self.assertEqual(response.status_code, 502)
        self.assertEqual([row["id"] for row in self.client.get(ROOT, self.query).json()["data"]], ["202612010001"])

    def test_saved_slips_show_even_when_wecom_is_off(self):
        self.grant(CODE)
        self.put(slip())
        self.sync()
        WeComConfig.objects.update(enabled=False)
        self.assertEqual(len(self.client.get(ROOT, self.query).json()["data"]), 1)
        self.assertEqual(self.client.post(ROOT, self.query, format="json").status_code, 503)

    def test_department_shows_its_parent(self):
        self.grant(CODE)
        self.put(slip(), slip("202612010003", "付款", PAYMENT, applyer={"userid": "worker.a", "partyid": "9"}))
        now = timezone.now()
        WeComDirectorySnapshot.objects.create(
            corp_id="test-corp", config_etag="x", fetched_at=now - timedelta(days=40), expires_at=now - timedelta(days=39),
            directory={"departments": [{"id": 1, "name": "公司", "parentid": 0}, {"id": 5, "name": "技术品质部", "parentid": 1},
                                       {"id": 7, "name": "品质部", "parentid": 5}, {"id": 9, "name": "仓库", "parentid": 1}]})
        rows, _ = self.sync()
        self.assertEqual([row["department"] for row in rows], ["仓库", "技术品质部/品质部"])

    def test_print_uses_saved_slips_and_remembers_who_printed(self):
        self.grant(CODE)
        self.put(slip(), slip("202612010003", "付款", PAYMENT))
        self.sync()
        self.sent.clear()
        response = self.client.post(PRINT, {"numbers": ["202612010003", "202612010001", "202612010003"]}, format="json")
        self.assertEqual((response.status_code, response["Content-Type"]), (200, "application/pdf"))
        self.assertTrue(response.content.startswith(b"%PDF"))
        self.assertEqual((pages(response.content), self.sent), (2, []))
        logs = AuditLog.objects.filter(object_type="WECOM_APPROVAL")
        self.assertEqual({log.after_data["number"] for log in logs}, {"202612010001", "202612010003"})
        self.assertNotIn("6200", str([log.after_data for log in logs]))
        rows = self.client.get(ROOT, self.query).json()["data"]
        self.assertTrue(all(row["printed_at"] and row["printed_by"] == self.scope_employee.display_name for row in rows))

    def test_purchases_and_loans_can_be_printed_too(self):
        self.grant(CODE)
        lines = [{"list": [field("Text", "物品名称", text="扳手"), field("Number", "数量", new_number="2"),
                           field("Money", "金额", new_money="36")]}]
        self.put(slip("202612010011", "采购", [field("Text", "采购", text="车间工具"), field("Table", "采购明细", children=lines)]),
                 slip("202612010012", "零星采购", [field("Text", "申请事由", text="补货"), field("Table", "采购明细", children=lines)]),
                 slip("202612010013", "借款", [field("Textarea", "借款事由", text="出差"), field("Money", "借款金额", new_money="500")]))
        rows, _ = self.sync()
        self.assertEqual({row["type"]: (row["reason"], row["amount"]) for row in rows},
                         {"采购": ("车间工具", "36.00"), "零星采购": ("补货", "36.00"), "借款": ("出差", "500.00")})
        response = self.client.post(PRINT, {"numbers": [row["id"] for row in rows]}, format="json")
        self.assertEqual((response.status_code, pages(response.content)), (200, 3))

    def with_files(self, **files):
        """企业微信里的附件：编号 → （文件名，内容）。返回记下载了哪些的清单。"""
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.enterContext(override_settings(MEDIA_ROOT=folder.name))
        self.folder, downloads = folder.name, []

        def media(_client, media_id):
            downloads.append(media_id)
            if media_id not in files:
                raise WeComError("APPROVAL_FILE_GONE", "没有了")
            return files[media_id]
        self.enterContext(patch("apps.wecom.approval_client.ApprovalClient.media", media))
        return downloads

    def test_attachments_follow_their_own_slip(self):
        from pypdf import PdfReader
        self.grant(CODE)
        downloads = self.with_files(f0=("收据.jpg", picture(900, 1200)), f1=("截图.png", picture(1200, 700, "PNG")),
                                    m=("付款.png", picture(400, 1600, "PNG")), one=("发票.pdf", paper(2)))
        self.put(slip(), slip("202612010003", "付款", PAYMENT, comments=[]))
        self.sync()
        query = {"numbers": ["202612010001", "202612010003"], "attachments": True}
        response = self.client.post(PRINT, query, format="json")
        self.assertEqual(response.status_code, 200)
        texts = ["".join(page.extract_text().split()) for page in PdfReader(BytesIO(response.content)).pages]
        # 报销单、两张图一页、长截图一页，然后才是付款单和它的两页发票
        self.assertEqual(len(texts), 6)
        for index, words in enumerate(("审批编号：202612010001", "202612010001附件1/3", "202612010001附件3/3",
                                       "审批编号：202612010003", "202612010003附件1/1", "202612010003附件1/1")):
            self.assertIn(words, texts[index])
        self.assertIn("202612010001附件2/3", texts[1])
        self.assertEqual(sorted(downloads), ["f0", "f1", "m", "one"])
        # 再打一次不重新下载，存在磁盘上的看不出内容
        self.assertEqual(self.client.post(PRINT, query, format="json").status_code, 200)
        self.assertEqual(len(downloads), 4)
        stored = [path.read_bytes() for path in Path(self.folder).rglob("*") if path.is_file()]
        self.assertEqual(len(stored), 4)
        self.assertFalse(any(b"JFIF" in content or b"%PDF" in content for content in stored))

    def test_attachments_that_cannot_be_printed_are_listed(self):
        from pypdf import PdfReader
        self.grant(CODE)
        downloads = self.with_files(f0=("明细.xlsx", b"PK\x03\x04"), f1=("坏的.pdf", b"%PDF-1.4 broken"))
        self.put(slip())
        self.sync()
        query = {"numbers": ["202612010001"], "attachments": True}
        response = self.client.post(PRINT, query, format="json")
        page, = PdfReader(BytesIO(response.content)).pages
        text = "".join(page.extract_text().split())
        for words in ("附件1/3明细.xlsx：这种格式打不了", "附件2/3坏的.pdf：文件打不开", "附件3/3：企业微信里已经没有了"):
            self.assertIn(words, text)
        self.client.post(PRINT, query, format="json")
        self.assertEqual(sorted(downloads), ["f0", "f1", "m", "m"])  # 没拿到的下次再试

    def test_failed_download_stops_the_print(self):
        self.grant(CODE)
        self.put(slip())
        self.sync()
        with patch("apps.wecom.approval_client.ApprovalClient.media", side_effect=WeComError("APPROVAL_FILE_FAILED", "附件没有下载下来")):
            response = self.client.post(PRINT, {"numbers": ["202612010001"], "attachments": True}, format="json")
        self.assertEqual(response.status_code, 502)
        self.assertFalse(AuditLog.objects.filter(object_type="WECOM_APPROVAL").exists())
        many = {"numbers": [str(n) for n in range(31)], "attachments": True}
        self.assertEqual(self.client.post(PRINT, many, format="json").status_code, 400)

    def test_slips_saved_before_attachments_are_read_once_more(self):
        self.grant(CODE)
        self.put(slip())
        self.sync()
        saved = WeComApproval.objects.get()
        content = opened(saved)
        del content["files"]
        saved.content_ciphertext = encrypt_secret(json.dumps(content))
        saved.save()
        self.assertEqual(self.sync()[1], ["202612010001"])
        self.assertEqual(self.sync()[1], [])

    def test_export_lists_every_row_and_adds_each_type_apart(self):
        self.grant(CODE)
        goods = [{"list": [field("Text", "物品名称", text="=1+1"), field("Number", "数量", new_number="2"),
                           field("Money", "金额", new_money="36")]}]
        self.put(slip(), slip("202612010003", "付款", PAYMENT), slip("202612010004", sp_status=3),
                 slip("202612010011", "采购", [field("Text", "采购", text="工具"), field("Table", "采购明细", children=goods)]))
        rows, _ = self.sync()
        self.client.post(PRINT, {"numbers": ["202612010001"]}, format="json")
        self.sent.clear()
        response = self.client.post(EXPORT, {**self.query, "numbers": [row["id"] for row in rows]}, format="json")
        self.assertEqual((response.status_code, self.sent), (200, []))
        book = load_workbook(BytesIO(response.content))
        self.assertEqual(book.sheetnames, ["明细", "按部门", "按人"])
        heads, *lines = book["明细"].iter_rows(values_only=True)
        found = {line[0]: dict(zip(heads, line, strict=True)) for line in lines}
        self.assertEqual(list(found), [row["id"] for row in rows])
        expense, payment, goods_row = (found[f"2026120100{n}"] for n in ("01", "03", "11"))
        self.assertEqual((expense["金额"], expense["明细"], expense["打印人"]),
                         (659, "快递 109元 / 胶带 433元", self.scope_employee.display_name))
        self.assertEqual(expense["提交时间"], datetime(2026, 12, 12))
        self.assertEqual((payment["收款人"], payment["金额"], payment["打印时间"]), ("测试员工", 5600, None))
        self.assertEqual(goods_row["明细"], "=1+1 数量2")
        self.assertEqual(book["明细"].cell(list(found).index("202612010011") + 2, 6).data_type, "s")  # 不当公式算
        self.assertNotIn("6200", str(lines))
        # 已驳回的在明细里，不进汇总；各类型分开加
        note, heads, *lines = book["按人"].iter_rows(values_only=True)
        self.assertIn("只算已通过的", note[0])
        self.assertEqual(heads, ("部门", "申请人", "报销张数", "报销金额", "付款张数", "付款金额", "采购张数", "采购金额"))
        self.assertEqual(lines, [("品质部", self.scope_employee.display_name, 1, 659, 1, 5600, 1, 36),
                                 ("合计", None, 1, 659, 1, 5600, 1, 36)])
        self.assertEqual([line[0] for line in book["按部门"].iter_rows(min_row=3, values_only=True)], ["品质部", "合计"])
        self.assertEqual(AuditLog.objects.get(action="EXPORT").after_data["count"], 4)
        self.assertEqual(self.client.post(EXPORT, {**self.query, "numbers": ["9"]}, format="json").status_code, 400)

    def test_export_with_nothing_passed_still_opens(self):
        self.grant(CODE)
        self.put(slip(sp_status=1))
        self.sync()
        response = self.client.post(EXPORT, {**self.query, "numbers": ["202612010001"]}, format="json")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(load_workbook(BytesIO(response.content))["按部门"]["A3"].value, "合计")

    def test_withdrawn_or_other_slips_are_not_printed(self):
        self.grant(CODE)
        self.put(slip(), slip("202612010002", "请假"), slip("202612010003", sp_status=1), slip("202612010004", sp_status=6))
        self.sync()
        for number in ("202612010002", "202612010003", "202612010004", "202612010009"):
            response = self.client.post(PRINT, {"numbers": ["202612010001", number]}, format="json")
            self.assertEqual(response.status_code, 400)
            self.assertIn(number, response.content.decode())
        self.assertFalse(AuditLog.objects.filter(object_type="WECOM_APPROVAL").exists())

    def test_wecom_refusal_is_explained(self):
        self.grant(CODE)
        for code, words in ((301055, "可调用接口的应用"), (45009, "过一分钟"), (50001, "")):
            self.post.side_effect = None
            self.post.return_value = {"errcode": code}
            response = self.client.post(ROOT, self.query, format="json")
            self.assertEqual(response.status_code, 502)
            self.assertIn(words, response.json()["error"]["message"])

    def test_print_needs_csrf(self):
        self.grant(CODE)
        session = APIClient(enforce_csrf_checks=True)
        session.force_login(self.scope_user)
        self.assertEqual(session.post(PRINT, {"numbers": ["1"]}, format="json").status_code, 403)

    def test_long_slip_runs_onto_more_pages(self):
        self.grant(CODE)
        lines = [expense_line("1.00", "说明很长" * 40) for _ in range(40)]
        self.put(slip(contents=[field("Table", "报销明细", children=lines), field("Textarea", "备注", text="很长\n" * 200)]))
        self.sync()
        response = self.client.post(PRINT, {"numbers": ["202612010001"]}, format="json")
        self.assertEqual(response.status_code, 200)
        self.assertGreater(pages(response.content), 3)

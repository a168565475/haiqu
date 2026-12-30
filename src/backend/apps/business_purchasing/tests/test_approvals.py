"""货款走钉钉审批。钉钉是假的，不碰外网；密钥、人、编号都是编的。"""
import json
from urllib.error import URLError
from urllib.parse import parse_qs, urlsplit
from unittest.mock import patch

from cryptography.fernet import Fernet
from django.test import override_settings

from apps.audit.models import AuditLog
from apps.business_purchasing import approvals, ding_api
from apps.business_purchasing.models import BizApproval, BizApprovalForm, BizDingPerson, BizOrder, BizOrderAttachment, BizPayment
from apps.files.models import BusinessFile

from .support import ROOT
from .test_money import TODAY, MoneyCase

SECRET = "fake-secret-" + "c3" * 20
PROCESS = "PROC-TEST-1"


def item(component, key, label, required=True, **props):
    return {"componentName": component, "props": {"id": key, "label": label, "required": required, **props}}


ITEMS = [
    item("TextField", "f1", "合同编号"), item("MoneyField", "f2", "金额（元）"), item("DDDateField", "f3", "日期", False, format="yyyy-MM-dd"),
    item("DDSelectField", "f4", "付款类型", options=['{"key":"option_0","value":"预付款"}', '{"key":"option_1","value":"货款"}']),
    item("InnerContactField", "f5", "经办人", False), item("DepartmentField", "f6", "部门", False),
    item("DDAttachment", "f7", "附件", False), {"componentName": "TextNote", "props": {"id": "n1", "content": "说明"}},
    {**item("TableField", "t1", "明细", False), "children": [item("TextField", "c1", "收款人"), item("NumberField", "c2", "数额", False)]},
]
MAPPING = {
    "f1": {"source": "order_no"}, "f2": {"source": "amount"}, "f3": {"source": "today"},
    "f4": {"source": "by_kind", "choices": {"DEPOSIT": "预付款", "BALANCE": "货款"}}, "f5": {"source": "me"}, "f6": {"source": "my_department"},
    "t1/c1": {"source": "supplier"}, "t1/c2": {"source": "amount"},
}


class FakeDing:
    """假的钉钉：记住发起的审批单；fail 里放着的，轮到那个接口就照着出错。"""

    def __init__(self):
        self.items, self.instances, self.calls, self.fail = ITEMS, {}, [], {}

    def __call__(self, method, url, payload=None, headers=None):
        path, query = urlsplit(url).path, parse_qs(urlsplit(url).query)
        name = {"/v1.0/oauth2/accessToken": "token", "/v1.0/workflow/forms/schemas/processCodes": "form", "/topapi/v2/user/getbymobile": "mobile",
                "/topapi/v2/user/get": "user", "/v1.0/workflow/processes/instanceIds/query": "recent",
                "/v1.0/workflow/processInstances/terminate": "terminate",
                "/topapi/v2/department/listsubid": "departments", "/topapi/v2/user/list": "members"}.get(path) or ("start" if method == "POST" else "instance")
        self.calls.append(name)
        failure = self.fail.get(name)
        if isinstance(failure, Exception):
            raise failure
        if failure:
            return failure
        return getattr(self, name)(payload, query)

    def token(self, payload, query):
        return 200, {"accessToken": "fake-token", "expireIn": 7200}

    def form(self, payload, query):
        return 200, {"result": {"name": "付款申请", "schemaContent": {"title": "付款申请", "items": self.items}}}

    def mobile(self, payload, query):
        return 200, {"errcode": 0, "result": {"userid": "u-" + payload["mobile"][-4:]}} if payload["mobile"] != "13900000000" else {"errcode": 60121}

    def user(self, payload, query):
        return 200, {"errcode": 0, "result": {"dept_id_list": [1]}}

    def departments(self, payload, query):
        return 200, {"errcode": 0, "result": {"dept_id_list": {1: [10, 20], 10: [11]}.get(payload["dept_id"], [])}}

    def members(self, payload, query):
        pages = {1: [["老板"]], 10: [["业务甲 Amy"], ["同名人"]], 11: [["同名人", "外人"]]}
        if payload["dept_id"] not in pages:
            return 200, {"errcode": 50004}
        page, more = pages[payload["dept_id"]][payload["cursor"]], payload["cursor"] + 1 < len(pages[payload["dept_id"]])
        return 200, {"errcode": 0, "result": {"has_more": more, "next_cursor": payload["cursor"] + 1,
                                              "list": [{"userid": f"d{payload['dept_id']}-{payload['cursor']}-{index}", "name": name} for index, name in enumerate(page)]}}

    def start(self, payload, query):
        pk = f"inst-{len(self.instances) + 1}"
        self.instances[pk] = {"status": "RUNNING", "result": "", "formComponentValues": payload["formComponentValues"], "asked": payload}
        return 200, {"instanceId": pk}

    def instance(self, payload, query):
        return 200, {"result": self.instances[query["processInstanceId"][0]]}

    def recent(self, payload, query):
        return 200, {"result": {"list": list(self.instances)}}

    def terminate(self, payload, query):
        self.instances[payload["processInstanceId"]]["status"] = "TERMINATED"
        return 200, {"result": True}


@override_settings(WECOM_FERNET_KEYS=[Fernet.generate_key().decode()])
class ApprovalTests(MoneyCase):
    def setUp(self):
        super().setUp()
        self.manager = self.person("主管", {"manage_bizsettings": "MODULE"})
        self.ding = FakeDing()
        ding_api._tokens.clear()
        fake = patch.object(ding_api, "_http", side_effect=self.ding)
        fake.start()
        self.addCleanup(fake.stop)

    def put(self, path, data):
        return self.post(self.manager, path, data, method="put")

    def save(self, **changes):
        return self.put("approval-form/", {"enabled": False, "client_id": "ding-test", "process_code": PROCESS, "mapping": MAPPING, **changes})

    def ready(self):
        self.assertEqual(self.save(secret=SECRET).status_code, 200)
        self.assertEqual(self.post(self.manager, "approval-form/read/").status_code, 200)
        self.put("approval-people/", {"people": [{"employee_id": str(self.follower.employee.pk), "mobile": "13800001111"},
                                                 {"employee_id": str(self.boss.employee.pk), "mobile": "13800002222"}]})
        done = self.save(enabled=True)
        self.assertEqual(done.status_code, 200, done.data)

    def ask(self, **changes):
        pk = self.signed(self.follower, **changes)
        done = self.apply(self.follower, pk)
        self.assertEqual(done.status_code, 200, done.data)
        return pk, done.data["data"]["payments"][0]["id"]

    def again(self):
        """时间到了，再跑一轮。"""
        BizApproval.objects.update(next_attempt_at=None, checked_at=None)
        approvals.run()

    def row(self, payment):
        return next(row for row in self.finance.get(f"{ROOT}payments/?status={BizPayment.objects.get(pk=payment).status}").data["data"] if row["id"] == payment)

    def test_setting_it_up(self):
        self.assertEqual(self.post(self.manager, "approval-form/read/").status_code, 400)
        self.assertEqual(self.save(secret=SECRET, enabled=True).data["data"]["enabled"], False)
        read = self.post(self.manager, "approval-form/read/").data["data"]
        self.assertEqual((read["form_name"], [row["name"] for row in read["fields"]]), ("付款申请", ["合同编号", "金额（元）", "日期", "付款类型", "经办人", "部门", "附件", "明细"]))
        self.assertEqual(read["fields"][3]["options"], ["预付款", "货款"])
        self.assertIn("合同编号", str(self.save(enabled=True, mapping={}).data))
        self.assertEqual(self.save(mapping={"f2": {"source": "supplier"}}).status_code, 400)
        half = {**MAPPING, "f4": {"source": "by_kind", "choices": {"DEPOSIT": "预付款"}}}
        self.assertEqual(self.save(enabled=True, mapping=half).status_code, 400)
        self.assertEqual(self.save(enabled=True, mapping={key: rule for key, rule in MAPPING.items() if key != "t1/c1"}).status_code, 400)
        done = self.save(enabled=True)
        self.assertEqual((done.data["data"]["enabled"], done.data["data"]["problems"]), (True, []))
        for text in (str(done.data), BizApprovalForm.objects.get().secret_ciphertext, str(list(AuditLog.objects.values_list("after_data", flat=True)))):
            self.assertNotIn("c3c3", text)
        self.assertEqual(self.follower.get(f"{ROOT}approval-form/").status_code, 403)

    def test_form_changed_in_dingtalk(self):
        self.ready()
        self.ding.items = [*ITEMS, item("DDAttachment", "f9", "发票照片")]
        read = self.post(self.manager, "approval-form/read/").data["data"]
        self.assertEqual((read["enabled"], len(read["mapping"])), (False, len(MAPPING)))
        self.assertIn("发票照片", read["problems"][0])

    def test_payment_suites_cannot_be_used(self):
        """付款总额在钉钉的付款套件里：不能只看外面的格子就当能发，发出去会没有金额。"""
        self.ready()
        self.ding.items = [*ITEMS, {"componentName": "DDBizSuite", "props": {"id": "s1"}, "children": [
            item("MoneyField", "s2", "付款总额"), item("InvoiceField", "s3", "发票", False)]}]
        read = self.post(self.manager, "approval-form/read/").data["data"]
        self.assertEqual((read["enabled"], read["fields"][-1]["name"], read["fields"][-1]["fillable"]), (False, "付款总额", False))
        self.assertIn("另建一张", read["problems"][0])
        self.assertEqual(self.save(enabled=True).status_code, 400)

    def test_people_are_checked_against_dingtalk(self):
        self.save(secret=SECRET)
        me = str(self.follower.employee.pk)
        self.assertEqual(self.put("approval-people/", {"people": [{"employee_id": me, "mobile": "123"}]}).status_code, 400)
        done = self.put("approval-people/", {"people": [{"employee_id": me, "mobile": "13900000000"}]}).data["data"]
        self.assertEqual((done["missing"], done["people"][0]["found"]), (["跟单甲：钉钉里没有这个手机号"], False))
        done = self.put("approval-people/", {"people": [{"employee_id": me, "mobile": "13800001111"}]}).data["data"]
        self.assertEqual((done["missing"], done["people"][0]["found"]), ([], True))
        self.assertEqual(BizDingPerson.objects.get().ding_department, "-1")
        self.assertEqual(self.put("approval-people/", {"people": []}).data["data"]["people"], [])

    def test_approved_in_dingtalk_then_paid(self):
        self.ready()
        _order, payment = self.ask()
        self.assertEqual((self.row(payment)["status_label"], self.ding.instances), ("发送中", {}))
        approvals.run()
        asked = self.ding.instances["inst-1"]["asked"]
        self.assertEqual((asked["processCode"], asked["originatorUserId"], asked["deptId"]), (PROCESS, "u-1111", -1))
        values = {row["name"]: row["value"] for row in asked["formComponentValues"]}
        self.assertEqual(values, {
            "合同编号": "T26001", "金额（元）": "1000.20", "日期": TODAY, "付款类型": "预付款", "经办人": '["u-1111"]', "部门": "-1",
            "明细": json.dumps([[{"name": "收款人", "value": "一号工厂有限公司"}, {"name": "数额", "value": "1000.20"}]], ensure_ascii=False)})
        self.assertEqual(self.row(payment)["status_label"], "钉钉在批")
        self.assertNotIn("approve", self.boss.get(f"{ROOT}payments/").data["data"][0]["allowed_actions"])
        self.assertEqual(self.act(self.boss, payment, "approve").status_code, 409)
        self.again()
        self.assertEqual(self.row(payment)["status"], "PENDING")
        self.ding.instances["inst-1"].update(status="COMPLETED", result="agree", operationRecords=[{"userId": "u-2222", "result": "AGREE"}])
        self.again()
        row = self.row(payment)
        self.assertEqual((row["status"], row["status_label"], row["decided_by"], row["in_dingtalk"]), ("APPROVED", "等付款", "审批人", True))
        self.assertEqual(self.act(self.finance, payment, "pay", paid_on=TODAY).status_code, 200)
        self.ding.calls.clear()
        self.again()
        self.assertEqual(self.ding.calls, [])

    def test_signed_contract_goes_along_as_pictures(self):
        self.ding.items = [*ITEMS, item("DDPhotoField", "f8", "盖章合同")]
        mapping = {**MAPPING, "f8": {"source": "signed_contract"}}
        self.save(secret=SECRET)
        self.post(self.manager, "approval-form/read/")
        self.put("approval-people/", {"people": [{"employee_id": str(self.follower.employee.pk), "mobile": "13800001111"}]})
        self.assertEqual(self.save(enabled=True, mapping=mapping).status_code, 200)
        pk = self.signed(self.follower)
        self.assertIn("盖章合同", str(self.apply(self.follower, pk).data))
        for name in ("一.png", "二.png"):
            file = BusinessFile.objects.get(pk=self.upload(self.follower, name).data["data"]["id"])
            BizOrderAttachment.objects.create(order_id=pk, file=file, use="SIGNED", contract_version=1)
        self.assertEqual(self.apply(self.follower, pk).status_code, 200)
        approvals.run()
        values = {row["name"]: row["value"] for row in self.ding.instances["inst-1"]["formComponentValues"]}
        urls = json.loads(values["盖章合同"])
        self.assertEqual(len(urls), 2)
        self.assertEqual(self.client.get(urlsplit(urls[0]).path).status_code, 200)

    def test_refused_or_revoked_in_dingtalk(self):
        self.ready()
        order, payment = self.ask()
        approvals.run()
        self.ding.instances["inst-1"].update(status="COMPLETED", result="refuse", operationRecords=[{"userId": "x", "result": "REFUSE", "remark": "金额不对"}])
        self.again()
        self.assertEqual((BizPayment.objects.get().status, BizPayment.objects.get().reason), ("REJECTED", "金额不对"))
        self.assertEqual(self.apply(self.follower, order).status_code, 200)
        approvals.run()
        self.ding.instances["inst-2"]["status"] = "TERMINATED"
        self.again()
        self.assertEqual(BizPayment.objects.filter(status="WITHDRAWN", reason="在钉钉里撤销了").count(), 1)

    def test_no_answer_looks_first_and_never_sends_two(self):
        self.ready()
        self.ask()
        real = self.ding.start
        with patch.object(self.ding, "start", side_effect=lambda payload, query: (real(payload, query), (_ for _ in ()).throw(TimeoutError()))[0]):
            approvals.run()
        self.assertEqual((BizApproval.objects.get().status, len(self.ding.instances)), ("WAITING", 1))
        self.again()
        self.assertEqual((BizApproval.objects.get().instance_id, len(self.ding.instances)), ("inst-1", 1))

    def test_no_answer_and_really_not_there(self):
        self.ready()
        self.ask()
        self.ding.fail["start"] = TimeoutError()
        approvals.run()
        del self.ding.fail["start"]
        self.again()
        self.assertEqual((BizApproval.objects.get().status, len(self.ding.instances)), ("RUNNING", 1))

    def test_no_answer_and_something_else_is_there(self):
        self.ready()
        _order, payment = self.ask()
        self.ding.fail["start"] = TimeoutError()
        approvals.run()
        del self.ding.fail["start"]
        self.ding.instances["other"] = {"status": "RUNNING", "formComponentValues": [{"name": "合同编号", "value": "别的"}]}
        self.again()
        self.assertEqual((BizApproval.objects.get().status, len(self.ding.instances)), ("FAILED", 1))
        self.assertIn("到钉钉看一眼", self.row(payment)["approval_error"])

    def test_refused_by_dingtalk_then_fixed_and_resent(self):
        self.ready()
        _order, payment = self.ask()
        self.ding.fail["start"] = (400, {"code": "formConverterError", "message": "表单数据校验失败，失败控件：合同编号"})
        approvals.run()
        row = self.row(payment)
        self.assertEqual(row["status_label"], "没发成")
        self.assertIn("失败控件：合同编号", row["approval_error"])
        self.assertIn("resend", row["allowed_actions"])
        del self.ding.fail["start"]
        self.save(enabled=True, mapping={**MAPPING, "f1": {"source": "fixed", "text": "改过了"}})
        self.assertEqual(self.act(self.follower, payment, "resend").status_code, 200)
        approvals.run()
        self.assertEqual(self.ding.instances["inst-1"]["formComponentValues"][0]["value"], "改过了")
        self.assertEqual(self.act(self.follower, payment, "resend").status_code, 409)

    def test_offline_is_retried_by_itself(self):
        self.ready()
        self.ask()
        self.ding.fail["start"] = URLError("没有网")
        approvals.run()
        self.assertEqual((BizApproval.objects.get().status, BizApproval.objects.get().unsure_since), ("WAITING", None))
        del self.ding.fail["start"]
        self.again()
        self.assertEqual(BizApproval.objects.get().status, "RUNNING")

    def test_withdraw(self):
        self.ready()
        order, payment = self.ask()
        self.assertEqual(self.act(self.follower, payment, "withdraw").status_code, 200)
        self.again()
        self.assertEqual((self.ding.instances, "terminate" in self.ding.calls), ({}, False))
        payment = self.apply(self.follower, order).data["data"]["payments"][0]["id"]
        approvals.run()
        self.ding.fail["terminate"] = (400, {"code": "aflowProcessInstStatusException", "message": "x"})
        refused = self.act(self.follower, payment, "withdraw")
        self.assertEqual((refused.status_code, BizPayment.objects.get(pk=payment).status), (409, "PENDING"))
        self.assertIn("15 秒", str(refused.data))
        del self.ding.fail["terminate"]
        self.assertEqual(self.act(self.follower, payment, "withdraw").status_code, 200)
        self.assertEqual(self.ding.instances["inst-1"]["status"], "TERMINATED")

    def test_deleting_the_order_also_stops_dingtalk(self):
        self.ready()
        order, _payment = self.ask()
        approvals.run()
        self.ding.fail["terminate"] = URLError("没有网")
        etag = self.follower.get(f"{ROOT}orders/{order}/")["ETag"]
        done = self.post(self.follower, f"orders/{order}/", etag=etag, method="delete")
        self.assertEqual((done.status_code, BizOrder.objects.count()), (200, 0))
        self.assertIn("还没撤掉", done.data["data"]["notice"])
        del self.ding.fail["terminate"]
        self.again()
        self.assertEqual((self.ding.instances["inst-1"]["status"], BizApproval.objects.get().status), ("TERMINATED", "FINISHED"))
        order, _payment = self.ask(order_no="T2")
        etag = self.follower.get(f"{ROOT}orders/{order}/")["ETag"]
        self.assertEqual(self.post(self.follower, f"orders/{order}/", etag=etag, method="delete").status_code, 204)
        self.again()
        self.assertEqual(len(self.ding.instances), 1)

    def test_what_is_missing_is_said_when_applying(self):
        self.ready()
        BizDingPerson.objects.all().delete()
        pk = self.signed(self.follower)
        self.assertIn("还不知道你是钉钉里的谁", str(self.apply(self.follower, pk).data))
        self.put("approval-people/", {"people": [{"employee_id": str(self.follower.employee.pk), "mobile": "13800001111"}]})
        self.save(enabled=True, mapping={**MAPPING, "f1": {"source": "note"}})
        self.assertIn("合同编号", str(self.apply(self.follower, pk).data))
        self.assertEqual(self.apply(self.follower, pk, note="有了").status_code, 200)

    def test_turned_off_goes_back_to_erp_but_finishes_what_was_sent(self):
        self.ready()
        _order, payment = self.ask()
        approvals.run()
        self.save(enabled=False)
        other = self.apply(self.follower, self.signed(self.follower, order_no="T2")).data["data"]["payments"][0]
        self.assertEqual((other["status_label"], self.act(self.boss, other["id"], "approve").status_code), ("等审批", 200))
        self.ding.instances["inst-1"].update(status="COMPLETED", result="agree")
        self.again()
        self.assertEqual(BizPayment.objects.get(pk=payment).status, "APPROVED")
        BizApprovalForm.objects.update(secret_ciphertext="", enabled=True)  # 本机同步正式站数据以后就是这样
        self.assertIsNone(approvals.ready_form())

    def test_answers_from_dingtalk_never_carry_the_token(self):
        self.ready()
        self.ding.fail["mobile"] = (200, {"errcode": 88, "errmsg": "access_token=fake-token 不对"})
        done = self.put("approval-people/", {"people": [{"employee_id": str(self.follower.employee.pk), "mobile": "13800009999"}]})
        self.assertNotIn("fake-token", str(done.data))
        self.assertEqual(done.data["data"]["missing"], ["跟单甲：钉钉不接受（88）"])

    def test_people_are_read_from_dingtalk_and_matched_by_name(self):
        self.save(secret=SECRET)
        staff = [self.person(name).employee for name in ("业务甲139", "同名人", "钉钉没有")]
        with patch.object(approvals, "business_staff", return_value=[(person, {"salesperson"}) for person in staff]):
            read = self.post(self.manager, "approval-people/read/")
        self.assertEqual(read.status_code, 200, read.data)
        self.assertEqual([(row["name"], row["mobile"], row["found"]) for row in read.data["data"]["people"]], [("业务甲139", "", True)])
        self.assertEqual(sorted(read.data["data"]["missing"]), ["同名人：有同名的", "钉钉没有：钉钉里没有这个名字"])
        person = BizDingPerson.objects.get()
        self.assertEqual((person.ding_user, person.ding_department), ("d10-0-0", "10"))
        kept = self.put("approval-people/", {"people": [{"employee_id": str(staff[0].pk), "mobile": ""}]})
        self.assertEqual((kept.status_code, BizDingPerson.objects.get().ding_user), (200, "d10-0-0"))
        self.assertEqual(self.put("approval-people/", {"people": [{"employee_id": str(staff[1].pk), "mobile": ""}]}).status_code, 400)

    def test_reading_people_without_the_permission_says_so(self):
        self.save(secret=SECRET)
        self.ding.fail["departments"] = (200, {"errcode": 60011})
        self.assertIn("应用没有开通讯录的权限", str(self.post(self.manager, "approval-people/read/").data))

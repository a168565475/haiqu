"""测试夹具；公司、人名、金额都是编的。"""
import base64
import tempfile
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from apps.access_control.models import RoleActionGrant
from apps.business_purchasing.models import BizOrder, BizSupplier, BuyerCompany
from apps.business_purchasing.permissions import APP
from apps.business_purchasing.settings_services import save_template
from apps.organizations.models import Employee, EmployeeRoleAssignment, RoleProfile

ROOT = "/api/v1/business-purchasing/"
PNG = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAusB9Y9ZQmcAAAAASUVORK5CYII=")
ALL_ORDER = {"view_bizorder": "ALL", "change_bizorder": "ALL", "follow_bizorder": "ALL", "view_bizsupplier": "MODULE"}
SALES_ORDER = {"view_bizorder": "OWN", "change_bizorder": "OWN"}
OWN_ORDER = {**SALES_ORDER, "follow_bizorder": "OWN", "view_bizsupplier": "MODULE"}  # 采购：只管自己的单子，看得到、能选供应商
FOLLOWER = ALL_ORDER
FINANCE = {"view_bizorder": "ALL", "pay_bizpayment": "MODULE"}
SUPPLIER = {"view_bizsupplier": "MODULE", "change_bizsupplier": "MODULE"}


def template_content(**changes):
    sentences = {
        "FULL_MONTHLY": ("全款月结，收到发票后付。", "全款月结。"), "FULL_ON_DELIVERY": ("全款现结，收到发票后付。", "全款现结。"),
        "D20_ON_DELIVERY": ("20%定金，80%尾款现结，收到发票后付。", "20%定金，80%尾款现结。"),
        "D20_MONTHLY": ("20%定金，80%尾款月结，收到发票后付。", "20%定金，80%尾款月结。"),
        "D30_ON_DELIVERY": ("30%定金，70%尾款现结，收到发票后付。", "30%定金，70%尾款现结。"),
        "D30_MONTHLY": ("30%定金，70%尾款月结，收到发票后付。", "30%定金，70%尾款月结。"),
    }
    return {
        "clauses": [
            {"key": "goods", "title": "供货说明", "body": ""},
            {"key": "delivery", "title": "交货期限", "body": "{交期}逾期按约定处理。"},
            {"key": "payment", "title": "付款方式", "body": "{付款方式}"},
            {"key": "quality", "title": "品质要求", "body": "按样品验收。"},
        ],
        "payment_sentences": {term: {"taxed": taxed, "untaxed": untaxed} for term, (taxed, untaxed) in sentences.items()},
        "overridden_sentences": {timing: {"taxed": "定金{定金}元，余款{余款}元，收到发票后付。", "untaxed": "定金{定金}元，余款{余款}元。"}
                                 for timing in ("ON_DELIVERY", "MONTHLY")},
        "footer": "正本请寄：{寄回地址}", **changes,
    }


class BusinessPurchasingCase(TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        config = override_settings(BUSINESS_PURCHASING_ENABLED=True, MEDIA_ROOT=folder.name, FILE_VIRUS_SCAN_ENABLED=False,
                                   ACCESS_MANAGEMENT_ENABLED=True, MODULE_ACCESS_ENABLED=True)
        config.enable()
        self.addCleanup(config.disable)

    def person(self, name, grants=None, *, superuser=False):
        """建一个员工和已登录的客户端；client.employee 是这个人。"""
        code = f"BIZ_{uuid4().hex[:10].upper()}"
        user = get_user_model().objects.create_user(code.lower(), password="isolated-test-only", is_superuser=superuser)
        employee = Employee.objects.create(user=user, employee_code=code, display_name=name)
        if grants:
            role = RoleProfile.objects.create(role_code=code, display_name=code, auth_group=Group.objects.create(name=code))
            for codename, scope in grants.items():
                permission = Permission.objects.get(content_type__app_label=APP, codename=codename)
                RoleActionGrant.objects.create(role=role, permission=permission, scope=scope)
                role.auth_group.permissions.add(permission)
            EmployeeRoleAssignment.objects.create(employee=employee, role_profile=role, effective_from=timezone.now())
        client = APIClient()
        client.force_login(user)
        client.employee = employee
        return client

    def base(self):
        self.template = save_template(template_content(), None)
        self.buyer = BuyerCompany.objects.create(full_name="甲公司", return_address="测试路1号")
        self.supplier = BizSupplier.objects.create(full_name="一号工厂有限公司", short_name="一号", account_holder="一号工厂", account_bank="测试银行", account_number="0000111122223333")

    def post(self, client, path, data=None, *, etag=None, key=None, method="post"):
        headers = {"HTTP_IDEMPOTENCY_KEY": str(key or uuid4())}
        if etag:
            headers["HTTP_IF_MATCH"] = etag
        return getattr(client, method)(ROOT + path, data or {}, format="json", **headers)

    def upload(self, client, name="图.png", content=PNG, kind="image"):
        return client.post(f"{ROOT}files/", {"file": SimpleUploadedFile(name, content), "kind": kind}, format="multipart")

    def order_data(self, client, **changes):
        return {
            "order_no": "T26001", "buyer": str(self.buyer.pk), "supplier": str(self.supplier.pk), "salesperson": str(client.employee.pk),
            "signed_on": "2026-12-01", "delivery_kind": "DATE", "delivery_on": "2027-01-15", "payment_term": "D20_ON_DELIVERY", "taxed": True,
            "products": [
                {"name": "折叠椅", "specs": [{"label": "布料", "value": "600D"}, {"label": "尺寸", "value": "50*50"}], "lines": [
                    {"key": "a", "color": "灰色", "quantity": 200, "cartons": "50", "unit_price": "10.0000"},
                    {"key": "b", "color": "黑色", "quantity": 300, "cartons": "75", "unit_price": "10.0000"}]},
                {"name": "折叠桌", "lines": [{"key": "c", "color": "", "quantity": 3, "unit_price": "0.3333"}]},
            ], **changes,
        }

    def create_order(self, client, **changes):
        response = self.post(client, "orders/", self.order_data(client, **changes))
        self.assertEqual(response.status_code, 201, response.data)
        return response

    def save(self, client, response, **changes):
        """在上次读到的内容上改几项再存。"""
        data = response.data["data"]
        body = {name: data[name] for name in (
            "order_no", "buyer", "supplier", "salesperson", "purchaser", "order_follower", "inspector", "signed_on", "delivery_kind", "delivery_on", "delivery_days",
            "delivery_ready_on", "delivery_text", "payment_term", "payment_text", "deposit_overridden", "deposit_amount", "taxed",
            "internal_note", "template_version", "clauses", "batches")}
        body["products"] = [{**{k: product[k] for k in ("id", "name", "specs", "note", "internal_note")},
                             "image_ids": [image["id"] for image in product["images"]],
                             "lines": [{**{k: line[k] for k in ("id", "key", "color", "quantity", "cartons", "unit_price", "is_sample")},
                                        "color_image_id": line["color_image"] and line["color_image"]["id"]} for line in product["lines"]]}
                            for product in data["products"]]
        body["attachments"] = [{"file_id": row["id"], "use": row["use"]} for row in data["attachments"]]
        etag = changes.pop("etag", response["ETag"])
        return self.post(client, f"orders/{data['id']}/", {**body, **changes}, etag=etag, method="put")

    def signed(self, client, *, reviewed=True, **changes):
        """一张已经生成合同、盖章合同也审过了的订单；总金额 5001，定金 1000.20，数量 503。"""
        order = self.create_order(client, **{"signed_on": "2026-01-01", **changes})
        done = self.post(client, f"orders/{order.data['data']['id']}/contracts/", etag=order["ETag"])
        self.assertEqual(done.status_code, 200, done.data)
        if reviewed:
            BizOrder.objects.filter(pk=done.data["data"]["id"]).update(review="APPROVED")
        return done.data["data"]["id"]

    def order(self, client, pk):
        return client.get(f"{ROOT}orders/{pk}/").data["data"]

from django.contrib.auth.models import Permission
from django.test import override_settings

from apps.access_control.catalog import catalog
from apps.business_purchasing.models import BizOrder
from apps.business_purchasing.permissions import BUSINESS_PURCHASING_PERMISSIONS, ORDER_ROLES

from .support import ALL_ORDER, OWN_ORDER, ROOT, SUPPLIER, BusinessPurchasingCase


class AccessTests(BusinessPurchasingCase):
    def total(self, client):
        return client.get(f"{ROOT}orders/").data["meta"]["total"]

    def test_everything_is_404_when_disabled(self):
        admin = self.person("管理员", superuser=True)
        self.assertEqual(admin.get(f"{ROOT}orders/").status_code, 200)
        with override_settings(BUSINESS_PURCHASING_ENABLED=False):
            for path in ("orders/", "suppliers/", "settings/", "options/"):
                self.assertEqual(admin.get(ROOT + path).status_code, 404, path)

    def test_who_sees_which_orders(self):
        own, everyone = self.person("业务甲", OWN_ORDER), self.person("跟单", ALL_ORDER)
        for role in (*ORDER_ROLES, "created_by"):
            BizOrder.objects.create(**{role: own.employee})
        stranger = BizOrder.objects.create(created_by=everyone.employee)
        self.assertEqual(self.total(own), 5)
        self.assertEqual(self.total(everyone), 6)
        self.assertEqual(self.total(self.person("管理员", superuser=True)), 6)
        for path in ("", "copy/", "preview/"):
            response = own.get(f"{ROOT}orders/{stranger.pk}/{path}")
            self.assertEqual(response.status_code, 404, path)
            self.assertIn("没有这张订单", str(response.data))
        self.assertEqual(self.post(own, f"orders/{stranger.pk}/cancel/", {"reason": "x"}, etag='"x"').status_code, 404)

    def test_unscoped_permission_means_own(self):
        client = self.person("临时")
        client.employee.user.user_permissions.add(Permission.objects.get(codename="view_bizorder"))
        BizOrder.objects.create()
        BizOrder.objects.create(purchaser=client.employee)
        self.assertEqual(self.total(client), 1)
        with override_settings(MODULE_ACCESS_ENABLED=False):
            self.assertEqual(self.total(client), 1)

    def test_no_grant_sees_nothing(self):
        client = self.person("别的部门", SUPPLIER)
        self.assertEqual(client.get(f"{ROOT}orders/").status_code, 403)
        self.assertEqual(self.post(client, "orders/").status_code, 403)
        self.assertEqual(self.person("没有权限").get(f"{ROOT}options/").status_code, 403)

    def test_view_only_cannot_write(self):
        client = self.person("财务", {"view_bizorder": "ALL"})
        order = BizOrder.objects.create()
        self.assertEqual(client.get(f"{ROOT}orders/{order.pk}/").data["data"]["allowed_actions"], [])
        self.assertEqual(self.post(client, "orders/").status_code, 403)

    def test_permissions_are_in_catalog(self):
        rows = {row["code"]: row for row in catalog()}
        for code in BUSINESS_PURCHASING_PERMISSIONS:
            self.assertEqual(rows[code]["module_name"], "业务采购")
            self.assertTrue(rows[code]["available"], code)
        self.assertEqual(rows["business_purchasing.view_bizorder"]["scopes"], ("OWN", "TEAM", "ALL"))
        self.assertEqual(rows["business_purchasing.view_bizsupplier"]["scopes"], ("MODULE",))

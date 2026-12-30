"""谁看得到哪些单子、盖章合同归谁审，按销售团队分。"""
from io import StringIO

from django.core.management import call_command

from apps.access_control.models import RoleActionGrant, SalesTeam, SalesTeamMembership
from apps.access_control.catalog import projected_permission_ids, validate_grants
from apps.business_purchasing.models import BizOrder, BizReviewer, BizSample

from .support import OWN_ORDER, ROOT, SALES_ORDER, BusinessPurchasingCase

TEAM_ORDER = {"view_bizorder": "TEAM", "change_bizorder": "TEAM"}


class TeamTests(BusinessPurchasingCase):
    def setUp(self):
        super().setUp()
        self.base()
        self.one, self.two = self.person("经理一", TEAM_ORDER), self.person("经理二", TEAM_ORDER)
        self.first, self.second, self.loner = (self.person(name, SALES_ORDER) for name in ("业务一", "业务二", "没分组的"))
        self.buyer_person = self.person("采购丙", OWN_ORDER)
        for number, (manager, member) in enumerate(((self.one, self.first), (self.two, self.second)), 1):
            team = SalesTeam.objects.create(code=f"T{number}", name=f"团队{number}", manager=manager.employee)
            SalesTeamMembership.objects.create(team=team, employee=member.employee, created_by_employee=manager.employee)
        for number, client in enumerate((self.first, self.second, self.loner, self.one), 1):
            BizOrder.objects.create(order_no=f"N{number}", salesperson=client.employee, purchaser=self.buyer_person.employee if number < 3 else None, created_by=client.employee)

    def numbers(self, client):
        return sorted(row["order_no"] for row in client.get(f"{ROOT}orders/").data["data"])

    def test_everyone_sees_their_own_and_managers_their_team(self):
        seen = {name: self.numbers(client) for name, client in (("业务一", self.first), ("采购", self.buyer_person), ("经理一", self.one), ("经理二", self.two))}
        self.assertEqual(seen, {"业务一": ["N1"], "采购": ["N1", "N2"], "经理一": ["N1", "N4"], "经理二": ["N2"]})
        self.assertEqual([client.get(f"{ROOT}orders/workbench/").data["data"]["scope"] for client in (self.one, self.first)], ["TEAM", "OWN"])

    def test_manager_edits_the_teams_orders_only(self):
        mine, other = BizOrder.objects.get(order_no="N1"), BizOrder.objects.get(order_no="N2")
        self.assertIn("edit", self.order(self.one, mine.pk)["allowed_actions"])
        self.assertEqual(self.one.get(f"{ROOT}orders/{other.pk}/").status_code, 404)

    def test_samples_follow_the_same_rule(self):
        BizSample.objects.create(name="样椅", salesperson=self.first.employee, created_by=self.first.employee)
        self.assertEqual([len(client.get(f"{ROOT}samples/").data["data"]) for client in (self.one, self.two)], [1, 0])

    def test_leaving_or_closing_the_team_takes_effect_at_once(self):
        SalesTeamMembership.objects.filter(employee=self.first.employee).delete()
        self.assertEqual(self.numbers(self.one), ["N4"])
        SalesTeam.objects.filter(manager=self.two.employee).update(is_active=False)
        self.assertEqual(self.numbers(self.two), [])

    def hand_in(self, order_no, **changes):
        pk = self.signed(self.buyer_boss, reviewed=False, order_no=order_no, **changes)
        etag = self.buyer_boss.get(f"{ROOT}orders/{pk}/")["ETag"]
        picture = self.upload(self.buyer_boss).data["data"]["id"]
        return pk, self.post(self.buyer_boss, f"orders/{pk}/signed-contract/", {"file_ids": [picture]}, etag=etag)

    def approve(self, client, pk):
        return self.post(client, f"orders/{pk}/review/approve/", etag=self.buyer_boss.get(f"{ROOT}orders/{pk}/")["ETag"]).status_code

    def test_the_teams_manager_reviews_the_contract(self):
        self.buyer_boss = self.person("采购主管", {"view_bizorder": "ALL", "change_bizorder": "ALL", "follow_bizorder": "ALL"})
        pk, sent = self.hand_in("A1", salesperson=str(self.first.employee.pk))
        self.assertEqual((sent.status_code, sent.data["data"]["review"]["reviewers"]), (200, ["经理一"]))
        self.assertEqual([self.approve(client, pk) for client in (self.two, self.first, self.one)], [404, 403, 200])
        # 经理自己的单子由采购交，经理自己审
        pk, sent = self.hand_in("A2", salesperson=str(self.one.employee.pk))
        self.assertEqual((sent.data["data"]["review"]["reviewers"], self.approve(self.one, pk)), (["经理一"], 200))

    def test_orders_without_a_team_go_to_the_people_in_settings(self):
        self.buyer_boss = self.person("采购主管", {"view_bizorder": "ALL", "change_bizorder": "ALL", "follow_bizorder": "ALL"})
        pk, refused = self.hand_in("B1", salesperson=str(self.loner.employee.pk))
        self.assertIn("还没分到团队", str(refused.data))
        helper = self.person("代审", {"view_bizorder": "OWN"})
        BizReviewer.objects.create(employee=helper.employee)
        self.assertEqual(self.numbers(helper), ["B1", "N3"])
        picture = self.upload(self.buyer_boss).data["data"]["id"]
        self.post(self.buyer_boss, f"orders/{pk}/signed-contract/", {"file_ids": [picture]}, etag=self.buyer_boss.get(f"{ROOT}orders/{pk}/")["ETag"])
        self.assertEqual(self.approve(helper, pk), 200)

    def test_roles_are_set_up_once(self):
        from django.contrib.auth.models import Group
        from apps.organizations.models import RoleProfile
        role = RoleProfile.objects.filter(role_code="ACCOUNT_MANAGER").first() or RoleProfile.objects.create(
            role_code="ACCOUNT_MANAGER", display_name="客户经理", auth_group=Group.objects.create(name="biz-manager"))
        factory = RoleProfile.objects.filter(role_code="FINANCE").first() or RoleProfile.objects.create(
            role_code="FINANCE", display_name="财务", auth_group=Group.objects.create(name="factory-finance"))
        grants = validate_grants([{"permission": "business_purchasing.pay_bizpayment", "scope": "MODULE"}])
        RoleActionGrant.objects.create(role=factory, permission=grants[0][0], scope="MODULE")
        kept = [(grant.permission, grant.scope) for grant in RoleActionGrant.objects.filter(role=factory)]
        factory.auth_group.permissions.set(projected_permission_ids(kept))
        admin, out = self.person("管理员", superuser=True), StringIO()
        call_command("setup_biz_roles", stdout=out)
        self.assertFalse(role.action_grants.exists())
        self.assertTrue(factory.action_grants.filter(permission__codename="pay_bizpayment").exists())
        for _ in range(2):
            call_command("setup_biz_roles", execute=True, actor=admin.employee.employee_code, stdout=out)
        self.assertEqual(sorted(RoleActionGrant.objects.filter(role=role).values_list("permission__codename", "scope")), [("change_bizorder", "TEAM"), ("view_bizorder", "TEAM"), ("view_bizsupplier", "MODULE")])
        # 工厂的财务不管业务部付款，给错的收回来
        self.assertFalse(factory.action_grants.filter(permission__codename="pay_bizpayment").exists())
        self.assertFalse(factory.auth_group.permissions.filter(codename="pay_bizpayment").exists())

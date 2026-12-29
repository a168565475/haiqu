"""工价方案整张保存：工序、单价、每件做几次。"""
from decimal import Decimal

from django.contrib.auth import get_user_model
from rest_framework.test import APITestCase

from apps.audit.models import AuditLog
from apps.organizations.models import Employee
from apps.reference_data.models import ProductionUnit

from ..models import Craft, CraftType, Operation, PlanCategory, Workshop

URL = "/api/v1/workshop-config/operations/"


class OperationSchemeTests(APITestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_superuser(username="scheme_user")
        Employee.objects.create(user=self.user, employee_code="SCHEME_USER", display_name="方案测试员")
        self.client.force_authenticate(self.user)
        self.craft = Craft.objects.create(
            craft_type=CraftType.INTERNAL, workshop=Workshop.objects.get(name="装配车间"), name="方案测试装配",
            plan_category=PlanCategory.ASSEMBLY)

    def read(self, name="五档椅"):
        response = self.client.get(f"{URL}scheme/", {"craft": str(self.craft.pk), "name": name})
        self.assertEqual(response.status_code, 200, response.data)
        return response.data["data"]

    def save(self, rows, *, name="五档椅", version="", craft=None):
        return self.client.post(f"{URL}scheme/", {
            "craft": str((craft or self.craft).pk), "name": name, "version": version, "rows": rows}, format="json")

    def create(self):
        response = self.save([
            {"name": "铆交叉", "unit_price": "0.04", "times_per_product": 3},
            {"name": "组架", "unit_price": "0.15", "times_per_product": 1},
            {"name": "装箱"},
        ])
        self.assertEqual(response.status_code, 200, response.data)
        return response.data["data"]

    def test_new_scheme_saves_every_row_at_once(self):
        saved = self.create()
        self.assertEqual([row["name"] for row in saved["rows"]], ["铆交叉", "组架", "装箱"])
        first, _, last = saved["rows"]
        self.assertEqual((first["unit_price"], first["times_per_product"]), ("0.0400", 3))
        self.assertEqual((last["unit_price"], last["times_per_product"]), (None, None))
        self.assertEqual(Operation.objects.filter(craft=self.craft, product_name="五档椅").count(), 3)
        self.assertEqual(self.read()["rows"], saved["rows"])

    def test_new_scheme_does_not_overwrite_an_existing_name(self):
        self.create()
        self.assertEqual(self.save([{"name": "套袋"}]).status_code, 409)

    def test_edit_adds_changes_and_removes_in_one_save(self):
        saved = self.create()
        first, second, _ = saved["rows"]
        response = self.save([
            {"id": first["id"], "name": "铆前交叉", "unit_price": "0.05", "times_per_product": 2},
            {"id": second["id"], "name": "组架", "unit_price": "0.15", "times_per_product": 1},
            {"name": "套袋", "unit_price": "0.03", "times_per_product": 1},
        ], version=saved["version"])
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual([row["name"] for row in response.data["data"]["rows"]], ["铆前交叉", "组架", "套袋"])
        self.assertEqual(Operation.objects.get(pk=first["id"]).unit_price, Decimal("0.05"))
        self.assertFalse(Operation.objects.filter(craft=self.craft, name="装箱").exists())

    def test_unchanged_rows_leave_no_audit_record(self):
        saved = self.create()
        before = AuditLog.objects.count()
        rows = [{key: row[key] for key in ("id", "name", "unit_price", "times_per_product")} for row in saved["rows"]]
        self.assertEqual(self.save(rows, version=saved["version"]).status_code, 200)
        self.assertEqual(AuditLog.objects.count(), before)

    def test_stale_version_is_rejected(self):
        saved = self.create()
        self.assertEqual(self.save([{"name": "套袋"}], version=saved["version"]).status_code, 200)
        late = self.save([{"name": "别人的"}], version=saved["version"])
        self.assertEqual(late.status_code, 409, late.data)
        self.assertFalse(Operation.objects.filter(name="别人的").exists())

    def test_name_used_before_comes_back_instead_of_failing(self):
        saved = self.create()
        Operation.objects.filter(pk=saved["rows"][2]["id"]).update(status="INACTIVE")
        now = self.read()
        self.assertEqual(len(now["rows"]), 2)
        rows = [{"id": row["id"], "name": row["name"]} for row in now["rows"]] + [{"name": "装箱", "unit_price": "0.1"}]
        response = self.save(rows, version=now["version"])
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data["data"]["rows"][2]["id"], saved["rows"][2]["id"])

    def test_invalid_rows_say_which_one(self):
        for rows, words in (
            ([{"name": "铆交叉"}, {"name": " 铆交叉 "}], "重复"),
            ([{"name": "铆交叉"}, {"name": ""}], "第 2 行"),
            ([{"name": "铆交叉", "times_per_product": 0}], "第 1 行"),
            ([{"name": "铆交叉", "times_per_product": "1.5"}], "第 1 行"),
            ([{"name": "铆交叉", "unit_price": "-1"}], "第 1 行"),
            ([{"name": "铆交叉", "unit_price": "0.00001"}], "第 1 行"),
        ):
            with self.subTest(words=words, rows=rows):
                response = self.save(rows)
                self.assertEqual(response.status_code, 400)
                self.assertIn(words, str(response.data))
        self.assertFalse(Operation.objects.filter(craft=self.craft).exists())

    def test_row_of_another_scheme_is_rejected(self):
        other = self.save([{"name": "别的"}], name="另一把").data["data"]["rows"][0]
        saved = self.create()
        response = self.save([{"id": other["id"], "name": "别的"}], version=saved["version"])
        self.assertEqual(response.status_code, 409, response.data)

    def test_tube_operations_take_names_in_bulk_without_prices(self):
        craft = Craft.objects.create(craft_type=CraftType.INTERNAL, workshop=Workshop.objects.get(name="金工车间"),
                                     name="方案测试管材", plan_category=PlanCategory.METAL)
        response = self.save([{"name": "冲孔"}, {"name": "弯管"}], name="", craft=craft)
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(Operation.objects.filter(craft=craft, product_name="").count(), 2)
        self.assertEqual(self.save([{"name": "x"}], name="", craft=self.craft).status_code, 400)

    def test_copied_scheme_keeps_prices(self):
        self.create()
        response = self.client.post(f"{URL}copy-scheme/", {
            "craft": str(self.craft.pk), "source_name": "五档椅", "target_name": "七档椅"}, format="json")
        self.assertEqual(response.status_code, 201, response.data)
        row = self.read("七档椅")["rows"][0]
        self.assertEqual((row["unit_price"], row["times_per_product"]), ("0.0400", 3))

    def test_prices_from_a_wage_form_go_back_to_the_scheme(self):
        saved = self.create()
        response = self.client.post(f"{URL}scheme-prices/", {"craft": str(self.craft.pk), "rows": [
            {"id": saved["rows"][2]["id"], "unit_price": "0.1", "times_per_product": 2}]}, format="json")
        self.assertEqual(response.status_code, 200, response.data)
        row = self.read()["rows"][2]
        self.assertEqual((row["unit_price"], row["times_per_product"]), ("0.1000", 2))

    def test_unit_is_kept_for_existing_rows(self):
        unit = ProductionUnit.objects.create(unit_code="SCHEME-U", unit_name="方案测试件")
        saved = self.create()
        Operation.objects.filter(pk=saved["rows"][0]["id"]).update(reporting_unit=unit)
        now = self.read()
        rows = [{"id": row["id"], "name": row["name"], "unit_price": "0.2"} for row in now["rows"]]
        self.assertEqual(self.save(rows, version=now["version"]).status_code, 200)
        self.assertEqual(Operation.objects.get(pk=saved["rows"][0]["id"]).reporting_unit, unit)


class OperationSchemePermissionTests(APITestCase):
    def test_reader_cannot_save(self):
        user = get_user_model().objects.create_user(username="scheme_reader")
        Employee.objects.create(user=user, employee_code="SCHEME_READER", display_name="只读")
        self.client.force_authenticate(user)
        craft = Craft.objects.create(craft_type=CraftType.INTERNAL, workshop=Workshop.objects.get(name="装配车间"),
                                     name="只读装配", plan_category=PlanCategory.ASSEMBLY)
        response = self.client.post(f"{URL}scheme/", {"craft": str(craft.pk), "name": "x", "rows": [{"name": "y"}]},
                                    format="json")
        self.assertEqual(response.status_code, 403)

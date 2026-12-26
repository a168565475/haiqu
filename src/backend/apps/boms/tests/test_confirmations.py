"""BOM 确认留底：改了什么系统自己列，再确认要写原因。"""
from copy import deepcopy

from django.contrib.auth.models import Permission
from django.test import SimpleTestCase, TestCase

from apps.boms.confirmations import compare_contents
from apps.boms.models import Bom, BomConfirmation, BomLine, BomStatus
from apps.boms.services import sync_latest_boms_from_order
from . import test_material_flow_bom as fixtures


def row(component="a", **changes):
    return {"component": component, "bom_line_id": f"line-{component}", "section": "五金件", "name": "螺丝",
            "material_key": ["c1", "specification=m6", "个"], "material": "螺丝 M6", "purchase": True, "packaging": False,
            "usage": [["每件", "2", "个"]], **changes}


def content(*lines, order="100"):
    return {"order_quantity": order, "lines": list(lines)}


class CompareContentsTests(SimpleTestCase):
    def kinds(self, before, after):
        return [(item["kind"], item["before"], item["after"]) for item in compare_contents(before, after)]

    def test_same_content_and_line_order_are_not_changes(self):
        first, second = row(), row("b", name="垫片")
        self.assertEqual(self.kinds(content(first, second), content(second, first)), [])

    def test_each_kind_shows_before_and_after(self):
        before = content(row(), row("b"), row("c"), row("d"))
        after = content(row(usage=[["每件", "3", "个"]]), row("b", material_key=["c2", "个"], material="螺丝 M8"),
                        row("c", purchase=False), row("e", name="螺母", material_key=["c3", "个"], material="螺母 M6"))
        self.assertEqual(self.kinds(before, after), [
            ("USAGE", "每件 2 个", "每件 3 个"), ("REPLACED", "螺丝 M6", "螺丝 M8"), ("PURCHASE", "要买", "不买"),
            ("REMOVED", "螺丝 M6 · 每件 2 个", "—"), ("ADDED", "—", "螺母 M6 · 每件 2 个")])

    def test_order_quantity_is_said_once(self):
        lines = [row(), row("b", usage=[], total=["200", "个"])]
        after = deepcopy(lines)
        after[1]["total"] = ["400", "个"]
        self.assertEqual(self.kinds(content(*lines), content(*after, order="200")), [("ORDER_QUANTITY", "100", "200")])
        after[1]["total"] = ["450", "个"]
        self.assertEqual(self.kinds(content(*lines), content(*after, order="200"))[1:], [("USAGE", "共 200 个", "共 450 个")])

    def test_material_deleted_and_added_back_is_one_line(self):
        self.assertEqual(self.kinds(content(row()), content(row("new"))), [])
        self.assertEqual(self.kinds(content(row()), content(row("new", usage=[["每件", "4", "个"]]))),
                         [("USAGE", "每件 2 个", "每件 4 个")])

    def test_lines_never_bought_do_not_count(self):
        self.assertEqual(self.kinds(content(row(purchase=False)), content(row(purchase=False, usage=[["每件", "9", "个"]]))), [])

    def test_only_hand_filled_allowance_counts(self):
        automatic, manual = row(allowance=["", "0"]), row(allowance=["CUSTOM:3", "3"])
        self.assertEqual(self.kinds(content(automatic), content(row(allowance=["", "8"]))), [])
        self.assertEqual(self.kinds(content(automatic), content(manual)), [("USAGE", "余量 0 根", "余量 3 根")])


class ConfirmationTests(TestCase):
    setUpFixture = fixtures.MaterialFlowBomTests.setUpFixture
    tearDown = fixtures.MaterialFlowBomTests.tearDown
    material = fixtures.MaterialFlowBomTests.material
    get = fixtures.MaterialFlowBomTests.get
    save = fixtures.MaterialFlowBomTests.save
    pipe_payload = fixtures.MaterialFlowBomTests.pipe_payload
    initial = fixtures.MaterialFlowBomTests.initial
    first_verify = fixtures.MaterialFlowBomTests.verify

    def setUp(self):
        fixtures.MaterialFlowBomTests.setUp(self)
        self.user.user_permissions.add(*Permission.objects.filter(content_type__app_label="material_catalog"))
        self.initial()
        response = self.first_verify()
        self.assertEqual(response.status_code, 200, response.data)

    def verify(self, **data):
        current = self.get()
        return self.client.post(f"/api/v1/boms/{self.bom.pk}/verify/", {"quantity_confirmation_reason": "测试", **data},
                                format="json", HTTP_IF_MATCH=current["ETag"])

    def edit(self, **changes):
        sections = self.get().data["data"]["sections"]
        pipes = next(section for section in sections if section["title"] == "管材类")
        response = self.save([{"section_type": "PROFILE", "title": "管材类",
                               "lines": [{**pipes["lines"][0], **changes}]}])
        self.assertEqual(response.status_code, 200, response.data)

    def records(self):
        response = self.client.get(f"/api/v1/boms/{self.bom.pk}/changes/")
        self.assertEqual(response.status_code, 200, response.data)
        return response.data["data"]

    def test_first_confirmation_needs_no_reason_and_is_not_listed(self):
        self.assertEqual(BomConfirmation.objects.count(), 1)
        self.assertEqual(self.records(), [])

    def test_changed_bom_needs_a_reason_and_lists_what_changed(self):
        self.edit(unit_consumption="3")
        response = self.verify()
        self.assertEqual(response.status_code, 409, response.data)
        error = response.json()["error"]
        self.assertEqual(error["code"], "BOM_CHANGE_REASON_REQUIRED")
        change, = error["meta"]["changes"]
        self.assertEqual((change["name"], change["before"], change["after"]), ("座架", "每件 2 支", "每件 3 支"))
        self.assertTrue(change["material"].startswith("座架 测试材质"), change["material"])
        self.assertEqual(Bom.objects.get(pk=self.bom.pk).status, BomStatus.PENDING_CONFIRMATION)

        self.assertEqual(self.verify(change_reason="  ").status_code, 409)
        self.assertEqual(self.verify(change_reason="客户改结构").status_code, 200)
        record, = self.records()
        self.assertEqual((record["reason"], record["employee_name"]), ("客户改结构", self.employee.display_name))
        self.assertEqual(record["changes"][0]["after"], "每件 3 支")

    def test_save_and_confirm_in_one_request_changes_nothing_without_a_reason(self):
        current = self.get()
        sections = fixtures.fixtures.BomApiTests.fixed_sections(
            [{"section_type": "PROFILE", "title": "管材类", "lines": [self.pipe_payload(
                id=str(BomLine.objects.get(section__bom=self.bom).pk), unit_consumption="4")]}])
        ids = {item["title"]: item["id"] for item in current.data["data"]["sections"]}
        body = {"sections": [{**section, "id": ids[section["title"]]} for section in sections], "intent": "verify",
                "quantity_confirmation_reason": "测试"}
        url = f"/api/v1/boms/{self.bom.pk}/"
        response = self.client.patch(url, body, format="json", HTTP_IF_MATCH=current["ETag"])
        self.assertEqual(response.status_code, 409, response.data)
        self.assertEqual(self.get()["ETag"], current["ETag"], "没写原因时整次都不生效")
        response = self.client.patch(url, {**body, "change_reason": "改用量"}, format="json", HTTP_IF_MATCH=current["ETag"])
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(self.records()[0]["changes"][0]["after"], "每件 4 支")

    def test_saved_without_changes_needs_no_reason(self):
        self.edit()
        self.assertEqual(self.verify().status_code, 200)
        self.edit(notes="只加备注")
        self.assertEqual(self.verify().status_code, 200)
        self.assertEqual(self.records(), [])

    def test_bom_confirmed_before_release_is_compared_with_what_it_was(self):
        BomConfirmation.objects.all().delete()
        self.edit(unit_consumption="3")
        self.assertEqual(self.verify().status_code, 409)
        self.assertEqual(self.verify(change_reason="改用量").status_code, 200)
        self.assertEqual(self.records()[0]["changes"][0]["before"], "每件 2 支")

    def test_bom_waiting_at_release_counts_as_first_confirmation(self):
        self.edit(unit_consumption="3")
        BomConfirmation.objects.all().delete()
        self.assertEqual(self.verify().status_code, 200)
        self.assertEqual(self.records(), [])

    def test_order_quantity_change_is_compared_across_versions(self):
        BomConfirmation.objects.all().delete()
        self.product_line.quantity = 1200
        self.product_line.save()
        self.bom, = sync_latest_boms_from_order(product_line_ids=[self.product_line.pk], actor_employee=self.employee, request=None)
        self.assertEqual(self.bom.version_number, 2)
        response = self.first_verify()
        self.assertEqual(response.status_code, 409, response.data)
        meta = response.json()["error"]["meta"]
        self.assertEqual([item["kind"] for item in meta["changes"]], ["ORDER_QUANTITY"])
        self.assertEqual(meta["suggested_reason"], "订单数量从 1000 改为 1200")
        self.assertEqual(self.verify(change_reason=meta["suggested_reason"]).status_code, 200)
        self.assertEqual(len(self.records()), 1)

    def test_viewing_changes_needs_only_the_view_permission(self):
        self.user.is_superuser = False
        self.user.save()
        self.user.user_permissions.set(Permission.objects.filter(codename="add_bom"))
        self.assertEqual(self.client.get(f"/api/v1/boms/{self.bom.pk}/changes/").status_code, 403)

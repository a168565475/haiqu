from decimal import Decimal

from django.contrib.auth.models import Permission
from rest_framework.test import APIClient

from apps.material_issues.models import MaterialIssue
from apps.material_issues.tests.test_task_cutting import TaskMaterialFixture
from apps.inventory.models import PublicStockBalance, PublicStockMovement


class MaterialOutboundDocumentTests(TaskMaterialFixture):
    ledger = "/api/v1/material-stock-records/"

    def search(self, q="", **filters):
        response = self.client.get(self.ledger, {"direction": "OUT", "section": "FABRIC", "q": q, **filters})
        self.assertEqual(response.status_code, 200, response.data)
        return response.data

    def test_same_day_separate_issues_search_member_and_page_whole_document(self):
        self.fabric(self.bom_line, stock="18.4")
        self.fabric(self.blue_line)
        numbers = []
        for quantity in ("12.3456", "2.1"):
            row, = self.choices()["items"]
            path, pending = self.submit(self.payload(row, quantity))
            self.confirm(path, pending)
            numbers.append(pending.data["data"]["issue_number"])
        first, second = [self.search(page=i, page_size=1) for i in (1, 2)]
        self.assertEqual((first["total"], second["total"]), (2, 2))
        self.assertEqual([page["data"][0]["voucher_number"] for page in (second, first)], numbers)
        self.assertEqual(self.search(page=3, page_size=1)["data"], [])
        members = list(MaterialIssue.objects.filter(assembly_root__issue_number=numbers[0])
                       .values_list("issue_number", flat=True))
        self.assertEqual(len(members), 2)
        for lookup in [numbers[0], *members]:
            result, = self.search(lookup, task_number=self.task.task_number)["data"]
            self.assertEqual(result["outbound"]["number"], numbers[0])
            line, = result["outbound"]["lines"]
            self.assertEqual((line["quantity"], line["unit"]), ("12.3456", "米"))
            self.assertCountEqual([m["number"] for m in line["movements"]], members)
            self.assertEqual(sum(Decimal(m["quantity"]) for m in line["movements"]), Decimal("12.3456"))
        self.assertEqual(self.search(section="TUBE")["total"], 0)
        self.assertEqual(PublicStockMovement.objects.filter(direction="OUT").count(), 3)
        self.assertEqual(PublicStockBalance.objects.get().quantity, Decimal("3.9544"))

    def test_specification_hit_keeps_other_color_and_visibility_follows_source(self):
        self.fabric(self.bom_line, color="红色", stock="10")
        self.fabric(self.blue_line, color="蓝色", spec="600D", stock="10")
        first, second = self.choices()["items"]
        payload = self.payload(first, "1")
        payload["lines"] += self.payload(second, "2")["lines"]
        self.confirm(*self.submit(payload))
        result, = self.search("600D")["data"]
        self.assertCountEqual([(line["color"], line["specification"]) for line in result["outbound"]["lines"]],
                              [("红色", "420D"), ("蓝色", "600D")])
        # 获得仓库记录查看权仍须有领料来源权限，查子单不能绕过权限。
        client = APIClient()
        self.user.user_permissions.remove(Permission.objects.get(
            content_type__app_label="material_issues", codename="view_materialissue"))
        client.force_authenticate(type(self.user).objects.get(pk=self.user.pk))
        number = result["outbound"]["lines"][0]["movements"][0]["number"]
        hidden = client.get(self.ledger, {"direction": "OUT", "section": "FABRIC", "q": number})
        self.assertEqual(hidden.status_code, 200, hidden.data)
        self.assertEqual(hidden.data["total"], 0)

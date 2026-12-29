"""任务单 BOM 里缺的常用包材：列出来、这单不要、加进来以后不再提醒。"""
from django.test import override_settings
from rest_framework.test import APITestCase

from apps.audit.models import AuditLog
from apps.boms.models import BomLine, BomSection

from ..models import PurchaseGroupLine
from . import test_packaging_purchase as purchase

KINDS = purchase.PACKAGING + "kinds/"


@override_settings(MODULE_ACCESS_ENABLED=True, SALES_ACCESS_ENABLED=True)
class PackagingKindTests(APITestCase):
    make_task = purchase.PackagingPurchaseTests.make_task
    make_product_line = purchase.PackagingPurchaseTests.make_product_line
    make_bom = purchase.PackagingPurchaseTests.make_bom
    get_source = purchase.PackagingPurchaseTests.get_source
    grant_packaging = purchase.PackagingPurchaseTests.grant_packaging
    prepare = purchase.PackagingPurchaseTests.prepare

    def setUp(self):
        purchase.PackagingPurchaseTests.setUp(self)
        self.grant_packaging()
        self.task = self.tasks[0]

    def status(self, *tasks):
        response = self.client.get(KINDS, {"production_task_ids": [str(task.pk) for task in tasks or [self.task]]})
        self.assertEqual(response.status_code, 200, response.data)
        return response.data["data"]

    def missing(self):
        task, = self.status()["tasks"]
        return task["missing"]

    def record(self, *names):
        section = BomSection.objects.get(bom__production_task=self.task, title="包材类")
        for number, name in enumerate(names, 10 + section.lines.count()):
            BomLine.objects.create(section=section, line_number=number, part_name=name, category="包材", unit="张")

    def test_lists_kinds_missing_from_the_bom_whatever_the_writing(self):
        self.assertEqual(self.missing(), ["不干胶", "说明书", "水洗标", "外袋水洗标"])
        self.record("外箱不干胶", "25138订单外袋水洗标")
        self.assertEqual(self.missing(), ["说明书", "水洗标"])
        self.record("水洗标/警告标")
        self.assertEqual(self.missing(), ["说明书"])

    def test_task_without_any_packaging_lists_every_kind(self):
        BomSection.objects.filter(bom__production_task=self.task, title="包材类").delete()
        self.assertEqual(self.missing(), ["纸箱", "不干胶", "说明书", "水洗标", "外袋水洗标"])

    def test_added_while_purchasing_counts(self):
        group = next(row for row in self.prepare() if str(row["production_task_id"]) == str(self.task.pk))
        line = PurchaseGroupLine.objects.filter(purchase_group_id=group["id"]).first()
        line.source_snapshot = {**line.source_snapshot, "part_name_snapshot": "说明书"}
        line.save(update_fields=["source_snapshot"])
        self.assertNotIn("说明书", self.missing())

    def test_not_needed_is_remembered_with_the_person_and_can_be_undone(self):
        body = {"production_task_id": str(self.task.pk), "name": "说明书", "skipped": True}
        for _ in range(2):
            response = self.client.post(KINDS + "skip/", body, format="json")
            self.assertEqual(response.status_code, 200, response.data)
        task, = response.data["data"]["tasks"]
        self.assertNotIn("说明书", task["missing"])
        self.assertEqual(task["skipped"], [{"name": "说明书", "by": self.employee.display_name}])
        self.assertEqual(AuditLog.objects.filter(action="PACKAGING_KIND_SKIPPED").count(), 1)
        other, = self.status(self.tasks[1])["tasks"]
        self.assertIn("说明书", other["missing"])
        self.client.post(KINDS + "skip/", {**body, "skipped": False}, format="json")
        self.assertIn("说明书", self.missing())

    def test_only_followed_tasks_and_known_kinds(self):
        self.assertEqual(self.status(self.tasks[2])["tasks"], [])
        body = {"production_task_id": str(self.tasks[2].pk), "name": "说明书", "skipped": True}
        self.assertEqual(self.client.post(KINDS + "skip/", body, format="json").status_code, 404)
        unknown = {"production_task_id": str(self.task.pk), "name": "没有这类", "skipped": True}
        self.assertEqual(self.client.post(KINDS + "skip/", unknown, format="json").status_code, 404)

    def test_kinds_can_be_changed_on_the_page(self):
        kinds = [{"name": "说明书", "keywords": ["说明书"], "excluded": []}, {"name": "吊卡", "keywords": ["吊卡", "吊牌"]}]
        saved = self.client.put(KINDS, {"kinds": kinds}, format="json")
        self.assertEqual(saved.status_code, 200, saved.data)
        self.assertEqual([kind["name"] for kind in saved.data["data"]["kinds"]], ["说明书", "吊卡"])
        self.assertEqual(self.missing(), ["说明书", "吊卡"])
        self.assertEqual(self.client.put(KINDS, {"kinds": [kinds[0], kinds[0]]}, format="json").status_code, 400)
        self.assertEqual(self.client.put(KINDS, {"kinds": []}, format="json").status_code, 400)

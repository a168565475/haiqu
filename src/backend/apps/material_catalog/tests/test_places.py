"""品名放在哪个仓、几楼：单个保存、一批一起设、列表带出放在哪。"""
from rest_framework.test import APITestCase

from apps.audit.models import AuditLog
from apps.inventory.models import Warehouse, WarehouseZone

from ..models import MaterialCatalog
from . import test_material_catalog_api as api

ROOT = api.ROOT


class MaterialPlaceTests(APITestCase):
    create_catalog = api.MaterialCatalogApiTests.create_catalog
    write = api.MaterialCatalogApiTests.write

    def setUp(self):
        api.MaterialCatalogApiTests.setUp(self)
        self.packs = Warehouse.objects.create(warehouse_number="PLACE-1", warehouse_name="包材仓", warehouse_type="MATERIAL")
        self.third, self.fourth = (WarehouseZone.objects.create(warehouse=self.packs, zone_name=name) for name in ("三楼", "四楼"))
        self.hardware = Warehouse.objects.create(warehouse_number="PLACE-2", warehouse_name="五金仓", warehouse_type="MATERIAL")
        self.only = WarehouseZone.objects.create(warehouse=self.hardware, zone_name="四楼")
        semi = Warehouse.objects.create(warehouse_number="PLACE-3", warehouse_name="成品布面仓", warehouse_type="SEMI_FINISHED")
        self.semi_zone = WarehouseZone.objects.create(warehouse=semi, zone_name="四楼")

    def pack(self, name, **extra):
        return self.create_catalog(name=name, category_key="PACKAGING", template_key="PACKAGING_GENERAL", **extra)

    def listed(self):
        response = self.client.get(ROOT, {"category": "PACKAGING", "page_size": 100})
        self.assertEqual(response.status_code, 200, response.data)
        return {row["name"]: row["place"] for row in response.data["data"]}

    def draft(self, response, **changes):
        keys = ("name", "spray_enabled", "base_warehouse_id", "semi_warehouse_id")
        data = {key: response.data["data"][key] for key in keys}
        return {**data, "values": [], "units": [], **changes}

    def test_choosing_a_floor_sets_its_warehouse_and_wrong_places_are_refused(self):
        label = self.pack("水洗标")
        saved = self.write(label, "put", payload=self.draft(label, base_zone_id=str(self.third.pk)))
        self.assertEqual(saved.status_code, 200, saved.data)
        self.assertEqual((saved.data["data"]["base_zone_id"], saved.data["data"]["base_warehouse_id"]),
                         (str(self.third.pk), str(self.packs.pk)))
        self.assertEqual(self.listed()["水洗标"], "包材仓 / 三楼")
        wrong = self.write(saved, "put", payload=self.draft(saved, base_zone_id=str(self.semi_zone.pk)))
        self.assertEqual(wrong.status_code, 400, wrong.data)
        # 旧页面不认识楼层：仓库没换就保留，换了仓库楼层作废。
        kept = self.write(saved, "put", payload=self.draft(saved))
        self.assertEqual(kept.data["data"]["base_zone_id"], str(self.third.pk))
        moved = self.write(kept, "put", payload=self.draft(kept, base_warehouse_id=str(self.hardware.pk)))
        self.assertIsNone(moved.data["data"]["base_zone_id"])
        self.assertEqual(self.listed()["水洗标"], "五金仓 / 四楼")

    def test_a_batch_is_placed_together_and_the_list_shows_places(self):
        ids = [self.pack(name).data["data"]["id"] for name in ("水洗标", "外袋水洗标")]
        self.pack("说明书", base_warehouse_id=str(self.packs.pk))
        self.pack("纸箱", base_warehouse_id=str(self.hardware.pk))
        self.assertEqual({name for name, place in self.listed().items() if not place}, {"水洗标", "外袋水洗标", "说明书"})
        placed = self.client.post(ROOT + "places/", {"catalog_ids": ids, "zone_id": str(self.third.pk)}, format="json")
        self.assertEqual((placed.status_code, placed.data["data"]["count"]), (200, 2), placed.data)
        self.assertEqual(self.listed(), {"水洗标": "包材仓 / 三楼", "外袋水洗标": "包材仓 / 三楼", "说明书": "", "纸箱": "五金仓 / 四楼"})
        self.assertEqual(AuditLog.objects.filter(action="PLACE_SET").count(), 2)

    def test_batch_refuses_outsourced_covers_missing_names_and_closed_floors(self):
        cover = self.create_catalog(name="椅面", category_key="FABRIC_SEMI", template_key="FABRIC_SEMI").data["data"]["id"]
        label = self.pack("水洗标").data["data"]["id"]
        for ids, zone, status in (([label, cover], self.third, 400), ([label, str(self.packs.pk)], self.third, 404),
                                  ([label], self.semi_zone, 400), ([], self.third, 400)):
            response = self.client.post(ROOT + "places/", {"catalog_ids": ids, "zone_id": str(zone.pk)}, format="json")
            self.assertEqual(response.status_code, status, response.data)
        self.assertFalse(MaterialCatalog.objects.exclude(base_zone=None).exists())
        MaterialCatalog.objects.filter(pk=label).update(base_warehouse=self.packs, base_zone=self.third)
        WarehouseZone.objects.filter(pk=self.third.pk).update(status="DISABLED")
        # 三楼停用了，不能再带三楼；也不能悄悄换成剩下的四楼。
        self.assertEqual(self.listed()["水洗标"], "")

    def test_options_offer_only_raw_material_places(self):
        places = {row["label"] for row in self.client.get(ROOT + "options/").data["data"]["places"]}
        self.assertTrue({"包材仓 / 三楼", "包材仓 / 四楼", "五金仓 / 四楼"} <= places)
        self.assertNotIn("成品布面仓 / 四楼", places)

"""BOM 打开、预览、保存的速度约束：只约束语句形态，业务结果由既有用例保证。"""
import re

from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from rest_framework.test import APITestCase

from apps.reference_data.models import ProductionUnit
from ..models import BomLine
from . import test_catalog_selection as catalog_fixtures
from . import test_loading_read_api as read_fixtures
from . import test_unsaved_fabric_links as fabric_fixtures


def matching(queries, pattern):
    return [item["sql"] for item in queries if re.search(pattern, item["sql"])]


class BomReadQueryShapeTests(APITestCase):
    setUp = read_fixtures.BomLoadingReadTests.setUp
    create_task = read_fixtures.BomLoadingReadTests.create_task
    create_bom = read_fixtures.BomLoadingReadTests.create_bom

    def test_reads_do_not_deduplicate_wide_rows_and_never_repeat_a_bom(self):
        # 多名跟单员会让任务授权出现多条匹配，列表仍只能有一份。
        self.task.followers.add(self.employee, self.other)
        cases = [
            ("/api/v1/boms/", {}, 4), ("/api/v1/boms/", {"q": "BOM-LOAD"}, 4), ("/api/v1/boms/", {"status": "VERIFIED"}, 2),
            ("/api/v1/boms/", {"product_category_id": str(self.category.pk)}, 4),
        ]
        for url, params, expected in cases:
            with self.subTest(params=params), CaptureQueriesContext(connection) as queries:
                response = self.client.get(url, params, HTTP_HOST="localhost")
            self.assertEqual(response.status_code, 200, response.data)
            ids = [row["id"] for row in response.data["data"]]
            self.assertEqual((len(ids), len(set(ids))), (expected, expected))
            self.assertEqual(matching(queries, r'^SELECT DISTINCT "bom"\."'), [])
        with CaptureQueriesContext(connection) as queries:
            response = self.client.get(f"/api/v1/boms/{self.current.pk}/", HTTP_HOST="localhost")
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(matching(queries, r'^SELECT DISTINCT "bom"\."'), [])
        self.assertEqual(self.client.get(f"/api/v1/boms/{self.hidden.pk}/", HTTP_HOST="localhost").status_code, 404)


class BomSaveWriteCountTests(TestCase):
    setUpFixture = fabric_fixtures.UnsavedFabricLinkApiTests.setUpFixture
    tearDown = fabric_fixtures.UnsavedFabricLinkApiTests.tearDown
    material = fabric_fixtures.UnsavedFabricLinkApiTests.material
    get = fabric_fixtures.UnsavedFabricLinkApiTests.get
    save = fabric_fixtures.UnsavedFabricLinkApiTests.save
    setUp = fabric_fixtures.UnsavedFabricLinkApiTests.setUp
    payload = fabric_fixtures.UnsavedFabricLinkApiTests.payload

    def many(self, count):
        fabric, cutting = self.payload()
        row = cutting["lines"][0]
        cutting["lines"] = [{**row, "cutting_pieces_per_set": index + 1} for index in range(count)]
        return [fabric, cutting]

    def rows(self):
        return list(BomLine.objects.filter(section__bom=self.bom).order_by("section__line_number", "line_number")
                    .values("id", "part_name", "cutting_pieces_per_set", "line_number", "fabric_source_line_id", "raw_values", "created_at"))

    def test_line_writes_do_not_grow_with_the_number_of_lines(self):
        for label, count in (("新增", 3), ("改存", 3), ("加行", 9)):
            supplied = self.many(count) if label != "改存" else self.get().data["data"]["sections"]
            with self.subTest(label), CaptureQueriesContext(connection) as queries:
                response = self.save(supplied)
            self.assertEqual(response.status_code, 200, response.data)
            writes = matching(queries, r'^(UPDATE|INSERT INTO) "bom_line"')
            # 让出行号一次、写入明细一次、继承来源面料后再写一次；删除旧行前解除引用一次。
            self.assertLessEqual(len(writes), 4, label)

    def test_reordering_keeps_ids_creation_time_links_and_values(self):
        self.assertEqual(self.save(self.many(4)).status_code, 200)
        # 页面回传的字段比首次录入更全，先原样存一次，再单独比较换序的影响。
        self.assertEqual(self.save(self.get().data["data"]["sections"]).status_code, 200)
        before = self.rows()
        sections = self.get().data["data"]["sections"]
        cutting = next(section for section in sections if section["title"] == "裁剪明细")
        cutting["lines"] = cutting["lines"][::-1]
        self.assertEqual(self.save(sections).status_code, 200)
        after = self.rows()
        self.assertEqual([row["cutting_pieces_per_set"] for row in after], [None, 4, 3, 2, 1])
        self.assertEqual([row["line_number"] for row in after], [1, 1, 2, 3, 4])
        drop = lambda rows: {row["id"]: {key: value for key, value in row.items() if key != "line_number"} for row in rows}
        self.assertEqual(drop(after), drop(before))
        self.assertTrue(all(row["fabric_source_line_id"] == after[0]["id"] for row in after[1:]))

    def test_new_part_and_piece_keep_their_links_when_saved_together(self):
        unit = ProductionUnit.objects.get(unit_name="套")
        fabric = self.payload()[0]
        part = {"part_name": "座布", "client_key": "11111111-1111-4111-8111-111111111111", "component_kind": "SEWN_PART",
                "parts_per_product": 1, "unit": unit.unit_name, "specification": "10×10",
                "fabric_source_client_key": fabric["lines"][0]["client_key"]}
        piece = {"part_name": "座布裁片", "component_kind": "CUT_PIECE", "pieces_per_part": 2, "unit": unit.unit_name,
                 "specification": "5×5", "parent_part_client_key": part["client_key"],
                 "fabric_source_client_key": fabric["lines"][0]["client_key"]}
        response = self.save([fabric, {"section_type": "FABRIC", "title": "裁剪明细", "lines": [part, piece]}])
        self.assertEqual(response.status_code, 200, response.data)
        saved = {line.part_name: line for line in BomLine.objects.filter(section__bom=self.bom)}
        self.assertEqual(saved["座布裁片"].parent_part_id, saved["座布"].pk)
        self.assertEqual({saved["座布裁片"].fabric_source_line_id, saved["座布"].fabric_source_line_id}, {saved["新面料"].pk})


class BomRawMaterialLookupTests(TestCase):
    setUpFixture = catalog_fixtures.CatalogSelectionTests.setUpFixture
    material = catalog_fixtures.CatalogSelectionTests.material
    get = catalog_fixtures.CatalogSelectionTests.get
    save = catalog_fixtures.CatalogSelectionTests.save
    tearDown = catalog_fixtures.CatalogSelectionTests.tearDown
    setUp = catalog_fixtures.CatalogSelectionTests.setUp
    configure_tube = catalog_fixtures.CatalogSelectionTests.configure_tube
    line = catalog_fixtures.CatalogSelectionTests.line
    supplied = catalog_fixtures.CatalogSelectionTests.supplied
    by_name = r'(?s)FROM "raw_material_information".*TRIM\("raw_material_information"\."material_name"\)'

    def test_catalog_lines_do_not_load_same_named_raw_materials(self):
        self.configure_tube()
        # 同名旧原料再多，也不参与已经选好目录的明细。
        self.material(self.catalog.name, "管材", self.root_unit)
        with CaptureQueriesContext(connection) as queries:
            response = self.save(self.supplied(self.line()))
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(matching(queries, self.by_name), [])

    def test_legacy_line_beside_catalog_lines_still_matches_existing_raw_material(self):
        self.configure_tube()
        legacy = {"part_name": "座架", "source_inventory_material_id": str(self.pipe.pk), "length_value": "500",
                  "material": self.pipe.material, "tube_shape": "圆管", "tube_diameter": "25", "tube_thickness": "1",
                  "unit_consumption": "2", "tube_cut_piece_count": "6"}
        with CaptureQueriesContext(connection) as queries:
            response = self.save(self.supplied(self.line(), legacy))
        self.assertEqual(response.status_code, 200, response.data)
        self.assertTrue(matching(queries, self.by_name))
        row = BomLine.objects.get(section__bom=self.bom, part_name="座架")
        self.assertEqual(row.raw_values["source_inventory_material_id"], str(self.pipe.pk))

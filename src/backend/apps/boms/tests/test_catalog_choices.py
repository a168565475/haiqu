"""使用虚构档案核实分区、原格限定和可见历史共同影响候选，但不能猜档。"""

from django.http import HttpRequest
from django.utils import timezone
from rest_framework.test import APITestCase

from ..mcp.catalog_choices import rank_candidates
from ..mcp.queries import catalog_suggestions
from ..models import Bom, BomLine
from .test_import_plan_drafts import DraftFixtures, directory


class CatalogChoiceTests(DraftFixtures, APITestCase):
    def _use(self, item, index, section):
        pid = self.new_product(index + 1, 10)["id"]
        bom = Bom.objects.create(
            bom_number=f"DEMO-C{index}", production_task=self.task, product_line_id=pid,
            creation_method="BLANK", status="VERIFIED", order_quantity=10,
            confirmed_by_employee=self.employee, confirmed_at=timezone.now(),
        )
        group = bom.sections.create(title=section, section_type="ACCESSORY", line_number=1)
        catalog_id = item["material_catalog_id"]
        BomLine.objects.create(
            section=group, line_number=1, part_name=item["name"], category=section, unit="个",
            material_catalog_id=catalog_id, material_selection_snapshot={"catalog_id": catalog_id},
        )

    def _query(self, text, spec, section="塑料件类", unit="个"):
        request = HttpRequest()
        request.user, request.employee = self.user, self.employee
        return catalog_suggestions(request, {"category": section, "text": text, "specification": spec, "unit": unit})

    def test_cross_category_near_name_with_history_requires_review_and_stays_scoped(self):
        part = directory("PLASTIC", "PLASTIC", "扶手样品圈塑件",
                         {"specification": "内径Φ75", "color": "黑色", "material": "PE"}, "个")
        other = directory("AUXILIARY", "AUXILIARY_GENERAL", "样品圈", {"specification": "内径75"}, "个")
        self._use(part, 1, "塑料件类")
        self._use(part, 2, "塑料件类")
        args = (part["name"], "内径Φ75/PE/黑色")
        self.assertEqual(self._query(*args)["auto_selected_id"], part["material_catalog_id"])
        self._use(other, 3, "辅料类")
        result = self._query(*args)
        self.assertIn("其他分区", result["reason"])
        self.assertIsNone(result["auto_selected_id"])
        self.assertEqual([c["id"] for c in result["top3"]], [part["material_catalog_id"]])

    def test_generic_and_more_specific_catalog_remain_choices_in_both_directions(self):
        cap = directory("PLASTIC", "PLASTIC", "样品塞", {"tube_size": "25*25*0.6", "color": "黑色"}, "个")
        self._use(cap, 1, "塑料件类")
        self._use(cap, 2, "塑料件类")
        spec = "配25*25*0.6mm/黑色"
        self.assertEqual(self._query(cap["name"], spec)["auto_selected_id"], cap["material_catalog_id"])
        detail = directory("PLASTIC", "PLASTIC", "方管样品塞", {"tube_size": "25*25*0.6方管"}, "个")
        for query in (cap["name"], detail["name"]):
            result = self._query(query, spec)
            self.assertIsNone(result["auto_selected_id"])
            self.assertCountEqual([c["name"] for c in result["top3"]], [cap["name"], detail["name"]])
            self.assertTrue(all(c["specification"] for c in result["top3"]))

    def test_popular_alias_cannot_replace_a_more_specific_original(self):
        tape = directory("AUXILIARY", "TAPE", "样品织带", {"specification": "25mm"}, "米")
        result = self._query("平纹样品织带", "2.5CM", "辅料类", "米")
        row, = result["items"]
        row.update(confirmed_alias=True, confirmed_bom_count=20)
        self.assertEqual(row["id"], tape["material_catalog_id"])
        ranked = rank_candidates([row], query="平纹样品织带", category="AUXILIARY",
                                 unit="米", by_size=False, aliases={row["id"]: 20})
        self.assertIsNone(ranked["auto_selected_id"])
        self.assertIn("泛名", ranked["reason"])
        for text in ("2.5CM/黑色/丙纶", "3cm宽加密/黑色/75CM"):
            result = self._query(tape["name"], text, "辅料类", "米")
            self.assertFalse(result["top3"][0]["options"])
            self.assertEqual(result["top3"][0]["specification"], "25mm")

    def test_learned_choices_rank_first_without_granting_automatic_selection(self):
        rows = []
        for index, name in enumerate(("连接块", "固定座", "组合扣", "安装扣")):
            rows.append({
                "id": str(index), "name": name, "category": "五金件", "category_key": "HARDWARE",
                "confirmed_alias": False, "confirmed_bom_count": 50 - index,
                "spec_match": {"status": "exact", "options": [{"specification": "小号"}]},
                "units": [{"unit_name": "个"}],
            })

        def choose(manual, candidates=rows):
            return rank_candidates(candidates, query="连接块", category="HARDWARE", unit="个",
                                   by_size=False, aliases={}, manual=manual)

        self.assertEqual(choose({})["auto_selected_id"], "0")
        one = choose({"2": 2})
        self.assertEqual([c["id"] for c in one["top3"]], ["2", "0", "1"])
        self.assertIsNone(one["auto_selected_id"])
        multiple = choose({"2": 2, "3": 3})
        self.assertEqual([c["id"] for c in multiple["top3"]], ["3", "2", "0"])
        self.assertIsNone(multiple["auto_selected_id"])
        self.assertIsNone(choose({"2": 2}, [r for r in rows if r["id"] == "2"])["auto_selected_id"])
        self.assertIsNone(choose({"another-category": 2})["auto_selected_id"])

"""BOM 草稿填一半也能存：填了什么原样留着，确认前必须补全。"""
from io import StringIO
from uuid import uuid4

from django.contrib.auth.models import Permission
from django.core.management import call_command
from django.test import TestCase

from apps.boms.models import Bom, BomLine
from apps.boms.services import _copy_sections
from apps.boms.unfinished_lines import KEY
from apps.material_catalog.models import MaterialCatalog
from . import test_material_flow_bom as fixtures


class UnfinishedLineTests(TestCase):
    setUpFixture = fixtures.MaterialFlowBomTests.setUpFixture
    tearDown = fixtures.MaterialFlowBomTests.tearDown
    material = fixtures.MaterialFlowBomTests.material
    get = fixtures.MaterialFlowBomTests.get
    save = fixtures.MaterialFlowBomTests.save
    verify = fixtures.MaterialFlowBomTests.verify
    pipe_payload = fixtures.MaterialFlowBomTests.pipe_payload

    def setUp(self):
        fixtures.MaterialFlowBomTests.setUp(self)
        self.user.user_permissions.add(*Permission.objects.filter(content_type__app_label="material_catalog"))

    def lines(self, response, title):
        return next(row["lines"] for row in response.data["data"]["sections"] if row["title"] == title)

    def tubes(self, *lines):
        return self.save([{"section_type": "PROFILE", "title": "管材类", "lines": list(lines)}])

    def test_half_filled_lines_of_every_section_are_saved_as_typed(self):
        typed = {
            "管材类": {"part_name": "前脚管", "length_value": "500", "unit_consumption": "", "tube_shape": "圆管", "notes": "等师傅量"},
            "五金件": {"part_name": "", "unit_consumption": "4"},
            "塑料件类": {"part_name": "脚套", "unit": "", "unit_consumption": "四个"},
            "辅料类": {"part_name": "织带", "unit_consumption": "1.5"},
            "面料类": {"part_name": "", "notes": "牛津布，还没定"},
            "包材类": {"part_name": "外箱", "units_per_box": "0"},
            "裁剪明细": {"part_name": "座布", "component_kind": "SEWN_PART", "parts_per_product": None, "unit": "片"},
        }
        types = {"管材类": "PROFILE", "五金件": "ACCESSORY", "塑料件类": "ACCESSORY", "包材类": "ACCESSORY"}
        response = self.save([{"section_type": types.get(title, "FABRIC"), "title": title, "lines": [{**line, "save_unfinished": True}]}
                              for title, line in typed.items()])
        self.assertEqual(response.status_code, 200, response.data)
        for read in (response, self.get()):
            for title, line in typed.items():
                with self.subTest(title=title):
                    row = self.lines(read, title)[0]
                    self.assertTrue(row["unfinished"])
                    self.assertEqual({key: row[key] for key in line}, line)
                    self.assertNotIn(KEY, row["raw_values"])
        self.assertEqual(Bom.objects.get(pk=self.bom.pk).line_count, 7)

    def test_finished_lines_are_saved_normally_beside_an_unfinished_one(self):
        response = self.tubes({"part_name": "没填完", "save_unfinished": True}, self.pipe_payload())
        self.assertEqual(response.status_code, 200, response.data)
        first, second = self.lines(response, "管材类")
        self.assertEqual((first["unfinished"], second["unfinished"]), (True, False))
        self.assertEqual(second["suggested_bar_count"], BomLine.objects.get(pk=second["id"]).suggested_bar_count)
        self.assertIsNotNone(second["suggested_bar_count"])

    def test_confirmation_lists_every_unfinished_line_and_changes_nothing(self):
        self.assertEqual(self.tubes({"part_name": "前脚管", "save_unfinished": True}, {"part_name": "", "save_unfinished": True},
                                    self.pipe_payload()).status_code, 200)
        response = self.verify()
        self.assertEqual(response.status_code, 400, response.data)
        self.assertEqual(response.data["error"]["field_errors"]["purchase_lines"],
                         ["管材类第 1 行「前脚管」：还没填完", "管材类第 2 行「还没选品名」：还没填完"])
        self.assertEqual(Bom.objects.get(pk=self.bom.pk).status, "PENDING_CONFIRMATION")

    def test_confirmed_bom_with_unusable_line_is_listed_without_changing_it(self):
        saved = self.lines(self.tubes(self.pipe_payload()), "管材类")[0]
        self.assertEqual(self.verify().status_code, 200)
        url = f"/api/v1/boms/purchase-problems/?ids={self.bom.pk}"
        self.assertEqual(self.client.get(url).data["data"], {})
        # 旧单在这项检查上线前就确认过，管材资料可能不全。
        line = BomLine.objects.get(pk=saved["id"])
        for field in ("cutting_length_mm", "pieces_per_product", "pieces_per_bar", "raw_bar_length_m",
                      "suggested_bar_count", "suggested_purchase_meters"):
            setattr(line, field, None)
        line.save()
        problems = self.client.get(url).data["data"][str(self.bom.pk)]
        self.assertEqual(len(problems), 1)
        self.assertIn("管材类第 1 行", problems[0])
        output = StringIO()
        call_command("list_unusable_purchase_lines", stdout=output)
        self.assertIn(problems[0], output.getvalue())
        self.assertIn("1 张有问题，1 行", output.getvalue())
        self.assertEqual(Bom.objects.get(pk=self.bom.pk).status, "VERIFIED")
        self.assertEqual(self.client.get("/api/v1/boms/purchase-problems/?ids=x").status_code, 400)

    def test_line_can_be_finished_later(self):
        saved = self.lines(self.tubes({"part_name": "座架", "length_value": "500", "save_unfinished": True}), "管材类")[0]
        response = self.tubes(self.pipe_payload(id=saved["id"]))
        self.assertEqual(response.status_code, 200, response.data)
        row = self.lines(response, "管材类")[0]
        self.assertEqual((row["id"], row["unfinished"], row["unit_consumption"]), (saved["id"], False, "2"))
        self.assertNotIn(KEY, BomLine.objects.get(pk=saved["id"]).raw_values)

    def test_old_page_echoing_the_read_flag_does_not_store_a_line_as_unfinished(self):
        response = self.tubes(self.pipe_payload(unfinished=True))
        self.assertEqual(response.status_code, 200, response.data)
        self.assertFalse(self.lines(response, "管材类")[0]["unfinished"])

    def test_finished_line_edited_half_way_keeps_what_was_typed(self):
        saved = self.lines(self.tubes(self.pipe_payload()), "管材类")[0]
        bars = saved["suggested_bar_count"]
        response = self.tubes({**saved, "unit_consumption": "", "save_unfinished": True})
        self.assertEqual(response.status_code, 200, response.data)
        row = self.lines(self.get(), "管材类")[0]
        self.assertEqual((row["unfinished"], row["unit_consumption"], row["length_value"]), (True, "", "500"))
        # 行上仍是上次填完的数，别处读到的不会是半截内容。
        self.assertEqual(BomLine.objects.get(pk=saved["id"]).suggested_bar_count, bars)
        self.assertEqual(self.verify().status_code, 400)

    def test_piece_waits_when_its_fabric_or_part_is_unfinished(self):
        fabric, part, piece = str(uuid4()), str(uuid4()), str(uuid4())
        response = self.save([
            {"section_type": "FABRIC", "title": "面料类", "lines": [{"part_name": "", "client_key": fabric, "save_unfinished": True}]},
            {"section_type": "FABRIC", "title": "裁剪明细", "lines": [
                {"part_name": "座布", "client_key": part, "component_kind": "SEWN_PART", "parts_per_product": 1, "unit": "片"},
                {"part_name": "大片", "client_key": piece, "component_kind": "CUT_PIECE", "pieces_per_part": 2, "unit": "片",
                 "specification": "50*40", "parent_part_client_key": part, "fabric_source_client_key": fabric},
            ]},
        ])
        self.assertEqual(response.status_code, 200, response.data)
        fabric_row = self.lines(response, "面料类")[0]
        part_row, piece_row = self.lines(self.get(), "裁剪明细")
        self.assertEqual((part_row["unfinished"], piece_row["unfinished"]), (False, True))
        self.assertEqual((piece_row["fabric_source_line_id"], piece_row["parent_part_id"]), (fabric_row["id"], part_row["id"]))
        self.assertNotIn("parent_part_client_key", piece_row)

    def test_copy_keeps_unfinished_lines_and_their_links(self):
        part = str(uuid4())
        self.assertEqual(self.save([{"section_type": "FABRIC", "title": "裁剪明细", "lines": [
            {"part_name": "座布", "client_key": part, "component_kind": "SEWN_PART", "parts_per_product": 1, "unit": "片"},
            {"part_name": "", "component_kind": "CUT_PIECE", "parent_part_client_key": part, "save_unfinished": True},
        ]}]).status_code, 200)
        copy = Bom.objects.get(pk=self.bom.pk)
        copy.pk, copy.version_number, copy.bom_number = uuid4(), copy.version_number + 1, "UNFINISHED-COPY"
        copy._state.adding = True
        copy.save()
        _copy_sections(copy, self.bom)
        parent, piece = BomLine.objects.filter(section__bom=copy, section__title="裁剪明细").order_by("line_number")
        self.assertEqual(piece.raw_values[KEY]["parent_part_id"], str(parent.pk))

    def test_reopened_selection_uses_the_current_catalog_version(self):
        catalog = MaterialCatalog.objects.create(category_key="TUBE", template_key="TUBE", name="没填完测试管")
        selection = {"catalog_version": catalog.updated_at.isoformat(), "scope": "BASE", "processing_state": "RAW",
                     "attributes": {"material": "铁"}}
        self.assertEqual(self.tubes({"part_name": catalog.name, "material_catalog_id": str(catalog.pk),
                                     "material_selection": selection, "save_unfinished": True}).status_code, 200)
        catalog.save()
        row = self.lines(self.get(), "管材类")[0]
        self.assertEqual(row["material_catalog_id"], str(catalog.pk))
        self.assertEqual(row["material_selection"], {**selection, "catalog_version": catalog.updated_at.isoformat(),
                                                     "template_key": "TUBE"})

    def test_unusable_unfinished_payloads_are_rejected(self):
        for line in ({"id": "not-a-uuid"}, {"id": str(uuid4())}, {"part_name": "长" * 20001}, {"draft_image_ids": "x"}):
            with self.subTest(line=str(line)[:40]):
                self.assertEqual(self.tubes({**line, "save_unfinished": True}).status_code, 400)
        self.assertFalse(BomLine.objects.filter(section__bom=self.bom).exists())

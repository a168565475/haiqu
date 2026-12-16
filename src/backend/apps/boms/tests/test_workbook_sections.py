from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

from django.test import SimpleTestCase
from openpyxl import Workbook

from apps.boms.workbook_import import BomWorkbookError, parse_bom_workbook


class WorkbookSectionTests(SimpleTestCase):
    def test_plastic_part_specification_is_distinct_from_tube_fit(self):
        from apps.boms.workbook_sections import _plastic
        from apps.boms.workbook_catalog import _source_attributes
        for original, expected in (
            ('Ф16/PE/黑色', {'specification': 'Φ16', 'material': 'PE', 'color': '黑色'}),
            ('半通孔Ф22/18/PP', {'specification': 'Φ22/18', 'material': 'PP'}),
            ('Ф19半通孔/PP', {'specification': 'Φ19', 'material': 'PP'}),
            ('配22管', {'tube_size': 'Φ22'}),
            ('配∅19圆管--30cm长-5mm厚/光面', {'tube_size': 'Φ19', 'specification': '30cm长-5mm厚'}),
        ):
            with self.subTest(original=original):
                line = dict(part_name='塑件', specification=original, raw_values={}, material='', notes='')
                _plastic(line, {})
                self.assertEqual(_source_attributes(SimpleNamespace(**line), SimpleNamespace(category_key='PLASTIC', template_key='PLASTIC')), expected)
                if 'tube_size' in expected:
                    self.assertIn('配', line['notes'])

    def test_carton_dimensions_use_the_selected_catalog_template(self):
        from apps.boms.workbook_catalog import _source_attributes
        line = SimpleNamespace(material="", part_name="12号/全盖", specification="18x16*102cm", raw_values={})
        for template, size_key in (("PACKAGING_GENERAL", "specification"), ("CARTON", "size")):
            with self.subTest(template=template):
                catalog = SimpleNamespace(category_key="PACKAGING", template_key=template)
                self.assertEqual(_source_attributes(line, catalog), {size_key: "18x16*102cm", "box_type": "全盖"})

    def test_protective_pearl_cotton_lists_cut_size_width_and_thickness_separately(self):
        from apps.boms.workbook_sections import canonicalize_import_sections
        from apps.boms.workbook_catalog import _source_attributes
        line = dict(part_name="珍珠棉1-88*27cm", specification="1.5mm厚度/1.1门幅/白色", material="",
                    notes="成品防护珍珠棉（包材）", raw_values={}, category="塑料件", source_row_number=35)
        section = dict(section_type="ACCESSORY", title="配件清单", source_title_row=3, source_header_row=4,
                       headers={}, calculation_rows=[], lines=[line])
        result, = canonicalize_import_sections([section])
        saved, = result["lines"]
        self.assertEqual((result["title"], saved["part_name"]), ("包材类", "成品防护珍珠棉"))
        attrs = _source_attributes(SimpleNamespace(**saved), SimpleNamespace(category_key="PACKAGING", template_key="PACKAGING_GENERAL"))
        self.assertEqual(attrs, {"color": "白色", "width": "1.1", "thickness": "1.5", "specification": "88*27cm"})

    def test_select_product_bom_and_keep_only_independent_rows_of_merged_name(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "two-products.xlsx"
            workbook = Workbook()
            for product in ("A", "B"):
                sheet = workbook.create_sheet(f"{product}-BOM")
                for coord, value in {"A2": "产品编号", "C2": product, "A3": "产品名称", "C3": "椅子",
                                     "E4": "生产单号", "H4": "HT-1", "A5": "产品数量", "C5": 202,
                                     "A7": "面辅料清单", "A8": "序号", "D8": "裁片名称", "H8": "裁片尺寸",
                                     "K8": "单位", "L8": "单采购量", "M8": "订单量", "N8": "总采购量",
                                     "D9": "魔术贴", "H9": "毛/宽2cm", "K9": "M", "N9": 11.11,
                                     "H10": "齿/宽2cm", "N10": 11.11, "T11": "另一张重表",
                                     "D12": "总共", "N12": 22.22}.items():
                    sheet[coord] = value
                sheet.merge_cells("D9:F11")
                sheet.merge_cells("K9:K10")
            workbook.save(path)
            selected = SimpleNamespace(product_code_snapshot="B",
                                       production_task=SimpleNamespace(task_number="HT-1", order_number="", contract_number=""))
            plan = parse_bom_workbook(path, path.name, product_line=selected, catalog_categories={})
            self.assertEqual(plan["sheet_name"], "B-BOM")
            section, = plan["sections"]
            self.assertEqual([line["source_row_number"] for line in section["lines"]], [9, 10])
            self.assertEqual([line["unit"] for line in section["lines"]], ["M", "M"])
            self.assertEqual(section["calculation_rows"][0]["source_row_number"], 12)
            workbook.copy_worksheet(sheet)
            workbook.save(path)
            workbook.close()
            with self.assertRaisesMessage(BomWorkbookError, "对应多张 BOM"):
                parse_bom_workbook(path, path.name, product_line=selected, catalog_categories={})

    def test_mixed_source_blocks_become_actual_material_sections(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "example.xlsx"
            workbook = Workbook()
            sheet = workbook.create_sheet("BOM")
            for coordinate, value in {"A2": "产品编号", "C2": "A", "A3": "产品名称", "C3": "椅子",
                                      "E4": "生产单号", "H4": "HT-1", "A5": "产品数量", "C5": 202}.items():
                sheet[coordinate] = value
            for row in (
                ["型材清单"], ["序号", "类别", "材质", "配件名称", "规格/厚度", "", "", "长度", "单耗", "总耗", "单位"],
                [1, "型材", "铁", "床头管", "Φ", 16, 0.8, 500, 2, 404, "PCS", "", 4, "切", 8, "支", 51],
                [2, "", "", "塑粉", "黑色亮光喷塑", "", "", "", "", "单套面积", "", 0.3, "㎡", "", "", "箱", 3],
                ["配件清单"], ["序号", "类别", "材质", "配件名称", "规格", "", "", "颜色", "单耗", "订单量", "单位"],
                [1, "塑料件及包材", "五金件", "铆钉", "Ф", 5, 32, "蓝白锌", 1, 202, "PCS"],
                [2, "", "塑料件", "八角半通塑件", "Ф16/PP/黑色", "", "", "", 1, 202, "PCS"],
                [3, "", "", "邮购盒-纸箱", "60×20×32cm", "", "", "", 1, 202, "个"],
                ["面辅料清单"], ["序号", "配件名称", "", "裁片名称", "", "", "裁片量", "裁片尺寸", "颜色", "门幅", "单位", "单采购量", "订单量", "总采购量", "", "", "材质"],
                [1, "扶手", "", "拉链头", "", "", 1, "5#", "黑色", "", "PCS", 2, 201, 402],
                [2, "", "", "袋口绳", "", "", 1, "3mm", "黑色", "", "M", 1, 0, 0, "", "", "外供"],
            ):
                sheet.append(row)
            workbook.save(path)
            workbook.close()
            plan = parse_bom_workbook(path, path.name)
        by_name = {line["part_name"]: (section["title"], line) for section in plan["sections"] for line in section["lines"]}
        self.assertEqual(by_name["塑粉"][0], "辅料类")
        self.assertEqual(by_name["塑粉"][1]["unit"], "箱")
        self.assertEqual(by_name["塑粉"][1]["total_purchase_quantity"], "3")
        self.assertEqual(by_name["床头管"][1]["raw_values"]["tube_cut_piece_count"], "8")
        self.assertEqual(by_name["铆钉"][0], "五金件")
        self.assertEqual(by_name["铆钉"][1]["specification"], "Φ5×32")
        self.assertEqual(by_name["铆钉"][1]["raw_values"]["hardware_color"], "蓝白锌")
        self.assertEqual(by_name["八角半通塑件"][0], "塑料件类")
        self.assertEqual(by_name["八角半通塑件"][1]["specification"], "Φ16")
        self.assertEqual(by_name["八角半通塑件"][1]["material"], "PP")
        self.assertEqual(by_name["邮购盒-纸箱"][0], "包材类")
        self.assertEqual(by_name["拉链头"][0], "辅料类")
        self.assertEqual(by_name["拉链头"][1]["specification"], "5#")
        self.assertEqual(by_name["拉链头"][1]["raw_values"]["workbook_quantity"], {
            "unit": "PCS", "unit_consumption": "2", "source_order_quantity": "201", "total_purchase_quantity": "402",
        })
        self.assertEqual(by_name["袋口绳"][1]["raw_values"]["workbook_quantity"]["total_purchase_quantity"], "0")
        self.assertIs(by_name["袋口绳"][1]["raw_values"]["purchase_required"], False)

    def test_profile_geometry_uses_two_dimensions_without_inventing_cross_section(self):
        from apps.boms.workbook_sections import _pipe
        for e, f, formula, confirmed, expected in (
            ("Φ", "25*25", "=25*4*H10/1000000", "", ("方管", "25*25")),
            ("25", "25", "=E10*4*(H10*I10)/1000000", "", ("方管", "25*25")),
            ("", "32*32", "=(32+32)*2*H10/1000000", "", ("方管", "32*32")),
            ("28*14", "23", "=I10*H10*F10*3.14/1000000", "", ("", "28*14")),
            ("Φ", "28*20", "=I10*H10*20*28*3.14/10000000", "椭圆管", ("椭圆管", "28*20")),
            ("∅", "16", "", "", ("圆管", "16")),
        ):
            with self.subTest(e=e, f=f, confirmed=confirmed):
                raw = {"E": e, "F": f, "G": "0.7", "tube_shape": e, "tube_diameter": f, "tube_thickness": "0.7"}
                line = {"source_row_number": 10, "part_name": "测试管", "material": "铁", "notes": "", "raw_values": raw, "source_formulas": {"T": formula}}
                _pipe(line, {"E": "规格/厚度（MM）", "T": "配件面积"}, {"tube_shape": confirmed})
                self.assertEqual((raw["tube_shape"], raw["tube_diameter"]), expected)
                self.assertEqual(raw["E"], e)
                self.assertEqual(bool(raw.get("import_review_reasons")), not bool(expected[0]))

    def test_composite_auxiliary_and_tube_fit_do_not_corrupt_material_or_spec(self):
        from apps.boms.workbook_sections import _auxiliary, _plastic

        for name, description, product_material, color, spec in (
            ("魔术贴", "2.5cm宽/黑色/29.5长", "", "黑色", "2.5cm"),
            ("袋口绳", "1200D/Φ3mm/90cm/黑色", "", "黑色", "1200D/Φ3mm"),
            ("包边带", "2.3cm宽/黑色", "HTB-001A", "黑色", "2.3cm"),
            ("喷胶棉", "105*60/58cm", "120g/割好回厂", "白色", "105*60/58cm"),
        ):
            with self.subTest(name=name):
                raw = {"H": description, "I": "白色" if name == "喷胶棉" else "", "Q": product_material}
                line = {"raw_values": raw, "part_name": name, "material": product_material, "notes": ""}
                _auxiliary(line, {})
                self.assertEqual((line["specification"], raw.get("accessory_color"), line["material"]), (spec, color, ""))
                if name == "喷胶棉":
                    self.assertEqual((raw["workbook_gram_weight"], line["notes"]), ("120", "割好回厂"))
                if name == "魔术贴":
                    self.assertIn("29.5长", line["notes"])
        line = {"raw_values": {}, "material": "标准件", "notes": "", "specification": "匹配Ф18与Ф13管"}
        _plastic(line, {})
        self.assertEqual((line["specification"], line["material"], line["raw_values"]["tube_size"]), ("", "", "Φ18/13"))
        self.assertIn("匹配", line["notes"])

    def test_one_product_create_rejects_other_colour_blocks_and_quotes_source_rows(self):
        from apps.boms.workbook_import import _check_single_product_sections

        common = [(8, "型材清单", "PROFILE"), (17, "配件清单", "ACCESSORY")]
        black = (62, "黑色（永前定色092204A）-面辅料清单", "FABRIC")
        blue = (88, "蓝色（永前定色092205C）-面辅料清单", "FABRIC")
        self.assertIsNone(_check_single_product_sections(common + [black], "本款BOM"))
        with self.assertRaisesMessage(BomWorkbookError, "第62行「黑色（永前定色092204A）」、第88行「蓝色（永前定色092205C）」"):
            _check_single_product_sections(common + [black, blue], "本款BOM")

    def test_pipe_material_uses_only_one_matching_task_and_one_product(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "管材.xlsx"
            wb = Workbook()
            task = wb.active
            for cell, value in {"A1":"生产任务单", "A2":"生产单号", "C2":"HT0001", "A8":1, "B8":"椅", "E8":2,
                                "E10":"管材", "G10":"铁管", "I10":"铁管喷前22*0.7mm"}.items():
                task[cell] = value
            bom = wb.create_sheet("BOM")
            for cell, value in {"A2":"产品编号","C2":"A", "A3":"产品名称","C3":"椅", "E4":"生产单号","H4":"HT0001",
                                "A7":"型材清单","A8":"序号","C8":"材质","D8":"配件名称","E8":"规格/厚度",
                                "A9":1,"D9":"扶手管","E9":"Φ","F9":22,"G9":0.7}.items():
                bom[cell] = value
            def single_line():
                wb.save(path)
                return parse_bom_workbook(path, path.name, sheet_name="BOM")["sections"][0]["lines"][0]
            self.assertEqual(single_line()["raw_values"]["workbook_material_source_cell"], "Sheet!G10")
            task["A9"], task["B9"], task["E9"] = 2, "床", 3
            self.assertEqual(single_line()["material"], "")
            wb.close()

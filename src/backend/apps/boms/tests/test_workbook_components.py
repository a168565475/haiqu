from django.test import SimpleTestCase, TestCase

from ..component_structure import imported_component_structure
from ..models import BomLine, BomSection
from ..workbook_components import link_workbook_components, split_fabric_components
from ..workbook_sections import canonicalize_import_sections
from . import test_material_flow_bom as fixtures


class FabricWorkbookTests(SimpleTestCase):
    def test_cotton_rope_is_one_accessory_but_rope_fabric_piece_stays_a_cut(self):
        section = {'source_title_row': 29, 'source_header_row': 30, 'section_type': 'FABRIC', 'title': '面辅料清单',
                   'calculation_rows': [], 'headers': {'D': '裁片名称', 'H': '原材料', 'G': '裁片量',
                   'K': '单位', 'L': '单采购量', 'M': '订单量', 'N': '总采购量'}}
        section['lines'] = [dict(source_row_number=row, part_name=name, material='', unit='M', notes='',
            raw_material=desc, category='面料', specification='', cut_piece_quantity='1', purchase_consumption='0.4',
            source_order_quantity='2042', total_purchase_quantity='816.8', raw_values=dict(D=name, H=desc, G='1',
            K='M', L='0.4', M='2042', N='816.8')) for row, name, desc in (
                (37, '棉绳', 'Φ3MM/白色/涤棉'), (38, '棉绳固定布20*5cm', '300*300D/PE/白色/1.5门幅'))]
        sections = {s['title']: s['lines'] for s in canonicalize_import_sections([section])}
        rope, = sections['辅料类']
        self.assertEqual((rope['part_name'], rope['material'], rope['specification'], rope['raw_values']['accessory_color']),
                         ('棉绳', '涤棉', 'Φ3MM', '白色'))
        self.assertEqual((rope['unit'], rope['total_purchase_quantity']), ('M', '816.8'))
        self.assertFalse(any(row['source_row_number'] == 37 for key in ('面料类','裁剪明细') for row in sections[key]))
        self.assertTrue(any(row['part_name'] == '棉绳固定布' for row in sections['裁剪明细']))

    def test_source_fabric_keeps_color_card_suffix_and_striped_pattern(self):
        from ..workbook_components import _source_fabric
        for original, expected in (
            ('300*300D／PE/1.5M门幅\n/永前色卡2026-F/23#灰', ('灰', '永前色卡2026-F', '23')),
            ('400*300D/PE/1.5门幅/黄秀#18号米色', ('米色', '黄秀', '18')),
            ('300D*300D／PE/1.5门幅/蓝白绿条纹', ('蓝白绿条纹', '', '')),
            ('300D*300D/PE/1.5门幅/签样待定', ('', '', '')),
        ):
            with self.subTest(original=original):
                item = _source_fabric({'source_row_number': 10, 'raw_values': {}}, '布料', original, '', {}, generated=True)
                raw = item['raw_values']
                self.assertEqual((raw['fabric_color_name'], raw['fabric_color_card'], raw['fabric_color_code']), expected)

    def test_mesh_weight_per_area_excludes_sample_total_weight(self):
        from ..workbook_catalog import _source_attributes
        from types import SimpleNamespace
        for note, expected in [('160g/平方', '160'), ('样品共重160g', None)]:
            with self.subTest(note=note):
                section = {'source_title_row': 69, 'headers': {'D': '裁片名称', 'H': '原材料', 'Q': '重量/g'},
                           'lines': [{'part_name': '网布67.5*33', 'source_row_number': 77, 'cut_piece_quantity': '1',
                                      'raw_values': {'D': '网布67.5*33', 'H': '1.5M门幅/加厚摇篮网/黑色', 'Q': note}}]}
                item, = [row for section_title, row in split_fabric_components(section) if section_title == '面料类']
                catalog = SimpleNamespace(category_key='FABRIC', template_key='AUXILIARY_GENERAL')
                attrs = _source_attributes(SimpleNamespace(**item), catalog)
                self.assertEqual((attrs.get('material'), attrs.get('width'), attrs.get('gram_weight')),
                                 ('加厚摇篮网', '1.5', expected))

    def test_cut_size_and_original_color_identifiers_from_different_layouts(self):
        section = {
            'source_title_row': 8, 'headers': {'B': '部位', 'D': '裁片名称', 'H': '裁片尺寸',
                                             'I': '颜色', 'J': '门幅', 'Q': '材质'},
            'lines': [
                {'source_row_number': row, 'part_name': name, 'cut_piece_quantity': '1',
                 'raw_values': {'B': '扶手', 'D': name, 'H': size, 'I': color,
                                'J': '1.5门幅', 'Q': '300*300DPE'}}
                for row, name, size, color in [
                    (10, '杯托底Ф10CM', '', '绿色永前定色（092203B）'),
                    (11, '右大手', '长72*宽45CM', '#4目绿'), (12, '扶手裁片', '', '墨绿#4')]
            ],
        }
        result = split_fabric_components(section)
        fibers = [line for title, line in result if title == '面料类']
        cut = [line for title, line in result if line.get('component_kind') == 'CUT_PIECE']
        self.assertEqual([line['specification'] for line in cut], ['Ф10CM', '长72*宽45CM', ''])
        self.assertEqual([line['raw_values']['fabric_color_name'] for line in fibers], ['绿色', '目绿', '墨绿'])
        self.assertEqual([line['raw_values']['fabric_color_code'] for line in fibers], ['092203B', '4', '4'])
        self.assertEqual(fibers[0]['raw_values']['fabric_color_card'], '永前定色')
        self.assertTrue(all(line['material'] == 'PE' for line in fibers))
        self.assertEqual(cut[2]['raw_values']['workbook_fabric_key'], 'fabric:12')
        self.assertIn('请补裁片的实际裁剪尺寸。', cut[2]['raw_values']['import_review_reasons'])

    def test_one_purchase_row_shared_by_two_cut_pieces_and_an_auxiliary_stays_separate(self):
        section = {'title': '面辅料清单', 'section_type': 'FABRIC', 'source_title_row': 18,
                   'source_header_row': 19, 'calculation_rows': [], 'fabric_merges': [
                       (20, 22, 2, 3), (20, 21, 9, 10), (20, 21, 12, 12), (20, 21, 14, 16)],
                   'headers': {'B': '配件名称', 'D': '裁片名称', 'G': '裁片量', 'H': '裁片尺寸',
                               'I': '颜色', 'J': '门幅', 'K': '单位', 'L': '单采购量', 'N': '总采购量'}}
        def line(row, name, raw):
            return {'source_row_number': row, 'part_name': name, 'raw_values': raw, 'material': '',
                    'specification': '', 'raw_material': '', 'notes': '', 'category': '', 'unit': raw.get('K', ''),
                    'cut_piece_quantity': raw.get('G', ''), 'purchase_consumption': raw.get('L', ''),
                    'source_order_quantity': raw.get('M', ''), 'total_purchase_quantity': raw.get('N', '')}

        section['lines'] = [
            line(20, '中间拼布', dict(B='椅面', D='中间拼布', G='1', H='106.5*43/33.5',
                                  I='300*300D牛津布PE涂层/黄秀#23银灰/1.5门幅', K='M', L='1.17', M='202', N='236.34')),
            line(21, '后大片', dict(D='后大片', G='2', H='105*60/58cm')),
            line(22, '喷胶棉', dict(D='喷胶棉', G='1', H='105*60/58cm', I='白色', K='片', L='1', M='202', N='202')),
        ]
        sections = canonicalize_import_sections([section], overrides={20: {'parts_per_product': 1}})
        by_title = {s['title']: s['lines'] for s in sections}
        fabric, = by_title['面料类']
        self.assertEqual((fabric['specification'], fabric['material'], fabric['total_purchase_quantity']),
                         ('300*300D', 'PE', '236.34'))
        self.assertEqual((fabric['raw_values']['fabric_color_name'], fabric['raw_values']['fabric_width']), ('银灰', '1.5'))
        sewn, first, second = by_title['裁剪明细']
        self.assertEqual((sewn['component_kind'], first['pieces_per_part'], second['pieces_per_part']), ('SEWN_PART', 1, 2))
        for cut in (first, second):
            self.assertEqual(cut['raw_values']['workbook_fabric_key'], fabric['raw_values']['workbook_component_key'])
            self.assertEqual(cut['raw_values']['workbook_parent_key'], sewn['raw_values']['workbook_component_key'])
            self.assertEqual(cut['total_purchase_quantity'], '')
            self.assertNotIn('workbook_quantity', cut['raw_values'])
        aux, = by_title['辅料类']
        self.assertEqual((aux['part_name'], aux['unit']), ('喷胶棉', '片'))
        self.assertFalse(imported_component_structure({'sections': sections})['pending'])


class FabricWorkbookLinkTests(TestCase):
    setUpFixture = fixtures.MaterialFlowBomTests.setUpFixture
    tearDown = fixtures.MaterialFlowBomTests.tearDown
    material = fixtures.MaterialFlowBomTests.material

    def setUp(self):
        fixtures.MaterialFlowBomTests.setUp(self)

    def test_resolve_source_and_parent_for_inserted_draft_lines_idempotently(self):
        face = BomSection.objects.create(bom=self.bom, line_number=2, section_type='FABRIC', title='面料类')
        cuts = BomSection.objects.create(bom=self.bom, line_number=3, section_type='FABRIC', title='裁剪明细')
        mesh = BomLine.objects.create(section=face, line_number=1, part_name='网布',
                                      raw_values={'workbook_component_key': 'fabric:48'})
        part = BomLine.objects.create(section=cuts, line_number=1, part_name='椅面', component_kind='SEWN_PART',
                                      raw_values={'workbook_component_key': 'part:38:椅面'})
        cut = BomLine.objects.create(section=cuts, line_number=2, part_name='侧袋网布', component_kind='CUT_PIECE',
                                     raw_values={'workbook_component_key': 'cut:48', 'workbook_fabric_key': 'fabric:48',
                                                 'workbook_parent_key': 'part:38:椅面'})
        link_workbook_components(self.bom)
        link_workbook_components(self.bom)
        cut.refresh_from_db()
        self.assertEqual((cut.fabric_source_line_id, cut.parent_part_id), (mesh.pk, part.pk))

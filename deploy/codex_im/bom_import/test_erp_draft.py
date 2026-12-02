import hashlib
import json
import sys
from copy import deepcopy
from io import BytesIO
from pathlib import Path
from unittest.mock import patch

from django.conf import settings
from django.contrib.auth.models import Permission
from django.test import TestCase, override_settings
from openpyxl import load_workbook
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError

from apps.audit.models import AuditLog
from apps.boms.api.serializers import FIXED_BOM_SECTIONS
from apps.boms.models import Bom, BomLine, BomStatus
from apps.boms.tests import test_bom_api as bom_fixtures
from apps.core.api.exceptions import Conflict
from apps.files.models import BusinessFile
from apps.procurement.models import PurchaseGroup, PurchaseOrder, PurchaseRequest
from apps.production_tasks.models import ProductionTaskProduct
from apps.products.models import RawMaterialInformation
from apps.reference_data.models import AccessoryMaterial, AccessoryProductName, AccessorySpecification, ProductCategory, ProductionUnit
from apps.wecom.models import WeComBinding, WeComConfig

from . import erp_draft


@override_settings(FILE_VIRUS_SCAN_ENABLED=False)
class OwnerBomDraftTests(TestCase):
    def setUp(self):
        bom_fixtures.BomApiTests.setUp(self)
        self.addCleanup(bom_fixtures.BomApiTests.tearDown, self)
        self.corp = 'test-owner-bom-corp'
        self.member = 'test-owner-bom-member'
        WeComConfig.objects.update_or_create(singleton=1, defaults={'corp_id': self.corp, 'enabled': True})
        self.binding = WeComBinding.objects.create(corp_id=self.corp, user_id=self.member, employee=self.employee,
                                                  member_name=self.employee.display_name, source='MANUAL')

    def actor(self):
        return erp_draft.resolve_actor(corp_id=self.corp, wecom_user_id=self.member)

    def workbook(self):
        # Keep one independently identifiable hardware row in the existing ERP import template.
        unit = self.product.unit
        part = AccessoryProductName.objects.create(product_name='测试专用铆钉')
        AccessoryMaterial.objects.create(material_name='测试专用钢')
        AccessorySpecification.objects.create(product_name=part, specification_value='TEST-4X35')
        raw = RawMaterialInformation.objects.create(
            material_number='TEST-RIVET-001', material_name=part.product_name, item_type='MATERIAL',
            category=ProductCategory.objects.get(category_name='五金', item_type='MATERIAL'),
            material='测试专用钢', specification='TEST-4X35', unit=unit,
        )
        self.task.delivery_batches.filter(line_number=2).update(quantity=5)
        original = bom_fixtures.BomApiTests.workbook_bytes(self)
        book = load_workbook(original)
        sheet = book['BOM数据']
        sheet.delete_rows(15, sheet.max_row - 14)
        sheet.delete_rows(8, 4)
        sheet['C5'] = self.product_line.quantity
        sheet['C10'], sheet['D10'], sheet['E10'] = raw.material, raw.material_name, raw.specification
        sheet['J10'], sheet['K10'] = self.product_line.quantity, unit.unit_name
        sheet['O9'], sheet['O10'] = '物料编码', raw.material_number
        output = BytesIO()
        book.save(output)
        book.close()
        return dict(task_number=self.task.task_number, product_line_id=str(self.product_line.pk),
                    filename='bom.xlsx', content=output.getvalue())

    def test_exact_task_lookup_and_binding(self):
        result = erp_draft.lookup(self.actor(), task_number=self.task.task_number)
        self.assertEqual(result['task_number'], self.task.task_number)
        self.assertEqual([str(row['id']) for row in result['products']], [str(self.product_line.pk)])
        with self.assertRaises(NotFound):
            erp_draft.lookup(self.actor(), task_number=self.task.task_number[:-1])
        with self.assertRaises(PermissionDenied):
            erp_draft.resolve_actor(corp_id='another-corp', wecom_user_id=self.member)
        self.user.is_active = False
        self.user.save(update_fields=['is_active'])
        with self.assertRaises(PermissionDenied):
            self.actor()

    def test_bound_reader_without_add_permission_cannot_create(self):
        args = self.workbook()
        actor = self.actor()
        preview = erp_draft.prepare(actor, **args)
        self.assertTrue(preview['ready'], preview['issues'])
        self.user.user_permissions.remove(Permission.objects.get(content_type__app_label='boms', codename='add_bom'))
        with self.assertRaises(PermissionDenied):
            erp_draft.commit(self.actor(), **args, preview_digest=preview['preview_digest'])
        self.assertFalse(Bom.objects.filter(product_line=self.product_line).exists())

    def test_source_xlsx_is_saved_once_as_a_pending_draft(self):
        args = self.workbook()
        actor = self.actor()
        counts_before = [model.objects.count() for model in (RawMaterialInformation, PurchaseGroup, PurchaseRequest, PurchaseOrder)]
        preview = erp_draft.prepare(actor, **args)
        self.assertTrue(preview['ready'], preview['issues'])
        self.assertFalse(Bom.objects.filter(product_line=self.product_line).exists())
        result = erp_draft.commit(actor, **args, preview_digest=preview['preview_digest'])
        seen_again = erp_draft.commit(actor, **args, preview_digest=preview['preview_digest'])
        self.assertFalse(result['replayed'])
        self.assertTrue(seen_again['replayed'])
        self.assertEqual(result['bom_id'], seen_again['bom_id'])
        bom = Bom.objects.select_related('source_file').get(product_line=self.product_line)
        self.assertEqual(str(bom.pk), str(result['bom_id']))
        self.assertEqual(bom.status, BomStatus.PENDING_CONFIRMATION)
        self.assertIsNone(bom.confirmed_at)
        self.assertEqual(bom.created_by_employee_id, self.employee.pk)
        self.assertEqual(bom.source_file.content_hash, hashlib.sha256(args['content']).hexdigest())
        self.assertEqual((Path(self.media_dir.name) / bom.source_file.storage_key).read_bytes(), args['content'])
        saved_line = BomLine.objects.get(section__bom=bom)
        source_material = RawMaterialInformation.objects.get(material_number='TEST-RIVET-001')
        self.assertEqual(saved_line.part_name, source_material.material_name)
        self.assertEqual(saved_line.raw_values['source_inventory_material_id'], str(source_material.pk))
        self.assertEqual(AuditLog.objects.filter(object_type='BOM', object_id=bom.pk, action='CREATE', actor_employee=self.employee).count(), 1)
        self.assertEqual([model.objects.count() for model in (RawMaterialInformation, PurchaseGroup, PurchaseRequest, PurchaseOrder)], counts_before)

    def test_different_product_line_conflicts_with_workbook(self):
        args = self.workbook()
        other = ProductionTaskProduct.objects.create(
            production_task=self.task, line_number=2, product_name_snapshot='另一产品',
            product_code_snapshot='TEST-OTHER', quantity=10, unit=self.product.unit, currency=self.currency,
            unit_price=1, total_amount=10, exchange_rate=1,
        )
        preview = erp_draft.prepare(self.actor(), **{**args, 'product_line_id': str(other.pk)})
        self.assertFalse(preview['ready'])
        self.assertTrue(preview['issues'])
        self.assertFalse(Bom.objects.filter(production_task=self.task).exists())

    def test_same_product_code_in_two_colors_needs_color_evidence(self):
        args = self.workbook()
        self.product_line.color_name_snapshot = '红色'
        self.product_line.save(update_fields=['color_name_snapshot'])
        ProductionTaskProduct.objects.create(
            production_task=self.task, line_number=2, product=self.product,
            product_code_snapshot=self.product_line.product_code_snapshot,
            product_name_snapshot=self.product_line.product_name_snapshot, color_name_snapshot='蓝色',
            quantity=10, unit=self.product.unit, currency=self.currency, unit_price=1, total_amount=10, exchange_rate=1,
        )
        preview = erp_draft.prepare(self.actor(), **args)
        self.assertFalse(preview['ready'])
        self.assertTrue(preview['issues'])
        self.assertFalse(Bom.objects.filter(production_task=self.task).exists())

    def one_sheet_plan(self):
        args = self.workbook()
        book = load_workbook(BytesIO(args['content']))
        del book['生产任务单']
        sheet = book.active
        sheet.title = '工程部用料'
        cells = {'part_name': 'D10', 'material_number': 'O10', 'specification': 'E10', 'unit': 'K10', 'unit_consumption': 'I10'}
        row = {field: str(sheet[ref].value) for field, ref in cells.items()}
        row.update(source_sheet=sheet.title, source_row_number=10, source_cells=cells)
        sections = [{'title': title, 'section_type': kind, 'lines': [row] if title == '五金件' else []}
                    for title, kind in FIXED_BOM_SECTIONS]
        args['sections'] = sections
        args['product_evidence'] = {key: {'sheet': sheet.title, 'cell': ref} for key, ref in (
            ('task_number', 'H4'), ('product_code', 'C2'), ('quantity', 'C5'))}
        output = BytesIO()
        book.save(output)
        book.close()
        args['content'] = output.getvalue()
        return args, row

    def test_one_sheet_mapping_uses_original_cells_and_saves_its_evidence(self):
        args, row = self.one_sheet_plan()
        cells = row['source_cells']
        args['expected_source_rows'] = [{'sheet': '工程部用料', 'row': 10}]
        actor = self.actor()

        changed = deepcopy(args)
        next(s for s in changed['sections'] if s['title'] == '五金件')['lines'][0]['unit_consumption'] = '400'
        invalid = erp_draft.prepare(actor, **changed)
        self.assertFalse(invalid['ready'])
        self.assertIn('source_mismatch', [issue['code'] for issue in invalid['issues']])
        self.assertFalse(Bom.objects.filter(product_line=self.product_line).exists())

        preview = erp_draft.prepare(actor, **args)
        self.assertTrue(preview['ready'], preview['issues'])
        result = erp_draft.commit(actor, preview_digest=preview['preview_digest'], **args)
        draft = Bom.objects.get(pk=result['bom_id'])
        self.assertEqual(draft.status, BomStatus.PENDING_CONFIRMATION)
        self.assertEqual(draft.source_quantity, self.product_line.quantity)
        self.assertEqual(draft.source_metadata['wecom_product_evidence'], args['product_evidence'])
        source = draft.source_metadata['wecom_source_rows'][0]
        raw = RawMaterialInformation.objects.get(material_number='TEST-RIVET-001')
        self.assertEqual((source['sheet'], source['row'], source['cells'], source['material_id']), ('工程部用料', 10, cells, str(raw.pk)))
        self.assertEqual(draft.sections.count(), 7)
        self.assertEqual(BomLine.objects.get(section__bom=draft).raw_values['source_inventory_material_id'], str(raw.pk))

    @override_settings(FILE_VIRUS_SCAN_ENABLED=True)
    def test_controller_imports_all_classified_rows_and_returns_same_draft_on_retry(self):
        # Deployment runs these sibling scripts directly, with their directory on the import path.
        with patch.object(sys, 'path', [str(Path(__file__).resolve().parent), *sys.path]):
            import import_service
            from model_worker import OUTPUT
            from workbook_tools import prepare_job

            args, _ = self.one_sheet_plan()
            actor = self.actor()
            product_id = args['product_line_id']
            history = [{'source': '上传说明', 'text': '保存这张用料表的 BOM 草稿'}]
            root = Path(self.media_dir.name)
            with patch.object(import_service, 'JOBS', root / 'jobs'), patch.object(import_service, 'STATE', root / 'state'):
                import_service.initialize()
                with import_service.database() as db:
                    key = import_service.begin(db, [(args['filename'], args['content'])], history[0]['text'])
                    job = dict(db.execute('SELECT * FROM jobs WHERE id=?', (key,)).fetchone())
                folder = import_service.JOBS / key
                evidence = prepare_job(folder, import_service.file_paths(job), settings.BASE_DIR)
                self.assertEqual(evidence['sources'][0]['scan_status'], 'CLEAN')
                import_service.write_json(folder / 'evidence.json', evidence)
                coverage = [dict(source='file_1', sheet='工程部用料', first=first, last=last, kind=kind,
                                 product_line_ids=targets, reason=reason) for first, last, kind, targets, reason in (
                    (1, 7, 'task', [], '生产任务、产品及数量'), (8, 9, 'header', [], '配件清单标题及列标题'),
                    (10, 10, 'material', [product_id], '此产品的铆钉用量'),
                )]
                result = dict(action='bom', has_bom=True, message='', task_json='{}', coverage_json=json.dumps(coverage), targets=[{
                    'source': 'file_1', 'task_number': self.task.task_number, 'product_line_id': product_id,
                    'sections_json': json.dumps(args['sections']), 'product_evidence_json': json.dumps(args['product_evidence']),
                }])
                self.assertEqual(set(result), set(OUTPUT['required']))
                first_state, first_reply = import_service.validate_plan(actor, result, job, history, {})
                self.assertEqual(first_state, 'done', first_reply)
                bom = Bom.objects.get(product_line=self.product_line)
                self.assertEqual(bom.status, BomStatus.PENDING_CONFIRMATION)
                self.assertIn(bom.bom_number, first_reply)
                self.assertIn(f'/boms/{bom.pk}/edit', first_reply)
                replay = import_service.validate_plan(actor, result, job, history, {})
                self.assertEqual(replay, (first_state, first_reply))
                self.assertEqual(Bom.objects.filter(product_line=self.product_line).count(), 1)
                self.assertEqual(BusinessFile.objects.filter(content_hash=hashlib.sha256(args['content']).hexdigest()).count(), 1)

    def test_missing_and_unexpected_material_rows_report_exact_sheet_and_row(self):
        args, _ = self.one_sheet_plan()
        book = load_workbook(BytesIO(args['content']))
        sheet = book['工程部用料']
        for cell in sheet[10]:
            sheet.cell(row=11, column=cell.column, value=cell.value)
        sheet['A11'] = 2
        output = BytesIO()
        book.save(output)
        book.close()
        args['content'] = output.getvalue()
        args['expected_source_rows'] = [{'sheet': '工程部用料', 'row': 11}]

        actor = self.actor()
        preview = erp_draft.prepare(actor, **args)
        self.assertFalse(preview['ready'])
        self.assertEqual({(i['code'], i['field'], i['sheet'], i['row']) for i in preview['issues']}, {
            ('missing_source_row', 'sections', '工程部用料', 11), ('unexpected_source_row', 'sections', '工程部用料', 10),
        })
        with self.assertRaises(ValidationError):
            erp_draft.commit(actor, **args, preview_digest=preview['preview_digest'])
        self.assertFalse(Bom.objects.filter(product_line=self.product_line).exists())

    def test_stock_code_with_known_usage_resolves_only_a_unique_stock_name_and_unit(self):
        args, row = self.one_sheet_plan()
        book = load_workbook(BytesIO(args['content']))
        sheet = book['工程部用料']
        for cell in ('C10', 'D10', 'E10', 'K10'):
            sheet[cell] = None
        output = BytesIO()
        book.save(output)
        book.close()
        args['content'] = output.getvalue()
        for field in ('part_name', 'specification', 'unit'):
            del row[field]
            del row['source_cells'][field]
        self.assertEqual(set(row['source_cells']), {'material_number', 'unit_consumption'})
        raw = RawMaterialInformation.objects.get(material_number=row['material_number'])
        actor = self.actor()
        preview = erp_draft.prepare(actor, **args)
        self.assertTrue(preview['ready'], preview['issues'])
        saved = erp_draft.commit(actor, **args, preview_digest=preview['preview_digest'])
        line = BomLine.objects.get(section__bom_id=saved['bom_id'])
        self.assertEqual((line.part_name, line.unit, line.raw_values['source_inventory_material_id']),
                         (raw.material_name, raw.unit.unit_name, str(raw.pk)))

        different_unit = ProductionUnit.objects.create(unit_code='TEST-PACK', unit_name='测试专用包')
        RawMaterialInformation.objects.create(material_number=raw.material_number, material_name=raw.material_name,
            unit=different_unit, item_type=raw.item_type, category=raw.category, source_row_number=987654321)
        ambiguous = erp_draft.prepare(actor, **args)
        self.assertFalse(ambiguous['ready'])
        self.assertTrue(any(i['code'] == 'material_match' for i in ambiguous['issues']))

    def test_section_color_must_match_inventory_even_when_name_is_unique(self):
        args, row = self.one_sheet_plan()
        del row['material_number']
        del row['source_cells']['material_number']
        book = load_workbook(BytesIO(args['content']))
        sheet = book['工程部用料']
        sheet['O10'] = None
        sheet['P9'], sheet['P10'] = '颜色', '银白'
        output = BytesIO()
        book.save(output)
        book.close()
        args['content'] = output.getvalue()
        raw = RawMaterialInformation.objects.get(material_number='TEST-RIVET-001')
        for section_name, category, color_key in (
            ('五金件', '五金', 'hardware_color'), ('塑料件类', '塑料件', 'plastic_color'), ('包材类', '包材', 'packaging_color'),
        ):
            with self.subTest(section=section_name, field=color_key):
                raw.category = ProductCategory.objects.get(category_name=category, item_type='MATERIAL')
                raw.color_snapshot = '哑黑'
                raw.save(update_fields=['category', 'color_snapshot'])
                colored = deepcopy(row)
                colored[color_key] = '银白'
                colored['source_cells'][color_key] = 'P10'
                for section in args['sections']:
                    section['lines'] = [colored] if section['title'] == section_name else []
                actor = self.actor()
                preview = erp_draft.prepare(actor, **args)
                self.assertFalse(preview['ready'])
                self.assertTrue(any((i['code'], i['sheet'], i['row']) == ('material_match', '工程部用料', 10)
                                    for i in preview['issues']), preview['issues'])
                with self.assertRaises(ValidationError):
                    erp_draft.commit(actor, **args, preview_digest=preview['preview_digest'])
                self.assertFalse(Bom.objects.filter(product_line=self.product_line).exists())

    def test_missing_field_can_only_be_filled_from_a_real_answer(self):
        args, row = self.one_sheet_plan()
        actor = self.actor()
        row['notes'] = '逐个贴标'
        row['source_cells']['notes'] = {'answer': 1, 'quote': row['notes']}
        for answers in ([], ['外箱贴标即可']):
            with self.subTest(answers=answers):
                wrong = {**args, 'trusted_answers': answers}
                preview = erp_draft.prepare(actor, **wrong)
                self.assertFalse(preview['ready'])
                self.assertIn('invalid_mapping', [i['code'] for i in preview['issues']])
                with self.assertRaises(ValidationError):
                    erp_draft.commit(actor, **wrong, preview_digest=preview['preview_digest'])
        self.assertFalse(Bom.objects.filter(product_line=self.product_line).exists())
        args['trusted_answers'] = ['这款铆钉请逐个贴标。']
        preview = erp_draft.prepare(actor, **args)
        self.assertTrue(preview['ready'], preview['issues'])
        result = erp_draft.commit(actor, **args, preview_digest=preview['preview_digest'])
        bom = Bom.objects.get(pk=result['bom_id'])
        self.assertEqual(BomLine.objects.get(section__bom=bom).notes, '逐个贴标')
        self.assertEqual(bom.source_metadata['wecom_source_rows'][0]['cells']['notes'], row['source_cells']['notes'])

    def test_new_attachment_requires_the_current_bom_version(self):
        actor, initial = self.actor(), self.workbook()
        old_preview = erp_draft.prepare(actor, **initial)
        self.assertTrue(old_preview['ready'], old_preview['issues'])
        old = erp_draft.commit(actor, **initial, preview_digest=old_preview['preview_digest'])

        def revised_workbook(label):
            book = load_workbook(BytesIO(initial['content']))
            book['BOM数据']['A1'] = label
            output = BytesIO()
            book.save(output)
            book.close()
            return {**initial, 'content': output.getvalue()}

        second = revised_workbook('第二版')
        missing = erp_draft.prepare(actor, **second)
        self.assertFalse(missing['ready'])
        issue = next(i for i in missing['issues'] if i['code'] == 'revision_required')
        self.assertEqual((issue['existing_bom_id'], issue['existing_bom_number']), (old['bom_id'], old['bom_number']))
        with self.assertRaises(ValidationError):
            erp_draft.commit(actor, **second, preview_digest=missing['preview_digest'])
        self.assertEqual(Bom.objects.filter(product_line=self.product_line).count(), 1)

        second['revision_of'] = old['bom_id']
        approved = erp_draft.prepare(actor, **second)
        self.assertTrue(approved['ready'], approved['issues'])
        new = erp_draft.commit(actor, **second, preview_digest=approved['preview_digest'])
        new_bom = Bom.objects.get(pk=new['bom_id'])
        self.assertEqual(new_bom.version_number, 2)
        self.assertEqual(new_bom.status, BomStatus.PENDING_CONFIRMATION)
        third = {**revised_workbook('第三版'), 'revision_of': old['bom_id']}
        stale = erp_draft.prepare(actor, **third)
        self.assertFalse(stale['ready'])
        self.assertTrue(any(i['field'] == 'revision_of' for i in stale['issues']))
        with self.assertRaises(ValidationError):
            erp_draft.commit(actor, **third, preview_digest=stale['preview_digest'])
        self.assertEqual(Bom.objects.filter(product_line=self.product_line).count(), 2)

    def test_quantity_conflict_names_the_field_and_blocks_creation(self):
        args = self.workbook()
        self.product_line.quantity = 12
        self.product_line.save(update_fields=['quantity'])
        preview = erp_draft.prepare(self.actor(), **args)
        self.assertFalse(preview['ready'])
        self.assertIn(('quantity_conflict', 'quantity'), {(i['code'], i['field']) for i in preview['issues']})
        with self.assertRaises(ValidationError):
            erp_draft.commit(self.actor(), **args, preview_digest=preview['preview_digest'])
        self.assertFalse(Bom.objects.filter(product_line=self.product_line).exists())

    def test_conflict_on_second_product_rolls_back_first_draft_and_attachment(self):
        first = self.workbook()
        other = ProductionTaskProduct.objects.create(
            production_task=self.task, line_number=2, product_name_snapshot='第二款', product_code_snapshot='TEST-SECOND',
            quantity=10, unit=self.product.unit, currency=self.currency, unit_price=1, total_amount=10, exchange_rate=1,
        )
        book = load_workbook(BytesIO(first['content']))
        book['BOM数据']['C2'] = other.product_code_snapshot
        book['BOM数据']['C3'] = other.product_name_snapshot
        output = BytesIO()
        book.save(output)
        book.close()
        second = {**first, 'product_line_id': str(other.pk), 'content': output.getvalue()}
        actor = self.actor()
        existing_plan = {**second, 'product_line_confirmed': True}
        old = erp_draft.prepare(actor, **existing_plan)
        self.assertTrue(old['ready'], old['issues'])
        existing = erp_draft.commit(actor, **existing_plan, preview_digest=old['preview_digest'])
        media_root = Path(self.media_dir.name)
        files_before = {p for p in media_root.rglob('*') if p.is_file()}
        attachments_before = set(BusinessFile.objects.values_list('pk', flat=True))
        audits_before = set(AuditLog.objects.filter(object_type='BOM').values_list('pk', flat=True))

        plans = []
        for product_plan in (first, second):
            preview = erp_draft.prepare(actor, **product_plan)
            self.assertTrue(preview['ready'], preview['issues'])
            plans.append({**product_plan, 'preview_digest': preview['preview_digest']})
        with self.assertRaises(Conflict):
            erp_draft.commit_many(actor, plans=plans)
        self.assertEqual([str(pk) for pk in Bom.objects.filter(production_task=self.task).values_list('pk', flat=True)], [existing['bom_id']])
        self.assertEqual(set(BusinessFile.objects.values_list('pk', flat=True)), attachments_before)
        self.assertEqual(set(AuditLog.objects.filter(object_type='BOM').values_list('pk', flat=True)), audits_before)
        self.assertEqual({p for p in media_root.rglob('*') if p.is_file()}, files_before)

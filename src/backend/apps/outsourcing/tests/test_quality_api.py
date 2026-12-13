from uuid import uuid4

from django.conf import settings
from django.test import SimpleTestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient, APITestCase

from apps.access_control.tests.test_resource_scopes import ScopedActorMixin
from apps.inventory.models import PublicStockBalance, PublicStockMovement, SemiFinishedStockBalance, SemiFinishedStockMovement
from apps.inventory.public_stock_services import debit_public_stock
from apps.inventory.stock_services import debit_semi_finished_stock
from apps.outsourcing.quality_models import OutsourcingQualityReceipt
from apps.workshop_config.models import Craft
from .test_material_flow import MaterialFlowFixture
from .test_plan_orders_api import PlanApiFixture
from .test_plan_record_corrections import CorrectionApiMixin


BASE = '/api/v1/outsourcing-quality-receipts/'
VIEW = 'outsourcing.view_outsourcingqualityreceipt'
CONFIRM = 'outsourcing.confirm_outsourcingqualityreceipt'


class QualityInputTests(SimpleTestCase):
    def test_rejects_duplicate_line_ids_and_defects_without_reason(self):
        from apps.outsourcing.api.quality import QualityConfirmation

        line = {'id': str(uuid4()), 'accepted_quantity': '1', 'defective_quantity': '0'}
        self.assertFalse(QualityConfirmation(data={'lines': [line, line]}).is_valid())
        self.assertFalse(QualityConfirmation(data={'lines': [{**line, 'defective_quantity': '1'}]}).is_valid())
        self.assertFalse(QualityConfirmation(data={'lines': [{**line, 'accepted_quantity': '0.5'}]}).is_valid())


@override_settings(MODULE_ACCESS_ENABLED=True, SALES_ACCESS_ENABLED=True,
                   ACCESS_RESOURCE_SCOPES_ENABLED=True, ACCESS_MANAGEMENT_ENABLED=True)
class QualityApiTests(ScopedActorMixin, APITestCase):
    def setUp(self):
        self.scoped_actor()
        self.craft = Craft.objects.create(name='质检工艺', craft_type='EXTERNAL')
        self.receipt = OutsourcingQualityReceipt.objects.create(
            source_kind='REGULAR', source_id=uuid4(), order_id=uuid4(), receipt_number='Q-R01',
            order_number='Q-O01', craft=self.craft, craft_name=self.craft.name,
            receipt_date=timezone.localdate(), received_by=self.scope_employee)
        self.line = self.receipt.lines.create(source_line_id=uuid4(), part_name='侧架', unit='支',
                                              factory_name='加工厂甲', received_quantity=10)
        self.url = f'{BASE}{self.receipt.pk}/'
        self.payload = {'lines': [{'id': str(self.line.pk), 'accepted_quantity': '10', 'defective_quantity': '0'}]}

    def test_craft_scope_separates_reading_from_confirming(self):
        self.grant(VIEW, 'CRAFT', [self.craft])
        self.grant(CONFIRM, 'CRAFT', [])
        self.line.unit = '计量' * 40
        self.line.save(update_fields=['unit'])
        page = self.client.get(BASE, {'quality': 'PENDING', 'q': '加工厂甲'})
        self.assertEqual(page.status_code, 200, page.data)
        self.assertEqual(page.data['meta']['total'], 1)
        self.assertFalse(page.data['data'][0]['can_confirm'])
        detail = self.client.get(self.url)
        self.assertEqual(detail.status_code, 200, detail.data)
        self.assertEqual(detail.data['data']['lines'][0]['unit'], self.line.unit)
        denied = self.client.post(self.url + 'confirm/', self.payload, format='json', HTTP_IF_MATCH=detail['ETag'])
        self.assertEqual(denied.status_code, 404, denied.data)
        self.receipt.refresh_from_db()
        self.assertEqual(self.receipt.status, 'PENDING')

    def test_confirmation_checks_source_totals_etag_and_records_actor(self):
        from apps.audit.models import AuditLog

        self.grant(CONFIRM, 'CRAFT', [self.craft])
        detail = self.client.get(self.url)
        self.assertEqual(detail.status_code, 200, detail.data)
        etag = detail['ETag']
        url = self.url + 'confirm/'
        self.assertEqual(self.client.post(url, self.payload, format='json').status_code, 428)
        for accepted in ('9', '11'):
            row = {**self.payload['lines'][0], 'accepted_quantity': accepted}
            rejected = self.client.post(url, {'lines': [row]}, format='json', HTTP_IF_MATCH=etag)
            self.assertEqual(rejected.status_code, 400, rejected.data)
        self.receipt.refresh_from_db()
        self.assertEqual(self.receipt.status, 'PENDING')
        browser = APIClient(enforce_csrf_checks=True)
        browser.force_login(self.scope_user)
        self.assertEqual(browser.post(url, self.payload, format='json', HTTP_IF_MATCH=etag).status_code, 403)
        self.assertEqual(browser.get('/api/auth/me/').status_code, 200)
        csrf_token = browser.cookies[settings.CSRF_COOKIE_NAME].value
        result = browser.post(url, self.payload, format='json', HTTP_IF_MATCH=etag, HTTP_X_CSRFTOKEN=csrf_token)
        self.assertEqual(result.status_code, 200, result.data)
        self.assertEqual(result.data['data']['checked_by_name'], self.scope_employee.display_name)
        self.assertTrue(result.data['data']['can_reopen'])
        self.assertEqual(result.data['data']['lines'][0]['accepted_quantity'], '10.0000')
        self.assertEqual(self.client.get(BASE, {'quality': 'PENDING'}).data['meta']['total'], 0)
        self.assertEqual(self.client.get(BASE, {'quality': 'CHECKED'}).data['meta']['total'], 1)
        self.assertEqual(self.client.post(url, self.payload, format='json', HTTP_IF_MATCH=etag).status_code, 412)
        self.assertEqual(AuditLog.objects.filter(object_id=self.receipt.pk, action='QUALITY_CONFIRMED').count(), 1)


@override_settings(TUBE_OUTSOURCING_ENABLED=True, PUBLIC_STOCK_FLOW_ENABLED=True)
class QualityPlanStockTests(CorrectionApiMixin, PlanApiFixture, APITestCase):
    def setUp(self):
        super().setUp()
        order = self.plan()
        self.order = self.write_plan(order, 'receipt', self.receipt_payload(order, '100'))
        self.inspection = OutsourcingQualityReceipt.objects.get(order_id=order['id'])
        self.detail_url = f'{BASE}{self.inspection.pk}/'
        self.reclassify = {'lines': [{'id': str(self.inspection.lines.get().pk), 'accepted_quantity': '96',
                                     'defective_quantity': '4', 'defect_reason': '涂层破损',
                                     'target_zone_id': str(self.make_zone('DEFECTIVE', 'DEFECTIVE').pk)}]}
        self.credit = PublicStockMovement.objects.get(source_id=self.inspection.source_id, direction='IN')

    def test_partial_inspection_moves_only_difference_once(self):
        count = PublicStockMovement.objects.count()
        etag = self.client.get(self.detail_url)['ETag']
        result = self.client.post(self.detail_url + 'confirm/', self.reclassify, format='json', HTTP_IF_MATCH=etag)
        self.assertEqual(result.status_code, 200, result.data)
        self.assertEqual(PublicStockMovement.objects.count(), count + 2)
        self.assertEqual(PublicStockBalance.objects.get(pk=self.credit.balance_id).quantity, 96)
        self.assertEqual(PublicStockBalance.objects.get(quality='DEFECTIVE').quantity, 4)
        self.assertEqual(result.data['data']['lines'][0]['target_zone_name'], '测试区')
        duplicate = self.client.post(self.detail_url + 'confirm/', self.reclassify, format='json', HTTP_IF_MATCH=etag)
        self.assertEqual(duplicate.status_code, 412)
        self.assertEqual(PublicStockMovement.objects.count(), count + 2)
        checked_etag = result['ETag']
        undo = self.client.post(self.detail_url + 'reopen/', {}, format='json', HTTP_IF_MATCH=checked_etag)
        self.assertEqual(undo.status_code, 200, undo.data)
        detail = undo.data['data']
        self.assertEqual(detail['status'], 'PENDING')
        self.assertTrue(detail['can_confirm'])
        self.assertFalse(detail['can_reopen'])
        self.assertIsNone(detail['lines'][0]['accepted_quantity'])
        self.assertIsNone(detail['lines'][0]['target_zone_id'])
        self.assertEqual(PublicStockBalance.objects.get(pk=self.credit.balance_id).quantity, 100)
        self.assertEqual(PublicStockBalance.objects.get(quality='DEFECTIVE').quantity, 0)
        retry = self.client.post(self.detail_url + 'reopen/', {}, format='json', HTTP_IF_MATCH=checked_etag)
        self.assertEqual(retry.status_code, 412)
        self.assertEqual(PublicStockMovement.objects.count(), count + 4)
        self.reclassify['lines'][0].update(accepted_quantity='97', defective_quantity='3')
        recheck = self.client.post(self.detail_url + 'confirm/', self.reclassify, format='json', HTTP_IF_MATCH=undo['ETag'])
        self.assertEqual(recheck.status_code, 200, recheck.data)
        self.assertEqual(PublicStockBalance.objects.get(pk=self.credit.balance_id).quantity, 97)
        self.assertEqual(PublicStockBalance.objects.get(quality='DEFECTIVE').quantity, 3)
        self.assertEqual(PublicStockMovement.objects.count(), count + 6)

    def test_issued_pending_goods_block_overdraw_and_leave_everything_pending(self):
        debit_public_stock(balance_id=self.credit.balance_id, quantity=99, source_type='MATERIAL_ISSUE',
                           source_id=uuid4(), source_line_id=uuid4(), actor_employee=self.employee,
                           production_task=self.task, product_line=self.product_line, bom_line=self.metal_bom_line)
        count = PublicStockMovement.objects.count()
        etag = self.client.get(self.detail_url)['ETag']
        result = self.client.post(self.detail_url + 'confirm/', self.reclassify, format='json', HTTP_IF_MATCH=etag)
        self.assertEqual(result.status_code, 409, result.data)
        self.assertIn(self.inspection.receipt_number, result.data['error']['message'])
        self.inspection.refresh_from_db()
        self.assertEqual(self.inspection.status, 'PENDING')
        self.assertIsNone(self.inspection.lines.get().defective_quantity)
        self.assertEqual(PublicStockMovement.objects.count(), count)
        self.assertEqual(PublicStockBalance.objects.get(pk=self.credit.balance_id).quantity, 1)

    def test_receipt_correction_invalidates_previously_open_inspection(self):
        etag = self.client.get(self.detail_url)['ETag']
        self.correct(self.order, self.correction_payload(self.order, kind='RECEIPT', quantity=90))
        result = self.client.post(self.detail_url + 'confirm/', self.reclassify, format='json', HTTP_IF_MATCH=etag)
        self.assertEqual(result.status_code, 412, result.data)
        self.assertEqual(self.inspection.lines.get().received_quantity, 90)


@override_settings(MODULE_ACCESS_ENABLED=True, SALES_ACCESS_ENABLED=True,
                   ACCESS_RESOURCE_SCOPES_ENABLED=True, ACCESS_MANAGEMENT_ENABLED=True)
class QualityOriginalStockTests(ScopedActorMixin, MaterialFlowFixture, APITestCase):
    def test_existing_defective_stock_is_reclassified_by_difference(self):
        order = self.create()
        _, source = self.dispatch(order)
        self.raw_return(order, source, 2)
        self.reconcile(order, source, 'RAW_INPUT', 65)
        self.return_goods(order, source, 380, 5)
        inspection = OutsourcingQualityReceipt.objects.get(order_id=order)
        good, bad = inspection.lines.order_by('initial_defective_quantity')
        self.scoped_actor()
        self.grant(CONFIRM, 'CRAFT', [inspection.craft])
        detail_url = f'{BASE}{inspection.pk}/'
        etag = self.client.get(detail_url)['ETag']
        data = {'lines': [
            {'id': str(good.pk), 'accepted_quantity': 380, 'defective_quantity': 0},
            {'id': str(bad.pk), 'accepted_quantity': 2, 'defective_quantity': 3, 'defect_reason': '复核表面不良',
             'target_zone_id': str(self.f.semi_zone.pk)},
        ]}
        count = SemiFinishedStockMovement.objects.count()
        result = self.client.post(detail_url + 'confirm/', data, format='json', HTTP_IF_MATCH=etag)
        self.assertEqual(result.status_code, 200, result.data)
        self.assertEqual(SemiFinishedStockMovement.objects.count(), count + 2)
        self.assertEqual(SemiFinishedStockBalance.objects.get(quality='AVAILABLE').quantity, 382)
        self.assertEqual(SemiFinishedStockBalance.objects.get(quality='DEFECTIVE').quantity, 3)
        available = SemiFinishedStockBalance.objects.get(quality='AVAILABLE')
        debit_semi_finished_stock(balance_id=available.pk, quantity=382, source_type='MATERIAL_ISSUE',
                                  source_id=uuid4(), source_line_id=uuid4(), actor_employee=self.f.employee)
        blocked = self.client.post(detail_url + 'reopen/', {}, format='json', HTTP_IF_MATCH=result['ETag'])
        self.assertEqual(blocked.status_code, 409, blocked.data)
        inspection.refresh_from_db()
        self.assertEqual(inspection.status, 'CHECKED')
        self.assertEqual(inspection.lines.get(pk=bad.pk).defective_quantity, 3)
        self.assertEqual(SemiFinishedStockBalance.objects.get(quality='DEFECTIVE').quantity, 3)
        self.assertEqual(SemiFinishedStockMovement.objects.count(), count + 3)

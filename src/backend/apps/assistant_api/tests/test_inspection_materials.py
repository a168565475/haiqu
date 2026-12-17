"""以真实采购、收货、领料和余额验证巡检口径，巡检本身不建单、不动库存。"""
from datetime import timedelta
from decimal import Decimal
import json
from uuid import uuid4

from django.contrib.auth.models import Permission
from django.db import connection
from django.test import override_settings
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from rest_framework.test import APITestCase

from apps.inventory.models import MaterialStockBalance
from apps.material_issues.tests import test_material_issue_api as issue_tests
from apps.material_issues.tests.factories import ensure_stock_test_references, issue_review_client
from apps.material_issues.tests.test_task_packaging import add_task_cartons
from apps.procurement.models import PurchaseOrder, PurchaseReturn, PurchaseReturnLine
from apps.procurement.tests import test_purchase_order_api as order_tests
from apps.procurement.tests import test_tracking_queries as purchase_tests
from apps.procurement.tests.group_test_fixtures import ensure_group_test_reference_data
from apps.workflow.factory_access import manager_context
from ..inspection_materials import inspect


class InspectionChecks:
    def scan(self, previous=()):
        with CaptureQueriesContext(connection) as sql:
            items, self.warnings = inspect(manager_context(self.employee), self.now, previous)
        self.assertFalse(any(q['sql'].lstrip().upper().startswith(('INSERT ', 'UPDATE ', 'DELETE '))
                             or 'nextval(' in q['sql'].lower() for q in sql))
        data = json.dumps([item.evidence for item in items], ensure_ascii=False)
        self.assertNotRegex(data, 'customer|price|amount|supplier|currency|客户|金额')
        return items


@override_settings(PURCHASE_TRACKING_ENABLED=False, PURCHASE_TRACKING_POLICY_ENABLED=False)
class ArrivalInspectionTests(InspectionChecks, APITestCase):
    fixture = purchase_tests.TrackingQueryTests
    make_task = fixture.make_task
    make_product_line = fixture.make_product_line
    make_bom = fixture.make_bom
    get_source = fixture.get_source
    detail = fixture.detail
    batch_payload = fixture.batch_payload
    batch = fixture.batch
    inbound = fixture.inbound

    def setUp(self):
        ensure_group_test_reference_data()
        self.fixture.setUp(self)
        self.order = self.batch('100')
        self.line = PurchaseOrder.objects.get(pk=self.order['id']).lines.get()
        self.now = timezone.localtime()
        self.line.delivery_date = self.now.date() - timedelta(days=1)
        self.line.save(update_fields=['delivery_date'])

    def test_partial_arrival_becomes_pending_then_quality_return_then_verified(self):
        self.inbound(self.order, '60')
        first, = self.scan()
        self.assertEqual(first.rule, 'PURCHASE_OVERDUE')
        self.assertEqual(Decimal(first.evidence['unreceived_quantity']), 40)
        receipt, line = self.inbound(self.order, '40', status='PENDING_QUALITY')
        second = {item.rule: item for item in self.scan([first])}
        self.assertFalse(second[first.rule].active)
        waiting = second['MATERIAL_PENDING_QUALITY']
        self.assertEqual(waiting.key, first.key)
        self.assertEqual(Decimal(waiting.evidence['pending_quality_quantity']), 40)
        line.accepted_quantity, line.return_quantity = 30, 10
        line.save(update_fields=['accepted_quantity', 'return_quantity'])
        receipt.status = 'CONFIRMED'
        receipt.save(update_fields=['status'])
        third = {item.rule: item for item in self.scan([waiting])}
        self.assertFalse(third[waiting.rule].active)
        rejected = third['MATERIAL_QUALITY_RETURN']
        self.assertTrue(rejected.active)
        returned = PurchaseReturn.objects.create(return_number='CHECK-RETURN', purchase_order_id=self.order['id'],
            inbound=receipt, supplier=self.supplier, supplier_number_snapshot=self.supplier.supplier_number,
            supplier_name_snapshot=self.supplier.supplier_name, generated_by_employee=self.employee, status='COMPLETED')
        PurchaseReturnLine.objects.create(return_order=returned, inbound_line=line, quantity=Decimal('10'))
        resolved, = self.scan([rejected])
        self.assertFalse(resolved.active)

    def test_unreliable_source_or_moved_deadline_cannot_verify_arrival(self):
        issue, = self.scan()
        self.line.delivery_date = self.now.date() + timedelta(days=1)
        self.line.save(update_fields=['delivery_date'])
        self.assertEqual(self.scan([issue]), [])
        self.assertTrue(self.warnings)
        _, inbound = self.inbound(self.order, '100')
        inbound.source_unit_text_snapshot = '箱'
        inbound.save(update_fields=['source_unit_text_snapshot'])
        self.assertEqual(self.scan([issue]), [])
        self.assertTrue(any('单位' in warning for warning in self.warnings))

    def test_completed_order_requires_actual_arrival_to_resolve(self):
        issue, = self.scan()
        PurchaseOrder.objects.filter(pk=self.order['id']).update(status='COMPLETED',
            completed_at=self.now, completed_by_employee=self.employee)
        self.assertEqual(self.scan([issue]), [])
        self.inbound(self.order, '100')
        resolved, = self.scan([issue])
        self.assertFalse(resolved.active)


class IssueInspectionTests(InspectionChecks, APITestCase):
    _plan_source = issue_tests.MaterialIssueApiTests._plan_source
    _requirements = issue_tests.MaterialIssueApiTests._requirements
    _create_issue = issue_tests.MaterialIssueApiTests._create_issue

    def setUp(self):
        ensure_stock_test_references()
        issue_tests.MaterialIssueApiTests.setUp(self)
        self.now = timezone.localtime()
        self.task.planned_start_date = self.now.date() + timedelta(days=1)
        self.task.planned_end_date = self.task.planned_start_date
        self.task.save(update_fields=['planned_start_date', 'planned_end_date'])

    def test_unissued_and_stock_shortage_are_different(self):
        enough, = self.scan()
        self.assertEqual(enough.rule, 'MATERIAL_UNISSUED')
        self.assertEqual(Decimal(enough.evidence['unissued_quantity']), 500)
        self.assertEqual(Decimal(enough.evidence['stock_shortfall']), 0)
        MaterialStockBalance.objects.filter(raw_material=self.raw_material).update(quantity=400)
        short, = self.scan([enough])
        self.assertEqual(short.key, enough.key)
        self.assertEqual(short.severity, 'IMPORTANT')
        self.assertEqual(Decimal(short.evidence['stock_shortfall']), 100)
        self.now += timedelta(days=2)
        self.assertEqual(self.scan(), [])
        self.assertEqual(self.scan([short])[0].severity, 'URGENT')

    def test_shared_stock_is_not_counted_twice_and_inventory_permission_is_checked(self):
        self.sales_currency = self.currency
        self.inventory_material = self.raw_material
        source = order_tests.PurchaseOrderApiTests
        other = source.make_task(self, 'SHARED')
        other.planned_start_date = self.task.planned_start_date
        other.save(update_fields=['planned_start_date'])
        product = source.make_product_line(self, other)
        source.make_bom(self, product, section_type='ACCESSORY', budget_quantity='300')
        rows = self.scan()
        self.assertEqual(len(rows), 2)
        for item in rows:
            self.assertCountEqual(item.evidence['same_material_tasks'], [self.task.task_number, other.task_number])
            self.assertEqual(Decimal(item.evidence['stock_shortfall']), 0)
            self.assertEqual(Decimal(item.evidence['shared_stock_shortfall']), 200)
        self.user.user_permissions.remove(Permission.objects.get(content_type__app_label='inventory',
                                                                 codename='view_materialstockbalance'))
        self.employee.refresh_from_db()
        current = self.scan(rows)
        self.assertEqual(len(current), 2)
        for item in current:
            self.assertNotIn('库存不足', item.title)
            self.assertNotIn('shared_stock_shortfall', item.evidence)
            self.assertNotIn('max_issue_quantity', item.evidence)

    def test_pending_issue_is_not_stock_shortage_or_actual_issue(self):
        issue, = self.scan()
        draft = self._create_issue('500')
        url = f"/api/v1/material-issues/{draft.data['data']['id']}/"
        pending = self.client.post(url+'submit/', {}, format='json', HTTP_IF_MATCH=draft['ETag'])
        self.assertEqual(pending.status_code, 200, pending.data)
        reserved, = self.scan([issue])
        self.assertTrue(reserved.active)
        self.assertEqual(Decimal(reserved.evidence['pending_issue_quantity']), 500)
        self.assertNotIn('库存不足', reserved.title)
        issued = issue_review_client().post(url+'confirm-issue/', {'request_id': str(uuid4())},
                                            format='json', HTTP_IF_MATCH=pending['ETag'])
        self.assertEqual(issued.status_code, 200, issued.data)
        resolved, = self.scan([reserved])
        self.assertFalse(resolved.active)
        self.assertEqual(Decimal(resolved.evidence['unissued_quantity']), 0)

    def test_no_implicit_closure_on_invalid_bom_or_lost_material_permission(self):
        issue, = self.scan()
        self.bom.status = 'PENDING_CONFIRMATION'
        self.bom.save(update_fields=['status'])
        self.assertEqual(self.scan([issue]), [])
        self.assertTrue(any('BOM' in warning for warning in self.warnings))
        self.user.user_permissions.clear()
        self.employee.refresh_from_db()
        self.assertEqual(self.scan([issue]), [])
        self.assertTrue(self.warnings)

    @override_settings(PUBLIC_STOCK_ISSUES_ENABLED=True)
    def test_packaging_uses_one_task_allowance_and_excludes_external_supply(self):
        self.bom_line.raw_values['purchase_required'] = False
        self.bom_line.save(update_fields=['raw_values'])
        add_task_cartons([self.bom], self.raw_material.unit, self.zone, self.employee, stock=8)
        item, = self.scan()
        self.assertEqual(item.evidence['material_name'], '整单纸箱')
        self.assertEqual(Decimal(item.evidence['required_quantity']), 5)
        self.assertEqual(Decimal(item.evidence['stock_shortfall']), 0)

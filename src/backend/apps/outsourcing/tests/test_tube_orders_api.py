"""委外总单保存：真实来源、数据库事务、权限与并发；独立外发单已退役。"""
import copy
import json
import threading
import uuid
from datetime import timedelta
from decimal import Decimal
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.core.serializers.json import DjangoJSONEncoder
from django.db import connections, transaction
from django.test import TransactionTestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient, APITestCase

from apps.audit.models import AuditLog
from apps.core.models import DailyBusinessNumberCounter
from apps.access_control.tests import test_resource_scopes as access_fixture
from apps.inventory.models import PublicStockMovement
from apps.inventory.public_stock_identity import build_pipe_stock_identity
from apps.inventory.public_stock_services import credit_public_stock, debit_public_stock
from apps.inventory.tests import test_tube_processing_services as tube_fixture
from apps.organizations.models import Employee
from apps.material_issues.models import MaterialIssue, MaterialIssueLine, MaterialIssueAuditEvent, MaterialIssuePublicStockAllocation
from apps.material_issues.pipe_requirements import PIPE_NAMESPACE
from apps.production_scheduling.models import ProductionScheduleProductCraft
from apps.procurement.tracking_models import PurchaseTrackingPolicy
from apps.workshop_config.models import Craft
from ..models import OutsourcingFactory, OutsourcingFactoryCraft, TubeOutsourcingOrder, TubeOutsourcingLine
from .numbering_concurrency import assert_reference_locks_allow_number_holder


BASE = '/api/v1/tube-outsourcing-orders/'


class TubeApiFixture(tube_fixture.TubeProcessingFixture):
    def make_issue(self, quantity, *, plan=None, proof=True):
        # 原S2夹具允许独立长管参数；D2须使用BOM计算出的5.05米并建立同口径出库凭证。
        length = Decimal('5.05')
        self.metal_bom_line.raw_bar_length_m = length
        self.metal_bom_line.suggested_bar_count = 21
        self.metal_bom_line.suggested_purchase_meters = Decimal('106.05')
        self.metal_bom_line.save(update_fields=['raw_bar_length_m', 'suggested_bar_count', 'suggested_purchase_meters'])
        self.requirement.delete()
        self.requirement.pk = uuid.uuid5(PIPE_NAMESPACE, f'{self.task.pk}:{self.product_line.pk}:{self.component}')
        self.requirement.required_quantity = 210
        self.requirement.raw_bar_length_m = length
        self.requirement.internal_issued_quantity = quantity
        self.requirement.save(force_insert=True)
        identity = build_pipe_stock_identity(raw_material=self.raw, raw_bar_length_m=length, unit=self.root_unit)
        self.pipe_identity = json.loads(json.dumps(identity, cls=DjangoJSONEncoder))
        self.raw_balance = credit_public_stock(identity=identity, zone=self.raw_zone, quantity=100,
            source_type='TEST_TUBE_D2_OPENING', source_id=uuid.uuid4(), source_line_id=uuid.uuid4(),
            actor_employee=self.employee).balance
        issue = MaterialIssue.objects.create(issue_number=f'TUBE-D2-ISSUE-{uuid.uuid4().hex[:8]}',
            stock_mode='PUBLIC_V2', status='ISSUED', client_request_id=uuid.uuid4(), request_payload_hash='i' * 64,
            production_task=self.task, product_line=self.product_line, workshop=self.workshop,
            recipient_workshop_employee=self.worker, issue_at=timezone.now(), issued_at=timezone.now(),
            issued_by_employee=self.employee, created_by_employee=self.employee, updated_by_employee=self.employee,
            source_revision_hash='i' * 64)
        frozen = {'kind': 'PIPE', 'component_identity': self.component, 'raw_material_id': str(self.raw.pk),
            'product_line_id': str(self.product_line.pk), 'bom_line_id': str(self.metal_bom_line.pk),
            'bom_id': str(self.bom.pk), 'source_revision_hash': 'b' * 64, 'cutting_length_mm': 500,
            'pieces_per_bar': 10, 'raw_bar_length_m': str(length), 'public_identity': self.pipe_identity}
        line = MaterialIssueLine.objects.create(issue=issue, line_number=1, requirement=self.requirement,
            line_type='RAW', raw_material=self.raw, unit=self.piece_unit, unit_snapshot='支',
            section_code_snapshot='PROFILE', conversion_snapshot=frozen,
            requested_quantity=quantity, issued_quantity=quantity)
        MaterialIssueAuditEvent.objects.create(issue=issue, action='CREATED', issue_version=1,
            actor_employee=self.employee, snapshot={'plan_source': {'plan_category': 'METAL',
                'schedule_product_id': str((plan or self.schedule_product).pk)}})
        if proof:
            bars = Decimal(quantity) / 10
            allocation = MaterialIssuePublicStockAllocation.objects.create(line=line, balance=self.raw_balance,
                requested_quantity=quantity, stock_quantity=bars, meter_quantity=bars * length,
                snapshot={'identity_key': self.pipe_identity['identity_key']})
            allocation.movement = debit_public_stock(balance_id=self.raw_balance.pk, quantity=bars,
                source_type='MATERIAL_ISSUE', source_id=issue.pk, source_line_id=allocation.pk,
                actor_employee=self.employee, production_task=self.task, product_line=self.product_line,
                bom_line=self.metal_bom_line, snapshot={'issue_line_id': str(line.pk),
                    'public_identity': self.pipe_identity, 'conversion': frozen})
            allocation.save(update_fields=['movement'])
        return line

    @transaction.atomic
    def setUp(self):
        # TransactionTestCase 清库不会重放数据迁移；业务回调仍须具备默认政策。
        PurchaseTrackingPolicy.objects.get_or_create(key='default')
        super().setUp()
        self.raw_balance.refresh_from_db()
        self.spray = Craft.objects.create(craft_type='EXTERNAL', name='测试喷塑', outsourcing_code='POWDER_COATING')
        ProductionScheduleProductCraft.objects.create(schedule_product=self.schedule_product, craft=self.spray,
            craft_type_snapshot='EXTERNAL', craft_name_snapshot=self.spray.name)
        self.factory = OutsourcingFactory.objects.create(factory_number='TUBE-API-FACTORY', name='管材加工厂',
            processing_type='喷塑', contact_name='测试', contact_phone='123', address='隔离环境',
            created_by_employee=self.employee, updated_by_employee=self.employee)
        OutsourcingFactoryCraft.objects.create(factory=self.factory, craft=self.spray, craft_name_snapshot=self.spray.name)
        self.client = APIClient()
        self.client.force_authenticate(self.user)
        self.report((100, 100))

    def plan_source_context(self, source='METAL', *, client=None):
        query = {'schedule_product_id': str(self.schedule_product.pk), 'source_kind': source, 'is_plan': 'true'}
        if source != 'METAL':
            query['zone_id'] = str((self.raw_zone if source == 'RAW_PIPE' else self.semi_zone).pk)
        response = (client or self.client).get(BASE + 'source-context/', query, HTTP_HOST='localhost')
        self.assertEqual(response.status_code, 200, response.data)
        return response.data['data']

    def plan_payload(self, source='METAL', quantity='20'):
        # 独立外发单已退役：建单只保存委外总单，实际发货改在总单中分次登记。
        context = self.plan_source_context(source)
        return {'is_plan': True, 'client_request_id': str(uuid.uuid4()), 'source_revision': context['source_revision'],
            'schedule_product_id': str(self.schedule_product.pk), 'source_kind': source,
            'zone_id': context['zone_id'], 'planned_dispatch_date': str(timezone.localdate()),
            'expected_return_date': str(timezone.localdate()), 'remark': '隔离测试',
            'lines': [{'component_identity': self.component, 'quantity': quantity,
                       'factory_id': str(self.factory.pk), 'unit_price': '1.25'}]}

    def post_order(self, payload, expected=201, *, client=None):
        response = (client or self.client).post(BASE, payload, format='json', HTTP_HOST='localhost')
        self.assertEqual(response.status_code, expected, response.data)
        return response


@override_settings(TUBE_OUTSOURCING_ENABLED=True, PUBLIC_STOCK_FLOW_ENABLED=True)
class TubeOrdersApiTests(TubeApiFixture, APITestCase):
    def test_options_and_plan_context_read_current_source_without_business_writes(self):
        before = (TubeOutsourcingOrder.objects.count(), PublicStockMovement.objects.count(), AuditLog.objects.count())
        options = self.client.get(BASE + 'options/', HTTP_HOST='localhost')
        self.assertEqual(options.status_code, 200, options.data)
        self.assertEqual(options.data['data']['tasks'][0]['products'][0]['id'], str(self.product_line.pk))
        context = self.plan_source_context()
        self.assertEqual(context['rows'][0]['order_required'], '200')
        self.assertNotIn('input_identity', context['rows'][0])
        self.assertNotIn('snapshot', context['rows'][0])
        self.assertEqual(before, (TubeOutsourcingOrder.objects.count(), PublicStockMovement.objects.count(), AuditLog.objects.count()))

    def test_blank_rows_skip_and_invalid_or_split_rows_reject(self):
        for quantity in ['', '0', None, '-1', '1.5', 'NaN', True, '9' * 5000]:
            with self.subTest(quantity=str(quantity)[:20]):
                self.post_order(self.plan_payload(quantity=quantity), 400)
        payload = self.plan_payload()
        payload['lines'].append(dict(payload['lines'][0]))
        self.post_order(payload, 400)
        payload = self.plan_payload()
        payload['lines'].append({'component_identity': str(uuid.uuid4()), 'quantity': ''})
        self.post_order(payload)
        self.assertEqual(TubeOutsourcingLine.objects.count(), 1)

    def test_inactive_zone_and_factory_without_current_craft_cannot_save(self):
        payload = self.plan_payload('RAW_PIPE')
        self.raw_zone.status = 'DISABLED'
        self.raw_zone.save(update_fields=['status'])
        self.post_order(payload, 400)
        self.raw_zone.status = 'ACTIVE'
        self.raw_zone.save(update_fields=['status'])
        OutsourcingFactoryCraft.objects.filter(factory=self.factory).delete()
        self.post_order(payload, 400)
        self.assertFalse(TubeOutsourcingOrder.objects.exists())

    def test_feature_and_public_mode_gates(self):
        with override_settings(TUBE_OUTSOURCING_ENABLED=False):
            self.assertEqual(self.client.get(BASE + 'options/', HTTP_HOST='localhost').status_code, 404)
        with override_settings(PUBLIC_STOCK_FLOW_ENABLED=False):
            self.assertEqual(self.client.get(BASE + 'options/', HTTP_HOST='localhost').status_code, 409)

    def test_return_date_cannot_precede_dispatch_date(self):
        payload = self.plan_payload()
        payload['expected_return_date'] = str(timezone.localdate() - timedelta(days=1))
        self.post_order(payload, 400)
        self.assertFalse(TubeOutsourcingOrder.objects.exists())

    def test_invisible_task_and_missing_action_permission_are_rejected(self):
        payload = self.plan_payload()
        outsider = get_user_model().objects.create_user(username='tube-outsider')
        Employee.objects.create(user=outsider, employee_code='TUBE-OUTSIDER', display_name='无任务范围')
        client = APIClient()
        client.force_authenticate(outsider)
        self.post_order(payload, 403, client=client)
        outsider.user_permissions.add(*Permission.objects.filter(content_type__app_label='outsourcing',
            codename__in=['view_outsourcingorder', 'add_outsourcingorder']))
        client.force_authenticate(get_user_model().objects.get(pk=outsider.pk))
        self.post_order(payload, 404, client=client)
        options = client.get(BASE + 'options/', HTTP_HOST='localhost')
        self.assertEqual(options.status_code, 200, options.data)
        self.assertEqual(options.data['data']['tasks'], [])
        self.assertFalse(TubeOutsourcingOrder.objects.exists())

    def test_audit_failure_rolls_back_plan_and_number(self):
        payload = self.plan_payload()
        counters = list(DailyBusinessNumberCounter.objects.order_by('pk').values())
        with patch('apps.outsourcing.plan_services.write_audit_log', side_effect=RuntimeError('模拟审计故障')):
            with self.assertRaises(RuntimeError):
                self.post_order(payload)
        self.assertFalse(TubeOutsourcingOrder.objects.exists())
        self.assertFalse(TubeOutsourcingLine.objects.exists())
        self.assertEqual(list(DailyBusinessNumberCounter.objects.order_by('pk').values()), counters)
        self.post_order(payload)


@override_settings(TUBE_OUTSOURCING_ENABLED=True, PUBLIC_STOCK_FLOW_ENABLED=True)
class TubeOrdersConcurrencyTests(TubeApiFixture, TransactionTestCase):
    def test_factory_lock_allows_other_wf_order_foreign_key(self):
        payload = self.plan_payload()

        def create():
            client = APIClient()
            client.force_authenticate(get_user_model().objects.get(pk=self.user.pk))
            return self.post_order(payload, client=client).data['data']['order_number']

        assert_reference_locks_allow_number_holder(self, create, [(OutsourcingFactory, self.factory.pk)])

    def concurrent_posts(self, payloads):
        barrier, results = threading.Barrier(len(payloads)), []

        def run(payload):
            connections.close_all()
            try:
                client = APIClient()
                client.force_authenticate(get_user_model().objects.get(pk=self.user.pk))
                barrier.wait(timeout=10)
                response = client.post(BASE, payload, format='json', HTTP_HOST='localhost')
                results.append(response.status_code)
            except Exception as error:
                results.append(repr(error))
            finally:
                connections.close_all()

        threads = [threading.Thread(target=run, args=(payload,)) for payload in payloads]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=30)
        self.assertFalse(any(thread.is_alive() for thread in threads), results)
        return results

    def test_same_request_concurrently_creates_one_plan(self):
        payload = self.plan_payload()
        self.assertCountEqual(self.concurrent_posts([payload, copy.deepcopy(payload)]), [201, 200])
        self.assertEqual(TubeOutsourcingOrder.objects.count(), 1)
        self.assertEqual(TubeOutsourcingLine.objects.count(), 1)


@override_settings(TUBE_OUTSOURCING_ENABLED=True, PUBLIC_STOCK_FLOW_ENABLED=True,
    ACCESS_MANAGEMENT_ENABLED=True, MODULE_ACCESS_ENABLED=True, SALES_ACCESS_ENABLED=True,
    ACCESS_RESOURCE_SCOPES_ENABLED=True)
class TubeOrdersScopedPermissionsTests(access_fixture.ScopedActorMixin, TubeApiFixture, APITestCase):
    def test_craft_operator_can_save_plan_without_production_task_read_permission(self):
        self.scoped_actor()
        self.grant('outsourcing.view_outsourcingorder', 'CRAFT', [self.spray])
        self.grant('outsourcing.add_outsourcingorder', 'CRAFT', [self.spray])
        self.assertFalse(self.scope_user.has_perm('production_tasks.view_productiontask'))
        options = self.client.get(BASE + 'options/', HTTP_HOST='localhost')
        self.assertEqual(options.status_code, 200, options.data)
        self.assertEqual(len(options.data['data']['tasks']), 1)
        self.post_order(self.plan_payload())

    def test_ungranted_spray_cannot_read_context_save_or_recover_saved_plan(self):
        payload = self.plan_payload()
        self.post_order(payload)
        unrelated = Craft.objects.create(craft_type='EXTERNAL', name='只授权车缝', outsourcing_code='SEWING')
        self.scoped_actor()
        self.grant('outsourcing.view_outsourcingorder', 'CRAFT', [unrelated])
        self.grant('outsourcing.add_outsourcingorder', 'CRAFT', [unrelated])
        options = self.client.get(BASE + 'options/', HTTP_HOST='localhost')
        self.assertEqual(options.status_code, 200, options.data)
        self.assertEqual(options.data['data']['tasks'], [])
        self.assertEqual(options.data['data']['factories'], [])
        self.post_order(payload, 403)
        recovery = self.client.get(BASE + f"by-request/{payload['client_request_id']}/", HTTP_HOST='localhost')
        self.assertEqual(recovery.status_code, 403, recovery.data)
        payload['client_request_id'] = str(uuid.uuid4())
        self.post_order(payload, 404)

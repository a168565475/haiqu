"""隔离数据库 API 回归：厂内裁片直交与首次入库/外发共用产出额度。"""
import uuid
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, override_settings
from django.utils import timezone

from apps.inventory.catalog_stock_identity import build_catalog_stock_identity
from apps.inventory.public_stock_identity import build_semi_finished_identity
from apps.inventory.public_stock_services import credit_public_stock
from apps.material_catalog.models import MaterialCatalog
from apps.inventory.models import InternalSemiFinishedReceipt, PublicStockBalance, PublicStockMovement
from apps.inventory.tests import test_part_flow_receipts as receipt_fixture
from apps.organizations.models import Employee
from apps.outsourcing.models import OutsourcingFactoryCraft, TubeOutsourcingOrder
from apps.outsourcing.printed_pieces import printed_pieces_for_sewing
from apps.outsourcing.quality_models import OutsourcingQualityReceipt
from apps.outsourcing.tests import test_part_flow_plan_api as outsourcing_fixture
from apps.production_scheduling.models import ProductionScheduleProductCraft
from apps.workshop_config.models import Craft
from apps.workshop_config.tests.factories import production_employee

from ..models import MaterialIssue, MaterialIssueAuditEvent, MaterialIssuePublicStockAllocation
from ..scopes import raw_line_allowed_for_plan


class RawCuttingSourceScopeTests(SimpleTestCase):
    def test_cuttable_cotton_only_goes_to_cutting_and_ordinary_auxiliary_stays_available(self):
        cotton, thread = uuid.uuid4(), uuid.uuid4()
        self.assertTrue(raw_line_allowed_for_plan(cotton, 'AUXILIARY', 'CUTTING', {cotton}))
        self.assertFalse(raw_line_allowed_for_plan(thread, 'AUXILIARY', 'CUTTING', {cotton}))
        for category in ('SEWING', 'ASSEMBLY'):
            self.assertFalse(raw_line_allowed_for_plan(cotton, 'AUXILIARY', category, {cotton}))
            self.assertTrue(raw_line_allowed_for_plan(thread, 'AUXILIARY', category, {cotton}))

    def test_legacy_bom_without_typed_sources_keeps_existing_scope(self):
        self.assertTrue(raw_line_allowed_for_plan(uuid.uuid4(), 'AUXILIARY', 'CUTTING', set()))


@override_settings(TUBE_OUTSOURCING_ENABLED=True, PUBLIC_STOCK_FLOW_ENABLED=True,
    PUBLIC_STOCK_ISSUES_ENABLED=True, MODULE_ACCESS_ENABLED=False, SALES_ACCESS_ENABLED=False,
    ACCESS_RESOURCE_SCOPES_ENABLED=False)
class PartFlowDirectIssueTests(receipt_fixture.PartFlowReceiptTests):
    # 默认只有厂内车缝。只有涉及外发的用例才增加外发排产。
    issue_url = '/api/v1/material-issues/'
    part_context = outsourcing_fixture.PartFlowPlanApiTests.part_context
    create_part_plan = outsourcing_fixture.PartFlowPlanApiTests.create_part_plan
    dispatch_part = outsourcing_fixture.PartFlowPlanApiTests.dispatch_part
    send_to_printer = outsourcing_fixture.PartFlowPlanApiTests.send_to_printer
    receive_part = outsourcing_fixture.PartFlowPlanApiTests.receive_part

    def setUp(self):
        super().setUp()
        self.sewing_craft = Craft.objects.get(plan_category='SEWING')
        self.sewing_workshop = self.sewing_craft.workshop
        self.sewing_recipient = production_employee(workshop=self.sewing_workshop, position='领料员', name='直交领料员')
        self.reviewer_user = get_user_model().objects.create_superuser(username='part-direct-reviewer', password='test')
        self.reviewer = Employee.objects.create(user=self.reviewer_user, employee_code='PART-DIRECT-REVIEWER', display_name='直交审核员')

    def schedule_external_sewing(self):
        ProductionScheduleProductCraft.objects.get_or_create(schedule_product=self.schedule_product, craft=self.external_sewing,
            defaults={'craft_type_snapshot': 'EXTERNAL', 'craft_name_snapshot': self.external_sewing.name})
        OutsourcingFactoryCraft.objects.get_or_create(factory=self.factory, craft=self.external_sewing,
            defaults={'craft_name_snapshot': self.external_sewing.name})

    def plan_piece_printing(self):
        self.cut_craft = Craft.objects.get(plan_category='CUTTING')
        self.piece_unit = self.cut_unit
        self.semi_zone = self.cutting_zone
        self.print_craft = Craft.objects.create(name='裁片丝印', craft_type='EXTERNAL', outsourcing_code='SCREEN_PRINTING')
        ProductionScheduleProductCraft.objects.create(schedule_product=self.schedule_product, craft=self.print_craft,
            craft_type_snapshot='EXTERNAL', craft_name_snapshot=self.print_craft.name)
        OutsourcingFactoryCraft.objects.create(factory=self.factory, craft=self.print_craft,
            craft_name_snapshot=self.print_craft.name)
        return outsourcing_fixture.PartFlowPlanApiTests.create_print_plan(self, self.factory)

    def issue_rows(self):
        response = self.client.get(self.issue_url + 'requirements/', {
            'production_task_id': str(self.task.pk), 'product_line_id': str(self.product_line.pk),
            'workshop_id': str(self.sewing_workshop.pk), 'plan_category': 'SEWING'})
        self.assertEqual(response.status_code, 200, response.data)
        return [row for row in response.data['data']['items'] if row.get('component_kind') == 'CUT_PIECE']

    def issue_row(self, piece=None):
        component = str((piece or self.parts[0]).component_identity)
        return next(row for row in self.issue_rows() if row['conversion_snapshot']['component_identity'] == component)

    def direct_payload(self, quantity='20', piece=None):
        row = self.issue_row(piece)
        return {'client_request_id': str(uuid.uuid4()), 'schedule_product_id': str(self.schedule_product.pk),
            'plan_category': 'SEWING', 'production_task_id': str(self.task.pk),
            'product_line_id': str(self.product_line.pk), 'workshop_id': str(self.sewing_workshop.pk),
            'recipient_workshop_employee_id': str(self.sewing_recipient.pk), 'issue_at': timezone.now().isoformat(),
            'lines': [{'requirement_id': row['requirement_id'], 'requested_quantity': str(quantity), 'source_kind': 'CUTTING_DIRECT'}]}

    def create_direct(self, quantity='20', piece=None):
        response = self.client.post(self.issue_url, self.direct_payload(quantity, piece), format='json')
        self.assertEqual(response.status_code, 201, response.data)
        return response

    def submit_direct(self, created):
        response = self.client.post(f"{self.issue_url}{created.data['data']['id']}/submit/", {},
            format='json', HTTP_IF_MATCH=created['ETag'])
        self.assertEqual(response.status_code, 200, response.data)
        return response

    def confirm_direct(self, pending, request_id=None, etag=None):
        self.client.force_authenticate(self.reviewer_user)
        return self.client.post(f"{self.issue_url}{pending.data['data']['id']}/confirm-issue/",
            {'request_id': request_id or str(uuid.uuid4())}, format='json', HTTP_IF_MATCH=etag or pending['ETag'])

    def test_sewing_task_cannot_bypass_unassigned_or_fully_outsourced_parts(self):
        self.schedule_external_sewing()
        scope = {'production_task_id': str(self.task.pk), 'workshop_id': str(self.sewing_workshop.pk),
                 'issue_scope': 'TASK_SEWING'}
        path = self.issue_url + 'requirements/'
        self.assertEqual(self.client.get(path, scope).status_code, 400)
        self.create_part_plan()
        self.assertEqual(self.client.get(path, scope).status_code, 400)

    def test_sewing_uses_only_returned_prints_for_its_own_part_and_returns_to_same_stock(self):
        self.schedule_external_sewing()
        sewing = outsourcing_fixture.PartFlowPlanApiTests.sewing_assignment(self, external=True)
        self.assertEqual(sewing.status_code, 201, sewing.data)
        tube = build_semi_finished_identity(bom_line=self.metal_bom_line, completed_craft=self.spray, unit=self.piece_unit)
        credit_public_stock(identity=tube, zone=self.semi_zone, quantity=100, actor_employee=self.employee,
            source_type='TEST_SPRAY_STOCK', source_id=uuid.uuid4(), source_line_id=uuid.uuid4())
        unprinted = self.issue_row()
        printing = self.plan_piece_printing()
        rows = self.issue_rows()
        self.assertCountEqual([row['material_name'] for row in rows], [self.parts[0].part_name, self.parts[2].part_name])
        printed = self.issue_row()
        identity = printed['conversion_snapshot']['public_identity']['identity_snapshot']
        self.assertEqual(identity['completed_craft']['code'], 'SCREEN_PRINTING')
        self.assertEqual(identity['print_product_line_id'], str(self.product_line.pk))
        self.assertEqual(identity['print_component_identity'], str(self.parts[0].component_identity))
        self.assertNotIn('direct_available_quantity', printed)
        self.assertEqual(Decimal(printed['max_issue_quantity']), 0)
        self.assertEqual(PublicStockBalance.objects.get(identity_key=unprinted['stock_item_id']).quantity, 100)
        payload = self.direct_payload('1')
        payload['lines'][0].update(requirement_id=unprinted['requirement_id'], source_kind='STOCK')
        old_stock = self.client.post(self.issue_url, payload, format='json')
        self.assertEqual(old_stock.status_code, 400, old_stock.data)
        forged = self.client.post(self.issue_url, self.direct_payload('1'), format='json')
        self.assertEqual(forged.status_code, 400, forged.data)
        dispatched = self.send_to_printer(printing, self.factory, 50)
        self.assertEqual(Decimal(self.issue_row()['max_issue_quantity']), 0)
        self.receive_part(dispatched, 30)
        scope = {'production_task_id': str(self.task.pk), 'workshop_id': str(self.sewing_workshop.pk),
                 'issue_scope': 'TASK_SEWING'}
        choices = self.client.get(self.issue_url + 'requirements/', scope)
        self.assertEqual(choices.status_code, 200, choices.data)
        self.assertCountEqual([row['material_name'] for row in choices.data['data']['items'] if row['line_type'] == 'SEMI'],
                              [self.parts[0].part_name, self.parts[2].part_name])
        cut = next(row for row in choices.data['data']['items'] if row['requirement_id'] == printed['requirement_id'])
        self.assertEqual(Decimal(cut['max_issue_quantity']), 30)
        self.assertEqual(cut['product_color_option']['id'], str(self.product_line.pk))
        self.assertNotIn('direct_available_quantity', cut)
        plain = self.issue_row(self.parts[2])
        self.assertGreater(Decimal(plain['direct_available_quantity']), 0)
        payload = {**scope, 'issue_at': timezone.now().isoformat(), 'client_request_id': str(uuid.uuid4()),
            'recipient_workshop_employee_id': str(self.sewing_recipient.pk),
            'lines': [{'requirement_id': cut['requirement_id'], 'requested_quantity': '12', 'source_kind': 'STOCK'},
                      {'requirement_id': plain['requirement_id'], 'requested_quantity': '6', 'source_kind': 'CUTTING_DIRECT'}]}
        created = self.client.post(self.issue_url, payload, format='json')
        self.assertEqual(created.status_code, 201, created.data)
        pending = self.submit_direct(created)
        self.assertEqual(Decimal(self.issue_row()['max_issue_quantity']), 18)
        request_id = str(uuid.uuid4())
        for _ in range(2):
            confirmed = self.confirm_direct(pending, request_id)
            self.assertEqual(confirmed.status_code, 200, confirmed.data)
        member = MaterialIssue.objects.get(assembly_root_id=created.data['data']['id'])
        allocation = MaterialIssuePublicStockAllocation.objects.get(line__issue=member)
        self.assertEqual((allocation.balance.identity_key, allocation.balance.quantity), (printed['stock_item_id'], 18))
        component = str(self.parts[0].component_identity)
        self.assertEqual(printed_pieces_for_sewing(self.product_line.pk)[component][1], 18)
        returns = '/api/v1/material-returns/'
        candidates = self.client.get(returns + 'candidates/', {'task_id': str(self.task.pk)})
        self.assertEqual(candidates.status_code, 200, candidates.data)
        returned = self.client.post(returns, {'task_id': str(self.task.pk), 'request_id': str(uuid.uuid4()),
            'lines': [{'source_id': str(allocation.movement_id), 'quantity': '2'}]},
            format='json', HTTP_IF_MATCH=candidates['ETag'])
        self.assertEqual(returned.status_code, 201, returned.data)
        allocation.balance.refresh_from_db()
        self.assertEqual(allocation.balance.quantity, 20)
        self.assertEqual(PublicStockBalance.objects.get(identity_key=unprinted['stock_item_id']).quantity, 50)
        self.assertEqual(PublicStockBalance.objects.get(identity_key=tube['identity_key']).quantity, 100)
        self.assertEqual(printed_pieces_for_sewing(self.product_line.pk)[component][1], 20)
        self.assertEqual(Decimal(self.issue_row()['internal_issued_quantity']), 10)

    def test_printed_piece_issue_is_limited_by_accepted_returns_even_when_stock_is_higher(self):
        plan = self.receive_part(self.send_to_printer(self.plan_piece_printing(), self.factory, 30), 20)
        inspection = OutsourcingQualityReceipt.objects.get(source_id=plan['receipt_records'][0]['id'])
        line = inspection.lines.get()
        line.accepted_quantity, line.defective_quantity = 17, 3
        line.save()
        inspection.status, inspection.checked_at, inspection.checked_by = 'CHECKED', timezone.now(), self.employee
        inspection.save()
        row = self.issue_row()
        self.assertEqual([Decimal(row[k]) for k in ('available_stock', 'max_issue_quantity')], [20, 17])
        payload = self.direct_payload('18')
        payload['lines'][0]['source_kind'] = 'STOCK'
        rejected = self.client.post(self.issue_url, payload, format='json')
        self.assertEqual(rejected.status_code, 400, rejected.data)
        self.assertEqual(PublicStockBalance.objects.get(identity_key=row['stock_item_id']).quantity, 20)

    def test_print_plan_keeps_prior_issued_pieces_but_rejects_old_draft_and_pending_direct(self):
        issued = self.confirm_direct(self.submit_direct(self.create_direct('20')))
        self.assertEqual(issued.status_code, 200, issued.data)
        self.client.force_authenticate(self.user)
        draft = self.create_direct('3')
        pending = self.submit_direct(self.create_direct('5'))
        printing = self.plan_piece_printing()
        self.receive_part(self.send_to_printer(printing, self.factory, 40), 40)
        row = self.issue_row()
        self.assertEqual([Decimal(row[k]) for k in ('internal_issued_quantity', 'pending_issue_quantity',
            'order_remaining', 'max_issue_quantity')], [20, 5, 175, 40])
        stock = PublicStockMovement.objects.count()
        stale = self.client.post(f"{self.issue_url}{draft.data['data']['id']}/submit/", {},
            format='json', HTTP_IF_MATCH=draft['ETag'])
        self.assertEqual(stale.status_code, 409, stale.data)
        blocked = self.confirm_direct(pending)
        self.assertEqual(blocked.status_code, 409, blocked.data)
        self.assertEqual(PublicStockMovement.objects.count(), stock)
        self.client.force_authenticate(self.user)
        payload = self.direct_payload('10')
        payload['lines'][0]['source_kind'] = 'STOCK'
        created = self.client.post(self.issue_url, payload, format='json')
        self.assertEqual(created.status_code, 201, created.data)
        confirmed = self.confirm_direct(self.submit_direct(created))
        self.assertEqual(confirmed.status_code, 200, confirmed.data)
        row = self.issue_row()
        self.assertEqual([Decimal(row[k]) for k in ('internal_issued_quantity', 'order_remaining',
            'max_issue_quantity')], [30, 165, 30])

    def mixed_sewing_task(self):
        scope = {'production_task_id': str(self.task.pk), 'workshop_id': str(self.sewing_workshop.pk),
                 'issue_scope': 'TASK_SEWING'}
        path = self.issue_url + 'requirements/'
        catalog = MaterialCatalog.objects.create(category_key='AUXILIARY', template_key='TAPE', name='包边带')
        catalog.allowed_units.create(unit=self.meter, scope='BASE')
        snapshot = {
            'schema_version': 1, 'catalog_id': str(catalog.pk), 'catalog_version': catalog.updated_at.isoformat(),
            'category_key': 'AUXILIARY', 'template_key': 'TAPE', 'name': catalog.name, 'scope': 'BASE',
            'processing_state': 'RAW', 'processing_stage': 'RAW', 'completed_craft': None, 'semi_kind': None,
            'attributes': {'color': '黑色', 'material': '丙纶', 'specification': '2.5'},
            'unit_id': str(self.meter.pk), 'unit_name': '米', 'display_name': catalog.name,
        }
        self.bom.sections.get(title='辅料类').lines.create(line_number=2, part_name=catalog.name,
            unit='米', unit_consumption='2', material_catalog=catalog, material_selection_snapshot=snapshot)
        identity = build_catalog_stock_identity(material_catalog_id=catalog.pk, material_selection_snapshot=snapshot)
        credit_public_stock(identity=identity, zone=self.raw_zone, quantity=Decimal(20), source_type='TASK_TEST',
            source_id=uuid.uuid4(), source_line_id=uuid.uuid4(), actor_employee=self.employee)
        result = self.client.get(path, scope)
        self.assertEqual(result.status_code, 200, result.data)
        rows = result.data['data']['items']
        raw, = [row for row in rows if row['material_name'] == catalog.name]
        cut = next(row for row in rows if row.get('component_kind') == 'CUT_PIECE')
        payload = {**scope, 'issue_at': timezone.now().isoformat(), 'client_request_id': str(uuid.uuid4()),
            'recipient_workshop_employee_id': str(self.sewing_recipient.pk),
            'lines': [{'requirement_id': raw['requirement_id'], 'requested_quantity': '3.5'},
                      {'requirement_id': cut['requirement_id'], 'requested_quantity': '2', 'source_kind': 'CUTTING_DIRECT'}]}
        return scope, identity, cut, payload

    def test_sewing_task_keeps_auxiliary_and_piece_color_counts_independent(self):
        _, _, cut, payload = self.mixed_sewing_task()
        color = cut['product_color_option']
        auxiliary = [{'product_line_id': color['id'], 'count': 2}]
        pieces = [{'product_line_id': color['id'], 'count': 1}]
        payload.update(reference_set_count=None, sewing_set_counts=auxiliary, sewing_piece_set_counts=pieces)
        # 同款两类物料独立填张数，不能把另一类的选色当成本类的有效归属。
        # prepare_sewing 已建面料领料单，拒绝错误请求后原单不变且不新增单据。
        issues = MaterialIssue.objects.values_list('pk', 'updated_at')
        before = set(issues)
        for line in payload['lines']:
            wrong = dict(payload, client_request_id=str(uuid.uuid4()), lines=[line])
            response = self.client.post(self.issue_url, wrong, format='json')
            self.assertEqual(response.status_code, 400, response.data)
            self.assertEqual(set(issues.all()), before)
        created = self.client.post(self.issue_url, payload, format='json')
        self.assertEqual(created.status_code, 201, created.data)
        path = self.issue_url + created.data['data']['id'] + '/'
        saved = self.client.get(path).data['data']
        self.assertEqual(saved['sewing_set_counts'], [dict(auxiliary[0], label=color['label'])])
        self.assertEqual(saved['sewing_piece_set_counts'], [dict(pieces[0], label=color['label'])])
        self.assertEqual([Decimal(row['requested_quantity']) for row in saved['lines']], [Decimal('3.5'), 2])
        changed = self.client.patch(path, {'lines': payload['lines'][1:], 'sewing_set_counts': [],
            'sewing_piece_set_counts': pieces}, format='json', HTTP_IF_MATCH=created['ETag'])
        self.assertEqual(changed.status_code, 200, changed.data)
        pieces_only = self.client.get(path).data['data']
        self.assertEqual(pieces_only['sewing_set_counts'], [])
        self.assertEqual(pieces_only['sewing_piece_set_counts'], saved['sewing_piece_set_counts'])
        piece, = pieces_only['lines']
        self.assertEqual((piece['source_kind'], Decimal(piece['requested_quantity'])), ('CUTTING_DIRECT', 2))

    def test_sewing_task_keeps_direct_cut_pieces_separate_from_stock_on_same_request(self):
        scope, identity, cut, payload = self.mixed_sewing_task()
        path = self.issue_url + 'requirements/'
        initial = Decimal(cut['direct_available_quantity'])
        created = self.client.post(self.issue_url, payload, format='json')
        self.assertEqual(created.status_code, 201, created.data)
        pending = self.submit_direct(created)
        self.assertEqual(pending.data['data']['lines'][1]['source_kind'], 'CUTTING_DIRECT')
        held = next(row for row in self.client.get(path, scope).data['data']['items']
                    if row['requirement_id'] == cut['requirement_id'])
        self.assertEqual(Decimal(held['direct_available_quantity']), initial - 2)
        request_id = str(uuid.uuid4())
        for _ in range(2):
            confirmed = self.confirm_direct(pending, request_id)
            self.assertEqual(confirmed.status_code, 200, confirmed.data)
            self.assertEqual([Decimal(row['issued_quantity']) for row in confirmed.data['data']['lines']],
                             [Decimal('3.5'), 2])
        self.assertEqual(PublicStockBalance.objects.get(identity_key=identity['identity_key']).quantity, Decimal('16.5'))
        member = MaterialIssue.objects.get(assembly_root_id=created.data['data']['id'])
        self.assertEqual(member.lines.get(semi_requirement_id=cut['requirement_id']).semi_requirement.internal_issued_quantity, 2)
        self.assertEqual(MaterialIssuePublicStockAllocation.objects.filter(line__issue=member).count(), 1)

    def test_zero_stock_direct_submission_confirmation_and_replay_do_not_debit_inventory(self):
        row = self.issue_row()
        self.assertEqual(Decimal(row['available_stock']), 0)
        initial = Decimal(row['direct_available_quantity'])
        balances = list(PublicStockBalance.objects.order_by('pk').values('id', 'quantity'))
        movements = PublicStockMovement.objects.count()
        created = self.create_direct()
        self.assertEqual(created.data['data']['lines'][0]['source_kind'], 'CUTTING_DIRECT')
        self.assertEqual(Decimal(self.issue_row()['direct_available_quantity']), initial)
        pending = self.submit_direct(created)
        self.assertEqual(Decimal(self.issue_row()['direct_available_quantity']), initial - 20)
        self.assertEqual(Decimal(self.issue_row()['public_pending_quantity']), 0)
        request_id = str(uuid.uuid4())
        confirmed = self.confirm_direct(pending, request_id)
        self.assertEqual(confirmed.status_code, 200, confirmed.data)
        replayed = self.confirm_direct(pending, request_id)
        self.assertEqual(replayed.status_code, 200, replayed.data)
        issue = MaterialIssue.objects.get(pk=created.data['data']['id'])
        self.assertEqual(issue.status, 'ISSUED')
        line = issue.lines.get()
        self.assertEqual(line.issued_quantity, 20)
        self.assertEqual(line.semi_requirement.internal_issued_quantity, 20)
        self.assertEqual(MaterialIssueAuditEvent.objects.filter(issue=issue, action='ISSUED').count(), 1)
        self.assertFalse(MaterialIssuePublicStockAllocation.objects.filter(line__issue=issue).exists())
        self.assertEqual(PublicStockMovement.objects.count(), movements)
        self.assertEqual(list(PublicStockBalance.objects.order_by('pk').values('id', 'quantity')), balances)
        self.assertEqual(Decimal(self.issue_row()['direct_available_quantity']), initial - 20)

    def test_pending_direct_receipt_and_outsourcing_share_capacity_and_return_releases_only_own_reservation(self):
        # 只有历史总单允许同一部位同时直交和发外厂。构造当时未保存分工的总单，
        # 仍走真实的领料、入库、分批发货、退回接口。新总单须按上一用例阻止本厂领取。
        self.schedule_external_sewing()
        plan = self.create_part_plan()
        historical = TubeOutsourcingOrder.objects.get(pk=plan['id'])
        historical.source_snapshot.pop('sewing_part_assignments')
        historical.save(update_fields=['source_snapshot'])
        initial = Decimal(self.issue_row()['direct_available_quantity'])
        pending = self.submit_direct(self.create_direct())
        received, _ = self.submit('CUTTING', self.parts[0], 10)
        self.assertEqual(received.status_code, 201, received.data)
        self.dispatch_part(plan, 15)
        remaining = initial - 20 - 10 - 15
        self.assertEqual(Decimal(self.issue_row()['direct_available_quantity']), remaining)
        receipt_line = next(row for row in self.preview('CUTTING')['lines'] if row['bom_line_id'] == str(self.parts[0].pk))
        self.assertEqual(Decimal(receipt_line['can_receive']), remaining)
        too_many = self.client.post(self.issue_url, self.direct_payload(remaining + 1), format='json')
        self.assertEqual(too_many.status_code, 400, too_many.data)
        self.client.force_authenticate(self.reviewer_user)
        returned = self.client.post(f"{self.issue_url}{pending.data['data']['id']}/return/", {'reason': '调整直交数量'},
            format='json', HTTP_IF_MATCH=pending['ETag'])
        self.assertEqual(returned.status_code, 200, returned.data)
        self.assertEqual(Decimal(self.issue_row()['direct_available_quantity']), initial - 10 - 15)

    def test_mixed_issue_still_rejects_stock_shortage_without_partially_reserving_direct_quantity(self):
        initial = Decimal(self.issue_row()['direct_available_quantity'])
        payload = self.direct_payload()
        stock_row = self.issue_row(self.parts[1])
        payload['lines'].append({'requirement_id': stock_row['requirement_id'], 'requested_quantity': '1', 'source_kind': 'STOCK'})
        before = MaterialIssue.objects.count()
        response = self.client.post(self.issue_url, payload, format='json')
        self.assertEqual(response.status_code, 400, response.data)
        self.assertEqual(MaterialIssue.objects.count(), before)
        self.assertEqual(Decimal(self.issue_row()['direct_available_quantity']), initial)

    def test_direct_requires_integer_quantity_permissions_and_current_version(self):
        invalid = self.client.post(self.issue_url, self.direct_payload('1.5'), format='json')
        self.assertEqual(invalid.status_code, 400, invalid.data)
        created = self.create_direct()
        identifier = created.data['data']['id']
        missing = self.client.post(f'{self.issue_url}{identifier}/submit/', {}, format='json')
        self.assertEqual(missing.status_code, 428, missing.data)
        pending = self.submit_direct(created)
        stale = self.confirm_direct(pending, etag=created['ETag'])
        self.assertEqual(stale.status_code, 412, stale.data)
        outsider = get_user_model().objects.create_user(username='direct-no-permission')
        Employee.objects.create(user=outsider, employee_code='DIRECT-NO-PERMISSION', display_name='无领料权限')
        self.client.force_authenticate(outsider)
        denied = self.client.post(f'{self.issue_url}{identifier}/confirm-issue/', {'request_id': str(uuid.uuid4())},
            format='json', HTTP_IF_MATCH=pending['ETag'])
        self.assertEqual(denied.status_code, 403, denied.data)
        self.assertEqual(MaterialIssue.objects.get(pk=identifier).status, 'PENDING_REVIEW')

    def test_selected_unit_survives_cutting_receipt_and_stock_sewing_issue(self):
        piece = self.parts[0]
        piece.unit = '套'
        piece.save(update_fields=['unit'])
        preview = next(row for row in self.preview('CUTTING')['lines'] if row['bom_line_id'] == str(piece.pk))
        self.assertEqual(preview['unit'], '套')
        created, _ = self.submit('CUTTING', piece, 20)
        self.assertEqual(created.status_code, 201, created.data)
        confirmed = self.confirm(created)
        self.assertEqual(confirmed.status_code, 200, confirmed.data)
        receipt = InternalSemiFinishedReceipt.objects.get(pk=created.data['data']['receipt_id'])
        receipt_line = receipt.lines.get()
        self.assertEqual((receipt_line.unit.unit_name, receipt_line.input_unit_name), ('套', '片'))
        movement = PublicStockMovement.objects.get(source_type='INTERNAL_SEMI_RECEIPT', source_id=receipt.pk)
        self.assertEqual(movement.balance.unit.unit_name, '套')
        self.assertEqual(movement.balance.identity_snapshot['composition'][0]['piece']['unit_name'], '套')
        row = self.issue_row(piece)
        self.assertEqual(row['unit'], '套')
        self.assertEqual(Decimal(row['available_stock']), 20)
        payload = self.direct_payload('7', piece)
        payload['lines'][0]['source_kind'] = 'STOCK'
        issue = self.client.post(self.issue_url, payload, format='json')
        self.assertEqual(issue.status_code, 201, issue.data)
        pending = self.submit_direct(issue)
        issued = self.confirm_direct(pending)
        self.assertEqual(issued.status_code, 200, issued.data)
        line = MaterialIssue.objects.get(pk=issue.data['data']['id']).lines.get()
        self.assertEqual((line.unit_snapshot, line.unit.unit_name, line.issued_quantity), ('套', '套', 7))
        self.assertEqual(line.public_stock_allocations.get().stock_quantity, 7)
        movement.balance.refresh_from_db()
        self.assertEqual(movement.balance.quantity, 13)

    def test_mixed_selected_units_support_zero_stock_direct_handoff_with_integer_quantities(self):
        self.parts[0].unit = '米'
        self.parts[0].save(update_fields=['unit'])
        self.parts[1].unit = '个'
        self.parts[1].save(update_fields=['unit'])
        rows = {row['conversion_snapshot']['component_identity']: row for row in self.issue_rows()}
        for piece, unit in ((self.parts[0], '米'), (self.parts[1], '个'), (self.parts[2], '片')):
            self.assertEqual(rows[str(piece.component_identity)]['unit'], unit)
        initial = Decimal(rows[str(self.parts[0].component_identity)]['direct_available_quantity'])
        invalid, _ = self.submit('CUTTING', self.parts[0], '1.5')
        self.assertEqual(invalid.status_code, 400, invalid.data)
        invalid = self.client.post(self.issue_url, self.direct_payload('1.5'), format='json')
        self.assertEqual(invalid.status_code, 400, invalid.data)
        before = PublicStockMovement.objects.count()
        created = self.create_direct('3')
        pending = self.submit_direct(created)
        confirmed = self.confirm_direct(pending)
        self.assertEqual(confirmed.status_code, 200, confirmed.data)
        line = MaterialIssue.objects.get(pk=created.data['data']['id']).lines.get()
        self.assertEqual((line.unit_snapshot, line.issued_quantity), ('米', 3))
        self.assertEqual(PublicStockMovement.objects.count(), before)
        self.assertEqual(Decimal(self.issue_row()['direct_available_quantity']), initial - 3)

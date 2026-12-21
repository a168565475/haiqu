"""读取类测试的委外总单夹具：多部位总单、分次实际发货及总单回货。

同一产品与工艺只允许一张有效总单（数据库约束），需要多行列表时在同一任务下复制产品。
"""
import uuid
from copy import copy

from django.utils import timezone

from apps.audit.models import AuditLog
from apps.boms.models import BomLine
from apps.inventory.models import PublicStockBalance, PublicStockMovement
from ..models import OutsourcingFactory, OutsourcingFactoryCraft, TubeOutsourcingOrder, TubePlanReceipt, TubePlanReceiptLine
from .test_plan_orders_api import PlanApiFixture


def duplicate(original, **fields):
    row = copy(original)
    row.pk = uuid.uuid4()
    for field, value in fields.items():
        setattr(row, field, value)
    row.save(force_insert=True)
    return row


class PlanReaderFixture(PlanApiFixture):
    def extra_parts(self, *names):
        """复制当前管件 BOM 行作为同一产品的其他部位。"""
        return [duplicate(BomLine.objects.get(pk=self.metal_bom_line.pk), component_identity=uuid.uuid4(),
                          line_number=40 + index, part_name=name) for index, name in enumerate(names, 1)]

    def part_line(self, part, quantity, factory=None):
        return {'component_identity': str(part.component_identity), 'quantity': quantity,
                'factory_id': str((factory or self.factory).pk), 'unit_price': '1.25'}

    def plan_with_lines(self, source, lines):
        context = self.plan_context(source)
        return self.post_order({'is_plan': True, 'client_request_id': str(uuid.uuid4()),
            'source_revision': context['source_revision'], 'schedule_product_id': str(self.schedule_product.pk),
            'source_kind': source, 'zone_id': context['zone_id'], 'planned_dispatch_date': str(timezone.localdate()),
            'expected_return_date': str(timezone.localdate()), 'lines': lines}).data['data']

    def dispatch_part(self, order, part, quantity, *, source='RAW_PIPE', day=None, factory=None):
        payload = self.dispatch_payload(source, quantity)
        payload['lines'] = [self.part_line(part, quantity, factory)]
        if day is not None:
            payload['actual_dispatch_date'] = str(day)
        return self.write_plan(order, 'dispatch', payload)

    def dispatched_plan(self, source='METAL', quantity='20', *, dispatch_date=None):
        order = self.plan(source, quantity)
        payload = self.dispatch_payload(source, quantity)
        if dispatch_date is not None:
            payload['actual_dispatch_date'] = str(dispatch_date)
        return self.write_plan(order, 'dispatch', payload)

    def receive_plan(self, order, quantity, *, lines=None, client=None, expected=200):
        payload = {'client_request_id': str(uuid.uuid4()), 'receipt_date': str(timezone.localdate()),
            'warehouse_id': str(self.semi_zone.warehouse_id), 'lines': [
                {'order_line_id': line['id'], 'received_quantity': quantity, 'zone_id': str(self.semi_zone.pk)}
                for line in (lines or order['lines'])]}
        return self.write_plan(order, 'receipt', payload, client=client, expected=expected)

    def multi_part_plan(self, source='RAW_PIPE', quantity='20', second_quantity='10'):
        """两部位分属两家喷塑厂的总单，并按计划数量一次实际发出。"""
        second, = self.extra_parts('后脚管')
        factory = duplicate(OutsourcingFactory.objects.get(pk=self.factory.pk),
                            factory_number='PLAN-SECOND-FACTORY', name='第二喷塑厂')
        OutsourcingFactoryCraft.objects.create(factory=factory, craft=self.spray, craft_name_snapshot=self.spray.name)
        lines = [self.part_line(self.metal_bom_line, quantity), self.part_line(second, second_quantity, factory)]
        order = self.plan_with_lines(source, lines)
        dispatch = self.dispatch_payload(source, quantity)
        dispatch['lines'] = lines
        return self.write_plan(order, 'dispatch', dispatch)

    def another_product(self, number):
        """同一任务下复制产品、排产、BOM 管件行、管材需求及领料凭证，返回指向新产品的夹具副本。"""
        other = copy(self)
        # 运行中的测试用例复制时会丢掉不可序列化的属性（如已认证客户端），按原夹具补回。
        for key, value in self.__dict__.items():
            other.__dict__.setdefault(key, value)
        other.product_line = duplicate(self.product_line, line_number=number)
        other.schedule_product = duplicate(self.schedule_product, product_line=other.product_line, line_number=number)
        for craft in self.schedule_product.crafts.all():
            duplicate(craft, schedule_product=other.schedule_product)
        other.bom = duplicate(self.bom, bom_number=f'TUBE-PLAN-{number}', product_line=other.product_line)
        section = duplicate(self.metal_bom_line.section, bom=other.bom)
        other.metal_bom_line = duplicate(BomLine.objects.get(pk=self.metal_bom_line.pk), section=section,
                                         component_identity=uuid.uuid4())
        other.component = str(other.metal_bom_line.component_identity)
        other.requirement = duplicate(self.requirement, product_line=other.product_line,
                                      component_identity=other.metal_bom_line.component_identity)
        # 与原产品相同：管材需求按确定编号重建，并留有原管领料凭证。
        other.issue_line = other.make_issue(100)
        return other

    def read_snapshot(self):
        return (list(PublicStockBalance.objects.order_by('pk').values('pk', 'quantity', 'meter_quantity')),
            PublicStockMovement.objects.count(), TubePlanReceipt.objects.count(),
            TubePlanReceiptLine.objects.count(), TubeOutsourcingOrder.objects.count(), AuditLog.objects.count())

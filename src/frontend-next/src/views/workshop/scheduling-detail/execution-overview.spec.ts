import { flushPromises, mount } from '@vue/test-utils';
import ElementPlus from 'element-plus';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import {
  formatScheduleMoney,
  formatScheduleQuantity,
  formatScheduleUnitPrice,
  groupScheduleOutsourcingOrders
} from '@/utils/scheduleExecution';
import type { ScheduleProductExecution } from '@/types/scheduleExecution';
import ExecutionOverview from './modules/execution-overview.vue';

const navigation = vi.hoisted(() => ({ push: vi.fn() }));
const access = vi.hoisted(() => ({ followed: false }));
vi.mock('vue-router', () => ({ useRouter: () => navigation }));
vi.mock('@/stores/auth', () => ({
  useAuthStore: () => ({
    user: {
      is_superuser: !access.followed,
      effective_access: {
        actions: {
          'material_issues.view_materialissue': { scopes: ['FOLLOWED'], sources: [{ type: 'ROLE', scope: 'FOLLOWED' }] }
        },
        legacy_sources: []
      }
    },
    canReadAccessDirectory: false,
    hasPermission: () => true
  })
}));
const wrappers: ReturnType<typeof mount>[] = [];
function fixture(): ScheduleProductExecution {
  return {
    schedule_product_id: 'schedule-product-1',
    estimated_wage: '1000.00',
    reported_amount: '350.00',
    estimated_amount_status: 'READY',
    reported_amount_status: 'READY',
    internal_plans: [
      {
        category: 'METAL',
        craft_id: 'craft-1',
        craft_name: '管材加工',
        workshop_id: 'workshop-1',
        workshop_name: '金工车间',
        plan_date: '2026-10-27',
        milestone: '金工回货日期',
        planned_quantity: '1000',
        unit_name: '套',
        estimated_wage: '1000.00',
        reported_amount: '350.00',
        estimated_amount_status: 'READY',
        reported_amount_status: 'READY',
        progress_percent: 80,
        plan_status: 'IN_PROGRESS',
        plan_status_display: '进行中',
        wage_status: 'APPROVED',
        reason: '',
        scheme_id: 'scheme-1',
        can_view_wage: true,
        can_view_reports: true
      }
    ],
    outsourcing: {
      allowed: true,
      planned_amount: '2.00',
      records: [
        {
          id: 'allocation-1',
          order_id: 'order-1',
          order_kind: 'TUBE',
          order_number: 'WF-001',
          craft_name: '喷塑',
          part_name: '椅架腿管',
          factory_name: '加工厂',
          planned_quantity: '20000',
          quantity_unit: '支',
          dispatched_quantity: '15000',
          dispatched_unit: '支',
          received_quantity: null,
          received_unit: '支',
          shortage_quantity: null,
          unit_price: '0.0001',
          price_unit: '元/支',
          planned_amount: '2.00',
          expected_return_date: '2026-10-27',
          status: 'PROCESSING',
          status_display: '加工中',
          detail_access: 'TUBE',
          reason: ''
        }
      ]
    },
    material_issues: {
      allowed: true,
      records: [
        {
          id: 'issue-1',
          issue_number: 'LL-001',
          workshop_name: '金工车间',
          recipient_name: '员工',
          line_count: 3,
          issue_at: '2026-10-20',
          issued_at: '2026-10-20T01:20:00Z',
          status: 'ISSUED',
          status_display: '已出库'
        }
      ]
    }
  };
}
async function createView(
  summary: ScheduleProductExecution | null = fixture(),
  extraProps: Record<string, unknown> = {}
) {
  const wrapper = mount(ExecutionOverview, {
    props: {
      scheduleId: 'schedule-1',
      productionTaskId: 'task-1',
      productLineId: 'product-line-1',
      summary,
      loading: false,
      failed: false,
      active: true,
      ...extraProps
    },
    global: { plugins: [ElementPlus], stubs: { WageSchemeDetailDialog: true } }
  });
  wrappers.push(wrapper);
  await flushPromises();
  return wrapper;
}
const plans = (wrapper: ReturnType<typeof mount>) => wrapper.get('[data-testid="internal-plans"]');
const planRow = (wrapper: ReturnType<typeof mount>, index = 0) =>
  plans(wrapper).findAll('.el-table__body tbody tr')[index]!;
const orders = (wrapper: ReturnType<typeof mount>) => wrapper.get('[data-testid="outsourcing-orders"]');
const issues = (wrapper: ReturnType<typeof mount>) => wrapper.get('[data-testid="material-issues"]');
beforeEach(() => {
  vi.clearAllMocks();
  access.followed = false;
});
afterEach(() => {
  wrappers.splice(0).forEach(wrapper => wrapper.unmount());
});

describe('排产金额字符串展示', () => {
  it('保留大金额精度、两位小数及真实零，缺值不变成零', async () => {
    expect(formatScheduleMoney('9007199254740993.15')).toBe('¥9,007,199,254,740,993.15');
    expect(formatScheduleMoney('0')).toBe('¥0.00');
    expect(formatScheduleMoney('9.995')).toBe('¥10.00');
    expect(formatScheduleMoney(null)).toBe('—');
    expect(formatScheduleMoney('not-a-price')).toBe('—');
  });
  it('小单价保持四位有效精度，数量不进行跨单位相加', async () => {
    expect(formatScheduleUnitPrice('0.0001')).toBe('¥0.0001');
    expect(formatScheduleUnitPrice('0.8000')).toBe('¥0.8');
    expect(formatScheduleQuantity('9007199254740993.5000', '米')).toBe('9,007,199,254,740,993.5 米');
    expect(formatScheduleQuantity(null, '支')).toBe('—');
  });
});

describe('本产品外发单归并', () => {
  it('丝印回仓和直送车缝单列统计，同一行只算一次', async () => {
    const summary = fixture();
    const first = {
      ...summary.outsourcing.records[0]!,
      craft_name: '丝印',
      received_unit: '片',
      received_quantity: '30',
      transferred_quantity: '50'
    };
    summary.outsourcing.records = [
      first,
      { ...first },
      { ...first, id: 'piece-2', received_quantity: '0', transferred_quantity: '10' }
    ];
    const table = orders(await createView(summary));
    expect(table.findAll('th').map(header => header.text())).toContain('直送车缝');
    expect(table.get('[data-field="received_quantity"]').text()).toBe('30 片');
    expect(table.get('[data-field="transferred_quantity"]').text()).toBe('60 片');
  });
  it('一张单多条明细合并一行、工厂去重，部位不再成为表格列', async () => {
    const summary = fixture();
    const first = summary.outsourcing.records[0]!;
    summary.outsourcing.records.push({
      ...first,
      id: 'allocation-2',
      part_name: '扶手管',
      factory_name: '加工厂乙',
      planned_quantity: '10000',
      planned_amount: '1.00'
    });
    summary.outsourcing.records.push({
      ...first,
      id: 'allocation-3',
      planned_quantity: '5000',
      planned_amount: '0.50'
    });
    const originalRecords = structuredClone(summary.outsourcing.records);
    const wrapper = await createView(summary);
    const table = orders(wrapper);
    expect(table.findAll('tbody tr')).toHaveLength(1);
    // 工艺写在单号下方，计价单位写在单价下方；没有直送数据时不放直送车缝列
    expect(table.findAll('th').map(header => header.text())).toEqual([
      '外发单号',
      '加工厂',
      '计划加工量',
      '实发数量',
      '实收数量',
      '短少数量',
      '加工单价',
      '计划加工金额',
      '计划回货',
      '状态',
      '操作'
    ]);
    expect(wrapper.text()).toContain('本产品外发单');
    expect(wrapper.text()).toContain('共 1 张');
    const row = table.get('tbody tr');
    expect(row.findAll('td')[0]!.text()).toBe('WF-001喷塑');
    expect(row.findAll('td')[1]!.text()).toBe('加工厂、加工厂乙');
    expect(row.findAll('td')[6]!.text()).toBe('¥0.0001元/支');
    expect(row.get('[data-field="planned_quantity"]').text()).toBe('35,000 支');
    expect(row.get('[data-field="planned_amount"]').text()).toBe('¥3.50');
    expect(summary.outsourcing.records).toEqual(originalRecords);
    expect(summary.outsourcing.planned_amount).toBe('2.00');
    expect(wrapper.text()).toContain('不代表成品排产数');
  });
  it('不同订单各成一行，重复record.id仅计一次', async () => {
    const first = fixture().outsourcing.records[0]!;
    const rows = groupScheduleOutsourcingOrders([
      first,
      { ...first },
      { ...first, id: 'allocation-2', order_id: 'order-2' }
    ]);
    expect(rows.map(row => row.id)).toEqual(['TUBE:order-1', 'TUBE:order-2']);
    expect(rows[0]).toMatchObject({ record_count: 1, planned_quantity: '20000', planned_amount: '2.0000' });
  });
  it('四位金额先精确相加再展示两位，不逐行提前舍入', async () => {
    const first = fixture().outsourcing.records[0]!;
    const [row] = groupScheduleOutsourcingOrders([
      { ...first, planned_amount: '0.0049' },
      { ...first, id: 'allocation-2', planned_amount: '0.0049' }
    ]);
    expect(row!.planned_amount).toBe('0.0098');
    expect(formatScheduleMoney(row!.planned_amount)).toBe('¥0.01');
  });
  it('大金额和数量保持整数精度，真实零保持零', async () => {
    const first = fixture().outsourcing.records[0]!;
    const [large] = groupScheduleOutsourcingOrders([
      { ...first, planned_amount: '9007199254740993.0001', planned_quantity: '9007199254740993' },
      { ...first, id: 'allocation-2', planned_amount: '0.0002', planned_quantity: '1' }
    ]);
    expect(large!.planned_amount).toBe('9007199254740993.0003');
    expect(large!.planned_quantity).toBe('9007199254740994');
    const [zero] = groupScheduleOutsourcingOrders([
      { ...first, planned_quantity: '0', planned_amount: '0', unit_price: '0' }
    ]);
    expect(zero).toMatchObject({
      planned_quantity: '0',
      planned_amount: '0.0000',
      unit_price: '0',
      unit_price_status: 'READY'
    });
    expect(formatScheduleMoney(zero!.planned_amount)).toBe('¥0.00');
  });
  it('任一金额或数量缺失不汇总局部数，不从实发实收新算短少', async () => {
    const first = fixture().outsourcing.records[0]!;
    const [row] = groupScheduleOutsourcingOrders([
      { ...first, received_quantity: '1000' },
      {
        ...first,
        id: 'allocation-2',
        planned_amount: null,
        planned_quantity: null,
        dispatched_quantity: null,
        received_quantity: '500'
      }
    ]);
    expect(row).toMatchObject({
      planned_amount: null,
      planned_quantity: null,
      dispatched_quantity: null,
      received_quantity: '1500',
      shortage_quantity: null
    });
    expect(row!.planned_amount_note).toContain('不完整合计');
    expect(row!.quantity_notes.planned_quantity).toContain('不可用');
  });
  it('不同单位和后端已标多种单位都保持未知，不混加或漏掉', async () => {
    const first = fixture().outsourcing.records[0]!;
    const summary = fixture();
    summary.outsourcing.records = [
      first,
      { ...first, id: 'allocation-2', quantity_unit: '米', dispatched_unit: '多种单位', dispatched_quantity: null }
    ];
    const [row] = groupScheduleOutsourcingOrders(summary.outsourcing.records);
    expect(row).toMatchObject({
      planned_quantity: null,
      quantity_unit: '多种单位',
      dispatched_quantity: null,
      dispatched_unit: '多种单位'
    });
    const wrapper = await createView(summary);
    const cells = orders(wrapper).get('tbody tr');
    expect(cells.get('[data-field="planned_quantity"]').text()).toBe('多种单位');
    expect(cells.get('[data-field="dispatched_quantity"]').text()).toBe('多种单位');
  });
  it('等值不同精度单价合并为一个价格，不同有效价格显示多种单价', async () => {
    const first = fixture().outsourcing.records[0]!;
    const [samePrice] = groupScheduleOutsourcingOrders([
      { ...first, unit_price: '0.8' },
      { ...first, id: 'allocation-2', unit_price: '0.8000' }
    ]);
    expect(samePrice).toMatchObject({ unit_price: '0.8', unit_price_status: 'READY', price_unit: '元/支' });
    const summary = fixture();
    summary.outsourcing.records.push({ ...first, id: 'allocation-2', unit_price: '1.6' });
    const wrapper = await createView(summary);
    expect(wrapper.get('[data-field="unit_price"]').text()).toBe('多种单价');
    expect(wrapper.get('[data-field="unit_price"]').attributes('title')).toContain('不取平均');
  });
  it('计价单位不同也是多种单价；存在缺价优先显示未知', async () => {
    const first = fixture().outsourcing.records[0]!;
    const [differentUnit] = groupScheduleOutsourcingOrders([
      first,
      { ...first, id: 'allocation-2', price_unit: '元/米' }
    ]);
    expect(differentUnit).toMatchObject({ unit_price: null, unit_price_status: 'MULTIPLE', price_unit: '多种单位' });
    const summary = fixture();
    summary.outsourcing.records.push({ ...first, id: 'allocation-2', unit_price: null });
    summary.outsourcing.records.push({ ...first, id: 'allocation-3', unit_price: '2.0' });
    const wrapper = await createView(summary);
    expect(wrapper.get('[data-field="unit_price"]').text()).toBe('—');
    expect(wrapper.get('[data-field="unit_price"]').attributes('title')).toContain('缺少加工单价');
    expect(orders(wrapper).text()).toContain('按明细计价');
    expect(orders(wrapper).text()).not.toContain('多种单价');
  });
});

describe('排产产品关联信息', () => {
  it('跟单保留逐条关联详情，隐藏独立领料列表入口', async () => {
    access.followed = true;
    const wrapper = await createView();
    expect(wrapper.find('[data-all-issues]').exists()).toBe(false);
    await wrapper.get('[aria-label="查看领料单LL-001"]').trigger('click');
    expect(navigation.push).toHaveBeenLastCalledWith({ name: 'material-issue-detail', params: { issueId: 'issue-1' } });
    await orders(wrapper).get('tbody button').trigger('click');
    expect(navigation.push).toHaveBeenLastCalledWith('/workshop/outsourcing/tube/order-1');
  });
  it('每真实工艺独立显示，报工金额不按报工进度重算', async () => {
    const summary = fixture();
    summary.internal_plans.push({
      ...summary.internal_plans[0]!,
      craft_id: 'craft-2',
      craft_name: '布面打孔',
      workshop_id: 'workshop-2',
      scheme_id: 'scheme-2'
    });
    const wrapper = await createView(summary);
    expect(plans(wrapper).findAll('.el-table__body tbody tr')).toHaveLength(2);
    expect(planRow(wrapper).text()).toContain('80%');
    expect(planRow(wrapper).text()).toContain('¥350.00');
    expect(planRow(wrapper).text()).not.toContain('¥800.00');
    expect(planRow(wrapper).findAll('td')[3]!.text()).toBe('金工回货');
    expect(planRow(wrapper).findAll('td')[3]!.get('span').attributes('title')).toBe('金工回货日期');
    expect(orders(wrapper).text()).toContain('¥0.0001');
    expect(issues(wrapper).text()).toContain('2026-10-20 09:20');
  });
  it('计划与报工入口传递当前行真实范围', async () => {
    const wrapper = await createView();
    const links = planRow(wrapper).findAll('button');
    await links[0]!.trigger('click');
    expect(navigation.push).toHaveBeenLastCalledWith({
      path: '/workshop/plans/metalworking',
      query: { schedule_id: 'schedule-1', schedule_product_id: 'schedule-product-1' }
    });
    await links[2]!.trigger('click');
    expect(navigation.push).toHaveBeenLastCalledWith({
      name: 'work-report-days',
      query: { schedule_product_id: 'schedule-product-1', workshop_id: 'workshop-1', craft_id: 'craft-1' }
    });
    await wrapper.get('[data-all-issues]').trigger('click');
    expect(navigation.push).toHaveBeenLastCalledWith({
      name: 'material-issues',
      query: { production_task_id: 'task-1', product_line_id: 'product-line-1' }
    });
  });
  it('工价入口打开当前行方案，不创建新工价', async () => {
    const wrapper = await createView();
    await planRow(wrapper).findAll('button')[1]!.trigger('click');
    await flushPromises();
    expect(wrapper.get('wage-scheme-detail-dialog-stub').attributes('schemeid')).toBe('scheme-1');
    expect(wrapper.get('wage-scheme-detail-dialog-stub').attributes('modelvalue')).toBe('true');
    expect(navigation.push).not.toHaveBeenCalled();
  });
  it('外发单进入管材外发详情路由', async () => {
    const wrapper = await createView(fixture());
    await orders(wrapper).get('tbody button').trigger('click');
    expect(navigation.push).toHaveBeenLastCalledWith('/workshop/outsourcing/tube/order-1');
  });
  it('无权限区别于暂无记录，并禁用工价及报工入口', async () => {
    const summary = fixture();
    summary.outsourcing = { allowed: false, records: [], planned_amount: null };
    summary.material_issues = { allowed: false, records: [] };
    summary.internal_plans[0]!.can_view_reports = false;
    summary.internal_plans[0]!.can_view_wage = false;
    const wrapper = await createView(summary);
    expect(wrapper.text()).toContain('没有查看本产品外发记录的权限');
    expect(wrapper.text()).toContain('没有查看本产品领料记录的权限');
    expect(wrapper.text()).not.toContain('暂无关联外发记录');
    expect(wrapper.find('[data-all-issues]').exists()).toBe(false);
    expect(planRow(wrapper).findAll('button')[1]!.attributes('disabled')).toBeDefined();
    expect(planRow(wrapper).findAll('button')[2]!.attributes('disabled')).toBeDefined();
  });
  it('数量基数不匹配保持预计金额未知，真实报工零保持零', async () => {
    const summary = fixture();
    summary.estimated_wage = null;
    summary.estimated_amount_status = 'QUANTITY_BASIS_MISMATCH';
    summary.internal_plans[0]!.estimated_wage = null;
    summary.internal_plans[0]!.estimated_amount_status = 'QUANTITY_BASIS_MISMATCH';
    summary.internal_plans[0]!.reported_amount = '0.00';
    const wrapper = await createView(summary);
    expect(plans(wrapper).get('[data-notes]').text()).toContain('排产数量与工价计价基数不同');
    expect(planRow(wrapper).get('[data-field="estimated_wage"]').text()).toBe('—');
    expect(planRow(wrapper).get('[data-field="reported_amount"]').text()).toBe('¥0.00');
  });
  it('加载及失败不显示假空数据，作废排产不提供无效计划跳转', async () => {
    expect((await createView(null, { loading: true })).text()).toContain('正在加载');
    expect((await createView(null, { failed: true })).text()).toContain('重试关联信息');
    expect((await createView(null, { failed: true })).text()).not.toContain('暂无关联');
    const wrapper = await createView(fixture(), { active: false });
    expect(planRow(wrapper).findAll('button')[0]!.attributes('disabled')).toBeDefined();
  });
  it('入库出库记录入口按本产品带参数，成品出库另带任务和排产产品', async () => {
    const wrapper = await createView();
    const line = { product_line_id: 'product-line-1' };
    const targets = {
      成品入库: { name: 'finished-goods-inbound-records', query: line },
      成品出库: {
        name: 'finished-goods-outbounds',
        query: { ...line, production_task_id: 'task-1', schedule_product_id: 'schedule-product-1' }
      },
      半成品入库: { name: 'semi-receipt-records', query: line },
      半成品出库: { name: 'semi-outbound-records', query: line }
    };
    await Promise.all(
      Object.keys(targets).map(label =>
        plans(wrapper)
          .findAll('header button')
          .find(item => item.text() === label)!
          .trigger('click')
      )
    );
    expect(navigation.push.mock.calls.map(([target]) => target)).toEqual(Object.values(targets));
  });
});

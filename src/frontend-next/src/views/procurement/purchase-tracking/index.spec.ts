import { flushPromises, mount } from '@vue/test-utils';
import type { VueWrapper } from '@vue/test-utils';
import { createMemoryHistory, createRouter } from 'vue-router';
import type { Router } from 'vue-router';
import ElementPlus, { ElSelect } from 'element-plus';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import * as api from '@/api/purchaseTracking';
import { button } from '@/test/list-page';
import type { PurchaseTrackingArrival, PurchaseTrackingCoverage, PurchaseTrackingRow } from '@/types/purchaseTracking';
import PurchaseTrackingPolicyDialog from '../PurchaseTrackingPolicyDialog.vue';
import PurchaseTracking from './index.vue';

const auth = vi.hoisted(() => ({
  permissions: ['procurement.view_purchaseorder'],
  access: undefined as unknown
}));
vi.mock('@/stores/auth', () => ({
  useAuthStore: () => ({
    user: { is_superuser: false, effective_access: auth.access },
    hasPermission: (permission: string) => auth.permissions.includes(permission),
    managementCan: (permission: string) => auth.permissions.includes(permission)
  })
}));
vi.mock('@/api/purchaseTracking', () => ({
  fetchPurchaseTrackingArrivals: vi.fn(),
  fetchPurchaseTrackingCoverage: vi.fn(),
  fetchPurchaseTrackingFilterOptions: vi.fn(),
  fetchPurchaseTrackingPolicy: vi.fn(),
  updatePurchaseTrackingPolicy: vi.fn()
}));

const common = (): PurchaseTrackingRow => ({
  row_key: 'arrival:line-1',
  production_task_id: 'task-1',
  task_number: 'SC-1',
  product_line_id: 'product-1',
  product_name: '测试产品',
  material_name: '管材',
  specification: '20×20',
  unit: '米',
  purchase_group_id: 'group-1',
  source_bom_line_id: 'bom-line-1',
  source_reliable: true,
  verification_notes: [],
  is_history: false,
  risks: [{ code: 'OVERDUE', label: '逾期2天', level: 'danger', rank: 30 }],
  actions: [{ kind: 'view_order', label: '查看到货', path: '/purchase-orders/order-1/details' }],
  action_blocked_reason: '',
  evaluated_at: '2026-11-05T01:00:00Z'
});
const arrival = (overrides: Partial<PurchaseTrackingArrival> = {}): PurchaseTrackingArrival => ({
  ...common(),
  material_selection_snapshot: {},
  material_attributes_snapshot: {},
  part_name: '',
  material: '',
  raw_material: '',
  purchase_order_id: 'order-1',
  purchase_order_line_id: 'line-1',
  purchase_order_no: 'CG-1',
  batch_number: 1,
  publication_status: '已确认 · 未发布',
  supplier_name: '测试供应商',
  ordered_quantity: '600.0000',
  received_quantity: '360.0000',
  accepted_quantity: '280.0000',
  pending_quality_quantity: '80.0000',
  unreceived_quantity: '240.0000',
  return_quantity: '0.0000',
  return_pending: false,
  delivery_date: '2026-11-03',
  days_remaining: -2,
  ordered_root_count: null,
  received_root_count: null,
  unreceived_root_count: null,
  root_count_note: '',
  ...overrides
});
const coverage = (overrides: Partial<PurchaseTrackingCoverage> = {}): PurchaseTrackingCoverage => ({
  ...common(),
  bom_created_at: null,
  bom_confirmed_at: null,
  bom_purchase_due_at: null,
  latest_purchase_date: null,
  purchase_days_remaining: null,
  material_category_key: null,
  order_delivery_date: null,
  material_attributes_snapshot: {},
  material_selection_snapshot: {},
  part_name: '',
  material: '',
  raw_material: '',
  row_key: 'coverage:product-1:bom-line-1',
  required_quantity: '2000.0000',
  purchased_quantity: '0.0000',
  remaining_quantity: '2000.0000',
  scheduled: true,
  material_inbound_date: '2026-11-06',
  group_status: '需求未建',
  purchase_group_id: null,
  required_root_count: null,
  purchased_root_count: null,
  remaining_root_count: null,
  root_count_note: '',
  risks: [{ code: 'SCHEDULED_UNPURCHASED', label: '已排产未采购', level: 'danger', rank: 30 }],
  actions: [],
  action_blocked_reason: '当前账号仅有查看权限。',
  ...overrides
});
const page = <T>(rows: T[], total = rows.length, current = 1) => ({
  data: rows,
  meta: { page: current, page_size: 20, total, total_pages: Math.ceil(total / 20) }
});

const { fetchPurchaseTrackingArrivals: fetchArrivals, fetchPurchaseTrackingCoverage: fetchCoverage } = vi.mocked(api);
const fetchOptions = vi.mocked(api.fetchPurchaseTrackingFilterOptions);

let wrapper: VueWrapper;
let router: Router;

async function open(path = '/purchase-tracking') {
  const blank = { render: () => null };
  router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/purchase-tracking', name: 'purchase-tracking', component: blank },
      { path: '/purchase-alerts', name: 'purchase-alerts', component: blank },
      { path: '/purchase-orders/:id/details', name: 'purchase-order-detail', component: blank },
      { path: '/purchase-orders/tasks/:taskId', name: 'purchase-task-order', component: blank },
      { path: '/purchase-groups/:id', name: 'purchase-group-detail', component: blank },
      { path: '/purchase-groups/:id/batches/new', name: 'purchase-batch-create', component: blank },
      { path: '/packaging-purchases/:id', name: 'packaging-purchase-detail', component: blank },
      { path: '/purchase-return-records', name: 'purchase-return-records', component: blank },
      { path: '/:pathMatch(.*)*', name: 'not-found', component: blank }
    ]
  });
  await router.push(path);
  wrapper = mount(PurchaseTracking, { attachTo: document.body, global: { plugins: [router, ElementPlus] } });
  await flushPromises();
}

const headers = () => wrapper.findAll('thead th').map(cell => cell.text());
/** 材料行，不含任务单行 */
const bodyRows = () => wrapper.findAll('.el-table__body tbody tr:not(.is-task)');
const taskRows = () => wrapper.findAll('.el-table__body tbody tr.is-task');
/** 从上到下每一行第一格的字，任务单行前面带 # */
const outline = () =>
  wrapper
    .findAll('.el-table__body tbody tr')
    .map(row => `${row.classes('is-task') ? '#' : ''}${row.findAll('td')[0].text()}`);
const firstCells = () => bodyRows().map(row => row.findAll('td')[0]);
const cellUnder = (label: string, row = 0) => bodyRows()[row].findAll('td')[headers().indexOf(label)];
const tooltip = () =>
  wrapper.findAllComponents({ name: 'ElTooltip' }).find(item => item.props('virtualTriggering') === true)!;
const popper = () => document.body.querySelector('.material-attributes-popper')?.textContent;

beforeEach(() => {
  vi.clearAllMocks();
  auth.permissions = ['procurement.view_purchaseorder'];
  auth.access = undefined;
  fetchArrivals.mockResolvedValue(page([arrival()]));
  fetchCoverage.mockResolvedValue(page([coverage()]));
  fetchOptions.mockResolvedValue({
    production_tasks: [{ id: 'task-1', task_number: 'SC-1', order_number: 'XS-1' }]
  });
});
afterEach(() => wrapper.unmount());

describe('采购跟踪', () => {
  it('任务单占一整行，材料挂在下面，每格只放一样内容', async () => {
    await open();
    expect(wrapper.get('h1').text()).toBe('采购跟踪');
    expect(outline()).toEqual(['#SC-1测试产品', '管材']);
    expect(taskRows()[0].findAll('td')).toHaveLength(1);
    expect(taskRows()[0].get('td').attributes('colspan')).toBe(String(headers().length));
    expect(headers()).toEqual([
      '生产订单 / 材料',
      '规格',
      '供应商',
      '采购数量',
      '实际收货',
      '合格数量',
      '待检数量',
      '退货数量',
      '未到数量',
      '采购单价',
      '采购金额',
      '采购交期',
      '状态',
      '操作'
    ]);
    expect(cellUnder('规格').text()).toBe('20×20');
    expect(cellUnder('供应商').text()).toBe('测试供应商');
    expect(cellUnder('采购数量').text()).toBe('600 米');
    expect(cellUnder('实际收货').text()).toBe('360 米');
    expect(cellUnder('合格数量').text()).toBe('280 米');
    expect(cellUnder('待检数量').text()).toBe('80 米');
    expect(cellUnder('退货数量').text()).toBe('0');
    expect(cellUnder('未到数量').text()).toBe('240 米');
    expect(cellUnder('采购交期').text()).toBe('2026-11-03');
    expect(cellUnder('状态').text()).toBe('逾期2天');
    expect(wrapper.get('tbody').text()).not.toMatch(/CG-1|第|批/);
    expect(fetchCoverage).not.toHaveBeenCalled();
  });

  it('同一张任务单跨几张采购单的料归到一起，任务单号只写一次', async () => {
    fetchArrivals.mockResolvedValue(
      page([
        arrival(),
        arrival({ row_key: 'line-2', material_name: '铆钉' }),
        arrival({ row_key: 'line-4', production_task_id: 'task-2', task_number: 'SC-2', material_name: '布料' }),
        arrival({ row_key: 'line-3', purchase_order_no: 'CG-2', supplier_name: '供应商二', material_name: '织带' })
      ])
    );
    await open();
    expect(outline()).toEqual(['#SC-1测试产品', '管材', '铆钉', '织带', '#SC-2测试产品', '布料']);
    expect(wrapper.findAll('.branch').map(line => line.classes('is-last'))).toEqual([false, false, true, true]);
    expect(cellUnder('供应商', 2).text()).toBe('供应商二');
  });

  it.each([
    { label: '不同产品ID', first: {}, second: { product_line_id: 'product-2' } },
    { label: '产品名称不同', first: {}, second: { product_name: '另一产品' } },
    { label: '缺少产品ID', first: { product_line_id: null }, second: { product_line_id: null } }
  ])('同订单$label时各自归属，不混在一起', async ({ first, second }) => {
    fetchArrivals.mockResolvedValue(page([arrival(first), arrival({ row_key: 'arrival:line-2', ...second })]));
    await open();
    expect(outline()).toEqual(['#SC-1测试产品', '管材', `#SC-1${second.product_name || '测试产品'}`, '管材']);
  });

  it('按整单计价的包材单价写“整单”，金额是总价', async () => {
    const pricing = { key: 'order-1:a', quantity: '1', unit_price: '180', amount: '180', whole_order: true };
    fetchArrivals.mockResolvedValue(
      page([arrival({ row_key: 'p1', unit_price: null, amount: '180.0000', set_pricing: pricing })])
    );
    await open();
    expect(cellUnder('采购单价', 0).text()).toBe('整单');
    expect(cellUnder('采购金额', 0).text()).toBe('180.00');
  });

  it('一套的料用右括号括在一起，单价、金额、交期合成一格', async () => {
    const pricing = { key: 'order-1:a', quantity: '1000', unit_price: '15.8000', amount: '15800.0000' };
    fetchArrivals.mockResolvedValue(
      page([
        arrival({ row_key: 'p0', unit_price: '2.0000', amount: '100.0000' }),
        arrival({ row_key: 'p1', unit_price: null, amount: '0.0000', set_pricing: pricing }),
        arrival({ row_key: 'p2', unit_price: null, amount: '15800.0000', set_pricing: pricing }),
        arrival({ row_key: 'p3', unit_price: null, amount: '0.0000', set_pricing: { ...pricing, key: 'order-1:b' } })
      ])
    );
    await open();
    for (const label of ['采购单价', '采购金额', '采购交期']) {
      expect(cellUnder(label, 1).attributes('rowspan')).toBe('2');
    }
    expect(cellUnder('采购单价', 1).text()).toMatch(/^15\.80? 元\/套\s*× 1,000 套$/);
    expect(cellUnder('采购金额', 1).text()).toBe('15,800.00');
    expect(cellUnder('采购单价', 1).find('.right-brace').exists()).toBe(true);
    // 被合并的三格不再出现，状态和操作仍是一行一个
    expect(bodyRows()[2].findAll('td')).toHaveLength(headers().length - 3);
    expect(wrapper.findAll('[data-testid="tracking-status"]')).toHaveLength(4);
    // 一套里只剩一样没到时不画括号，仍写明是整套的价
    expect(cellUnder('采购单价', 3).find('.right-brace').exists()).toBe(false);
    expect(cellUnder('采购单价', 3).text()).toContain('元/套');
  });

  it.each([
    { code: 'NEAR_DUE', label: '5天后到期', level: 'warning', days: 5, tone: 'waiting', urgent: false },
    { code: 'NEAR_DUE', label: '2天后到期', level: 'warning', days: 2, tone: 'waiting', urgent: false },
    { code: 'NEAR_DUE', label: '1天后到期', level: 'warning', days: 1, tone: 'waiting', urgent: true },
    { code: 'DUE_TODAY', label: '今天到期', level: 'warning', days: 0, tone: 'danger', urgent: true },
    { code: 'OVERDUE', label: '逾期2天', level: 'danger', days: -2, tone: 'danger', urgent: true },
    { code: 'DELIVERY_UNKNOWN', label: '交期待核对', level: 'warning', days: null, tone: 'waiting', urgent: false },
    { code: 'OUTSIDE_WINDOW', label: '未到提醒时间', level: 'info', days: 6, tone: 'neutral', urgent: false },
    { code: 'ENDED', label: '已结束', level: 'info', days: -2, tone: 'neutral', urgent: false }
  ] as const)('交期状态 $label 按紧急程度着色并加重', async item => {
    fetchArrivals.mockResolvedValue(
      page([
        arrival({
          days_remaining: item.days,
          risks: [{ code: item.code, label: item.label, level: item.level, rank: 20 }]
        })
      ])
    );
    await open();
    const tag = wrapper.get('[data-testid="tracking-status"]');
    expect(tag.text()).toBe(item.label);
    expect(tag.classes()).toContain(`is-${item.tone}`);
    expect(tag.classes('is-urgent')).toBe(item.urgent);
  });

  it('混合风险优先显示交期倒计时，保留退货和核对内容', async () => {
    fetchArrivals.mockResolvedValue(
      page([
        arrival({
          days_remaining: 1,
          return_pending: true,
          verification_notes: ['收货记录待核对'],
          risks: [
            { code: 'RETURN_PENDING', label: '退货待处理', level: 'warning', rank: 75 },
            { code: 'NEAR_DUE', label: '1 天后到期', level: 'warning', rank: 60 }
          ]
        })
      ])
    );
    await open();
    const tag = wrapper.get('[data-testid="tracking-status"]');
    expect(tag.text()).toBe('1 天后到期、退货待处理、收货记录待核对');
    expect(tag.attributes('title')).toBe(tag.text());
    expect(tag.classes()).toContain('is-urgent');
  });

  it('显示采购单价与采购金额，缺省时显示破折号', async () => {
    fetchArrivals.mockResolvedValue(
      page([
        arrival({ row_key: 'p1', unit_price: '12.5000', amount: '1250.0000' }),
        arrival({ row_key: 'p2', product_line_id: 'product-2', unit_price: null, amount: null })
      ])
    );
    await open();
    expect(cellUnder('采购金额').text()).toBe('1,250.00');
    expect(cellUnder('采购单价').text()).toContain('12.5');
    expect(cellUnder('采购金额', 1).text()).toBe('—');
    expect(cellUnder('采购单价', 1).text()).toBe('—');
  });

  it('只允许跳转到真实本地动作', async () => {
    fetchArrivals.mockResolvedValue(
      page([
        arrival({
          actions: [
            { kind: 'view_order', label: '外链', path: '//evil.test/path' },
            { kind: 'view_order', label: '转义外链', path: '/%5Cevil.test' },
            { kind: 'view_order', label: '未知页', path: '/not-a-real-page' },
            { kind: 'view_order', label: '查看到货', path: '/purchase-orders/order-1/details' }
          ]
        })
      ])
    );
    await open();
    expect(cellUnder('操作').text()).toBe('去采购');
    await button(wrapper, '去采购').trigger('click');
    await flushPromises();
    expect(router.currentRoute.value.fullPath).toBe('/purchase-orders/tasks/task-1');
  });

  it('包材去自己的采购页；有退货时另给查看退货', async () => {
    fetchArrivals.mockResolvedValue(
      page([
        arrival({
          purchase_scope: 'PACKAGING',
          actions: [
            { kind: 'view_order', label: '查看到货', path: '/purchase-orders/order-1/details' },
            { kind: 'view_return', label: '查看退货', path: '/purchase-return-records?purchase_order_id=order-1' }
          ]
        })
      ])
    );
    await open();
    expect(cellUnder('操作').text()).toBe('去采购查看退货');
    await button(wrapper, '去采购').trigger('click');
    await flushPromises();
    expect(router.currentRoute.value.fullPath).toBe('/packaging-purchases/group-1');
  });
});

describe('采购提醒', () => {
  it('是独立页面，只读取未采购量，并说明操作受限原因', async () => {
    await open('/purchase-alerts');
    expect(wrapper.get('h1').text()).toBe('采购提醒');
    expect(cellUnder('待采购').text()).toBe('2,000 米');
    expect(cellUnder('采购单').text()).toBe('需求未建');
    expect(cellUnder('操作').get('span').attributes('title')).toBe('当前账号仅有查看权限。');
    expect(cellUnder('操作').text()).toBe('受限');
    expect(fetchArrivals).not.toHaveBeenCalled();
  });

  it('旧的 coverage 深链接仍显示采购提醒内容', async () => {
    await open('/purchase-tracking?tab=coverage&production_task_id=task-1');
    expect(wrapper.get('h1').text()).toBe('采购提醒');
    expect(fetchCoverage).toHaveBeenCalledWith(
      expect.objectContaining({ production_task_id: 'task-1' }),
      expect.any(AbortSignal)
    );
  });

  it('显示最晚采购日，保留后端紧急顺序，风险筛选提交到接口', async () => {
    fetchCoverage.mockResolvedValue(
      page([
        coverage({
          task_number: '紧急订单',
          latest_purchase_date: '2026-11-04',
          risks: [{ code: 'PURCHASE_OVERDUE', label: '采购已逾期2天', level: 'danger', rank: 110 }]
        }),
        coverage({
          row_key: 'coverage:task-2:line-2',
          production_task_id: 'task-2',
          task_number: '稍后订单',
          latest_purchase_date: '2026-11-10'
        })
      ])
    );
    await open('/purchase-alerts');
    expect(cellUnder('最晚采购日').text()).toBe('2026-11-04');
    expect(taskRows()[0].text()).toContain('紧急订单');
    wrapper.findAllComponents(ElSelect)[1].vm.$emit('update:modelValue', 'BOM_PURCHASE_TIMEOUT');
    await flushPromises();
    expect(fetchCoverage).toHaveBeenLastCalledWith(
      expect.objectContaining({ risk: 'BOM_PURCHASE_TIMEOUT' }),
      expect.any(AbortSignal)
    );
  });

  it.each([
    { code: 'PURCHASE_UPCOMING', label: '还剩5天采购', level: 'info', days: 5, tone: 'waiting', urgent: false },
    { code: 'PURCHASE_UPCOMING', label: '还剩1天采购', level: 'info', days: 1, tone: 'waiting', urgent: true },
    { code: 'PURCHASE_DUE_TODAY', label: '今天最晚采购', level: 'danger', days: 0, tone: 'danger', urgent: true },
    { code: 'PURCHASE_OVERDUE', label: '已超最晚采购日2天', level: 'danger', days: -2, tone: 'danger', urgent: true },
    {
      code: 'SCHEDULE_DATE_UNKNOWN',
      label: '入库日待核对',
      level: 'warning',
      days: null,
      tone: 'waiting',
      urgent: true
    },
    {
      code: 'ORDER_DELIVERY_UNKNOWN',
      label: '交期待核对',
      level: 'warning',
      days: null,
      tone: 'waiting',
      urgent: true
    },
    {
      code: 'BOM_CONFIRMATION_UNKNOWN',
      label: 'BOM待核对',
      level: 'warning',
      days: null,
      tone: 'waiting',
      urgent: true
    },
    { code: 'PURCHASE_RULE_UNKNOWN', label: '规则待设置', level: 'warning', days: null, tone: 'waiting', urgent: true },
    {
      code: 'BOM_PURCHASE_TIMEOUT',
      label: 'BOM后已超期',
      level: 'warning',
      days: null,
      tone: 'waiting',
      urgent: false
    },
    { code: 'PENDING_PURCHASE', label: '普通待采购', level: 'info', days: null, tone: 'neutral', urgent: false },
    { code: 'ENDED', label: '已结束', level: 'info', days: -2, tone: 'neutral', urgent: false }
  ] as const)('提醒 $label 依据实际期限风险着色并加重', async item => {
    fetchCoverage.mockResolvedValue(
      page([
        coverage({
          purchase_days_remaining: item.days,
          risks: [{ code: item.code, label: item.label, level: item.level, rank: 40 }]
        })
      ])
    );
    await open('/purchase-alerts');
    const tag = wrapper.get('[data-testid="tracking-status"]');
    expect(tag.text()).toBe(item.label);
    expect(tag.classes()).toContain(`is-${item.tone}`);
    expect(tag.classes('is-urgent')).toBe(item.urgent);
  });

  it('采购倒计时优先于BOM超时文字，但保留完整原因', async () => {
    fetchCoverage.mockResolvedValue(
      page([
        coverage({
          purchase_days_remaining: 1,
          risks: [
            { code: 'BOM_PURCHASE_TIMEOUT', label: 'BOM确认后已超采购期限', level: 'warning', rank: 90 },
            { code: 'PURCHASE_UPCOMING', label: '还剩1天采购', level: 'info', rank: 40 }
          ]
        })
      ])
    );
    await open('/purchase-alerts');
    const tag = wrapper.get('[data-testid="tracking-status"]');
    expect(tag.text()).toBe('还剩1天采购、BOM确认后已超采购期限');
    expect(tag.attributes('title')).toBe(tag.text());
    expect(tag.classes()).toContain('is-urgent');
  });

  it('缺日期在对应列明显标注，缺失原因不会被未来采购日覆盖', async () => {
    fetchCoverage.mockResolvedValue(
      page([
        coverage({
          material_inbound_date: null,
          risks: [{ code: 'SCHEDULE_DATE_UNKNOWN', label: '排产入库日期待核对', level: 'warning', rank: 95 }]
        }),
        coverage({
          row_key: 'coverage:other:line-2',
          production_task_id: 'task-2',
          latest_purchase_date: '2026-11-07',
          purchase_days_remaining: 1,
          risks: [
            { code: 'BOM_CONFIRMATION_UNKNOWN', label: 'BOM确认时间待核对', level: 'warning', rank: 95 },
            { code: 'PURCHASE_UPCOMING', label: '还剩1天采购', level: 'info', rank: 40 }
          ]
        })
      ])
    );
    await open('/purchase-alerts');
    for (const id of ['order-date-missing', 'schedule-date-missing', 'purchase-date-missing']) {
      expect(wrapper.get(`[data-testid="${id}"]`).classes()).toEqual(
        expect.arrayContaining(['is-waiting', 'is-urgent'])
      );
    }
    expect(wrapper.findAll('[data-testid="tracking-status"]')[1].text()).toBe('BOM确认时间待核对、还剩1天采购');
  });

  it('未排产不误报缺排产日期，规则缺失保留待核对说明', async () => {
    fetchCoverage.mockResolvedValue(
      page([
        coverage({
          scheduled: false,
          order_delivery_date: '2026-11-20',
          material_inbound_date: null,
          risks: [{ code: 'PENDING_PURCHASE', label: '普通待采购', level: 'info', rank: 20 }]
        }),
        coverage({
          row_key: 'coverage:other:line-2',
          production_task_id: 'task-2',
          material_inbound_date: '2026-11-09',
          latest_purchase_date: null,
          risks: [{ code: 'PURCHASE_RULE_UNKNOWN', label: '采购提醒规则待设置', level: 'warning', rank: 95 }]
        })
      ])
    );
    await open('/purchase-alerts');
    expect(wrapper.find('[data-testid="schedule-date-missing"]').exists()).toBe(false);
    const unknown = wrapper.findAll('[data-testid="purchase-date-missing"]');
    expect(unknown).toHaveLength(1);
    expect(unknown[0].text()).toBe('待核对');
    expect(unknown[0].attributes('title')).toBe('采购提醒规则待设置');
    expect(cellUnder('排产材料入库日').text()).toBe('未排产');
  });

  it('材料挂在任务单下面，任务单行写订单交期', async () => {
    fetchCoverage.mockResolvedValue(
      page([
        coverage(),
        coverage({ row_key: 'coverage:product-1:line-2', material_name: '布料' }),
        coverage({
          row_key: 'coverage:other:line-3',
          production_task_id: 'task-2',
          task_number: 'SC-2',
          order_delivery_date: '2026-11-20'
        })
      ])
    );
    await open('/purchase-alerts');
    expect(taskRows()).toHaveLength(2);
    expect(firstCells().map(cell => cell.text())).toEqual(['管材', '布料', '管材']);
    expect(taskRows()[0].text()).toContain('缺订单交期');
    expect(taskRows()[1].text()).toContain('SC-2');
    expect(taskRows()[1].text()).toContain('订单交期：2026-11-20');
  });

  it('查看和下单都去同一张采购单，只留一个“去采购”', async () => {
    fetchCoverage.mockResolvedValue(
      page([
        coverage({
          actions: [
            { kind: 'view_group', label: '查看采购单', path: '/purchase-groups/group-1' },
            { kind: 'create_batch', label: '去下单', path: '/purchase-groups/group-1/batches/new' }
          ]
        })
      ])
    );
    await open('/purchase-alerts');
    expect(cellUnder('操作').text()).toBe('去采购');
  });

  it('几份BOM时间不同时写最早的，悬停给出每份的确认时间和提醒起点', async () => {
    fetchCoverage.mockResolvedValue(
      page([
        coverage({ bom_created_at: '2026-11-01T09:20:30+08:00', bom_confirmed_at: '2026-11-03T08:00:00+08:00' }),
        coverage({ row_key: 'coverage:product-1:line-2', bom_created_at: '2026-11-02T10:30:40+08:00' })
      ])
    );
    await open('/purchase-alerts');
    expect(taskRows()).toHaveLength(1);
    expect(taskRows()[0].text()).toContain('BOM创建：2026-11-01 09:20');
    expect(taskRows()[0].html()).toContain('BOM确认：2026-11-03 08:00；采购提醒起点：');
    expect(taskRows()[0].html()).toContain('BOM创建：2026-11-02 10:30');
  });

  it('提醒设置只对有管理权限的采购提醒页显示，未打开不读取规则', async () => {
    await open('/purchase-alerts');
    expect(wrapper.find('[data-testid="open-tracking-policy"]').exists()).toBe(false);
    wrapper.unmount();
    auth.permissions.push('access_control.manage_notifications');
    await open();
    expect(wrapper.find('[data-testid="open-tracking-policy"]').exists()).toBe(false);
    await router.push('/purchase-alerts');
    await flushPromises();
    expect(wrapper.find('[data-testid="open-tracking-policy"]').exists()).toBe(true);
    expect(api.fetchPurchaseTrackingPolicy).not.toHaveBeenCalled();
  });

  it('设置成功后重新读取清单，离开提醒页后不保留打开状态', async () => {
    auth.permissions.push('access_control.manage_notifications');
    vi.mocked(api.fetchPurchaseTrackingPolicy).mockResolvedValue({
      bom_timeout_days: 2,
      category_lead_days: {},
      categories: [],
      etag: 'v1',
      can_manage: true
    });
    await open('/purchase-alerts');
    await wrapper.get('[data-testid="open-tracking-policy"]').trigger('click');
    await flushPromises();
    const dialog = wrapper.findComponent(PurchaseTrackingPolicyDialog);
    expect(dialog.props('modelValue')).toBe(true);
    dialog.vm.$emit('saved');
    await flushPromises();
    expect(fetchCoverage).toHaveBeenCalledTimes(2);
    await router.push('/purchase-tracking');
    await flushPromises();
    await router.push('/purchase-alerts');
    await flushPromises();
    expect(wrapper.findComponent(PurchaseTrackingPolicyDialog).props('modelValue')).toBe(false);
  });
});

describe('材料属性浮层', () => {
  const snapshot = (thickness: string) => ({
    fields: [
      { key: 'thickness', label: '厚度', value: thickness },
      { key: 'material', label: '材质', value: 'Q235' }
    ]
  });

  it.each([
    { path: '/purchase-tracking', name: '生产订单 / 材料', quantity: '实际收货' },
    { path: '/purchase-alerts', name: '规格', quantity: '待采购' }
  ])('$path 从材料和数量显示完整属性，任务单行不显示', async item => {
    fetchArrivals.mockResolvedValue(
      page([
        arrival({ material_attributes_snapshot: snapshot('1.5 mm') }),
        arrival({
          row_key: 'arrival:line-2',
          product_line_id: 'product-2',
          supplier_name: '供应商二',
          material_attributes_snapshot: snapshot('2.0 mm')
        })
      ])
    );
    fetchCoverage.mockResolvedValue(
      page([
        coverage({ material_attributes_snapshot: snapshot('1.5 mm') }),
        coverage({
          row_key: 'coverage:line-2',
          product_line_id: 'product-2',
          material_attributes_snapshot: snapshot('2.0 mm')
        })
      ])
    );
    await open(item.path);
    expect(tooltip().props('visible')).toBe(false);
    expect(wrapper.get('tbody').text()).not.toContain('1.5 mm');
    for (const label of [item.name, item.quantity]) {
      const cell = cellUnder(label);
      await cell.trigger('mouseenter');
      expect(tooltip().props('visible')).toBe(true);
      expect(tooltip().props('virtualRef')).toBe(cell.element);
      await vi.waitFor(() => expect(popper()).toContain('1.5 mm'));
      expect(popper()).toContain('Q235');
    }
    const next = cellUnder(item.name, 1);
    await next.trigger('mouseenter');
    await vi.waitFor(() => expect(popper()).toContain('2.0 mm'));
    expect(popper()).not.toContain('1.5 mm');
    // 只验证事件过滤，避免 jsdom 缺少布局测量而触发组件库的截断提示
    const heading = { id: 'task', materials: [common()] };
    wrapper
      .findComponent({ name: 'ElTable' })
      .vm.$emit('cell-mouse-enter', heading, {}, taskRows()[0].get('td').element);
    await flushPromises();
    expect(tooltip().props('visible')).toBe(false);
    await next.trigger('mouseenter');
    await next.trigger('mouseleave');
    expect(tooltip().props('visible')).toBe(false);
  });

  it('优先展示采购冻结属性', async () => {
    fetchArrivals.mockResolvedValue(
      page([
        arrival({
          material_selection_snapshot: {
            schema_version: 1,
            catalog_id: 'catalog-1',
            catalog_version: 'v1',
            category_key: 'TUBE',
            template_key: 'TUBE',
            name: '方管',
            scope: 'BASE',
            processing_state: 'RAW',
            processing_stage: '原材料',
            display_name: '方管',
            unit_id: 'unit-1',
            unit_name: '米',
            attributes: { thickness: '1.5 mm', material: '冻结Q235' }
          },
          material_attributes_snapshot: { fields: [{ key: 'material', label: '材质', value: '旧快照材质' }] },
          material: '不应覆盖冻结属性'
        })
      ])
    );
    await open();
    await cellUnder('规格').trigger('mouseenter');
    await vi.waitFor(() => expect(popper()).toContain('冻结Q235'));
    expect(popper()).toContain('1.5 mm');
    expect(popper()).not.toContain('不应覆盖冻结属性');
    expect(popper()).not.toContain('旧快照材质');
  });

  it.each(['/purchase-tracking', '/purchase-alerts'])('%s 可用键盘查看，滚动和刷新会关闭', async path => {
    await open(path);
    const trigger = wrapper.get('[data-testid="tracking-material"]');
    expect(trigger.attributes('tabindex')).toBe('0');
    await trigger.trigger('focus');
    expect(tooltip().props('visible')).toBe(true);
    expect(tooltip().props('virtualRef')).toBe(trigger.element);
    await trigger.trigger('keydown', { key: 'Escape' });
    expect(tooltip().props('visible')).toBe(false);
    await trigger.trigger('focus');
    await trigger.trigger('blur');
    expect(tooltip().props('visible')).toBe(false);
    await trigger.trigger('focus');
    await wrapper.get('.tracking-table').trigger('scroll');
    expect(tooltip().props('visible')).toBe(false);
    await trigger.trigger('focus');
    await wrapper.get('[data-testid="refresh-tracking"]').trigger('click');
    await flushPromises();
    expect(tooltip().props('visible')).toBe(false);
  });
});

describe('筛选、定位与权限', () => {
  it('筛选和分页都提交到接口，换筛选回到第一页', async () => {
    fetchArrivals.mockResolvedValue(page([arrival()], 41));
    await open('/purchase-tracking?page=2');
    expect(fetchArrivals).toHaveBeenLastCalledWith({ page: 2, page_size: 20 }, expect.any(AbortSignal));
    wrapper.findAllComponents(ElSelect)[1].vm.$emit('update:modelValue', 'RETURN_PENDING');
    await flushPromises();
    expect(fetchArrivals).toHaveBeenLastCalledWith(
      { page: 1, page_size: 20, risk: 'RETURN_PENDING' },
      expect.any(AbortSignal)
    );
    await button(wrapper, '重置').trigger('click');
    await flushPromises();
    expect(router.currentRoute.value.query).toEqual({});
  });

  it('选择已结束时自动带上历史记录', async () => {
    await open('/purchase-tracking?risk=ENDED');
    expect(fetchArrivals).toHaveBeenLastCalledWith(
      expect.objectContaining({ risk: 'ENDED', include_history: true }),
      expect.any(AbortSignal)
    );
  });

  it('深链接定位后标出记录，并可清除定位条件', async () => {
    await open('/purchase-tracking?production_task_id=task-1&row_key=arrival:line-1&page=3');
    expect(fetchArrivals).toHaveBeenLastCalledWith(
      expect.objectContaining({ row_key: 'arrival:line-1', production_task_id: 'task-1' }),
      expect.any(AbortSignal)
    );
    expect(bodyRows()[0].classes()).toContain('is-located');
    await wrapper.get('[data-testid="clear-tracking-location"]').trigger('click');
    await flushPromises();
    expect(router.currentRoute.value.query).toEqual({ production_task_id: 'task-1' });
  });

  it('快速切换页面时，迟到的旧请求不能覆盖新列表', async () => {
    let resolve!: (value: ReturnType<typeof page<PurchaseTrackingArrival>>) => void;
    fetchArrivals.mockReturnValueOnce(
      new Promise(done => {
        resolve = done;
      })
    );
    await open();
    await router.push('/purchase-alerts');
    await flushPromises();
    resolve(page([arrival({ material_name: '迟到的旧材料' })]));
    await flushPromises();
    expect(wrapper.get('tbody').text()).toContain('需求未建');
    expect(wrapper.get('tbody').text()).not.toContain('迟到的旧材料');
  });

  it('加载失败清空旧数据并允许重试', async () => {
    await open();
    fetchArrivals.mockRejectedValueOnce({
      isAxiosError: true,
      response: { status: 503, data: { error: { message: '服务暂不可用' } } }
    });
    await wrapper.get('[data-testid="refresh-tracking"]').trigger('click');
    await flushPromises();
    expect(wrapper.text()).toContain('服务暂不可用');
    expect(bodyRows()).toHaveLength(0);
    fetchArrivals.mockResolvedValueOnce(page([]));
    await button(wrapper, '重新加载').trigger('click');
    await flushPromises();
    expect(wrapper.text()).toContain('暂无没到齐的料');
  });

  it('筛选选项失败不阻塞列表，并提供重试', async () => {
    fetchOptions.mockRejectedValueOnce(new Error('offline'));
    await open();
    expect(wrapper.text()).toContain('生产订单筛选选项加载失败');
    expect(bodyRows()).toHaveLength(1);
    await button(wrapper, '重试选项').trigger('click');
    await flushPromises();
    expect(fetchOptions).toHaveBeenCalledTimes(2);
  });

  it('无采购查看权限不请求列表和筛选选项', async () => {
    auth.permissions = [];
    await open();
    expect(wrapper.text()).toContain('无权查看采购跟踪');
    expect(fetchArrivals).not.toHaveBeenCalled();
    expect(fetchOptions).not.toHaveBeenCalled();
  });

  it('只有包材权限时默认读包材范围，且不显示范围选择', async () => {
    auth.permissions = ['procurement.manage_packagingpurchase'];
    await open();
    expect(wrapper.get('h1').text()).toBe('包材采购跟踪');
    expect(fetchArrivals).toHaveBeenLastCalledWith(
      expect.objectContaining({ purchase_scope: 'PACKAGING' }),
      expect.any(AbortSignal)
    );
    expect(fetchOptions).toHaveBeenCalledWith(expect.any(AbortSignal), 'PACKAGING');
    expect(wrapper.find('[aria-label="采购范围"]').exists()).toBe(false);
  });

  it.each([
    { scope: 'MODULE', visible: true },
    { scope: 'OWN', visible: false }
  ])('PMC 岗位的 $scope 查看范围决定能否切换到包材', async item => {
    auth.access = {
      roles: [{ id: 'role-1', code: 'PMC' }],
      actions: { 'procurement.view_purchaseorder': { sources: [{ role_id: 'role-1', scope: item.scope }] } }
    };
    await open();
    expect(wrapper.find('[aria-label="采购范围"]').exists()).toBe(item.visible);
  });
});

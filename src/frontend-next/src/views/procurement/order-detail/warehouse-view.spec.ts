import { KeepAlive, defineComponent, h, ref } from 'vue';
import { flushPromises, mount } from '@vue/test-utils';
import type { VueWrapper } from '@vue/test-utils';
import ElementPlus from 'element-plus';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import * as groupApi from '@/api/purchaseGroups';
import * as api from '@/api/purchaseOrderReadDetail';
import ReceiptRecordMaterialTables from '@/components/inventory/ReceiptRecordMaterialTables.vue';
import PurchaseInboundHistory from '@/components/procurement/PurchaseInboundHistory.vue';
import { button } from '@/test/list-page';
import OrderDetail from './index.vue';

const state = vi.hoisted(() => ({
  permissions: [] as string[],
  push: vi.fn(),
  setTabTitle: vi.fn(),
  route: { params: { id: 'order-1' }, name: 'purchase-inbound-detail', query: {} as Record<string, string> }
}));
vi.mock('vue-router', () => ({ useRouter: () => ({ push: state.push }), useRoute: () => state.route }));
vi.mock('@/stores/auth', () => ({
  useAuthStore: () => ({
    identityReady: true,
    user: { id: 'user-1', is_superuser: false },
    hasPermission: (permission: string) => state.permissions.includes(permission),
    moduleCan: (permission: string) => state.permissions.includes(permission)
  })
}));
vi.mock('@/stores/pageTabs', () => ({
  usePageTabsStore: () => ({ accountId: 'user-1', setTabTitle: state.setTabTitle })
}));
vi.mock('@/api/purchaseOrderReadDetail', () => ({
  fetchPurchaseOrderReadDetail: vi.fn(),
  fetchInboundTaskDetail: vi.fn()
}));
vi.mock('@/api/purchaseGroups', () => ({ fetchVersionedPurchaseGroup: vi.fn() }));
const fetchOrder = vi.mocked(api.fetchPurchaseOrderReadDetail);
const fetchTask = vi.mocked(api.fetchInboundTaskDetail);

const line = {
  id: 'line-1',
  part_name: '上下脚管',
  raw_bar_length_m: '3.35',
  actual_bar_count: 808,
  source_unit_text: '米',
  actual_purchase_quantity: '2706.8000',
  unit_price: '2.5000',
  amount: '6767.0000',
  received_quantity: '2680.0000',
  accepted_quantity: '2646.5000',
  return_quantity: '33.5000',
  received_bar_count: 800,
  accepted_bar_count: 790,
  return_bar_count: 10
};
const inboundLine = {
  id: 'inbound-line-1',
  purchase_order_line_id: 'line-1',
  part_name_snapshot: '上下脚管',
  raw_bar_length_m: '3.35',
  source_unit_text_snapshot: '米',
  received_quantity: '2680.0000',
  accepted_quantity: '2646.5000',
  return_quantity: '33.5000',
  received_bar_count: 800,
  accepted_bar_count: 790,
  return_bar_count: 10
};
const inbound = { id: 'inbound-1', inbound_number: 'RK01', status: 'CONFIRMED', lines: [inboundLine] };
const returnLine = {
  id: 'return-line-1',
  raw_bar_length_m: '3.35',
  quantity: '33.5000',
  unit: '米',
  return_bar_count: 10
};
const returned = { id: 'return-1', status: 'COMPLETED', status_display: '已完成', lines: [returnLine] };
const order = {
  id: 'order-1',
  source_type: 'PRODUCTION',
  order_number: 'CGDD261020001',
  status: 'SUBMITTED',
  status_display: '已确认',
  currency_code: 'CNY',
  total_amount: '6767.0000',
  lines: [line],
  inbounds: [inbound],
  returns: [returned]
};

const wrappers: VueWrapper[] = [];
async function open(detail?: object) {
  if (detail) fetchOrder.mockResolvedValue(detail as never);
  const wrapper = mount(OrderDetail, { attachTo: document.body, global: { plugins: [ElementPlus] } });
  wrappers.push(wrapper);
  await flushPromises();
  return wrapper;
}
async function show(wrapper: VueWrapper, tab: string) {
  await wrapper.get(`#tab-${tab}`).trigger('click');
  await flushPromises();
}
const selected = (wrapper: VueWrapper, tab: string) =>
  wrapper.get(`#tab-${tab}`).attributes('aria-selected') === 'true';
const materials = (wrapper: VueWrapper) => wrapper.get('[aria-label="采购材料明细"].receipt-material-tables');
const quantities = (wrapper: VueWrapper) =>
  materials(wrapper)
    .findAll('tbody td.receipt-quantity')
    .map(cell => cell.text());

beforeEach(() => {
  vi.resetAllMocks();
  state.route.query = {};
  state.permissions = [
    'procurement.view_purchaseorder',
    'procurement.view_supplierpurchasesheet',
    'inventory.receive_material'
  ];
});
afterEach(() => {
  wrappers.splice(0).forEach(wrapper => wrapper.unmount());
});

describe('按生产任务查看入库', () => {
  beforeEach(() => {
    state.route.query = { task_receipts: '1' };
  });

  it('管材首次直收展示完整任务 BOM，切回详情后补采购数量和入库批次随接口更新', async () => {
    const pipe = {
      ...line,
      id: 'pipe',
      section_title: '管材',
      source_unit_text: 'KG',
      receipt_quantity_mode: 'ROOTS',
      quantity_unit: '根',
      demand_quantity: '850',
      actual_purchase_quantity: null,
      supplier_name: '管材厂',
      received_quantity: '800',
      return_quantity: '10',
      accepted_quantity: '790'
    };
    const fabric = {
      id: 'fabric',
      part_name: '座面布',
      section_title: '面料',
      source_unit_text: '米',
      quantity_unit: '米',
      demand_quantity: '125',
      actual_purchase_quantity: null,
      received_quantity: '0',
      return_quantity: '0',
      accepted_quantity: '0'
    };
    const first = { ...inbound, created_at: '2026-11-20' };
    const task = {
      ...order,
      order_number: '',
      production_task_number: 'HT26220',
      source_type_display: '直接入库',
      lines: [pipe, fabric],
      inbounds: [first],
      inbound_colors: { 'line-1': '藏青' }
    };
    fetchTask.mockResolvedValueOnce(task as never).mockResolvedValueOnce({
      ...task,
      order_number: 'CG01、CG02',
      source_type_display: '采购及直接入库',
      delivery_dates: ['2026-12-12', '2026-12-13'],
      completed_at: '2026-12-12',
      completed_by_name: '采购员甲',
      lines: [
        { ...pipe, actual_purchase_quantity: '900' },
        { ...fabric, received_quantity: '105' }
      ],
      inbounds: [first, { ...first, id: 'other', inbound_number: 'RK02', created_at: '2026-11-21', lines: [] }]
    } as never);
    const active = ref(true);
    const Host = defineComponent(() => () => h(KeepAlive, () => (active.value ? h(OrderDetail) : null)));
    const wrapper = mount(Host, { attachTo: document.body, global: { plugins: [ElementPlus] } });
    wrappers.push(wrapper);
    await flushPromises();
    expect(fetchTask).toHaveBeenCalledExactlyOnceWith('order-1');
    expect(wrapper.text()).toContain('直接入库');
    expect(wrapper.get('details').text()).toContain('藏青');
    await show(wrapper, 'materials');
    expect(
      materials(wrapper)
        .findAll('h3')
        .map(heading => heading.text())
    ).toEqual(['管材', '面料']);
    const cells = (category: string) =>
      materials(wrapper)
        .get(`[data-material-category="${category}"]`)
        .findAll('tbody td.receipt-quantity')
        .map(cell => cell.text());
    const headers = materials(wrapper)
      .findAll('thead th')
      .map(cell => cell.text());
    expect(headers.slice(-5)).toEqual(['需求数量', '采购数量', '累计到货', '退货数量', '合格入库数量']);
    expect(cells('TUBE')).toEqual(['850 根', '—', '800 根', '10 根', '790 根']);
    expect(cells('FABRIC')).toEqual(['125 米', '—', '0 米', '0 米', '0 米']);

    active.value = false;
    await flushPromises();
    active.value = true;
    await flushPromises();
    expect(fetchTask).toHaveBeenCalledTimes(2);
    expect(wrapper.text()).toContain('采购及直接入库');
    expect(wrapper.html()).not.toMatch(/CG01|CG02|采购单号|采购批次|采购员甲|完成记录/);
    expect(wrapper.get('header').text()).toContain('2026-12-12 ～ 2026-12-13');
    await show(wrapper, 'materials');
    expect(cells('TUBE')).toEqual(['850 根', '900 根', '800 根', '10 根', '790 根']);
    expect(cells('FABRIC')[2]).toBe('105 米');
    await show(wrapper, 'inbounds');
    expect(wrapper.findAll('.batch-label').map(item => item.text())).toEqual(['第 2 批', '第 1 批']);
    expect(fetchOrder).not.toHaveBeenCalled();
  });

  it('任务的退货入口按退货单号和来源入库单直接追溯，仓库无需挑选采购单', async () => {
    state.route.query = { task_receipts: '1', tab: 'returns' };
    fetchTask.mockResolvedValueOnce({
      ...order,
      source_type_display: '采购入库',
      production_task_number: 'HT26220',
      returns: [
        { ...returned, return_number: 'TH01', inbound_number: 'RK01' },
        {
          ...returned,
          id: 'return-2',
          return_number: 'TH02',
          inbound_number: 'RK02',
          lines: [{ ...returnLine, id: 'line-2' }]
        }
      ]
    } as never);
    const wrapper = await open();
    expect(selected(wrapper, 'returns')).toBe(true);
    const sources = wrapper
      .findAll('[data-testid="detail-table-returns"] .el-table__body tbody tr')
      .map(row => row.get('td').text());
    expect(sources[0]).toMatch(/TH01.*RK01/s);
    expect(sources[1]).toMatch(/TH02.*RK02/s);
    expect(wrapper.get('header').text()).toContain('HT26220');
    expect(wrapper.html()).not.toContain(order.order_number);
    expect(fetchOrder).not.toHaveBeenCalled();
  });

  it('列出不能入库的 BOM 明细原因，读取失败时说明是任务入库记录', async () => {
    fetchTask.mockResolvedValueOnce({ ...order, warnings: ['第 3 行缺少单重'] } as never);
    const wrapper = await open();
    expect(wrapper.get('details.bom-warnings').text()).toContain('有 1 条 BOM 明细暂时不能入库');
    expect(wrapper.get('details.bom-warnings').text()).toContain('第 3 行缺少单重');
    fetchTask.mockRejectedValueOnce({ isAxiosError: true, response: { status: 404, data: {} } });
    expect((await open()).text()).toContain('任务入库记录不存在或不在可查看范围内。');
  });
});

describe('按采购单查看入库', () => {
  it('标出已包含的直收，不能把根数当成公斤或再次相加', async () => {
    const wrapper = await open({
      ...order,
      lines: [
        {
          ...line,
          source_unit_text: 'KG',
          receipt_quantity_mode: 'ROOTS',
          direct_received_quantity: '100',
          received_quantity: '150',
          received_bar_count: 150
        }
      ]
    });
    await show(wrapper, 'materials');
    expect(quantities(wrapper)[1]).toBe('150 根（含直收 100 根）');
  });

  it('材料明细和页头不显示价格，保留原有数量、合计和退货单位', async () => {
    const weights = { received_weight_kg: '250.5000', accepted_weight_kg: '240.2500', return_weight_kg: '10.2500' };
    const wrapper = await open({
      ...order,
      total_amount: '750.0000',
      lines: [
        { ...line, source_unit_text: 'KG', actual_purchase_weight_kg: '300.0000', amount: '750.0000', ...weights }
      ],
      inbounds: [{ ...inbound, lines: [{ ...inboundLine, source_unit_text_snapshot: 'KG', ...weights }] }],
      returns: [{ ...returned, lines: [{ ...returnLine, quantity: '10.2500', unit: 'KG' }] }]
    });
    expect(wrapper.findComponent(PurchaseInboundHistory).props('showPipeRoots')).toBe(false);
    await show(wrapper, 'materials');
    const headers = materials(wrapper)
      .findAll('thead th')
      .map(cell => cell.text());
    expect(headers.slice(-4)).toEqual(['采购数量', '累计到货', '退货数量', '合格入库数量']);
    expect(quantities(wrapper)).toEqual(['300 kg', '250.5 kg', '10.25 kg', '240.25 kg']);
    const totals = materials(wrapper).get('.material-quantity-totals').findAll('span');
    expect(totals.map(item => item.text())).toEqual([
      '采购数量 300 kg',
      '累计到货 250.5 kg',
      '退货数量 10.25 kg',
      '合格入库数量 240.25 kg'
    ]);
    expect(wrapper.get('header').text()).toContain('CGDD261020001');
    expect(wrapper.text()).not.toMatch(/采购金额|单价|750\.00|查看采购表/);
    await show(wrapper, 'returns');
    expect(wrapper.get('[data-testid="detail-table-returns"] .el-table__body tbody tr').text()).toContain('10.25 kg');
  });

  it('在各次入库内套用材料分表并保留已知颜色和库位', async () => {
    const attributes = (key: string, label: string, value: string) => ({
      material_attributes_snapshot: { fields: [{ key, label, value }] }
    });
    const cartonAttributes = attributes('carton', '箱规', '4 套/箱');
    const hardwareAttributes = attributes('thread', '螺纹规格', 'M6');
    const carton = {
      ...inboundLine,
      id: 'carton',
      section_title_snapshot: '包材',
      source_unit_text_snapshot: '个',
      raw_bar_length_m: null,
      part_name_snapshot: '纸箱',
      warehouse_name: '包材仓',
      zone_name: '包材一区',
      location_number: 'C-12',
      ...cartonAttributes
    };
    const hardware = {
      ...carton,
      id: 'hardware',
      section_title_snapshot: '五金件',
      part_name_snapshot: '螺丝',
      ...hardwareAttributes
    };
    const old = { ...inbound, created_at: '2026-11-20', lines: [carton] };
    const newer = { ...old, id: 'latest', inbound_number: 'RK02', created_at: '2026-11-21', lines: [hardware, carton] };
    const wrapper = await open({
      ...order,
      lines: [
        { ...line, color: '藏青 19-4052', section_title: '包材', ...cartonAttributes },
        { ...line, id: 'hardware-line', part_name: '螺丝', section_title: '五金件', ...hardwareAttributes }
      ],
      inbounds: [old, newer]
    });
    expect(fetchOrder).toHaveBeenCalledWith('order-1', { receiving: true });
    expect(selected(wrapper, 'inbounds')).toBe(true);
    expect(wrapper.findAllComponents(ReceiptRecordMaterialTables)).toHaveLength(2);
    const [newest, previous] = wrapper.findAll('details');
    expect(newest.get('summary').text()).toContain('RK02');
    expect(newest.findAll('h3').map(heading => heading.text())).toEqual(['五金件', '包材']);
    expect(newest.get('[data-material-category="PACKAGING"]').text()).toContain('藏青 19-4052');
    expect(
      newest
        .findAll('tbody td')
        .slice(-2)
        .map(cell => cell.text())
    ).toEqual(['包材一区', 'C-12']);
    expect(previous.findAll('h3').map(heading => heading.text())).toEqual(['包材']);
    await show(wrapper, 'materials');
    const groups = materials(wrapper).findAll('[data-material-category]');
    expect(groups.map(group => group.get('h3').text())).toEqual(['五金件', '包材']);
    expect(groups[0].text()).not.toContain('箱规');
    expect(groups[1].text()).toContain('4 套/箱');
  });

  it('缺失实收重量时明细与合计均不伪造零', async () => {
    const wrapper = await open({
      ...order,
      lines: [
        {
          ...line,
          source_unit_text: 'KG',
          actual_purchase_weight_kg: '300',
          received_bar_count: null,
          received_weight_kg: null
        }
      ]
    });
    await show(wrapper, 'materials');
    expect(quantities(wrapper)[1]).toBe('—');
    expect(materials(wrapper).get('.material-quantity-totals').text()).toContain('累计到货 —');
  });

  it('仓库查看批次不请求无权父单，仍返回采购入库', async () => {
    state.permissions = ['inventory.receive_material'];
    const wrapper = await open({ ...order, purchase_group_id: 'group-1', batch_number: 1, batch_type: 'NORMAL' });
    expect(fetchOrder).toHaveBeenCalled();
    expect(groupApi.fetchVersionedPurchaseGroup).not.toHaveBeenCalled();
    expect(wrapper.text()).toContain('已关联采购需求');
    expect(state.setTabTitle).toHaveBeenLastCalledWith(state.route, '采购入库明细');
    await button(wrapper, '返回采购入库').trigger('click');
    expect(state.push).toHaveBeenLastCalledWith({ name: 'purchase-inbounds' });
  });
});

import { reactive } from 'vue';
import type { Component } from 'vue';
import { flushPromises, mount } from '@vue/test-utils';
import type { VueWrapper } from '@vue/test-utils';
import ElementPlus from 'element-plus';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import * as api from '@/api/inventory';
import RowActions from '@/components/list/row-actions.vue';
import type { RowAction } from '@/components/list/row-action';
import type { ProcurementInboundOrder, PurchaseReceivingSection } from '@/types/inventory';
import InboundList from './index.vue';
import { displayProductField, pendingSupplierText, receivingActionLabel } from './inbound-order';
import DirectReceivingDialog from './modules/direct-receiving-dialog.vue';

const { push, auth } = vi.hoisted(() => ({ push: vi.fn(), auth: { permissions: [] as string[] } }));
const route = reactive({ query: {} as Record<string, string> });
vi.mock('vue-router', () => ({ useRoute: () => route, useRouter: () => ({ push }) }));
vi.mock('@/stores/auth', () => ({
  useAuthStore: () => ({
    user: { is_superuser: false },
    hasPermission: (permission: string) => auth.permissions.includes(permission)
  })
}));
vi.mock('@/api/inventory', () => ({ fetchProcurementInboundOrders: vi.fn(), fetchDirectReceivingTasks: vi.fn() }));
const fetchOrders = vi.mocked(api.fetchProcurementInboundOrders);

type Section = { id: PurchaseReceivingSection; name: string };
const order = {
  id: 'order',
  order_number: 'CGDD-1',
  production_task_number: 'SC-1',
  source_number: 'DY-1',
  source_type: 'PRODUCTION',
  batch_number: 2,
  supplier_names: [],
  product_summary: [],
  supplier_summary: [],
  line_count: 1,
  quantity_unit: 'MIXED',
  received_quantity: '1020',
  receipt_progress_percent: '25.0',
  receiving_sections: [] as Section[],
  remaining_line_count: 1,
  return_status: 'NONE',
  receiving_status: 'PARTIAL_RECEIVED',
  workflow_status: 'PENDING_QUALITY',
  pending_quality_count: 1,
  confirmed_batch_count: 0,
  workflow_status_display: '已入库 · 待质检',
  updated_at: '2026-11-14T00:00:00Z'
};
const completed = {
  receiving_status: 'COMPLETED',
  workflow_status: 'COMPLETED',
  remaining_line_count: 0,
  pending_quality_count: 0
};
const orders = (...changes: object[]) =>
  changes.map(change => ({ ...order, ...change }) as unknown as ProcurementInboundOrder);

const wrappers: VueWrapper[] = [];
async function open(rows: ProcurementInboundOrder[] = []) {
  fetchOrders.mockResolvedValue(rows);
  const wrapper = mount(InboundList, { attachTo: document.body, global: { plugins: [ElementPlus] } });
  wrappers.push(wrapper);
  await flushPromises();
  return wrapper;
}
const actionsOf = (wrapper: VueWrapper) => wrapper.findComponent(RowActions as Component);
const labels = (wrapper: VueWrapper) => {
  const { actions } = actionsOf(wrapper).props() as { actions: RowAction[] };
  return actions.map(action => action.label);
};
async function choose(wrapper: VueWrapper, label: string) {
  const { actions } = actionsOf(wrapper).props() as { actions: RowAction[] };
  actionsOf(wrapper).vm.$emit('select', actions.find(action => action.label === label)?.key);
  await flushPromises();
}

beforeEach(() => {
  vi.clearAllMocks();
  auth.permissions = ['inventory.receive_material', 'inventory.quality_confirm_material'];
});
afterEach(() => {
  wrappers.splice(0).forEach(wrapper => wrapper.unmount());
});

describe('入库进度和操作', () => {
  it('任务单不伪造采购批次，都到齐了点行看详情，仍能从同一行再收货，各类材料进同一张表', async () => {
    const sections: Section[] = [
      { id: 'TUBE', name: '管材' },
      { id: 'FABRIC', name: '面料' }
    ];
    const wrapper = await open(
      orders({
        ...completed,
        id: 'task',
        production_task_number: 'HT26220',
        task_receipts: true,
        order_number: '',
        batch_number: null,
        confirmed_batch_count: 2,
        receiving_sections: sections
      })
    );
    const row = wrapper.get('.el-table__row');
    expect(row.get('td').text()).toBe('HT26220');
    expect(wrapper.get('thead').text()).not.toMatch(/采购单号|采购批次/);
    await row.trigger('click');
    expect(push).toHaveBeenCalledExactlyOnceWith({
      name: 'purchase-inbound-detail',
      params: { id: 'task' },
      query: { task_receipts: '1' }
    });
    expect(wrapper.get('[data-testid="pending-suppliers"]').text()).toBe('—');
    expect(labels(wrapper)).toEqual(['再次入库', '查看详情']);
    await choose(wrapper, '再次入库');
    expect(push).toHaveBeenLastCalledWith({ name: 'material-purchase-direct-inbound', params: { taskId: 'task' } });
  });

  it('任务单号下不显示入库批数，保留待质检单数和退货详情入口', async () => {
    const wrapper = await open(
      orders({
        id: 'task',
        task_receipts: true,
        order_number: 'CG01、CG02',
        batch_number: null,
        receipt_batch_count: 1,
        pending_quality_count: 3,
        return_status: 'PROCUREMENT_CONFIRMED'
      })
    );
    expect(wrapper.findAll('.el-table__row')).toHaveLength(1);
    expect(wrapper.get('.el-table__row td').text()).toBe('SC-1');
    expect(wrapper.get('[data-testid="pending-quality-batches"]').text()).toBe('3 单');
    expect(wrapper.html()).not.toMatch(/CG01|CG02|采购批次/);
    expect(labels(wrapper)).toEqual(['查看详情', '查看退货明细']);
    await choose(wrapper, '查看退货明细');
    expect(push).toHaveBeenCalledExactlyOnceWith({
      name: 'purchase-inbound-detail',
      params: { id: 'task' },
      query: { task_receipts: '1', tab: 'returns' }
    });
  });

  it.each([
    ['PRODUCTION', 'SC-1'],
    ['SAMPLE', 'DY-1']
  ])('历史单和打样单 %s 显示来源单号及采购单号，没有采购批次', async (sourceType, number) => {
    const wrapper = await open(orders({ source_type: sourceType }));
    const cell = wrapper.get('.el-table__body tbody tr td');
    expect(cell.get('strong').text()).toBe(number);
    expect(cell.findAll('span').map(item => item.text())).toEqual(['CGDD-1']);
    expect(wrapper.text()).not.toMatch(/采购批次|第 2 批/);
  });

  it('打样与生产任务同屏时仅打样行显示采购单号，打样点行进入原采购单收货', async () => {
    const wrapper = await open(
      orders(
        { id: 'task', task_receipts: true, order_number: 'CG01、CG02', production_task_number: 'HT26220' },
        {
          id: 'sample',
          source_type: 'SAMPLE',
          order_number: 'CG03',
          receiving_status: 'PENDING_RECEIPT',
          workflow_status: 'PENDING_RECEIPT',
          pending_quality_count: 0
        }
      )
    );
    const rows = wrapper.findAll('.el-table__row');
    expect(rows[0]!.get('td').text()).toBe('HT26220');
    expect(rows[1]!.get('td').text()).toContain('CG03');
    expect(wrapper.html()).not.toMatch(/CG01|CG02|采购批次/);
    await rows[1]!.trigger('click');
    expect(push).toHaveBeenCalledExactlyOnceWith({
      name: 'material-purchase-inbound',
      params: { purchaseOrderId: 'sample' }
    });
  });

  it('有待质检批次时仍只给详情和分区收货，点操作列不会误开详情', async () => {
    const wrapper = await open(orders({ receiving_sections: [{ id: 'D', name: '包材' }] }));
    expect(labels(wrapper)).toEqual(['包材入库', '查看详情']);
    await actionsOf(wrapper).get('[data-action="receive:D"]').trigger('click');
    expect(push).toHaveBeenCalledExactlyOnceWith({
      name: 'material-purchase-inbound',
      params: { purchaseOrderId: 'order' },
      query: { material_section: 'D' }
    });
  });

  it('任务单还有供应商没到齐时列出是哪几家，点行直接去收货', async () => {
    const wrapper = await open(
      orders({
        id: 'task',
        production_task_number: 'SC-2',
        task_receipts: true,
        order_number: '',
        batch_number: null,
        pending_suppliers: ['甲五金', '乙布行'],
        receiving_sections: [{ id: 'HARDWARE', name: '五金' }]
      })
    );
    expect(wrapper.get('thead').text()).toContain('还没到齐的供应商');
    // 几家都没到齐时写总数，名单在悬停提示里；只剩一家直接写名字
    expect(wrapper.get('[data-testid="pending-suppliers"]').text()).toBe('共 2 家');
    expect(pendingSupplierText({ ...orders()[0]!, pending_suppliers: ['丙包装'] })).toBe('丙包装');
    expect(labels(wrapper)).toEqual(['再次入库', '查看详情']);
    await wrapper.get('.el-table__row').trigger('click');
    expect(push).toHaveBeenCalledExactlyOnceWith({
      name: 'material-purchase-direct-inbound',
      params: { taskId: 'task' }
    });
  });

  it('点生产采购单行只打开详情，入库从分区按钮办理', async () => {
    const wrapper = await open(orders({ receiving_sections: [{ id: 'A', name: '管材' }] }));
    await wrapper.get('.el-table__row').trigger('click');
    expect(push).toHaveBeenCalledExactlyOnceWith({ name: 'purchase-inbound-detail', params: { id: 'order' } });
  });

  it('已完成采购单只有查看详情', async () => {
    const wrapper = await open(orders({ ...completed, receiving_sections: [{ id: 'A', name: '管材' }] }));
    expect(wrapper.get('[data-testid="receiving-status"]').text()).toBe('已完成');
    expect(wrapper.get('[data-testid="pending-quality-batches"]').text()).toBe('—');
    expect(labels(wrapper)).toEqual(['查看详情']);
  });

  it.each([
    ['QUALITY_GENERATED', '等待确认退货', '查看品质情况'],
    ['PROCUREMENT_CONFIRMED', '等待退货完成', '查看退货明细']
  ])('退货状态 %s 时暂停收货，从本行进入退货跟踪', async (returnStatus, note, label) => {
    const wrapper = await open(orders({ source_type: 'SAMPLE', return_status: returnStatus }));
    expect(wrapper.text()).toContain(note);
    expect(labels(wrapper)).toEqual(['查看详情', label]);
    await choose(wrapper, label);
    expect(push).toHaveBeenCalledExactlyOnceWith({
      name: 'purchase-returns',
      query: { purchase_order_id: 'order', from: 'inbound' }
    });
  });

  it.each(['0.0', '37.5', '99.9', '100.0'])('显示真实百分比 %s 和独立的收货、质检状态', async percent => {
    const wrapper = await open(orders({ receipt_progress_percent: percent }));
    expect(wrapper.findComponent({ name: 'ElProgress' }).props('percentage')).toBe(Number(percent));
    expect(wrapper.get('[data-testid="receipt-progress"]').text()).toBe(`${Number(percent)}%`);
    expect(wrapper.get('[data-testid="receiving-status"]').text()).toBe('部分到货');
    expect(wrapper.get('[data-testid="remaining-receipt-lines"]').text()).toBe('1 项');
    expect(wrapper.get('[data-testid="pending-quality-batches"]').text()).toBe('1 批');
    expect(wrapper.text()).not.toMatch(/累计到货|1,020|多单位，查看明细/);
  });

  it.each([null, undefined, '', 'bad', '-1', '101'])('未知或非法进度 %s 不显示虚假零进度', async percent => {
    const wrapper = await open(orders({ receipt_progress_percent: percent }));
    expect(wrapper.findComponent({ name: 'ElProgress' }).exists()).toBe(false);
    expect(wrapper.get('[data-testid="receipt-progress-unknown"]').text()).toBe('待核对');
  });

  it('已完成采购单不可再办理，已收货订单显示再次入库', async () => {
    const wrapper = await open();
    const vm = wrapper.vm as unknown as { canOpenReceiving: (row: object) => boolean };
    const row = orders({ pending_quality_count: 0 })[0]!;
    expect(vm.canOpenReceiving({ ...row, workflow_status: 'COMPLETED', remaining_line_count: 2 })).toBe(false);
    expect(receivingActionLabel({ ...row, received_quantity: '0.0000' })).toBe('办理入库');
    expect(receivingActionLabel({ ...row, received_quantity: '1.0000' })).toBe('再次入库');
  });

  it('没有收货权限的品质人员能看列表，但没有任何收货入口', async () => {
    auth.permissions = ['inventory.quality_confirm_material'];
    const wrapper = await open(orders({ receiving_sections: [{ id: 'A', name: '管材' }] }));
    expect(labels(wrapper)).toEqual(['查看详情']);
    expect(wrapper.text()).not.toContain('直接入库');
  });

  it('没有权限时不请求数据', async () => {
    auth.permissions = [];
    const wrapper = await open();
    expect(wrapper.text()).toContain('无权查看采购入库');
    expect(fetchOrders).not.toHaveBeenCalled();
  });

  it('多产品资料保持对应顺序，缺值不挤掉后续产品的位置', () => {
    const row = orders({
      product_summary: [
        { product_name: '折叠椅', item_number: '', specification: '47*55*79', color_name: '酒红色', material: 'PE' },
        {
          product_name: '三折床',
          item_number: 'XY-212',
          specification: '186*55*24cm',
          color_name: '深宝蓝',
          material: ''
        }
      ]
    })[0]!;
    expect(displayProductField(row, 'product_name')).toBe('折叠椅、三折床');
    expect(displayProductField(row, 'item_number')).toBe('—、XY-212');
    expect(displayProductField(row, 'specification')).toBe('47*55*79、186*55*24cm');
    expect(displayProductField(row, 'color_name')).toBe('酒红色、深宝蓝');
    expect(displayProductField(row, 'material')).toBe('PE、—');
    expect(displayProductField({ ...row, product_summary: [] }, 'product_name')).toBe('—');
    expect(displayProductField({ ...row, product_summary: undefined as never }, 'product_name')).toBe('—');
  });
});

describe('查询', () => {
  it('从仓库工作台带着采购单号进来直接定位；列表已打开时再点另一张也会换过去', async () => {
    route.query = { q: 'CGDD-1' };
    const wrapper = await open(orders({}));
    expect(fetchOrders).toHaveBeenLastCalledWith({ q: 'CGDD-1' });
    route.query = { q: 'CGDD-2' };
    await flushPromises();
    expect(fetchOrders).toHaveBeenLastCalledWith({ q: 'CGDD-2' });
    expect(wrapper.get<HTMLInputElement>('input[aria-label="搜索采购入库"]').element.value).toBe('CGDD-2');
    fetchOrders.mockClear();
    route.query = {};
    await flushPromises();
    expect(fetchOrders).not.toHaveBeenCalled();
  });

  it('支持回车、查询按钮和清空，并保留入库状态', async () => {
    const wrapper = await open(
      orders({ id: 'pending', workflow_status: 'PENDING_PROCUREMENT_CONFIRMATION' }, { ...completed, id: 'completed' })
    );
    const status = wrapper.getComponent({ name: 'ElSelect' });
    status.vm.$emit('update:modelValue', 'PENDING_QUALITY');
    await flushPromises();
    fetchOrders.mockClear();
    const input = wrapper.get('input[aria-label="搜索采购入库"]');
    await input.setValue('  CGDD001  ');
    await input.trigger('keydown', { key: 'Enter', isComposing: true });
    expect(fetchOrders).not.toHaveBeenCalled();
    const enter = new KeyboardEvent('keydown', { key: 'Enter', bubbles: true, cancelable: true });
    input.element.dispatchEvent(enter);
    await flushPromises();
    expect(enter.defaultPrevented).toBe(true);
    expect(fetchOrders).toHaveBeenCalledExactlyOnceWith({ q: 'CGDD001' });

    fetchOrders.mockClear();
    await input.setValue('  CGDD002  ');
    await wrapper.get('form').trigger('submit');
    await flushPromises();
    expect(fetchOrders).toHaveBeenCalledExactlyOnceWith({ q: 'CGDD002' });

    fetchOrders.mockClear();
    await wrapper.get('.list-search').trigger('mouseenter');
    await wrapper.get('.list-search .el-input__clear').trigger('click');
    await flushPromises();
    expect(fetchOrders).toHaveBeenCalledExactlyOnceWith({ q: undefined });

    const vm = wrapper.vm as unknown as { workflowStatus: string; filteredRows: Array<{ id: string }> };
    expect(vm.workflowStatus).toBe('PENDING_QUALITY');
    expect(vm.filteredRows.map(row => row.id)).toEqual(['pending']);
    status.vm.$emit('update:modelValue', 'PARTIAL_RECEIVED');
    await flushPromises();
    expect(vm.filteredRows.map(row => row.id)).toEqual(['pending']);
  });

  it('直收后切回原有列表标签重新加载并保留筛选', async () => {
    fetchOrders.mockResolvedValue([]);
    const wrapper = mount(
      {
        components: { InboundList },
        data: () => ({ active: true }),
        template: '<KeepAlive><InboundList v-if="active"/></KeepAlive>'
      },
      { global: { plugins: [ElementPlus] } }
    );
    wrappers.push(wrapper);
    await flushPromises();
    expect(fetchOrders).toHaveBeenCalledTimes(1);
    await wrapper.get('input[aria-label="搜索采购入库"]').setValue('HT26220');
    await wrapper.setData({ active: false });
    await wrapper.setData({ active: true });
    await flushPromises();
    expect(fetchOrders).toHaveBeenCalledTimes(2);
    expect(fetchOrders).toHaveBeenLastCalledWith({ q: 'HT26220' });
  });

  it('旧请求不覆盖新搜索，失败后可重试', async () => {
    const wrapper = await open();
    const vm = wrapper.vm as unknown as {
      loadRows: () => Promise<void>;
      filteredRows: Array<{ id: string }>;
      loading: boolean;
      listReady: boolean;
      loadError: string;
    };
    let finish!: (value: ProcurementInboundOrder[]) => void;
    fetchOrders
      .mockReturnValueOnce(
        new Promise(resolve => {
          finish = resolve;
        })
      )
      .mockResolvedValueOnce(orders({ id: 'new' }));
    const old = vm.loadRows();
    await vm.loadRows();
    finish(orders({ id: 'old' }));
    await old;
    expect(vm.filteredRows[0]?.id).toBe('new');
    expect(vm.loading).toBe(false);
    fetchOrders.mockRejectedValueOnce(new Error('读取失败'));
    await vm.loadRows();
    expect(vm.listReady).toBe(false);
    expect(vm.loadError).not.toBe('');
    await vm.loadRows();
    expect(vm.listReady).toBe(true);
    expect(vm.loadError).toBe('');
  });

  it('接口一次返回全部记录，本页分页显示且总数不变', async () => {
    const wrapper = await open(orders(...Array.from({ length: 51 }, (_, index) => ({ id: `order-${index}` }))));
    expect(wrapper.findAll('.el-table__row')).toHaveLength(50);
    expect(wrapper.text()).toContain('共 51 条');
    wrapper.getComponent({ name: 'ElPagination' }).vm.$emit('update:current-page', 2);
    await flushPromises();
    expect(wrapper.findAll('.el-table__row')).toHaveLength(1);
  });
});

describe('直接入库选任务', () => {
  const task = {
    id: 'task-1',
    task_number: 'HT0001',
    order_number: '',
    receiving_sections: [{ id: 'TUBE' as const, name: '管材' }]
  };

  function openDialog() {
    const wrapper = mount(DirectReceivingDialog, {
      props: { modelValue: true },
      global: {
        plugins: [ElementPlus],
        stubs: { AppWindowDialog: { template: '<div><slot /><slot name="footer" /></div>' } }
      }
    });
    wrappers.push(wrapper);
    return wrapper;
  }

  it('选任务后点去收货，各类材料进同一张表，并关闭窗口', async () => {
    vi.mocked(api.fetchDirectReceivingTasks).mockResolvedValue([task]);
    const wrapper = openDialog();
    await flushPromises();
    const select = wrapper.getComponent({ name: 'ElSelect' });
    (select.props('remoteMethod') as (keyword: string) => void)(' SC-001 ');
    await flushPromises();
    expect(api.fetchDirectReceivingTasks).toHaveBeenLastCalledWith('SC-001');
    select.vm.$emit('change', 'task-1');
    await flushPromises();
    const start = wrapper.findAll('button').find(item => item.text() === '去收货');
    await start!.trigger('click');
    expect(wrapper.emitted('update:modelValue')).toEqual([[false]]);
    expect(push).toHaveBeenCalledExactlyOnceWith({
      name: 'material-purchase-direct-inbound',
      params: { taskId: 'task-1' }
    });
  });

  it('任务读取失败时说明原因，可以重试', async () => {
    vi.mocked(api.fetchDirectReceivingTasks).mockRejectedValueOnce(new Error('失败')).mockResolvedValue([task]);
    const wrapper = openDialog();
    await flushPromises();
    expect(wrapper.text()).toContain('生产任务单加载失败，请重新查询。');
    await wrapper
      .findAll('button')
      .find(item => item.text() === '重试')!
      .trigger('click');
    await flushPromises();
    expect(wrapper.text()).not.toContain('生产任务单加载失败');
  });
});

it('从菜单角标进来只列采购单没收齐的，和角标一样多', async () => {
  route.query = { status: 'WAITING_RECEIPT' };
  const wrapper = await open([
    { ...order, id: 'waiting', production_task_number: 'HT-等收货', waiting_receipt: true },
    { ...order, id: 'other', production_task_number: 'HT-没下采购单', waiting_receipt: false }
  ] as unknown as ProcurementInboundOrder[]);
  expect(wrapper.findAll('.el-table__row')).toHaveLength(1);
  expect(wrapper.get('.el-table__row').text()).toContain('HT-等收货');
  route.query = {};
});

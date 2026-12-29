import { flushPromises, mount } from '@vue/test-utils';
import type { VueWrapper } from '@vue/test-utils';
import { createMemoryHistory, createRouter } from 'vue-router';
import type { Router } from 'vue-router';
import ElementPlus, { ElDropdown, ElMessageBox, ElPagination, ElSelect } from 'element-plus';
import { AxiosError } from 'axios';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import InboundRecords from './index.vue';

const api = vi.hoisted(() => ({
  records: vi.fn(),
  detail: vi.fn(),
  options: vi.fn(),
  placements: vi.fn(),
  confirm: vi.fn(),
  batch: vi.fn(),
  remove: vi.fn(),
  removeOffTask: vi.fn()
}));
const permissions = vi.hoisted(() => new Set<string>());
vi.mock('@/api/finishedReceipts', () => ({
  fetchFinishedRecords: api.records,
  fetchFinishedRecord: api.detail,
  confirmAssemblyReceiptRecord: api.confirm,
  confirmAssemblyReceiptBatch: api.batch,
  deleteAssemblyReceiptRecord: api.remove
}));
vi.mock('@/api/offTaskReceipts', () => ({ deleteOffTaskReceipt: api.removeOffTask }));
vi.mock('@/api/inventory', () => ({
  fetchFinishedGoodsFilterOptions: api.options,
  fetchInventoryOptions: api.placements
}));
vi.mock('@/stores/auth', () => ({
  useAuthStore: () => ({
    user: { is_superuser: false },
    hasPermission: (permission: string) => permissions.has(permission)
  })
}));

const DialogStub = {
  props: ['modelValue', 'title'],
  template: '<section v-if="modelValue" role="dialog"><h1>{{ title }}</h1><slot /><slot name="footer" /></section>'
};
const confirmButton = '[data-action="confirm"]';
const deleteButton = '[data-action="delete"]';
let wrapper: VueWrapper;
let router: Router;

async function render(warehouseStatus: 'CONFIRMED' | 'PENDING' = 'PENDING', query: Record<string, string> = {}) {
  router = createRouter({
    history: createMemoryHistory(),
    routes: [{ path: '/records', component: { template: '<div />' } }]
  });
  await router.push({ path: '/records', query });
  wrapper = mount(InboundRecords, {
    props: { warehouseStatus },
    global: { plugins: [ElementPlus, router], stubs: { AppWindowDialog: DialogStub } }
  });
  await flushPromises();
}
const button = (text: string) => wrapper.findAll('button').find(item => item.text() === text);
const lastQuery = () => api.records.mock.lastCall![0];
async function choose(select: VueWrapper, value: string) {
  select.vm.$emit('update:modelValue', value);
  select.vm.$emit('change', value);
  await flushPromises();
}

beforeEach(() => {
  vi.resetAllMocks();
  permissions.clear();
  permissions.add('inventory.confirm_finishedgoodsreceipt');
  vi.spyOn(ElMessageBox, 'confirm').mockResolvedValue('confirm' as never);
  api.records.mockResolvedValue({ items: [], total: 0 });
  api.options.mockResolvedValue({ warehouses: [], zones: [] });
  api.confirm.mockResolvedValue({
    id: 'receipt-1',
    receipt_number: 'CPRK-001',
    status: 'CONFIRMED',
    replayed: false
  });
});
afterEach(() => {
  wrapper?.unmount();
  vi.restoreAllMocks();
});

const placements = {
  warehouses: [{ id: 'wh', warehouse_name: '成品仓', warehouse_type: 'FINISHED', status: 'ACTIVE' }],
  zones: [{ id: 'zone', warehouse: 'wh', zone_name: 'A区', status: 'ACTIVE' }],
  locations: ['L1', 'L2'].map(id => ({
    id,
    warehouse_id: 'wh',
    zone: 'zone',
    location_number: id,
    status: 'ACTIVE'
  }))
};

describe('查询条件', () => {
  it('首次读取和筛选重置都排除样品，已入库按一次交仓合并', async () => {
    await render('CONFIRMED');
    expect(wrapper.get('h1').text()).toBe('成品入库记录');
    expect(lastQuery()).toMatchObject({
      exclude_sample: true,
      source: '',
      status: 'CONFIRMED',
      warehouse_history: true,
      group_by_submission: true,
      page: 1
    });
    expect(lastQuery().group_pending).toBeUndefined();
    await choose(wrapper.findAllComponents(ElSelect)[2], 'ASSEMBLY');
    expect(lastQuery()).toMatchObject({ exclude_sample: true, source: 'ASSEMBLY' });
    await button('重置')!.trigger('click');
    await flushPromises();
    expect(lastQuery()).toMatchObject({ exclude_sample: true, source: '' });
  });

  it('待入库按交仓合并，不带历史参数', async () => {
    await render('PENDING');
    expect(lastQuery()).toMatchObject({ status: 'PENDING', group_pending: true });
    expect(lastQuery().warehouse_history).toBeUndefined();
    expect(lastQuery().group_by_submission).toBeUndefined();
  });

  it('从计划打开时只看该计划，点查看全部后去掉来源限制并保留页签', async () => {
    await render('PENDING', { tab: 'pending', schedule_product_id: 'plan-1', product_line_id: 'line-1' });
    expect(lastQuery()).toMatchObject({ schedule_product_id: 'plan-1', product_line_id: 'line-1' });
    await button('查看全部')!.trigger('click');
    await flushPromises();
    expect(lastQuery().schedule_product_id).toBeUndefined();
    expect(lastQuery().product_line_id).toBeUndefined();
    expect(router.currentRoute.value.query).toEqual({ tab: 'pending' });
    expect(button('查看全部')).toBeUndefined();
  });

  it('换仓库时清空库区并重新查询', async () => {
    await render('CONFIRMED', { warehouse_id: 'w1', zone_id: 'z1' });
    expect(lastQuery()).toMatchObject({ warehouse_id: 'w1', zone_id: 'z1' });
    await choose(wrapper.findAllComponents(ElSelect)[0], 'w2');
    expect(lastQuery()).toMatchObject({ warehouse_id: 'w2', zone_id: undefined });
  });
});

describe('入库详情数量单位', () => {
  const listed = { id: 'receipt-1', receipt_number: 'CPRK-1', source_type: 'PRODUCTION_ORDER', status: 'CONFIRMED' };
  async function openDetail(detail: Record<string, unknown>) {
    api.records.mockResolvedValue({ items: [listed], total: 1 });
    api.detail.mockResolvedValue({ ...listed, ...detail });
    await render('CONFIRMED');
    await wrapper.get('[data-action="view"]').trigger('click');
    await flushPromises();
    expect(api.detail).toHaveBeenCalledExactlyOnceWith('receipt-1');
  }

  it.each(['张', '个'])('使用记录的%s单位区分数量、整箱和箱位', async unit => {
    await openDetail({
      task_number_snapshot: 'SC-1',
      unit_name: unit,
      received_quantity: 2001,
      quantity_per_box: 4,
      box_count: 500,
      tail_quantity: 1,
      occupied_box_slots: 501,
      received_before: 0,
      received_after: 2001,
      maximum_receivable: 2100
    });
    expect(wrapper.get('[data-testid="record-title"]').text()).toBe('SC-1');
    expect(wrapper.get('[data-testid="record-facts"]').text()).toContain('CPRK-1');
    const packaging = wrapper.get('[data-testid="packaging-facts"]').text();
    expect(packaging).toContain(`4 ${unit}/箱`);
    expect(packaging).toContain('500 箱');
    expect(packaging).toContain(`1 ${unit}`);
    expect(packaging).toContain('501 箱位');
    expect(wrapper.get('[data-testid="received-summary"]').text()).toMatch(
      new RegExp(`入库前 0 ${unit}，本次 2,?001 ${unit}`)
    );
  });

  it('没有包装信息时保持未计算', async () => {
    await openDetail({
      unit_name: '张',
      quantity_per_box: null,
      box_count: null,
      tail_quantity: null,
      occupied_box_slots: null
    });
    expect(
      wrapper
        .get('[data-testid="packaging-facts"]')
        .text()
        .match(/未计算/g)
    ).toHaveLength(4);
  });
});

describe('待入库确认', () => {
  const members = ['藏青', '深灰'].map((actual_color, i) => ({
    id: `id-${i}`,
    actual_color,
    product_name_snapshot: '扶手椅',
    receipt_number: `R-${i}`,
    source_type: 'ASSEMBLY',
    task_number_snapshot: 'HT-TEST',
    received_quantity: 3 + i,
    unit_name: '张',
    status: 'PENDING',
    etag: `tag-${i}`,
    can_delete: i === 1
  }));
  const group = () => ({ ...members[0], can_delete: false, batch_items: members, received_quantity: 7 });

  it('已入库两色只读查看，保留原单和每个位置', async () => {
    const batch = members.map((item, index) => ({
      ...item,
      status: 'CONFIRMED',
      can_delete: false,
      warehouse_name: '成品仓',
      zone_name: index ? '二楼' : '一楼',
      location_number: `A-${index}`,
      quantity_per_box: 4
    }));
    api.records.mockResolvedValueOnce({
      items: [{ ...batch[0], batch_items: batch, received_quantity: 7 }],
      total: 1
    });
    await render('CONFIRMED');
    expect(wrapper.findAll('tbody tr')).toHaveLength(1);
    expect(wrapper.get('.product-list-summary__count').text()).toBe('+1');
    await wrapper.get('[data-action="view"]').trigger('click');
    await flushPromises();
    const details = wrapper.findAll('[data-testid="finished-batches"] tbody tr');
    expect(details).toHaveLength(2);
    expect(details[0].text()).toContain('R-0');
    expect(details[1].text()).toContain('深灰');
    expect(details[1].text()).toContain('二楼');
    expect(details[1].text()).toContain('A-1');
    expect(wrapper.find('[data-testid="submit-placement"]').exists()).toBe(false);
    expect(button('删除')).toBeUndefined();
    expect(api.placements).not.toHaveBeenCalled();
    api.detail.mockResolvedValueOnce(batch[1]);
    await details[1].get('button').trigger('click');
    expect(api.detail).toHaveBeenCalledWith('id-1');
  });

  async function openBatch() {
    api.placements.mockResolvedValue(placements);
    api.records.mockResolvedValueOnce({ items: [group()], total: 1 });
    await render();
    await wrapper.get(confirmButton).trigger('click');
    await flushPromises();
    const form = wrapper.get('[data-testid="placement-form"]');
    return { selects: form.findAllComponents(ElSelect), boxes: form.findAll('[aria-label="每箱数量"]') };
  }

  it('一次交仓一行，统一填库位和箱数，单改深灰后只发一次确认', async () => {
    const { selects, boxes } = await openBatch();
    expect(wrapper.get('.product-list-summary__label').text()).toBe('藏青');
    expect(wrapper.get('.product-list-summary__count').text()).toBe('+1');
    expect(selects).toHaveLength(9);
    await choose(selects[0], 'wh');
    await choose(selects[1], 'zone');
    await choose(selects[2], 'L1');
    await boxes[0].setValue('3');
    expect(selects[8].props('modelValue')).toBe('L1');
    selects[8].vm.$emit('update:modelValue', 'L2');
    await boxes[2].setValue('2');
    await wrapper.get('[data-testid="submit-placement"]').trigger('click');
    await flushPromises();
    expect(api.batch).toHaveBeenCalledExactlyOnceWith([
      { id: 'id-0', etag: 'tag-0', location_id: 'L1', quantity_per_box: 3 },
      { id: 'id-1', etag: 'tag-1', location_id: 'L2', quantity_per_box: 2 }
    ]);
    expect(api.confirm).not.toHaveBeenCalled();
    expect(wrapper.find('[role="dialog"]').exists()).toBe(false);
    expect(api.records).toHaveBeenCalledTimes(2);
  });

  it('某个颜色每箱数量不对时指明颜色，不提交；留空按空值提交', async () => {
    const { selects, boxes } = await openBatch();
    await choose(selects[0], 'wh');
    await choose(selects[1], 'zone');
    await choose(selects[2], 'L1');
    await boxes[2].setValue('0');
    await wrapper.get('[data-testid="submit-placement"]').trigger('click');
    await flushPromises();
    expect(wrapper.get('[role="dialog"]').text()).toContain('深灰 · 每箱数量必须为正整数，或留空。');
    expect(api.batch).not.toHaveBeenCalled();
    await boxes[2].setValue('');
    await wrapper.get('[data-testid="submit-placement"]').trigger('click');
    await flushPromises();
    expect(api.batch.mock.calls[0][0].map((item: any) => item.quantity_per_box)).toEqual([null, null]);
  });

  it('只有查看和删除权限时可以查看各颜色的原单，不能分配库位或确认', async () => {
    permissions.clear();
    permissions.add('inventory.view_finishedgoodsreceipt');
    permissions.add('inventory.delete_finishedgoodsreceipt');
    api.records.mockResolvedValueOnce({ items: [group()], total: 1 });
    await render();
    await wrapper.get('[data-action="view"]').trigger('click');
    await flushPromises();
    const table = wrapper.get('[data-testid="finished-batches"]');
    expect(table.text()).toContain('深灰');
    expect(table.findAll('tbody tr')).toHaveLength(2);
    expect(table.findAll('[data-testid="delete-batch-item"]')).toHaveLength(1);
    expect(api.placements).not.toHaveBeenCalled();
    expect(wrapper.text()).not.toContain('确认入库');
    await table.get('[data-testid="delete-batch-item"]').trigger('click');
    await flushPromises();
    expect(api.remove).toHaveBeenCalledExactlyOnceWith('id-1', 'tag-1');
    expect(wrapper.find('[role="dialog"]').exists()).toBe(false);
    expect(api.records).toHaveBeenCalledTimes(2);
  });

  const single = (existing: boolean) => ({
    id: 'receipt-1',
    receipt_number: 'CPRK-001',
    source_type: 'ASSEMBLY',
    source_type_display: '装配入库',
    received_quantity: 30,
    unit_name: '件',
    status: 'PENDING',
    task_number_snapshot: 'SC-1',
    item_number_snapshot: 'P-1',
    product_code_snapshot: 'PC-1',
    product_name_snapshot: '产品',
    specification_snapshot: '',
    actual_color: '',
    warehouse_id: existing ? 'wh' : null,
    zone_id: existing ? 'zone' : null,
    location_id: existing ? 'L1' : null,
    location_number: existing ? 'L1' : null,
    receipt_date: '2026-10-22',
    etag: '"v1"'
  });

  it.each([false, true])('打开待入库单后分配位置并确认（已有库位 %s）', async existing => {
    api.records.mockResolvedValueOnce({ items: [single(existing)], total: 1 });
    api.placements.mockResolvedValue(placements);
    await render();
    expect(wrapper.text()).toContain('待入库');
    expect(wrapper.get('tbody td strong').text()).toBe('SC-1');
    expect(wrapper.get('tbody td').text()).toContain('CPRK-001');
    await wrapper.get(confirmButton).trigger('click');
    await flushPromises();
    expect(api.confirm).not.toHaveBeenCalled();
    expect(wrapper.get('[data-testid="placement-facts"]').text()).toContain('30 件');
    const selects = wrapper.get('[data-testid="placement-form"]').findAllComponents(ElSelect);
    expect(selects.map((select: VueWrapper<any>) => select.props('modelValue'))).toEqual(
      existing ? ['wh', 'zone', 'L1'] : ['', '', '']
    );
    if (!existing) {
      expect(wrapper.get('[data-testid="submit-placement"]').attributes('disabled')).toBeDefined();
      await choose(selects[0], 'wh');
      await choose(selects[1], 'zone');
      await choose(selects[2], 'L1');
    }
    await wrapper.get('[aria-label="每箱数量"]').setValue('10');
    await wrapper.get('[data-testid="submit-placement"]').trigger('click');
    await flushPromises();
    expect(api.confirm).toHaveBeenCalledExactlyOnceWith(
      'receipt-1',
      { location_id: 'L1', quantity_per_box: 10 },
      '"v1"'
    );
  });

  it('确认失败时弹窗不关，原因留在弹窗里', async () => {
    api.records.mockResolvedValueOnce({ items: [single(true)], total: 1 });
    api.placements.mockResolvedValue(placements);
    api.confirm.mockRejectedValue(new Error('network'));
    await render();
    await wrapper.get(confirmButton).trigger('click');
    await flushPromises();
    await wrapper.get('[data-testid="submit-placement"]').trigger('click');
    await flushPromises();
    expect(wrapper.get('[role="dialog"]').text()).toContain('确认入库失败，请重试。');
    expect(api.records).toHaveBeenCalledTimes(1);
  });
});

describe('待入库删除', () => {
  const pending = {
    id: 'receipt-1',
    receipt_number: 'CPRK-001',
    source_type: 'ASSEMBLY',
    source_type_display: '装配入库',
    received_quantity: 10,
    unit_name: '件',
    status: 'PENDING',
    product_name_snapshot: '产品',
    can_delete: true,
    etag: '"v1"'
  };
  beforeEach(() => {
    permissions.clear();
    permissions.add('inventory.view_finishedgoodsreceipt');
    permissions.add('inventory.delete_finishedgoodsreceipt');
  });

  it('普通仓管只有查看与删除权限也可读取记录并操作删除，不依赖计划或新增权限', async () => {
    api.records.mockResolvedValue({ items: [pending], total: 1 });
    await render();
    expect(api.records).toHaveBeenCalledOnce();
    expect(wrapper.find(deleteButton).exists()).toBe(true);
    expect(wrapper.find(confirmButton).exists()).toBe(false);
  });

  it('只有后台授权的待入库记录显示删除，已入库不显示', async () => {
    const items = [
      pending,
      { ...pending, id: 'forbidden', can_delete: false },
      { ...pending, id: 'confirmed', status: 'CONFIRMED' }
    ];
    api.records.mockResolvedValue({ items, total: 3 });
    await render();
    expect(wrapper.findAll(deleteButton)).toHaveLength(1);
  });

  it('已入库历史页即使后台返回可删除也不给删除和确认', async () => {
    permissions.add('inventory.confirm_finishedgoodsreceipt');
    api.records.mockResolvedValue({ items: [pending], total: 1 });
    await render('CONFIRMED');
    expect(wrapper.find('[data-action="view"]').exists()).toBe(true);
    expect(wrapper.find(deleteButton).exists()).toBe(false);
    expect(wrapper.find(confirmButton).exists()).toBe(false);
  });

  it('同时能确认时，确认入库在外面，删除收在更多里', async () => {
    permissions.add('inventory.confirm_finishedgoodsreceipt');
    api.records.mockResolvedValueOnce({ items: [pending], total: 1 });
    await render();
    expect(wrapper.find(confirmButton).exists()).toBe(true);
    wrapper.getComponent(ElDropdown).vm.$emit('command', 'delete');
    await flushPromises();
    expect(api.remove).toHaveBeenCalledExactlyOnceWith('receipt-1', '"v1"');
  });

  it('确认删除后携带记录版本并重新读取记录', async () => {
    api.records.mockResolvedValueOnce({ items: [pending], total: 1 });
    await render();
    await wrapper.get(deleteButton).trigger('click');
    await flushPromises();
    expect(ElMessageBox.confirm).toHaveBeenCalledWith(
      '确定删除待入库单“CPRK-001”？删除后可重新提交入库。',
      '删除待入库记录',
      expect.any(Object)
    );
    expect(api.remove).toHaveBeenCalledWith('receipt-1', '"v1"');
    expect(api.records).toHaveBeenCalledTimes(2);
    expect(wrapper.find(deleteButton).exists()).toBe(false);
  });

  it('删掉本页最后一条后回到上一页', async () => {
    let settle: (value: unknown) => void = () => {};
    api.records.mockResolvedValueOnce({ items: [pending], total: 60 });
    await render('PENDING', { page: '2' });
    expect(wrapper.getComponent(ElPagination).props('currentPage')).toBe(2);
    api.records.mockReturnValueOnce(
      new Promise(resolve => {
        settle = resolve;
      })
    );
    await wrapper.get(deleteButton).trigger('click');
    await flushPromises();
    settle({ items: [pending], total: 50 });
    await flushPromises();
    expect(lastQuery().page).toBe(1);
  });

  it('缺少记录版本时不发删除请求，重新读取并提示', async () => {
    api.records.mockResolvedValue({ items: [{ ...pending, etag: '' }], total: 1 });
    await render();
    await wrapper.get(deleteButton).trigger('click');
    await flushPromises();
    expect(api.remove).not.toHaveBeenCalled();
    expect(api.records).toHaveBeenCalledTimes(2);
    expect(wrapper.text()).toContain('记录版本缺失，请刷新后重试。');
  });

  it('取消删除时不发删除请求', async () => {
    api.records.mockResolvedValue({ items: [pending], total: 1 });
    vi.mocked(ElMessageBox.confirm).mockRejectedValue('cancel');
    await render();
    await wrapper.get(deleteButton).trigger('click');
    await flushPromises();
    expect(api.remove).not.toHaveBeenCalled();
    expect(api.records).toHaveBeenCalledTimes(1);
  });

  it.each([404, 409, 412])('删除遇到%s保留后端错误并刷新记录', async status => {
    api.records
      .mockResolvedValueOnce({ items: [pending], total: 1 })
      .mockResolvedValue({ items: [{ ...pending, status: 'CONFIRMED', can_delete: false }], total: 1 });
    const failure = new AxiosError('conflict');
    failure.response = { status, data: { error: { message: '记录已被确认，不能删除。' } } } as never;
    api.remove.mockRejectedValue(failure);
    await render();
    await wrapper.get(deleteButton).trigger('click');
    await flushPromises();
    expect(api.records).toHaveBeenCalledTimes(2);
    expect(wrapper.text()).toContain('记录已被确认，不能删除。');
    expect(wrapper.find(deleteButton).exists()).toBe(false);
  });
});

describe('不在任务单里的入库', () => {
  const offTask = (id: string, changes = {}) => ({
    id,
    receipt_number: `CPRK-${id}`,
    source_type: 'OFF_TASK',
    source_type_display: '不在任务单里',
    status: 'CONFIRMED',
    task_number_snapshot: 'OLD-1',
    product_name_snapshot: '沙滩椅',
    received_quantity: 5,
    unit_name: '张',
    etag: `"${id}"`,
    can_delete: true,
    ...changes
  });

  it('已入库的填错了能删，出过库的没有删除', async () => {
    api.records.mockResolvedValue({ items: [offTask('a'), offTask('b', { can_delete: false })], total: 2 });
    await render('CONFIRMED');
    expect(wrapper.findAll(deleteButton)).toHaveLength(1);
    await wrapper.get(deleteButton).trigger('click');
    await flushPromises();
    expect(vi.mocked(ElMessageBox.confirm).mock.calls[0][0]).toContain('库存同时减掉 5 张');
    expect(api.removeOffTask).toHaveBeenCalledExactlyOnceWith('a', '"a"');
    expect(api.remove).not.toHaveBeenCalled();
    expect(api.records).toHaveBeenCalledTimes(2);
  });

  it('一次入了几行的，点查看列出每行，可以单独删一行', async () => {
    const items = [offTask('a'), offTask('b', { can_delete: false })];
    api.records.mockResolvedValue({ items: [{ ...items[0], can_delete: false, batch_items: items }], total: 1 });
    await render('CONFIRMED');
    await wrapper.get('[data-action="view"]').trigger('click');
    await flushPromises();
    expect(wrapper.get('[data-testid="placement-facts"]').text()).toContain('原单号');
    expect(api.placements).not.toHaveBeenCalled();
    const buttons = wrapper.findAll('[data-testid="delete-batch-item"]');
    expect(buttons).toHaveLength(1);
    await buttons[0].trigger('click');
    await flushPromises();
    expect(api.removeOffTask).toHaveBeenCalledExactlyOnceWith('a', '"a"');
    expect(wrapper.find('[role="dialog"]').exists()).toBe(false);
  });
});

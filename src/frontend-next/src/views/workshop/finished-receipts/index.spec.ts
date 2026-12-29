import { flushPromises, mount } from '@vue/test-utils';
import type { VueWrapper } from '@vue/test-utils';
import { createMemoryHistory, createRouter } from 'vue-router';
import type { Router } from 'vue-router';
import ElementPlus, { ElMessageBox, ElNotification } from 'element-plus';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { bubble, guideAction, sayGuide } from '@/test/guide';
import { button } from '@/test/list-page';
import FinishedReceipts from './index.vue';

const access = vi.hoisted(() => ({ permissions: [] as string[] }));
vi.mock('@/stores/auth', () => ({
  useAuthStore: () => ({ user: {}, hasPermission: (code: string) => access.permissions.includes(code) })
}));
const api = vi.hoisted(() => ({ records: vi.fn(), detail: vi.fn(), remove: vi.fn() }));
vi.mock('@/api/finishedReceipts', () => ({
  fetchFinishedRecords: api.records,
  fetchFinishedRecord: api.detail,
  deleteAssemblyReceiptRecord: api.remove
}));

const receipt = {
  id: 'receipt-1',
  receipt_number: 'CPRK-001',
  source_type: 'ASSEMBLY',
  source_type_display: '装配入库',
  status: 'PENDING',
  can_delete: true,
  received_quantity: 3,
  unit_name: '套',
  task_number_snapshot: 'HT-001'
};

let wrapper: VueWrapper;
let router: Router;
async function open(url = '/list') {
  router = createRouter({
    history: createMemoryHistory(),
    routes: [{ path: '/list', component: { render: () => null } }]
  });
  await router.push(url);
  wrapper = mount(FinishedReceipts, {
    attachTo: document.body,
    global: {
      plugins: [router, ElementPlus],
      stubs: {
        AppWindowDialog: {
          props: ['modelValue'],
          template: '<section v-if="modelValue" role="dialog"><slot /><slot name="footer" /></section>'
        }
      }
    }
  });
  await flushPromises();
}
const lastQuery = () => api.records.mock.lastCall![0];
async function view() {
  await wrapper.get('[data-testid="view-finished-receipt"]').trigger('click');
  await flushPromises();
}

beforeEach(() => {
  vi.resetAllMocks();
  access.permissions = [];
  api.records.mockResolvedValue({ items: [receipt], total: 1 });
});
afterEach(() => wrapper.unmount());

describe('车间成品入库记录', () => {
  it('仅查询装配入库，保留查看并隐藏仓库操作', async () => {
    await open();
    expect(wrapper.get('h1').text()).toBe('成品入库记录');
    const row = wrapper.get('.el-table__row');
    expect(row.findAll('button').map(item => item.text())).toEqual(['查看']);
    for (const text of ['HT-001', 'CPRK-001', '装配入库', '3 套', '待分配', '待入库'])
      expect(row.text()).toContain(text);
    expect(wrapper.text()).not.toContain('确认入库');
    expect(wrapper.text()).not.toContain('删除');
    expect(lastQuery()).toMatchObject({ source: 'ASSEMBLY', exclude_sample: true, group_by_submission: true });
    expect(lastQuery()).not.toHaveProperty('group_pending');
    expect(lastQuery()).not.toHaveProperty('status');
  });

  it('首次读取和筛选重置都排除样品，重置清掉带来的仓库条件', async () => {
    await open('/list?q=旧条件&warehouse_id=wh&zone_id=zone');
    expect(lastQuery()).toMatchObject({ exclude_sample: true, q: '旧条件', warehouse_id: 'wh', zone_id: 'zone' });
    await button(wrapper, '重置').trigger('click');
    await flushPromises();
    expect(lastQuery()).toMatchObject({ exclude_sample: true, source: 'ASSEMBLY', q: '' });
    expect(lastQuery().warehouse_id).toBeUndefined();
    expect(lastQuery().zone_id).toBeUndefined();
  });

  it('从装配计划进来只看该计划，可以改看全部', async () => {
    await open('/list?schedule_product_id=plan-1&product_line_id=line-1');
    expect(lastQuery()).toMatchObject({ schedule_product_id: 'plan-1', product_line_id: 'line-1' });
    await button(wrapper, '查看全部').trigger('click');
    await flushPromises();
    expect(lastQuery().schedule_product_id).toBeUndefined();
    expect(router.currentRoute.value.query).toEqual({});
    expect(wrapper.text()).not.toContain('查看全部');
  });

  it('换一个生产任务打开时按新任务查询，不沿用上一次的筛选', async () => {
    await open('/list?production_task_id=task-1&q=椅');
    await router.push('/list?production_task_id=task-2');
    await flushPromises();
    expect(lastQuery()).toMatchObject({ production_task_id: 'task-2', q: '', page: 1 });
    expect(router.currentRoute.value.query).toEqual({ production_task_id: 'task-2' });
  });

  it('合并行有几种单位时逐个列出', async () => {
    api.records.mockResolvedValue({
      items: [{ ...receipt, received_quantity: null, quantity_totals: { 张: 3, 套: 4 } }],
      total: 1
    });
    await open();
    expect(wrapper.get('.el-table__row').text()).toContain('3 张、4 套');
  });
});

describe('成品入库详情数量单位', () => {
  it.each(['张', '个'])('使用记录的%s单位区分数量、整箱和箱位', async unit => {
    api.detail.mockResolvedValue({
      ...receipt,
      receipt_number: 'CPRK-1',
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
    await open();
    await view();
    expect(api.detail).toHaveBeenCalledWith('receipt-1');
    expect(wrapper.get('[data-testid="record-title"]').text()).toBe('SC-1');
    const facts = wrapper.get('[data-testid="record-facts"]');
    expect(facts.get('dt').text()).toBe('入库单号');
    expect(facts.get('dd').text()).toBe('CPRK-1');
    const packaging = wrapper.get('[data-testid="packaging-facts"]');
    expect(packaging.findAll('dd').map(item => item.text())).toEqual([
      `4 ${unit}/箱`,
      '500 箱',
      `1 ${unit}`,
      '501 箱位'
    ]);
    expect(wrapper.get('[data-testid="received-summary"]').text()).toBe(
      `本单入库前 0 ${unit}，本次 2,001 ${unit}，入库后累计 2,001 ${unit}；该订单产品上限 2,100 ${unit}。`
    );
  });

  it('没有包装信息时保持未计算', async () => {
    api.detail.mockResolvedValue({
      ...receipt,
      quantity_per_box: null,
      box_count: null,
      tail_quantity: null,
      occupied_box_slots: null
    });
    await open();
    await view();
    const packaging = wrapper.get('[data-testid="packaging-facts"]');
    expect(packaging.findAll('dt').map(item => item.text())).toEqual(['每箱数量', '整箱数', '尾数', '占用箱位']);
    expect(packaging.findAll('dd').map(item => item.text())).toEqual(['未计算', '未计算', '未计算', '未计算']);
    expect(wrapper.find('[data-testid="received-summary"]').exists()).toBe(false);
  });
});

describe('一次交多个颜色', () => {
  const members = ['藏青', '深灰'].map((color, index) => ({
    ...receipt,
    id: `id-${index}`,
    actual_color: color,
    product_name_snapshot: '扶手椅',
    receipt_number: `R-${index}`,
    etag: '"v1"',
    received_quantity: 3 + index,
    unit_name: '张'
  }));

  it('已入库两色只读查看，保留原单和每个位置', async () => {
    const batch = members.map((item, index) => ({
      ...item,
      status: 'CONFIRMED',
      warehouse_name: '成品仓',
      zone_name: index ? '二楼' : '一楼',
      location_number: `A-${index}`,
      quantity_per_box: 4
    }));
    api.records.mockResolvedValue({ items: [{ ...batch[0], batch_items: batch, received_quantity: 7 }], total: 1 });
    await open();
    expect(wrapper.findAll('.el-table__row')).toHaveLength(1);
    expect(wrapper.get('.product-list-summary__count').text()).toBe('+1');
    await view();
    const details = wrapper.get('[data-testid="finished-batches"]').findAll('.el-table__row');
    expect(details).toHaveLength(2);
    expect(details[0].text()).toContain('R-0');
    for (const text of ['深灰', '二楼', 'A-1']) expect(details[1].text()).toContain(text);
    expect(wrapper.text()).not.toContain('确认入库');
    expect(api.detail).not.toHaveBeenCalled();
    api.detail.mockResolvedValue(batch[1]);
    await details[1].get('button').trigger('click');
    expect(api.detail).toHaveBeenCalledWith('id-1');
  });

  it('待入库的可以查看各颜色的原单，不能分配库位、确认；填错的那一张自己能删', async () => {
    api.records.mockResolvedValue({
      items: [{ ...members[0], batch_items: members, received_quantity: 7 }],
      total: 1
    });
    await open();
    await view();
    const table = wrapper.get('[data-testid="finished-batches"]');
    expect(table.findAll('.el-table__row')).toHaveLength(2);
    expect(table.text()).toContain('深灰');
    expect(table.text()).not.toContain('库位');
    expect(wrapper.text()).not.toContain('确认入库');
    const confirm = vi.spyOn(ElMessageBox, 'confirm').mockResolvedValue('confirm' as never);
    await table.findAll('[data-testid="remove-receipt"]')[1]!.trigger('click');
    await flushPromises();
    expect(confirm.mock.lastCall![0]).toContain('R-1');
    expect(api.remove).toHaveBeenCalledExactlyOnceWith('id-1', '"v1"');
    expect(wrapper.find('[data-testid="finished-batches"]').exists()).toBe(false);
    expect(api.records).toHaveBeenCalledTimes(2);
  });
});

describe('教我删填错的入库', () => {
  const start = async () => {
    access.permissions = ['inventory.delete_finishedgoodsreceipt'];
    await open();
    await button(wrapper, '教我删填错的入库').trigger('click');
    await sayGuide('点它后面的「查看」');
  };

  it('带着找到那张、删掉，删完引导结束', async () => {
    const notify = vi.spyOn(ElNotification, 'success').mockReturnValue({ close: vi.fn() } as never);
    let answer!: (value: never) => void;
    vi.spyOn(ElMessageBox, 'confirm').mockReturnValue(new Promise(resolve => {
        answer = resolve;
      }) as never);
    await start();
    api.detail.mockResolvedValue({ ...receipt, etag: '"v1"' });
    await view();
    await sayGuide('点「删除」');
    await wrapper.get('[data-testid="remove-receipt"]').trigger('click');
    await sayGuide('确定是这张');
    answer('confirm' as never);
    await flushPromises();
    expect(api.remove).toHaveBeenCalledWith('receipt-1', '"v1"');
    expect(notify).toHaveBeenCalledWith(expect.objectContaining({ title: '删掉了' }));
    expect(bubble().exists()).toBe(false);
  });

  it('仓库已经收了的说清该找谁，没有删除按钮', async () => {
    await start();
    api.detail.mockResolvedValue({ ...receipt, status: 'CONFIRMED', can_delete: false });
    await view();
    await sayGuide('仓库已经收了这张单，车间删不了');
    expect(wrapper.find('[data-testid="remove-receipt"]').exists()).toBe(false);
    await guideAction('知道了');
    expect(bubble().exists()).toBe(false);
  });

  it('没有删除权限的不显示这项引导', async () => {
    await open();
    expect(wrapper.text()).not.toContain('教我删填错的入库');
  });
});

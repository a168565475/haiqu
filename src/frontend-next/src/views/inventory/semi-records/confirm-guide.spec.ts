import { flushPromises, mount } from '@vue/test-utils';
import type { VueWrapper } from '@vue/test-utils';
import { createMemoryHistory, createRouter } from 'vue-router';
import ElementPlus, { ElNotification, ElSelect } from 'element-plus';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { bubble, guideAction, guideList, page, sayGuide } from '@/test/guide';
import type { SemiReceiptRecord } from '@/types/internalReceipt';
import SemiRecords from './index.vue';

const api = vi.hoisted(() => ({ list: vi.fn(), detail: vi.fn(), confirm: vi.fn(), batch: vi.fn() }));
vi.mock('@/api/internalReceipts', () => ({
  fetchSemiReceiptRecords: api.list,
  fetchSemiReceiptRecord: api.detail,
  confirmInternalReceiptRecord: api.confirm,
  confirmInternalReceiptBatch: api.batch,
  deleteInternalReceiptRecord: vi.fn()
}));
vi.mock('@/stores/auth', () => ({
  useAuthStore: () => ({ user: { id: 1, is_superuser: true }, hasPermission: () => true })
}));

const zones = [
  { id: 'z1', warehouse_id: 'w1', warehouse: '半成品仓', name: '一楼' },
  { id: 'z2', warehouse_id: 'w1', warehouse: '半成品仓', name: '二楼' }
];
const record = (id: string, extra: Partial<SemiReceiptRecord> = {}) =>
  ({
    id,
    receipt_number: id,
    source: 'INTERNAL',
    source_display: '厂内车缝',
    production_order: 'HT-1',
    product: '折叠椅',
    stage: '车缝完成',
    quantity: '20',
    unit: '套',
    receipt_date: '2026-12-24',
    status: 'PENDING',
    warehouse: '',
    zone: '',
    actor: '',
    remark: '',
    etag: '"1"',
    attributes: { part_name: '椅套', category: '', material: '', specification: '', color: '', unit_name: '套' },
    zones,
    ...extra
  }) as SemiReceiptRecord;

let wrapper: VueWrapper;
async function start(detail: SemiReceiptRecord) {
  api.list.mockResolvedValue({ items: [detail, record('done', { status: 'CONFIRMED' })], total: 2 });
  api.detail.mockResolvedValue(detail);
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [{ path: '/in', name: 'semi-receipt-records', component: { render: () => null } }]
  });
  await router.push('/in');
  wrapper = mount(SemiRecords, {
    attachTo: document.body,
    global: { plugins: [router, ElementPlus], stubs: { DirectSemiReceiptPicker: true } }
  });
  await flushPromises();
  await page
    .findAll('button')
    .find(button => button.text() === '教我确认入库')!
    .trigger('click');
  await vi.waitFor(() => expect(page.findAll('[data-testid="guide-task"]')).toHaveLength(1));
  await page.get('[data-testid="guide-task"]').trigger('click');
  await vi.waitFor(() => expect(bubble().exists()).toBe(true));
}
async function choose(label: string, value: string) {
  wrapper
    .findAllComponents(ElSelect)
    .find(item => item.props('ariaLabel') === label)!
    .vm.$emit('change', value);
  await flushPromises();
}

beforeEach(() => vi.clearAllMocks());
afterEach(() => {
  wrapper.unmount();
  document.body.innerHTML = '';
});

describe('教我确认半成品入库', () => {
  it('只列待入库的单；点数、选仓、选库区，由用户确认', async () => {
    const said = vi.spyOn(ElNotification, 'success').mockImplementation(() => ({ close: vi.fn() }));
    await start(record('RK-1'));
    expect(bubble().text()).toContain('把货点一遍');
    expect(guideList()).toEqual(['椅套：20 套']);
    await guideAction('数目都对');
    await sayGuide('放进哪个仓？');
    await choose('半成品仓', 'w1');
    await sayGuide('放在哪个库区？');
    await choose('库区', 'z2');
    await sayGuide('货放好了，就点「确认入库」');
    expect(bubble().text()).toContain('现在选的是 半成品仓 / 二楼');
    api.confirm.mockResolvedValue({});
    await page.get('[data-testid="confirm-receipt-in-detail"]').trigger('click');
    await flushPromises();
    expect(api.confirm).toHaveBeenCalledWith('RK-1', '"1"', 'z2');
    expect(said).toHaveBeenCalledWith(expect.objectContaining({ title: '入库办好了' }));
    expect(bubble().exists()).toBe(false);
  });

  it('裁剪几种颜色一起入库，库区自动带出时直接说放在哪', async () => {
    const item = (id: string, color: string) => record(id, { product_color: color, zone_id: 'z1' });
    await start(
      record('RK-1', { plan_category: 'CUTTING', zone_id: 'z1', batch_items: [item('a', '藏青'), item('b', '墨绿')] })
    );
    await guideAction('数目都对');
    await sayGuide('现在选的是 半成品仓 / 一楼，放别处就先改上面的');
  });
});

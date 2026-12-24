import { reactive } from 'vue';
import { DOMWrapper, flushPromises, mount } from '@vue/test-utils';
import type { VueWrapper } from '@vue/test-utils';
import { createPinia, setActivePinia } from 'pinia';
import ElementPlus, { ElNotification } from 'element-plus';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import WorkshopPlanList from './index.vue';

const planId = (index: number) => `00000000-0000-4000-8000-00000000000${index}`;
const api = vi.hoisted(() => ({ preview: vi.fn(), submit: vi.fn(), push: vi.fn(), replace: vi.fn() }));
const state = vi.hoisted(() => ({ route: null as unknown as { name: string; path: string; query: object } }));
vi.mock('vue-router', () => ({
  useRoute: () => state.route,
  useRouter: () => ({ push: api.push, replace: api.replace })
}));
vi.mock('@/stores/auth', () => ({
  useAuthStore: () => ({
    user: { id: 7, is_superuser: false },
    initialized: true,
    identityReady: true,
    identityGeneration: 0,
    identityRequestGeneration: 0,
    hasPermission: () => true
  })
}));
vi.mock('@/api/productionScheduling', () => ({
  fetchSchedulePlanCategories: vi.fn().mockResolvedValue(['ASSEMBLY']),
  fetchScheduleItems: vi.fn().mockResolvedValue({ data: [], meta: { total: 0 } })
}));
vi.mock('@/api/workshopReporting', () => ({ fetchPlanWageStatuses: vi.fn().mockResolvedValue([]) }));
vi.mock('@/api/inventory', () => ({ fetchInventoryOptions: vi.fn() }));
vi.mock('@/api/finishedReceipts', () => ({
  fetchAssemblyPreview: api.preview,
  submitAssemblyReceipt: api.submit,
  fetchWarehouseReceiptPreview: vi.fn(),
  submitWarehouseReceipt: vi.fn()
}));

const row = (index: number, color: string, remaining: number, extra = {}) => ({
  schedule_product_id: planId(index),
  task_number: 'HT-1',
  product_name: '折叠椅',
  actual_color: color,
  unit_name: '套',
  order_quantity: 500,
  order_maximum: 500,
  received_total: 0,
  confirmed_received_total: 0,
  remaining_receivable: remaining,
  reported_minimum: remaining,
  reporting_basis_ready: true,
  receipt_date: '2026-12-24',
  etag: '"1"',
  ...extra
});
const page = new DOMWrapper(document.body);
const bubble = () => page.find('[data-testid="step-guide"]');
let wrapper: VueWrapper;

async function open(guide = true) {
  window.history.replaceState({ guide }, '');
  state.route = reactive({
    name: 'workshop-assembly-plan',
    path: '/workshop/plans/assembly',
    query: { receipt_plan_id: planId(1) }
  });
  wrapper = mount(WorkshopPlanList, {
    attachTo: document.body,
    global: { plugins: [ElementPlus], stubs: { WageSchemeDetailDialog: true } }
  });
  await vi.waitFor(() => expect(page.find('.assembly-receipt-table').exists()).toBe(true));
  await flushPromises();
}
async function type(index: number, value: string) {
  const input = page.findAll<HTMLInputElement>('.assembly-receipt-table .quantity-cell input')[index]!;
  input.element.focus();
  await input.setValue(value);
  await input.trigger('keydown', { key: 'Enter' });
  await flushPromises();
}

beforeEach(() => {
  setActivePinia(createPinia());
  vi.clearAllMocks();
  sessionStorage.clear();
  document.body.innerHTML = '';
  api.submit.mockResolvedValue({ receipt_number: 'CPRK-1' });
});
afterEach(() => {
  wrapper.unmount();
  window.history.replaceState(null, '');
});

describe('教我成品入库', () => {
  it('一种颜色一种颜色填，填多的指出来，没有的跳过，核对后由用户提交', async () => {
    api.preview.mockResolvedValue({
      ...row(1, '藏青', 300),
      other_products: [row(2, '墨绿', 200), row(3, '黑色', 100)]
    });
    const notify = vi.spyOn(ElNotification, 'success').mockImplementation(() => ({ close: vi.fn() }));
    await open();
    await vi.waitFor(() => expect(bubble().text()).toContain('「藏青」这次入库多少套？'));
    await type(0, '301');
    expect(bubble().text()).toContain('「藏青」填得不对：最多可入库 300 套');
    await type(0, '300');
    expect(bubble().text()).toContain('「墨绿」这次入库多少套？');
    await page.get('.guide-action').trigger('click');
    await flushPromises();
    expect(bubble().text()).toContain('核对一下，对了就点「提交」');
    expect(page.get('[data-testid="guide-list"]').text()).toBe('藏青：300 套');
    await page.get('[data-testid="submit-finished-receipt"]').trigger('click');
    await flushPromises();
    expect(api.submit.mock.lastCall![0].lines).toEqual([{ schedule_product_id: planId(1), received_quantity: 300 }]);
    expect(notify).toHaveBeenCalledWith(expect.objectContaining({ title: '成品入库单交上去了' }));
    expect(bubble().exists()).toBe(false);
    expect(window.history.state.guide).toBe(false);
  });

  it('还没报工时说清原因，可以换一张单', async () => {
    api.preview.mockResolvedValue(row(1, '藏青', 0));
    await open();
    await vi.waitFor(() => expect(bubble().text()).toContain('每道工序都报了，才能入库'));
    await page.get('.guide-action').trigger('click');
    await flushPromises();
    expect(page.find('[data-testid="guide-task-picker"]').exists()).toBe(true);
  });

  it('平常打开入库窗口不出引导', async () => {
    api.preview.mockResolvedValue(row(1, '藏青', 300));
    await open(false);
    expect(bubble().exists()).toBe(false);
  });
});

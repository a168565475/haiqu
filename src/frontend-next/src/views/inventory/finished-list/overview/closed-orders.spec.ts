import { flushPromises, mount } from '@vue/test-utils';
import type { VueWrapper } from '@vue/test-utils';
import { createMemoryHistory, createRouter } from 'vue-router';
import ElementPlus, { ElMessage } from 'element-plus';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import FinishedOverview from './index.vue';
import { sampleOverview } from './overview-fixture';

const api = vi.hoisted(() => ({
  overview: vi.fn(),
  getLegacy: vi.fn(),
  patchLegacy: vi.fn()
}));
const auth = vi.hoisted(() => ({
  identityGeneration: 1,
  user: { is_superuser: false },
  hasPermission: vi.fn()
}));

vi.mock('@/stores/auth', () => ({ useAuthStore: () => auth }));
vi.mock('@/api/finishedOverview', () => ({
  fetchFinishedOverview: api.overview,
  fetchLegacyFinishedOrder: api.getLegacy,
  updateLegacyFinishedOrder: api.patchLegacy
}));

const closedOrder = {
  legacy_id: 'legacy-1',
  key: 'T8999',
  number: 'T8999',
  products: '测试旧款甲',
  ship_date: '2037-12-20',
  ordered: 1000,
  shipped: 100,
  stock: 500
};
let wrapper: VueWrapper;

async function render() {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [{ path: '/', component: FinishedOverview }]
  });
  wrapper = mount(FinishedOverview, {
    global: {
      plugins: [ElementPlus, router],
      stubs: {
        AppWindowDialog: {
          props: ['modelValue', 'title'],
          template: '<section v-if="modelValue" role="dialog">{{ title }}<slot /><slot name="footer" /></section>'
        }
      }
    }
  });
  await flushPromises();
}

beforeEach(() => {
  vi.resetAllMocks();
  auth.hasPermission.mockReturnValue(true);
  const data = sampleOverview({ closed_orders: [closedOrder], shipped: null });
  data.orders = data.orders.filter(order => order.key !== closedOrder.key);
  data.periods[0] = { key: 'late', orders: 0, need: 0, ready: 0, short: 0 };
  api.overview.mockResolvedValue(data);
  vi.spyOn(ElMessage, 'success').mockReturnValue({} as never);
});

afterEach(() => {
  wrapper?.unmount();
  vi.restoreAllMocks();
});

describe('不再出的旧单', () => {
  it('没有不再出的单时不显示入口', async () => {
    api.overview.mockResolvedValue(sampleOverview({ shipped: null }));
    await render();
    expect(wrapper.find('.closed-orders').exists()).toBe(false);
  });

  it('能出库但不能改旧单时不显示入口', async () => {
    auth.hasPermission.mockImplementation((code: string) => code === 'inventory.add_finishedgoodsoutbound');
    await render();
    expect(wrapper.find('.outbound').exists()).toBe(true);
    expect(wrapper.find('.closed-orders').exists()).toBe(false);
    expect(wrapper.text()).not.toContain(closedOrder.number);
  });

  it('默认收起，展开后切到没有待出单的时段仍显示原来的单', async () => {
    await render();
    const toggle = wrapper.get('.plan .closed-orders-toggle');
    expect(toggle.text()).toBe('不再出的 1 张');
    expect(toggle.attributes('aria-expanded')).toBe('false');
    expect(wrapper.find('.closed-orders li').exists()).toBe(false);
    await toggle.trigger('click');
    const row = wrapper.get('.closed-orders li');
    expect(row.text().replace(/\s/g, '')).toBe('T8999测试旧款甲订了1,000已出100在库500改日期');
    await wrapper.findAll('.periods button')[2].trigger('click');
    expect(wrapper.text()).toContain('这段时间没有要出的货');
    expect(wrapper.get('.closed-orders li').text()).toContain(closedOrder.number);
    await wrapper.get('.closed-orders-toggle').trigger('click');
    expect(wrapper.find('.closed-orders li').exists()).toBe(false);
  });

  it('改日期打开原弹窗，取消不再出了并保存后回到原时段', async () => {
    const data = {
      id: closedOrder.legacy_id,
      order_number: closedOrder.number,
      order_quantity: closedOrder.ordered,
      ship_date: closedOrder.ship_date,
      closed: true,
      note: ''
    };
    api.getLegacy.mockResolvedValue({ data, etag: '"v1"' });
    api.patchLegacy.mockResolvedValue({ data: { ...data, closed: false }, etag: '"v2"' });
    await render();
    await wrapper.findAll('.periods button')[0].trigger('click');
    await wrapper.get('.closed-orders-toggle').trigger('click');
    await wrapper.get('.closed-orders li button').trigger('click');
    await flushPromises();
    expect(api.getLegacy).toHaveBeenCalledWith(closedOrder.legacy_id);
    const dialog = wrapper.get('[role="dialog"]');
    expect(dialog.text()).toContain('改日期 · T8999');
    const checkbox = dialog.get('input[type="checkbox"]');
    expect(checkbox.element).toHaveProperty('checked', true);
    await checkbox.setValue(false);
    api.overview.mockResolvedValue(sampleOverview({ shipped: null }));
    const save = dialog.findAll('button').find(btn => btn.text() === '保存')!;
    await save.trigger('click');
    await flushPromises();
    expect(api.patchLegacy).toHaveBeenCalledWith(
      closedOrder.legacy_id,
      { ship_date: closedOrder.ship_date, order_quantity: closedOrder.ordered, closed: false },
      '"v1"'
    );
    expect(api.overview).toHaveBeenCalledTimes(2);
    expect(wrapper.find('.closed-orders').exists()).toBe(false);
    expect(wrapper.get('.order-row').text()).toContain(closedOrder.number);
  });
});

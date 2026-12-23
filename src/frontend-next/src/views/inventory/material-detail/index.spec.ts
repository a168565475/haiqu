import { flushPromises, mount } from '@vue/test-utils';
import { createMemoryHistory, createRouter } from 'vue-router';
import ElementPlus from 'element-plus';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import * as api from '@/api/inventory';
import MaterialDetail from './index.vue';

vi.mock('@/api/inventory', () => ({
  fetchMaterialInventorySummary: vi.fn(),
  fetchMaterialOrderIssues: vi.fn(),
  fetchMaterialOrderPurchases: vi.fn()
}));

const page = { template: '<div />' };
const router = createRouter({
  history: createMemoryHistory(),
  routes: [
    { path: '/stock/:stockItemId', component: page },
    { path: '/issues/:issueId', name: 'material-issue-detail', component: page }
  ]
});
const wrappers: Array<ReturnType<typeof mount>> = [];
async function render() {
  const wrapper = mount(MaterialDetail, { global: { plugins: [ElementPlus, router] } });
  wrappers.push(wrapper);
  await flushPromises();
  return wrapper;
}
beforeEach(async () => {
  vi.resetAllMocks();
  vi.mocked(api.fetchMaterialOrderIssues).mockResolvedValue([]);
  vi.mocked(api.fetchMaterialOrderPurchases).mockResolvedValue([]);
  await router.replace('/stock/stock?identity_key=current');
});
afterEach(() => wrappers.splice(0).forEach(wrapper => wrapper.unmount()));

it('切换采购页签和打开领料单都更新当前页面的路由', async () => {
  vi.mocked(api.fetchMaterialInventorySummary).mockResolvedValue({ zones: [] } as never);
  vi.mocked(api.fetchMaterialOrderIssues).mockResolvedValue([
    { material_issue_id: 'issue', issue_number: 'LL01' }
  ] as never);
  const wrapper = await render();
  expect(api.fetchMaterialInventorySummary).toHaveBeenCalledWith('stock', 'current');
  await wrapper.get('#tab-purchases').trigger('click');
  await flushPromises();
  expect(router.currentRoute.value.query).toEqual({ identity_key: 'current', tab: 'purchases' });
  await wrapper.get('#tab-issues').trigger('click');
  await flushPromises();
  await wrapper.get('#pane-issues a').trigger('click');
  await flushPromises();
  expect(router.currentRoute.value.fullPath).toBe('/issues/issue');
});

it('读取失败时给出原因，可以重新加载', async () => {
  vi.mocked(api.fetchMaterialInventorySummary).mockRejectedValueOnce(new Error('x'));
  const wrapper = await render();
  expect(wrapper.get('[role="alert"]').text()).toContain('材料库存详情加载失败');
  vi.mocked(api.fetchMaterialInventorySummary).mockResolvedValue({ material_name: '圆管', zones: [] } as never);
  await wrapper.get('[role="alert"] button').trigger('click');
  await flushPromises();
  expect(wrapper.get('h1').text()).toBe('圆管');
});

describe('库存数量与计量单位', () => {
  it.each(['个', '片'])('五金库存%s和KG独立展示，关联采购为KG、领料仍是原单位', async unit => {
    vi.mocked(api.fetchMaterialInventorySummary).mockResolvedValue({
      measurement_kind: 'HARDWARE_WEIGHT',
      current_quantity: '900',
      available_quantity: '800',
      weight_quantity: '3.9',
      available_weight_quantity: '3.4667',
      cumulative_inbound_quantity: '1000',
      cumulative_issued_quantity: '100',
      unit,
      zones: [
        {
          zone_id: 'zone',
          warehouse_number: 'CK01',
          warehouse_name: '材料仓',
          zone_name: '五金区',
          quality: 'AVAILABLE',
          quantity: '900',
          weight_quantity: '3.9'
        }
      ]
    } as never);
    vi.mocked(api.fetchMaterialOrderIssues).mockResolvedValue([
      { material_issue_id: 'issue', issue_number: 'LL01', issued_quantity: '100', unit }
    ] as never);
    vi.mocked(api.fetchMaterialOrderPurchases).mockResolvedValue([
      {
        purchase_order_id: 'order',
        purchase_order_number: 'CG01',
        purchase_quantity: '6',
        actual_inbound_quantity: '3.9',
        pending_inbound_quantity: '2.1',
        weight_unit: true,
        unit: 'KG'
      }
    ] as never);
    const wrapper = await render();
    const cards = wrapper.findAll('[data-testid="stock-card"]');
    expect(cards[0]!.text()).toContain(`900 ${unit}`);
    expect(cards[0]!.get('small').text()).toBe('3.9 kg');
    expect(cards[1]!.text()).toContain(`800 ${unit}`);
    expect(cards[1]!.get('small').text()).toBe('3.4667 kg');
    const purchaseText = wrapper.get('#pane-purchases').text();
    for (const text of ['6 kg', '3.9 kg', '2.1 kg']) expect(purchaseText).toContain(text);
    const issueText = wrapper.get('#pane-issues').text();
    expect(issueText).toContain(`100 ${unit}`);
    expect(issueText).not.toContain('kg');
    const zones = wrapper.get('[data-testid="stock-zones"]').text();
    expect(zones).toContain(`900 ${unit}`);
    expect(zones).toContain('3.9');
  });

  it.each(['个', '片'])('五金库存保留%s数量和公斤，历史缺重明确待核对', async unit => {
    vi.mocked(api.fetchMaterialInventorySummary).mockResolvedValue({
      measurement_kind: 'HARDWARE_WEIGHT',
      current_quantity: '900',
      available_quantity: '900',
      weight_quantity: null,
      cumulative_inbound_quantity: '1000',
      cumulative_issued_quantity: '100',
      unit,
      zones: []
    } as never);
    const wrapper = await render();
    const cards = wrapper.findAll('[data-testid="stock-card"]');
    expect(cards[0]!.get('strong').text()).toBe(`900 ${unit}`);
    expect(cards[0]!.get('small').text()).toBe('重量待核对');
    expect(cards[1]!.get('small').text()).toBe('重量待核对');
  });

  it('管材库存和订单到货只显示根数，包括有历史实重的库区', async () => {
    vi.mocked(api.fetchMaterialInventorySummary).mockResolvedValue({
      measurement_kind: 'PIPE',
      current_quantity: '10',
      available_quantity: '6',
      weight_quantity: '20',
      available_weight_quantity: '12.5',
      cumulative_inbound_quantity: '10',
      cumulative_issued_quantity: '0',
      unit: '根',
      zones: [
        { warehouse_name: '原料仓', zone_name: '管材区', quantity: '10', weight_quantity: '20', bar_weight_kg: '2' }
      ]
    } as never);
    vi.mocked(api.fetchMaterialOrderPurchases).mockResolvedValue([
      {
        purchase_order_number: 'CG01',
        production_task_number: 'HT26205',
        purchase_quantity: '12',
        actual_inbound_quantity: '9.6',
        pending_inbound_quantity: '2.4',
        weight_unit: true,
        unit: 'KG',
        bar_counts: { ordered: 5, accepted: 4, pending: 1 }
      }
    ] as never);
    const wrapper = await render();
    const cards = wrapper.findAll('[data-testid="stock-card"]');
    expect(cards[0]!.get('strong').text()).toBe('10 根');
    expect(cards[1]!.get('strong').text()).toBe('6 根');
    expect(wrapper.text()).not.toMatch(/kg|重量/i);
    const purchases = wrapper.get('#pane-purchases').text();
    for (const value of ['HT26205', '5 根', '4 根', '1 根']) expect(purchases).toContain(value);
  });
});

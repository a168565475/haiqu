import { flushPromises, mount } from '@vue/test-utils';
import type { VueWrapper } from '@vue/test-utils';
import { createMemoryHistory, createRouter } from 'vue-router';
import type { Router } from 'vue-router';
import { createPinia } from 'pinia';
import ElementPlus from 'element-plus';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import ProtectedAttachmentLink from '@/components/common/ProtectedAttachmentLink.vue';
import ProtectedImage from '@/components/common/ProtectedImage.vue';
import OutboundDetail from './index.vue';

const api = vi.hoisted(() => ({ detail: vi.fn() }));
vi.mock('@/api/inventory', () => ({ fetchFinishedGoodsOutbound: api.detail }));

const fixture = () => ({
  id: 'out-1',
  outbound_number: 'CK-TEST',
  shipment_date: '2026-10-21',
  responsible_name_snapshot: '测试负责人',
  loading_fee: '12.50',
  other_fee: '2.00',
  outbound_at: '',
  remark: '',
  lines: [
    {
      id: 'line-1',
      task_number_snapshot: 'SC-TEST',
      product_code_snapshot: 'CODE',
      product_name_snapshot: '测试产品',
      material_snapshot: '钢管',
      order_quantity: '10' as string | null,
      received_quantity: 6,
      outbound_quantity: 2,
      unit_name: '个',
      warehouse_name: '成品仓',
      location_number: 'A1',
      quantity_per_box: 2,
      box_count: 1,
      tail_quantity: 0
    }
  ],
  loading_images: [{ id: 'image-1', name: '装卸凭证', url: '/api/v1/test-image/' }]
});

let wrapper: VueWrapper;
let router: Router;
async function render() {
  const page = { template: '<div />' };
  router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/outbounds', name: 'finished-goods-outbounds', component: page },
      { path: '/outbounds/:outboundId', component: page }
    ]
  });
  await router.push('/outbounds/out-1?q=CODE');
  wrapper = mount(OutboundDetail, { global: { plugins: [createPinia(), ElementPlus, router] } });
  await flushPromises();
}
const click = async (text: string) => {
  await wrapper
    .findAll('button')
    .find(button => button.text() === text)!
    .trigger('click');
  await flushPromises();
};
function cell(row: number, name: string) {
  const index = wrapper.findAll('thead th').findIndex(item => item.text() === name);
  return wrapper.findAll('tbody tr')[row].findAll('td')[index].text();
}
const fact = (label: string) =>
  wrapper.findAll('dt').find(item => item.text() === label)!.element.nextElementSibling?.textContent;

beforeEach(() => {
  api.detail.mockReset();
  api.detail.mockResolvedValue(fixture());
});
afterEach(() => wrapper?.unmount());

it('详情展示产品数量、来源仓库、负责人、费用和装卸图片', async () => {
  const detail = fixture();
  const [line] = detail.lines;
  detail.lines.push(
    { ...line, id: 'line-2', task_number_snapshot: 'SC-OTHER', ...{ zone_name: '二楼', receipt_number: 'CPRK-002' } },
    { ...line, id: 'line-3' }
  );
  api.detail.mockResolvedValue(detail);
  await render();
  expect(api.detail).toHaveBeenCalledExactlyOnceWith('out-1');
  for (const text of ['CK-TEST', 'SC-TEST', '钢管']) expect(wrapper.text()).toContain(text);
  expect(fact('任务单号 / 原单号')).toBe('SC-TEST、SC-OTHER');
  expect(fact('出库负责人')).toBe('测试负责人');
  expect(fact('装卸费用')).toBe('12.5');
  expect(fact('其他费用')).toBe('2');
  expect(cell(0, '订单数量')).toBe('10 个');
  expect(cell(0, '入库数量')).toBe('6 个');
  expect(cell(0, '出库数量')).toBe('2 个');
  expect(cell(0, '仓库 / 库区 / 库位')).toBe('成品仓 / A1');
  expect(cell(0, '整箱 / 尾数')).toBe('1 / 0');
  expect(cell(1, '仓库 / 库区 / 库位')).toBe('成品仓 / 二楼 / A1');
  expect(cell(1, '来源入库批次')).toBe('CPRK-002');
  expect(wrapper.getComponent(ProtectedImage).props('src')).toBe('/api/v1/test-image/');
  expect(wrapper.getComponent(ProtectedAttachmentLink).props('src')).toBe('/api/v1/test-image/');
});

it('订单数量缺失显示空值，入库数量为零时仍显示真实零值', async () => {
  const detail = fixture();
  Object.assign(detail.lines[0], { order_quantity: null, received_quantity: 0 });
  api.detail.mockResolvedValue(detail);
  await render();
  expect(cell(0, '订单数量')).toBe('—');
  expect(cell(0, '入库数量')).toBe('0 个');
  expect(cell(0, '出库数量')).toBe('2 个');
});

it('无明细和图片时展示明细空状态，不生成附件链接', async () => {
  api.detail.mockResolvedValue({ ...fixture(), lines: [], loading_images: [] });
  await render();
  expect(wrapper.text()).toContain('暂无出库明细');
  expect(wrapper.text()).not.toContain('装卸图片');
  expect(wrapper.findComponent(ProtectedAttachmentLink).exists()).toBe(false);
});

it('刷新失败清空旧单据并显示错误，避免显示过期详情', async () => {
  await render();
  api.detail.mockRejectedValueOnce(new Error('network failed'));
  await click('刷新');
  expect(wrapper.text()).toContain('出货单读取失败');
  expect(wrapper.text()).not.toContain('CK-TEST');
});

it('返回出库记录时带回原来的筛选条件', async () => {
  await render();
  await click('返回出库记录');
  expect(router.currentRoute.value.fullPath).toBe('/outbounds?q=CODE');
});

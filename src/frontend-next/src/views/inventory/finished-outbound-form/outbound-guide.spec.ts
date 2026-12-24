import { flushPromises, mount } from '@vue/test-utils';
import type { VueWrapper } from '@vue/test-utils';
import ElementPlus, { ElNotification, ElSelect } from 'element-plus';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { bubble, guideAction, guideList, page, sayGuide } from '@/test/guide';
import OutboundForm from './index.vue';

const api = vi.hoisted(() => ({ batches: vi.fn(), options: vi.fn(), create: vi.fn() }));
vi.mock('vue-router', () => ({
  useRoute: () => ({ query: { production_task_id: 'task1' } }),
  useRouter: () => ({ push: vi.fn(), back: vi.fn() })
}));
vi.mock('@/api/inventory', () => ({
  fetchOutboundBatches: api.batches,
  fetchInventoryOptions: api.options,
  createFinishedGoodsOutbound: api.create,
  fetchFinishedGoodsInventory: vi.fn()
}));

const batch = (id: string, color: string, remaining: number) => ({
  id,
  receipt_number: id,
  task_number_snapshot: 'HT1',
  product_name_snapshot: '扶手椅',
  actual_color: color,
  location_number: `A-${id}`,
  unit_name: '张',
  remaining_quantity: remaining,
  quantity_per_box: 4
});
let wrapper: VueWrapper;
async function type(label: string, value: string) {
  const input = page.get<HTMLInputElement>(`input[aria-label="${label}"]`);
  input.element.focus();
  await input.setValue(value);
  await input.trigger('keydown', { key: 'Enter' });
  await flushPromises();
}
beforeEach(() => {
  vi.clearAllMocks();
  window.history.replaceState({ guide: true }, '');
  api.batches.mockResolvedValue([batch('1', '藏青', 300), batch('2', '藏青', 50), batch('3', '深灰', 80)]);
  api.options.mockResolvedValue({ employees: [{ id: 'worker', display_name: '王小明' }] });
});
afterEach(() => {
  wrapper.unmount();
  document.body.innerHTML = '';
  window.history.replaceState(null, '');
});

it('教我出库：逐批填数量，出多了指出来，选负责人，装卸费可以不填，核对后由用户提交', async () => {
  const said = vi.spyOn(ElNotification, 'success').mockImplementation(() => ({ close: vi.fn() }));
  wrapper = mount(OutboundForm, { attachTo: document.body, global: { plugins: [ElementPlus] } });
  // 同一种颜色放在两个库位，要带上库位才分得清
  await vi.waitFor(() => expect(bubble().text()).toContain('「藏青 A-1」这次出库多少张？'));
  await type('藏青 A-1 出库数量', '301');
  expect(bubble().text()).toContain('「藏青 A-1」填得不对：最多可出库 300 张');
  await type('藏青 A-1 出库数量', '100');
  expect(bubble().text()).toContain('「藏青 A-2」这次出库多少张？');
  await guideAction('其余的没有，去提交');
  await sayGuide('谁负责这次出货？');
  wrapper.getComponent(ElSelect).vm.$emit('update:modelValue', 'worker');
  await sayGuide('这次有装卸费吗？');
  await guideAction('没有，下一步');
  await sayGuide('对了就点「生成出货单」');
  expect(guideList()).toEqual(['藏青 A-1：100 张']);
  expect(api.create).not.toHaveBeenCalled();
  api.create.mockResolvedValue({ id: 'out-1' });
  await page.get('[data-testid="finished-outbound-form"] footer .el-button--primary').trigger('click');
  await flushPromises();
  expect(api.create.mock.lastCall![0].items).toEqual([
    expect.objectContaining({ receipt_id: '1', outbound_quantity: 100 })
  ]);
  expect(said).toHaveBeenCalledWith(expect.objectContaining({ title: '出货单开好了' }));
  expect(bubble().exists()).toBe(false);
});

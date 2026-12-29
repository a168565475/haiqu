import { flushPromises, mount } from '@vue/test-utils';
import type { VueWrapper } from '@vue/test-utils';
import ElementPlus, { ElAutocomplete, ElMessage, ElMessageBox, ElSelect } from 'element-plus';
import { AxiosError } from 'axios';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import OffTaskDialog from './modules/off-task-dialog.vue';

const api = vi.hoisted(() => ({ options: vi.fn(), places: vi.fn(), submit: vi.fn() }));
vi.mock('@/api/offTaskReceipts', () => ({ fetchOffTaskOptions: api.options, submitOffTaskReceipts: api.submit }));
vi.mock('@/api/inventory', () => ({ fetchInventoryOptions: api.places }));

const DialogStub = {
  props: ['modelValue', 'title', 'beforeClose'],
  template: '<section v-if="modelValue" role="dialog"><slot /><slot name="footer" /></section>'
};
const chair = {
  id: 'p1',
  name: '沙滩椅',
  pinyin: 'shatanyi sty',
  product_code: 'HT-1',
  item_number: 'A9',
  specification: '60*50',
  unit_id: 'u1',
  colors: ['藏青', '深灰']
};
let wrapper: VueWrapper;
let warning: ReturnType<typeof vi.spyOn>;

const button = (text: string) => wrapper.findAll('button').find(item => item.text() === text)!;
const field = (label: string) => wrapper.get(`input[aria-label="${label}"]`);
const value = (label: string) => (field(label).element as HTMLInputElement).value;
async function fill(label: string, text: string) {
  await field(label).setValue(text);
}
async function pick(line: number, name: string, id: string) {
  const select =
    wrapper.findAllComponents(ElSelect).find(item => item.attributes('aria-label') === `第 ${line} 行${name}`) ??
    wrapper.findAllComponents(ElSelect).find(item => item.props('ariaLabel') === `第 ${line} 行${name}`);
  select!.vm.$emit('update:modelValue', id);
  await flushPromises();
}
async function chooseProduct(line: number) {
  const input = wrapper.findAllComponents(ElAutocomplete)[(line - 1) * 2];
  input.vm.$emit('update:modelValue', chair.name);
  input.vm.$emit('select', chair);
  await flushPromises();
}
async function submit() {
  await wrapper.get('[data-testid="submit-off-task"]').trigger('click');
  await flushPromises();
}
const sent = () => api.submit.mock.lastCall![0];

beforeEach(async () => {
  vi.resetAllMocks();
  warning = vi.spyOn(ElMessage, 'warning').mockReturnValue({} as never) as never;
  vi.spyOn(ElMessage, 'success').mockReturnValue({} as never);
  api.options.mockResolvedValue({ products: [chair], units: [{ id: 'u1', unit_name: '张' }] });
  api.places.mockResolvedValue({
    zones: [{ id: 'z', zone_name: '一楼' }],
    locations: ['A1-1', 'A1-2'].map(id => ({ id, zone: 'z', location_number: id, status: 'ACTIVE' }))
  });
  api.submit.mockResolvedValue([{ id: 'r', receipt_number: 'CPRK-1' }]);
  wrapper = mount(OffTaskDialog, {
    attachTo: document.body,
    global: { plugins: [ElementPlus], stubs: { AppWindowDialog: DialogStub } }
  });
  (wrapper.vm as unknown as { open: () => void }).open();
  await flushPromises();
});
afterEach(() => {
  wrapper.unmount();
  vi.restoreAllMocks();
});

it('选产品带出规格和单位，加一行沿用原单号，多行一次提交', async () => {
  await fill('第 1 行原单号', ' OLD-1 ');
  await chooseProduct(1);
  expect(value('第 1 行规格')).toBe('60*50');
  // 有两个颜色，不替人选
  expect(value('第 1 行颜色')).toBe('');
  await fill('第 1 行颜色', '藏青');
  await fill('第 1 行入库数量', '25');
  await fill('第 1 行每箱数量', '10');
  await pick(1, '库位', 'A1-1');
  await button('加一行').trigger('click');
  expect(value('第 2 行原单号').trim()).toBe('OLD-1');
  await fill('第 2 行产品', '老款折叠桌');
  await pick(2, '单位', 'u1');
  await fill('第 2 行入库数量', '3');
  await pick(2, '库位', 'A1-2');
  // 只带着原单号的空行不提交
  await button('加一行').trigger('click');
  await submit();
  expect(sent().lines).toEqual([
    {
      order_number: 'OLD-1',
      product_catalog_id: 'p1',
      product_name: '沙滩椅',
      specification: '60*50',
      actual_color: '藏青',
      unit_id: 'u1',
      received_quantity: 25,
      quantity_per_box: 10,
      location_id: 'A1-1'
    },
    {
      order_number: 'OLD-1',
      product_catalog_id: null,
      product_name: '老款折叠桌',
      specification: '',
      actual_color: '',
      unit_id: 'u1',
      received_quantity: 3,
      quantity_per_box: null,
      location_id: 'A1-2'
    }
  ]);
  expect(wrapper.emitted('submitted')).toHaveLength(1);
  expect(wrapper.find('[role="dialog"]').exists()).toBe(false);
});

it('选了产品又改名字，不再算档案里的那个', async () => {
  await fill('第 1 行原单号', 'OLD-1');
  await chooseProduct(1);
  await fill('第 1 行产品', '沙滩椅加宽');
  await fill('第 1 行入库数量', '1');
  await pick(1, '库位', 'A1-1');
  await submit();
  expect(sent().lines[0]).toMatchObject({ product_catalog_id: null, product_name: '沙滩椅加宽' });
});

it('漏填时说清第几行缺什么，标出格子，不提交', async () => {
  await chooseProduct(1);
  await submit();
  expect(warning).toHaveBeenLastCalledWith('第 1 行：请填原单号。');
  await fill('第 1 行原单号', 'OLD-1');
  await fill('第 1 行入库数量', '1.5');
  await submit();
  expect(warning).toHaveBeenLastCalledWith('第 1 行：入库数量要填正整数。');
  expect(wrapper.findAll('.is-wrong')).toHaveLength(2);
  await fill('第 1 行入库数量', '2');
  await submit();
  expect(warning).toHaveBeenLastCalledWith('第 1 行：请选库位。');
  expect(api.submit).not.toHaveBeenCalled();
});

it('没收到结果时保留内容，再点一次用同一个编号', async () => {
  await fill('第 1 行原单号', 'OLD-1');
  await chooseProduct(1);
  await fill('第 1 行入库数量', '2');
  await pick(1, '库位', 'A1-1');
  api.submit.mockRejectedValueOnce(new AxiosError('timeout'));
  await submit();
  expect(wrapper.text()).toContain('不会重复入库');
  const first = sent().request_id;
  await submit();
  expect(sent().request_id).toBe(first);
  expect(wrapper.emitted('submitted')).toHaveLength(1);
});

it('填了内容再取消会先问，没填直接关', async () => {
  const ask = vi.spyOn(ElMessageBox, 'confirm').mockRejectedValue('cancel');
  await fill('第 1 行原单号', 'OLD-1');
  await button('取消').trigger('click');
  await flushPromises();
  expect(ask).toHaveBeenCalledOnce();
  expect(wrapper.find('[role="dialog"]').exists()).toBe(true);
  await fill('第 1 行原单号', '');
  await button('取消').trigger('click');
  await flushPromises();
  expect(ask).toHaveBeenCalledOnce();
  expect(wrapper.find('[role="dialog"]').exists()).toBe(false);
});

import { DOMWrapper, flushPromises, mount } from '@vue/test-utils';
import type { VueWrapper } from '@vue/test-utils';
import ElementPlus from 'element-plus';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { bubble, guideAction, sayGuide } from '@/test/guide';
import OperationSchemes from './index.vue';

const api = vi.hoisted(() => ({ crafts: vi.fn(), operations: vi.fn(), read: vi.fn(), save: vi.fn() }));
const auth = vi.hoisted(() => ({ user: { is_superuser: true }, hasPermission: vi.fn() }));
vi.mock('vue-router', () => ({ useRoute: () => ({ path: '/workshop/configuration', params: {}, query: {} }) }));
vi.mock('@/stores/auth', () => ({ useAuthStore: () => auth }));
vi.mock('@/api/operationSchemes', () => ({
  fetchInternalCrafts: api.crafts,
  fetchCraftOperations: api.operations,
  fetchOperationScheme: api.read,
  saveOperationScheme: api.save
}));

const operation = (
  id: string,
  scheme: string,
  name: string,
  price: string | null = null,
  times: number | null = null
) => ({
  id,
  product_name: scheme,
  name,
  unit_price: price,
  times_per_product: times
});
const page = new DOMWrapper(document.body);
const inputs = (testId: string) => page.findAll<HTMLInputElement>(`[data-testid="${testId}"]`);
let wrapper: VueWrapper;

async function open(props = {}) {
  wrapper = mount(OperationSchemes, { attachTo: document.body, props, global: { plugins: [ElementPlus] } });
  await flushPromises();
}
const press = async (label: string) => {
  await page
    .findAll('button')
    .find(item => item.text() === label)!
    .trigger('click');
  await flushPromises();
};
const payload = () => api.save.mock.calls[0]![0];

beforeEach(() => {
  vi.clearAllMocks();
  auth.user.is_superuser = true;
  api.crafts.mockResolvedValue([
    { id: 'tube', name: '管材加工', workshop_name: '金工车间', active_operation_count: 0 },
    { id: 'assembly', name: '装配', workshop_name: '装配车间', active_operation_count: 3 }
  ]);
  api.operations.mockResolvedValue([
    operation('1', '五档椅', '铆交叉', '0.0400', 3),
    operation('2', '五档椅', '套袋'),
    operation('3', '三折床', '装箱')
  ]);
  api.read.mockResolvedValue({
    craft: 'assembly',
    name: '五档椅',
    version: 'v1',
    rows: [
      { id: '1', name: '铆交叉', unit_price: '0.0400', times_per_product: 3 },
      { id: '2', name: '套袋', unit_price: null, times_per_product: null }
    ]
  });
  api.save.mockResolvedValue({});
});
afterEach(() => {
  wrapper.unmount();
  document.body.innerHTML = '';
});

describe('工价方案卡片', () => {
  it('每张卡片写出工序、单价次数和做一件的合计，搜工序名也能找到', async () => {
    await open();
    const cards = wrapper.findAll('[data-testid="scheme-card"]');
    expect(cards.map(card => card.get('h3').text())).toEqual(['三折床', '五档椅']);
    expect(cards[1]!.text()).toContain('铆交叉 0.04×3');
    expect(cards[1]!.text()).toContain('做一件合计 ¥0.12，1 道没定价');
    expect(cards[0]!.text()).toContain('还没定价');
    await wrapper.get('input[aria-label="搜索方案或工序"]').setValue('铆');
    expect(wrapper.findAll('[data-testid="scheme-card"]')).toHaveLength(1);
  });

  it('编辑时一次改几道、加几道，总价跟着算，一次保存', async () => {
    await open();
    await page.get('[aria-label="编辑方案 五档椅"]').trigger('click');
    await flushPromises();
    expect(inputs('scheme-row-name').map(item => item.element.value)).toEqual(['铆交叉', '套袋', '']);
    await inputs('scheme-row-price')[1]!.setValue('0.03');
    await press('一次加多道');
    await page.get('textarea').setValue('组架 0.15\n装箱\t0.1\t2');
    await press('加到表里');
    expect(page.findAll('[data-testid="scheme-row-total"]').map(item => item.text())).toEqual([
      '0.12',
      '0.03',
      '0.15',
      '0.2',
      '—'
    ]);
    expect(page.get('[data-testid="scheme-total"]').text()).toBe('¥0.5');
    await page.get('[data-testid="scheme-save"]').trigger('click');
    await flushPromises();
    expect(payload()).toMatchObject({ craft: 'assembly', name: '五档椅', version: 'v1' });
    expect(payload().rows).toEqual([
      { id: '1', name: '铆交叉', unit_price: '0.04', times_per_product: 3 },
      { id: '2', name: '套袋', unit_price: '0.03', times_per_product: 1 },
      { name: '组架', unit_price: '0.15', times_per_product: 1 },
      { name: '装箱', unit_price: '0.1', times_per_product: 2 }
    ]);
    expect(wrapper.emitted('changed')).toEqual([['五档椅']]);
  });

  it('复制出来的是新方案，不带原来的编号', async () => {
    await open();
    await page.get('[aria-label="复制方案 五档椅"]').trigger('click');
    await flushPromises();
    await page.get('[data-testid="scheme-save"]').trigger('click');
    expect(page.get('[role="alert"]').text()).toBe('请先填方案名称。');
    await inputs('scheme-name')[0]!.setValue('七档椅');
    await page.get('[data-testid="scheme-save"]').trigger('click');
    await flushPromises();
    expect(payload()).toMatchObject({ name: '七档椅', version: '' });
    expect(payload().rows[0]).toEqual({ name: '铆交叉', unit_price: '0.04', times_per_product: 3 });
  });

  it('没读出来时不能保存，免得把原来的工序当成删掉了', async () => {
    api.read.mockRejectedValue(new Error('网络'));
    await open();
    await page.get('[aria-label="编辑方案 五档椅"]').trigger('click');
    await flushPromises();
    expect(page.get('[data-testid="scheme-save"]').attributes('disabled')).toBeDefined();
  });

  it('名称重了当场说，能直接打开原来的；没重才能保存', async () => {
    await open();
    await wrapper.get('[data-testid="scheme-new"]').trigger('click');
    await flushPromises();
    const name = page.get<HTMLInputElement>('[data-testid="scheme-name"]');
    await name.setValue('新椅子');
    expect(page.find('[data-testid="scheme-duplicated"]').exists()).toBe(false);
    await name.setValue(' 五档椅 ');
    expect(page.get('[data-testid="scheme-duplicated"]').text()).toContain('已有这个方案');
    expect(page.get('[data-testid="scheme-save"]').attributes('disabled')).toBeDefined();
    await press('打开原来的');
    expect(api.read).toHaveBeenCalledWith('assembly', '五档椅');
    expect(page.text()).toContain('编辑方案：五档椅');
    expect(page.find('[data-testid="scheme-duplicated"]').exists()).toBe(false);
  });

  it('定工价时第一张卡就是新建：没有对得上的就写明，名称填好，建完直接选用', async () => {
    await open({ craftId: 'assembly', selectable: true, productName: '空心椅' });
    const card = wrapper.get('[data-testid="scheme-new"]');
    expect(card.element).toBe(wrapper.get('.scheme-grid').element.firstElementChild);
    expect(card.text()).toContain('没有“空心椅”的方案');
    await card.trigger('click');
    await flushPromises();
    expect(page.get<HTMLInputElement>('[data-testid="scheme-name"]').element.value).toBe('空心椅');
    await inputs('scheme-row-name')[0]!.setValue('整套');
    await press('保存');
    expect(payload()).toMatchObject({ craft: 'assembly', name: '空心椅', version: '' });
    expect(wrapper.emitted('changed')).toEqual([['空心椅']]);
    expect(wrapper.emitted('select')).toEqual([['空心椅']]);
  });

  it('有对得上的方案时，新建那张卡不说没有；改原来的方案不会自动换', async () => {
    await open({ craftId: 'assembly', selectable: true, productName: '大号五档椅' });
    expect(wrapper.get('[data-testid="scheme-new"]').text()).toBe('新建方案');
    await wrapper.get('[aria-label="编辑方案 五档椅"]').trigger('click');
    await flushPromises();
    await press('保存');
    expect(wrapper.emitted('changed')).toEqual([['五档椅']]);
    expect(wrapper.emitted('select')).toBeUndefined();
  });

  it('管材只填工序名，可以一次加多道', async () => {
    api.read.mockResolvedValue({ craft: 'tube', name: '', version: '', rows: [] });
    await open({ craftId: 'tube' });
    await page.get('[data-testid="scheme-new"]').trigger('click');
    await flushPromises();
    expect(inputs('scheme-row-price')).toHaveLength(0);
    await press('一次加多道');
    await page.get('textarea').setValue('冲孔\n弯管');
    await press('加到表里');
    await page.get('[data-testid="scheme-save"]').trigger('click');
    await flushPromises();
    expect(payload()).toMatchObject({ craft: 'tube', name: '' });
    expect(payload().rows.map((row: { name: string }) => row.name)).toEqual(['冲孔', '弯管']);
  });

  it('新建工价时能选用；没有修改权限的只能看', async () => {
    auth.user.is_superuser = false;
    auth.hasPermission.mockImplementation((code: string) => code.endsWith('view_operation'));
    await open({ craftId: 'assembly', selectable: true });
    expect(page.find('[data-testid="scheme-new"]').exists()).toBe(false);
    expect(page.find('[aria-label="编辑方案 五档椅"]').exists()).toBe(false);
    await page.get('[aria-label="选用工价方案 五档椅"]').trigger('click');
    expect(wrapper.emitted('select')).toEqual([['五档椅']]);
  });
});

describe('教我建方案', () => {
  it('从起名字带到保存', async () => {
    await open();
    await press('教我建方案');
    await sayGuide('先给方案起个名字');
    const type = async (testId: string, value: string, index = 0) => {
      const input = inputs(testId)[index]!;
      input.element.focus();
      await input.setValue(value);
      await input.trigger('keydown', { key: 'Enter' });
      await flushPromises();
    };
    await type('scheme-name', '七档椅');
    await sayGuide('这道工序叫什么');
    await type('scheme-row-name', '铆交叉');
    await sayGuide('「铆交叉」做一次给多少钱');
    await type('scheme-row-price', '0.04');
    await sayGuide('「铆交叉」要做几次');
    await type('scheme-row-times', '3');
    await sayGuide('还有工序吗');
    await guideAction('都填好了');
    await sayGuide('核对一下，对了就点「保存」');
    await page.get('[data-testid="scheme-save"]').trigger('click');
    await flushPromises();
    expect(payload().rows).toEqual([{ name: '铆交叉', unit_price: '0.04', times_per_product: 3 }]);
    expect(bubble().exists()).toBe(false);
  });
});

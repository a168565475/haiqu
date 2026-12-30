import { flushPromises, mount } from '@vue/test-utils';
import type { VueWrapper } from '@vue/test-utils';
import ElementPlus from 'element-plus';
import { afterEach, describe, expect, it } from 'vitest';
import PurchaseSetPricingDialog from './PurchaseSetPricingDialog.vue';

const line = (id: string, name: string, more: object = {}) => ({
  purchase_group_line_id: id,
  part_name: name,
  material: '',
  raw_material: '',
  specification: '',
  source_unit_text: '个',
  quantityText: '100',
  eligible: true,
  supplier_id: null,
  delivery_date: null,
  set_pricing: null,
  ...more
});
const lines = [
  line('a', '脚套'),
  line('b', '管塞'),
  line('c', '管夹'),
  line('empty', '没数量的', { eligible: false, quantityText: '' }),
  line('other', '别的套餐的', { set_pricing: { anchor_id: 'x', quantity: 100, unit_price: '1' } })
];

let wrapper: VueWrapper;
const box = (text: string) =>
  wrapper.findAllComponents({ name: 'ElCheckbox' }).find(item => item.text().includes(text))!;
const press = async (text: string) => {
  await box(text)
    .get('input')
    .setValue(!(box(text).get('input').element as HTMLInputElement).checked);
  await flushPromises();
};

async function open() {
  wrapper = mount(PurchaseSetPricingDialog, {
    props: { source: lines[0], lines, suppliers: [], defaultQuantity: '100', category: '塑料件' } as never,
    global: {
      plugins: [ElementPlus],
      stubs: { AppWindowDialog: { template: '<section><slot /><slot name="footer" /></section>' } }
    }
  });
  await flushPromises();
}
async function applied() {
  await wrapper.get('input[aria-label="每套单价"]').setValue('2');
  await wrapper
    .findAll('button')
    .find(item => item.text() === '应用套价')!
    .trigger('click');
  const [change] = wrapper.emitted('apply')!.at(-1) as [{ members: string[] }];
  return change.members;
}
afterEach(() => wrapper.unmount());

describe('按套计价选部件', () => {
  it('打开时不全勾；全选只勾能选的，再点一次只剩发起的那一项', async () => {
    await open();
    expect(wrapper.get('.selection-count').text()).toBe('已选 1 项');
    await press('全选');
    expect(wrapper.get('.selection-count').text()).toBe('已选 3 项');
    expect(await applied()).toEqual(['a', 'b', 'c']);
    await press('全选');
    expect(wrapper.get('.selection-count').text()).toBe('已选 1 项');
  });

  it('只勾了一部分时全选显示半选；搜索后只勾搜到的，别的不动', async () => {
    await open();
    await press('管塞');
    expect(box('全选').props('indeterminate')).toBe(true);
    await wrapper.get('input[aria-label="搜索本单部件"]').setValue('管夹');
    expect(box('全选').props('modelValue')).toBe(false);
    await press('全选');
    expect(await applied()).toEqual(['a', 'b', 'c']);
    await press('全选');
    expect(await applied()).toEqual(['a', 'b']);
  });
});

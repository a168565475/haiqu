import { reactive, ref } from 'vue';
import { describe, expect, it } from 'vitest';
import { currentStep, guideContext } from '@/test/guide';
import { consumableSteps } from './consumable-steps';
import type { ConsumableEntry } from './consumable-steps';

const blank = {
  name: '',
  specification: '',
  unit: '',
  quantity: '',
  supplier_name: '',
  unit_price: '',
  consumable_id: '',
  recipient_name: ''
};
const entry = (inbound: boolean, form: Partial<typeof blank> = {}): ConsumableEntry => ({
  form: reactive({ ...blank, ...form }),
  inbound: ref(inbound),
  options: ref({ data: [{ id: 'c', name: '手套', specification: 'M', unit: '双' }], supplier_names: [] } as never),
  loadingOptions: ref(false),
  saving: ref(false),
  saveError: ref(''),
  saved: ref(false)
});
const say = (value: ConsumableEntry, ...settled: string[]) =>
  currentStep(consumableSteps(value, guideContext(...settled)));

describe('教我耗材出入库', () => {
  it('入库：名称、规格、单位、数量、供应商，单价可以不填', () => {
    const form: Partial<typeof blank> = {};
    expect(say(entry(true, form)).text).toContain('是什么耗材？');
    form.name = '手套';
    expect(say(entry(true, form)).text).toBe('什么规格？');
    form.specification = 'M';
    expect(say(entry(true, form)).text).toContain('按什么单位算？');
    form.unit = '双';
    expect(say(entry(true, form)).text).toBe('这次入库多少双？');
    expect(say(entry(true, { ...form, quantity: '0' })).tip).toContain('只能填大于 0 的数');
    form.quantity = '20';
    expect(say(entry(true, form)).text).toBe('哪家供应商的？');
    form.supplier_name = '劳保店';
    expect(say(entry(true, form)).action?.label).toBe('不填');
    expect(say(entry(true, { ...form, unit_price: '两块' }), 'unit_price').text).toContain('单价只能填数字');
    expect(say(entry(true, form), 'unit_price').list).toEqual(['手套 M：20 双', '供应商：劳保店']);
  });

  it('出库：选耗材、填数量、写领用人', () => {
    expect(say(entry(false)).text).toBe('发出去的是什么耗材？');
    expect(say(entry(false, { consumable_id: 'c' })).text).toBe('这次发出去多少双？');
    expect(say(entry(false, { consumable_id: 'c', quantity: '2' })).text).toContain('谁领走的？');
    expect(say(entry(false, { consumable_id: 'c', quantity: '2', recipient_name: '王小明' })).list).toEqual([
      '手套 M：2 双',
      '领用人：王小明'
    ]);
  });
});

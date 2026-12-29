import { mount } from '@vue/test-utils';
import ElementPlus, { ElOption, ElSelect } from 'element-plus';
import { expect, it } from 'vitest';
import SupplierSelect from './modules/supplier-select.vue';

it('打名字或拼音首字母都能找到供应商，前面的分组还在前面', async () => {
  const wrapper = mount(SupplierSelect, {
    props: {
      modelValue: '',
      groups: [
        { label: '以前供过这样料', options: [{ id: 'a', name: '标准件厂', pinyin: 'biaozhunjianchang bzjc' }] },
        { label: '其他供应商', options: [{ id: 'b', name: '五金厂', pinyin: 'wujinchang wjc' }] }
      ]
    },
    global: { plugins: [ElementPlus] }
  });
  const names = () => wrapper.findAllComponents(ElOption).map(item => item.props('label'));
  const search = async (value: string) => {
    (wrapper.getComponent(ElSelect).props('filterMethod') as (value: string) => void)(value);
    await wrapper.vm.$nextTick();
  };
  expect(names()).toEqual(['标准件厂', '五金厂']);
  await search('wjc');
  expect(names()).toEqual(['五金厂']);
  await search('标准');
  expect(names()).toEqual(['标准件厂']);
  await search('');
  expect(names()).toHaveLength(2);
});

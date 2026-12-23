import { nextTick } from 'vue';
import { mount } from '@vue/test-utils';
import { expect, it } from 'vitest';
import ThemePage from './index.vue';

const drawerStub = {
  props: ['modelValue'],
  emits: ['update:modelValue'],
  template: '<aside v-if="modelValue" role="dialog" @click="$emit(\'update:modelValue\', false)">主题配置</aside>'
};

it('打开页面自动展开主题配置，关闭后可以再次打开', async () => {
  const wrapper = mount(ThemePage, {
    global: { stubs: { ThemeDrawer: drawerStub, ElButton: { template: '<button><slot /></button>' } } }
  });
  await nextTick();
  expect(wrapper.find('[role="dialog"]').exists()).toBe(true);
  await wrapper.get('[role="dialog"]').trigger('click');
  expect(wrapper.find('[role="dialog"]').exists()).toBe(false);
  await wrapper.get('button').trigger('click');
  expect(wrapper.find('[role="dialog"]').exists()).toBe(true);
});

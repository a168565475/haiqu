import { proxyRefs } from 'vue';
import type { ShallowUnwrapRef } from 'vue';
import { flushPromises, mount } from '@vue/test-utils';
import type { ComponentMountingOptions, VueWrapper } from '@vue/test-utils';
import ElementPlus from 'element-plus';
import type { OrderForm } from './use-order-form';
import OrderFormPage from './index.vue';

/** 用例共用：打开打样采购填写页，并取到页面里的状态和方法 */
export type FormPage = ShallowUnwrapRef<OrderForm>;

interface MountOptions {
  attachTo?: HTMLElement;
  stubs?: Record<string, unknown>;
  config?: NonNullable<ComponentMountingOptions<unknown>['global']>['config'];
}

export async function mountForm({ attachTo, stubs = { ElDatePicker: true }, config }: MountOptions = {}) {
  const wrapper: VueWrapper = mount(OrderFormPage, {
    attachTo,
    global: { plugins: [ElementPlus], stubs: stubs as Record<string, boolean>, config }
  });
  await flushPromises();
  const { page } = wrapper.vm as unknown as { page: OrderForm };
  return { wrapper, page: proxyRefs(page) };
}

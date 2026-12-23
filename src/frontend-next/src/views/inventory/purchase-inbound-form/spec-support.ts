import { reactive } from 'vue';
import type { UnwrapNestedRefs } from 'vue';
import { mount } from '@vue/test-utils';
import type { VueWrapper } from '@vue/test-utils';
import ElementPlus from 'element-plus';
import InboundForm from './index.vue';
import type { InboundForm as FormState } from './use-inbound-form';

/** 真实的表格、输入框和按钮；屏蔽下拉和日期浮层，以及与收货无关的历史记录查询 */
export function mountInboundForm(options: { attachTo?: HTMLElement; plugins?: object[] } = {}) {
  return mount(InboundForm, {
    attachTo: options.attachTo,
    global: {
      plugins: [ElementPlus, ...((options.plugins ?? []) as [])],
      stubs: { ElSelect: true, ElOption: true, ElDatePicker: true, PurchaseInboundHistory: true }
    }
  });
}

/** 页面状态分散在各个内容块里，用例直接读写同一份 */
export function formState(wrapper: VueWrapper) {
  return reactive((wrapper.vm as unknown as { inbound: FormState }).inbound) as UnwrapNestedRefs<FormState>;
}

/** 页头资料，写成“名称 内容” */
export const factTexts = (wrapper: VueWrapper) =>
  wrapper.findAll('header dl > div').map(item => `${item.get('dt').text()} ${item.get('dd').text()}`);

export const headerTexts = (wrapper: Pick<VueWrapper, 'findAll'>) =>
  wrapper.findAll('thead th').map(cell => cell.text());

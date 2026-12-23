import { inject, provide } from 'vue';
import type { InjectionKey } from 'vue';
import type { InboundForm } from './use-inbound-form';

const inboundFormKey: InjectionKey<InboundForm> = Symbol('purchase-inbound-form');

export const provideInboundForm = (form: InboundForm) => provide(inboundFormKey, form);

/** 明细表的单元格用到的状态多，直接取本页状态，不逐层传参数 */
export function useInboundFormContext(): InboundForm {
  const form = inject(inboundFormKey);
  if (!form) throw new Error('收货填写页的内容块只能放在收货填写页里使用');
  return form;
}

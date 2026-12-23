import { inject, provide } from 'vue';
import type { InjectionKey } from 'vue';
import type { OrderForm } from './use-order-form';

const orderFormKey: InjectionKey<OrderForm> = Symbol('purchase-order-form');

export const provideOrderForm = (form: OrderForm) => provide(orderFormKey, form);

/** 表格单元格嵌得深、用到的方法多，直接取本页状态，不逐层传参数 */
export function useOrderFormContext(): OrderForm {
  const form = inject(orderFormKey);
  if (!form) throw new Error('采购填写页的内容块只能放在采购填写页里使用');
  return form;
}

import { inject, provide } from 'vue';
import type { InjectionKey } from 'vue';
import type { TubeOrderForm } from './use-tube-order-form';

const formKey: InjectionKey<TubeOrderForm> = Symbol('tube-order-form');

export const provideTubeOrderForm = (form: TubeOrderForm) => provide(formKey, form);

/** 单元格嵌得深、用到的方法多，直接取本页状态，不逐层传参数 */
export function useTubeOrderFormContext(): TubeOrderForm {
  const form = inject(formKey);
  if (!form) throw new Error('外发单填写页的内容块只能放在外发单填写页里使用');
  return form;
}

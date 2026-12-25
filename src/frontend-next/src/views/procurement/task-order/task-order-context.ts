import { inject, provide } from 'vue';
import type { InjectionKey } from 'vue';
import { provideOrderForm } from '../order-form/form-context';
import type { OrderForm } from '../order-form/use-order-form';
import type { TaskOrder } from './use-task-order';

const taskOrderKey: InjectionKey<TaskOrder> = Symbol('purchase-task-order');

/** 单元格和打样采购共用，它们要用到的方法本页都有，一起提供出去 */
export function provideTaskOrder(order: TaskOrder) {
  provide(taskOrderKey, order);
  provideOrderForm(order as unknown as OrderForm);
}

export function useTaskOrderContext(): TaskOrder {
  const order = inject(taskOrderKey);
  if (!order) throw new Error('这个内容块只能放在采购单页面里使用');
  return order;
}

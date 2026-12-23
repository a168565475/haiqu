import { inject, provide } from 'vue';
import type { InjectionKey } from 'vue';
import type { OrderDetailPage } from './use-order-detail';

const detailKey: InjectionKey<OrderDetailPage> = Symbol('tube-order-detail');

export const provideOrderDetail = (page: OrderDetailPage) => provide(detailKey, page);

export function useOrderDetailContext(): OrderDetailPage {
  const page = inject(detailKey);
  if (!page) throw new Error('委外单详情的内容块只能放在委外单详情页里使用');
  return page;
}

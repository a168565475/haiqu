import type { ListState } from '@/hooks/use-list-page';
import type {
  ProductionDeliveryMethod,
  ProductionOrderSource,
  ProductionTaskQuery,
  ProductionTaskStatus
} from '@/types/productionTask';

export const newTaskFilters = () => ({
  search: '',
  status: '',
  salesperson_id: '',
  due_soon: false,
  contract_number: '',
  /** catalog:产品管理里的产品，legacy:历史产品 */
  product: '',
  follower_id: '',
  delivery: [] as string[],
  order_source: '',
  delivery_method: '',
  quantity_pending: false
});

export type TaskFilters = ReturnType<typeof newTaskFilters>;

/** 「更多筛选」里的字段；按钮上的数字沿用旧页规则，不含「仅看数量待确认」 */
const countedKeys = [
  'contract_number',
  'product',
  'salesperson_id',
  'follower_id',
  'order_source',
  'delivery_method',
  'delivery'
] as const;

export function moreFilterCount(filters: TaskFilters): number {
  return countedKeys.filter(key => filters[key]?.length).length;
}

export function clearMoreFilters(filters: TaskFilters) {
  const initial = newTaskFilters();
  countedKeys.forEach(key => Object.assign(filters, { [key]: initial[key] }));
}

export function buildTaskQuery({ filters, page, pageSize }: ListState<TaskFilters, string>): ProductionTaskQuery {
  const [productSource, productId] = filters.product.split(':');
  const [from, to] = filters.delivery;
  return {
    page,
    page_size: pageSize,
    ordering: '-created_at',
    search: filters.search || undefined,
    status: (filters.status || undefined) as ProductionTaskStatus | undefined,
    contract_number: filters.contract_number || undefined,
    product_catalog_id: productSource === 'catalog' ? productId : undefined,
    product_id: productSource === 'legacy' ? productId : undefined,
    salesperson_id: filters.salesperson_id || undefined,
    follower_id: filters.follower_id || undefined,
    order_source: (filters.order_source || undefined) as ProductionOrderSource | undefined,
    delivery_method: (filters.delivery_method || undefined) as ProductionDeliveryMethod | undefined,
    delivery_from: to ? from : undefined,
    delivery_to: to || undefined,
    quantity_pending: filters.quantity_pending || undefined,
    due_within_days: filters.due_soon ? 30 : undefined
  };
}

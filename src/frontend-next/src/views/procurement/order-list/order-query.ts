import type { ListState } from '@/hooks/use-list-page';
import type { PurchaseOrderQuery } from '@/types/purchaseOrder';

export const newOrderFilters = () => ({
  q: '',
  supplier_id: '',
  status: '',
  return_status: '',
  production_task_id: '',
  created_after: ''
});
export type OrderFilters = ReturnType<typeof newOrderFilters>;

export function buildOrderQuery(state: ListState<OrderFilters, string>): PurchaseOrderQuery {
  const { filters } = state;
  return {
    source_type: 'SAMPLE',
    page: state.page,
    page_size: state.pageSize,
    q: filters.q || undefined,
    production_task_id: filters.production_task_id || undefined,
    supplier_id: filters.supplier_id || undefined,
    status: filters.status as PurchaseOrderQuery['status'],
    return_status: filters.return_status as PurchaseOrderQuery['return_status'],
    created_after: filters.created_after || undefined,
    ordering: state.ordering
  };
}

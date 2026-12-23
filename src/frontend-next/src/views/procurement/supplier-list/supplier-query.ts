import type { ListResult, ListState } from '@/hooks/use-list-page';
import type { PaginatedSuppliers, Supplier, SupplierQuery } from '@/types/supplier';

export const newSupplierFilters = () => ({
  q: '',
  supplier_type: '',
  category: '',
  payment_cycle: '',
  /** 地址栏只能存文字，用 true / false 区分禁用和正常 */
  is_disabled: ''
});
export type SupplierFilters = ReturnType<typeof newSupplierFilters>;

export function buildSupplierQuery(state: ListState<SupplierFilters, string>): SupplierQuery {
  const { filters } = state;
  return {
    page: state.page,
    page_size: state.pageSize,
    q: filters.q || undefined,
    supplier_type: filters.supplier_type as SupplierQuery['supplier_type'],
    category: filters.category as SupplierQuery['category'],
    payment_cycle: filters.payment_cycle as SupplierQuery['payment_cycle'],
    is_disabled: filters.is_disabled ? filters.is_disabled === 'true' : '',
    ordering: state.ordering
  };
}

/** 总数或明细缺失时按加载失败处理，不显示成空列表 */
export function checkedSuppliers({ data, meta }: PaginatedSuppliers, pageSize: number): ListResult<Supplier> {
  if (!Array.isArray(data) || !Number.isInteger(meta?.total) || meta.total < 0) throw new Error('供应商列表响应不完整');
  return { data, meta: { total: meta.total, total_pages: Math.max(1, Math.ceil(meta.total / pageSize)) } };
}

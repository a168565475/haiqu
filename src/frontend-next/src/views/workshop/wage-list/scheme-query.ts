import type { ListState } from '@/hooks/use-list-page';

export const orderingOptions = [
  { value: '-updated_at', label: '更新时间 ↓' },
  { value: 'updated_at', label: '更新时间 ↑' },
  { value: '-scheme_number', label: '方案编号 ↓' },
  { value: 'scheme_number', label: '方案编号 ↑' }
] as const;

export type SchemeOrdering = (typeof orderingOptions)[number]['value'];

export const newSchemeFilters = () => ({
  search: '',
  workshop_id: '',
  status: '',
  scheme_type: '',
  /** 更新日期的起止，两个日期一起选 */
  updated: [] as string[]
});
export type SchemeFilters = ReturnType<typeof newSchemeFilters>;

export function buildSchemeQuery({ filters, page, pageSize, ordering }: ListState<SchemeFilters, SchemeOrdering>) {
  return {
    page,
    page_size: pageSize,
    search: filters.search || undefined,
    workshop_id: filters.workshop_id || undefined,
    status: filters.status || undefined,
    scheme_type: filters.scheme_type || undefined,
    updated_from: filters.updated[0] || undefined,
    updated_to: filters.updated[1] || undefined,
    ordering
  };
}

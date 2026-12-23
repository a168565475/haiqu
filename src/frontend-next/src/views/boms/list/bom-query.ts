import type { ListState } from '@/hooks/use-list-page';
import { apiErrorMessage } from '@/utils/api-error';
import type { BomQuery, BomStatus } from '@/types/bom';

/** 产品管理里的类别带此前缀，与旧产品信息的类别分开传参 */
export const CATALOG_PREFIX = 'catalog:';

export const newBomFilters = () => ({ task_number: '', status: '', category: '', updated: [] as string[] });
export type BomFilters = ReturnType<typeof newBomFilters>;

export type BomOrdering = 'task_number' | '-task_number';

export function buildBomQuery({ filters, page, pageSize, ordering }: ListState<BomFilters, BomOrdering>): BomQuery {
  const isCatalog = filters.category.startsWith(CATALOG_PREFIX);
  return {
    page,
    page_size: pageSize,
    ordering,
    task_number: filters.task_number || undefined,
    status: (filters.status || undefined) as BomStatus | undefined,
    product_category_id: (!isCatalog && filters.category) || undefined,
    product_catalog_category_id: (isCatalog && filters.category.slice(CATALOG_PREFIX.length)) || undefined,
    updated_after: filters.updated[0] || undefined,
    updated_before: filters.updated[1] || undefined
  };
}

export const bomListError = (error: unknown) =>
  apiErrorMessage(error, { forbidden: '当前账号没有查看 BOM 的权限。', fallback: 'BOM 数据加载失败。' });

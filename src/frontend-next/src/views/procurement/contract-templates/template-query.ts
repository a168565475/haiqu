import { fetchPurchaseContractTemplates } from '@/api/purchaseOrders';
import type { ListResult, ListState } from '@/hooks/use-list-page';
import type { PurchaseContractTemplate } from '@/types/purchaseOrder';
import { errorResponse, listErrorMessage } from '../list-error';

export const newTemplateFilters = () => ({ q: '', status: '' });
export type TemplateFilters = ReturnType<typeof newTemplateFilters>;

export async function fetchTemplates({
  filters,
  page,
  pageSize
}: ListState<TemplateFilters, string>): Promise<ListResult<PurchaseContractTemplate>> {
  try {
    const { data, meta } = await fetchPurchaseContractTemplates({
      q: filters.q || undefined,
      status: filters.status || undefined,
      page,
      page_size: pageSize
    });
    if (!Array.isArray(data) || !Number.isInteger(meta?.total) || meta.total < 0) throw new Error('列表数据格式异常');
    return { data, meta: { total: meta.total, total_pages: Math.max(1, Math.ceil(meta.total / pageSize)) } };
  } catch (error) {
    // 页码超出范围时接口返回 404，按只有一页处理，列表会自动回到第一页
    if (errorResponse(error)?.status === 404 && page > 1) return { data: [], meta: { total: 0, total_pages: 1 } };
    throw error;
  }
}

export function templateErrorMessage(error: unknown): string {
  if (errorResponse(error)?.status === 412) return '模板已被其他人修改，请关闭后重新打开。';
  return listErrorMessage(error, '采购模板加载失败，请刷新重试。');
}

const categoryLabels: Record<string, string> = {
  TUBE: '管材',
  HARDWARE: '五金',
  PLASTIC_PART: '塑料件',
  PACKAGING: '包材',
  FABRIC: '面料',
  AUXILIARY: '辅料',
  FINISHED_GOODS: '成品'
};

export function categoryLabel({ supplier_categories: categories }: PurchaseContractTemplate): string {
  return categories?.length ? categories.map(value => categoryLabels[value] || value).join('、') : '通用模板';
}

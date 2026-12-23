import { formatQuantity } from '@/utils/format';
import { productEntryUnitName } from '@/utils/productEntryDraft';
import type { StatusTone } from '@/components/list/status-tone';
import type { Bom, BomProductionTaskProduct } from '@/types/bom';
import { taskStatusTone } from '@/views/production/task-list/task-status';

export const unitName = (item?: BomProductionTaskProduct | null) => productEntryUnitName(item) || 'PCS';
export const productCode = (item?: BomProductionTaskProduct | null) => item?.product_code || item?.product_number || '';
export const productColor = (item: BomProductionTaskProduct) =>
  item.color_name || item.product_selection_snapshot?.color_name || '';

export function taskStatus(item: BomProductionTaskProduct): { label: string; tone: StatusTone } {
  return {
    label: item.task_status === 'READY' ? '已接单' : item.task_status_display || '—',
    tone: taskStatusTone[item.task_status as keyof typeof taskStatusTone] ?? 'neutral'
  };
}

export function matchesTaskSearch(item: BomProductionTaskProduct, keyword: string) {
  const text = keyword.trim().toLowerCase();
  if (!text) return true;
  return [item.task_number, item.order_number, item.product_number, item.product_code, item.product_name].some(value =>
    String(value || '')
      .toLowerCase()
      .includes(text)
  );
}

/** 历史 BOM 的说明文字；任务、产品、数量和状态都相同时才加版本号区分 */
export function historyBomLabels(boms: Bom[]): Map<string, string> {
  const choices = boms.map(bom => ({
    bom,
    description: [
      bom.production_task_number,
      bom.product_name_snapshot,
      bom.product_color_snapshot,
      formatQuantity(bom.order_quantity, bom.product_unit_name)
    ]
      .filter(Boolean)
      .join(' · ')
  }));
  return new Map(
    choices.map(({ bom, description }) => {
      const repeated = choices.some(
        other => other.bom !== bom && other.description === description && other.bom.status === bom.status
      );
      const version = repeated ? `V${bom.version_number}` : '';
      return [bom.id, [description, version, bom.status_display].filter(Boolean).join(' · ')];
    })
  );
}

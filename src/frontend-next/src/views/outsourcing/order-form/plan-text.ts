import { isAxiosError } from 'axios';
import { tubeMaterialColumn } from '@/utils/tubeOutsourcing';
import type { ComponentSourceField } from '@/utils/componentSourceColumns';
import type { TubeProduct } from '@/types/tubeOutsourcing';
import type {
  LineGroup,
  MaterialEntry,
  PlanColumn,
  PlanEntry,
  PlanLine,
  PlanProduct,
  ProductSourceError
} from './plan-types';

export const numberText = (value: unknown) =>
  value === null || value === undefined || value === ''
    ? '—'
    : Number(value).toLocaleString('zh-CN', { maximumFractionDigits: 2 });

export const materialNumber = (value: string) => Number(value).toLocaleString('zh-CN', { maximumFractionDigits: 4 });

export function materialZoneName(row: MaterialEntry) {
  const zone = row.zones.find(item => item.zone_id === row.zoneId);
  return zone ? `${zone.warehouse_name} / ${zone.zone_name}` : '—';
}

export function cellText(row: PlanEntry, key: string): string {
  if (key === 'shape' || key === 'thickness' || key === 'spray_color') return tubeMaterialColumn(row, key);
  if (key === 'order_required') return numberText(row.order_required);
  return String(row[key as keyof PlanEntry] ?? '—');
}

/** 新旧 BOM 混在一张表里时，旧 BOM 的面料字段填进来源布料各列 */
export function legacySourceText(row: PlanEntry, field: ComponentSourceField) {
  const values: Partial<Record<ComponentSourceField, string>> = {
    material: row.fabric_material,
    color: row.fabric_color,
    fabric_spec: row.fabric_specification
  };
  return values[field] || '—';
}

/** 这几列只看不填，上下一样就合成一格；管材的规格、厚度每样各写各的 */
const mergedKeys = ['product_label', 'product_color', 'parent_name', 'material', 'shape', 'raw_color', 'spray_color'];
const fabricKeys = ['specification', 'fabric_material', 'fabric_color', 'completed_craft_name'];

interface MergeContext {
  cutting: boolean;
  /** 新旧两种 BOM 混在一张表里 */
  mixed: boolean;
}

/** 合并时比较用的文字；不能合并的列返回 null */
export function mergedText(column: PlanColumn, group: LineGroup, { cutting, mixed }: MergeContext) {
  const { key, sourceField } = column;
  const partFlow = Boolean(group.context?.part_flow);
  if (sourceField) {
    return ({ row, fabric }: PlanLine) => {
      if (mixed && !partFlow) return legacySourceText(row, sourceField);
      const sources = fabric?.sources ?? row.component_source_materials ?? [];
      return sources.map(source => source[sourceField] || '未记录').join('\n');
    };
  }
  if (!mergedKeys.includes(key) && !(cutting && fabricKeys.includes(key))) return null;
  // 同布料的几款并成一行时，产品和颜色列写的是各款数量
  if (key === 'product_label' || key === 'product_color') {
    return ({ fabric }: PlanLine) => (fabric || !group.product ? '' : group.id);
  }
  return ({ row, fabric }: PlanLine) => {
    if (column.legacyOnly && partFlow) return '';
    return key === 'specification' && fabric ? fabric.specification : cellText(row, key);
  };
}

export function errorText(cause: unknown, fallback: string): string {
  if (!isAxiosError(cause)) return cause instanceof Error ? cause.message : fallback;
  const body = cause.response?.data as { error?: { message?: string }; detail?: string } | undefined;
  return body?.error?.message || body?.detail || fallback;
}

export function cutPieceSourceError(cause: unknown): ProductSourceError {
  const temporary = isAxiosError(cause) ? isTemporaryFailure(cause.response?.status, cause.code) : false;
  return {
    message: temporary ? '裁片资料暂时无法读取，请稍后重试' : errorText(cause, '裁片资料加载失败，请刷新后重试。'),
    retryable: temporary
  };
}

function isTemporaryFailure(status: number | undefined, code: string | undefined) {
  if (status !== undefined) return [408, 502, 503, 504].includes(status);
  return ['ERR_NETWORK', 'ECONNABORTED', 'ETIMEDOUT'].includes(code ?? '');
}

/** 同名同色的几款要靠规格区分，其余只写名称、颜色和编号 */
export function labelProducts(products: TubeProduct[]): PlanProduct[] {
  const nameAndColor = (item: TubeProduct) => `${item.product_name} · ${item.product_color_display || '颜色未填'}`;
  const counts = new Map<string, number>();
  products.forEach(item => counts.set(nameAndColor(item), (counts.get(nameAndColor(item)) ?? 0) + 1));
  return products.map(item => {
    const base = nameAndColor(item);
    const specification = counts.get(base)! > 1 ? item.specification_display || item.specification : '';
    const note = [specification, item.product_number].filter(Boolean).join(' · ');
    return { ...item, note, label: [base, note].filter(Boolean).join(' · ') };
  });
}

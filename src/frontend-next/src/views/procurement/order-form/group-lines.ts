import { pipeRootsFromMeters } from '@/utils/pipeQuantities';
import { materialSpecificationValue } from '@/utils/materialAttributes';
import { fixedSectionDefinitions } from '@/views/boms/bomEditorHelpers';
import type { PurchaseGroupProgressLine } from '@/types/purchaseGroup';
import type { PurchaseOrderSourceLine } from '@/types/purchaseOrder';
import type { SupplierCategory } from '@/types/supplier';
import { purchaseMaterialColor } from '../purchaseMaterialDisplay';
import { isWeightPurchaseLine as isWeightSourceLine } from '../purchaseWeight';
import { remainingForBatch, remainingPurchaseQuantity } from './line-quantity';
import type { PurchaseLineDraft } from './types';

type SourceSnapshot = PurchaseGroupProgressLine['source_snapshot'];

export function materialTitle(line: PurchaseLineDraft): string {
  return line.part_name || line.material || line.raw_material || '未命名物料';
}

export function purchaseLineKey(line: PurchaseLineDraft): string {
  return line.sample_line_key || line.bom_line_id || String(line.line_number);
}

export const sectionTitle = (line: PurchaseLineDraft) => line.section_title.trim() || line.category?.trim() || '未分区';

const catalogCategories: Record<string, SupplierCategory> = {
  TUBE: 'TUBE',
  HARDWARE: 'HARDWARE',
  PLASTIC: 'PLASTIC_PART',
  PACKAGING: 'PACKAGING',
  FABRIC: 'FABRIC',
  AUXILIARY: 'AUXILIARY'
};

const keywordRules: [SupplierCategory, string[]][] = [
  ['PACKAGING', ['包材', '包装', '纸箱', '纸盒', '塑料袋', '编织袋']],
  ['PLASTIC_PART', ['塑料', '塑胶', '尼龙件', '注塑']],
  ['HARDWARE', ['五金', '螺丝', '螺母', '铆钉', '垫片', '铁件']],
  ['AUXILIARY', ['辅料', '织带', '松紧', '拉链', '魔术贴', '绳', '线']],
  ['FABRIC', ['面料', '布', '牛津', '涤纶', '帆布', '网布']]
];

export function groupSupplierCategory(snapshot: SourceSnapshot): SupplierCategory | null {
  const catalogCategory = snapshot.material_selection_snapshot?.category_key;
  if (catalogCategory) {
    return Object.hasOwn(catalogCategories, catalogCategory) ? catalogCategories[catalogCategory] : null;
  }
  // 旧总单没有目录类别时，沿用采购来源已有的分类顺序，仅使用冻结文字。
  if (snapshot.section_type_snapshot === 'PROFILE') return 'TUBE';
  const text = [
    snapshot.section_title_snapshot,
    snapshot.category_snapshot,
    snapshot.material_snapshot,
    snapshot.part_name_snapshot,
    snapshot.raw_material_snapshot
  ]
    .join(' ')
    .toLowerCase();
  return keywordRules.find(([, keywords]) => keywords.some(keyword => text.includes(keyword)))?.[0] || null;
}

export function isWeightGroupLine(line: PurchaseGroupProgressLine): boolean {
  const snapshot = line.source_snapshot;
  return isWeightSourceLine({
    section_type: snapshot.section_type_snapshot,
    section_title: snapshot.section_title_snapshot,
    source_unit_text: line.source_unit_text || snapshot.source_unit_text,
    suggested_purchase_weight_kg: snapshot.suggested_purchase_weight_kg,
    calculation_snapshot: snapshot.calculation_snapshot
  });
}

/** 批次行默认根数：后端没给剩余量时按根数相减，否则由剩余米数折算 */
function remainingBarCount(line: PurchaseGroupProgressLine, remaining: string | null): string {
  const snapshot = line.source_snapshot;
  const count =
    line.remaining_purchase_quantity === undefined
      ? remainingPurchaseQuantity(snapshot.suggested_bar_count, line.purchased_bar_count, true)
      : pipeRootsFromMeters(remaining || '', snapshot.raw_bar_length_m);
  return count ?? '';
}

/** 采购需求的一行转成待填写的批次行，数量默认带剩余采购量 */
export function groupDraft(line: PurchaseGroupProgressLine): PurchaseLineDraft {
  const snapshot = line.source_snapshot;
  const weightLine = isWeightGroupLine(line);
  const remaining = remainingForBatch(
    line,
    weightLine ? snapshot.suggested_purchase_weight_kg || line.required_quantity : line.required_quantity
  );
  const byBar = Boolean(snapshot.raw_bar_length_m) && !weightLine;
  return {
    batch_source: line,
    material_color: purchaseMaterialColor(snapshot),
    purchase_group_line_id: line.id,
    material_catalog_id: snapshot.material_catalog_id,
    material_selection_snapshot: snapshot.material_selection_snapshot,
    bom_id: snapshot.bom_id || undefined,
    bom_line_id: snapshot.bom_line_id || undefined,
    bom_number: snapshot.bom_number_snapshot,
    bom_status: '',
    bom_status_display: '',
    line_number: line.line_number,
    section_type: snapshot.section_type_snapshot,
    section_title: snapshot.section_title_snapshot,
    category: snapshot.category_snapshot,
    product_line_id: snapshot.product_line_id_snapshot || '',
    product_line_number: 0,
    product_number: snapshot.product_number_snapshot,
    product_name: snapshot.product_name_snapshot,
    product_specification: snapshot.product_specification_snapshot,
    product_color: '',
    material: snapshot.material_snapshot,
    part_name: snapshot.part_name_snapshot,
    specification: snapshot.specification_snapshot,
    raw_material: snapshot.raw_material_snapshot,
    source_bom_line_id_snapshot: snapshot.source_bom_line_id_snapshot || '',
    required_quantity: line.required_quantity,
    source_quantity_field: snapshot.source_quantity_field,
    source_quantity_text: snapshot.source_quantity_text,
    source_unit_text: line.source_unit_text,
    quantity_parse_status: snapshot.quantity_parse_status,
    suggested_supplier_category: groupSupplierCategory(snapshot),
    category_source: 'UNKNOWN',
    material_attributes_snapshot: snapshot.material_attributes_snapshot,
    calculation_snapshot: snapshot.calculation_snapshot,
    raw_bar_length_m: snapshot.raw_bar_length_m,
    suggested_bar_count: snapshot.suggested_bar_count,
    suggested_purchase_meters: snapshot.suggested_purchase_meters,
    raw_bar_weight_kg: snapshot.raw_bar_weight_kg,
    suggested_purchase_weight_kg: snapshot.suggested_purchase_weight_kg,
    supplier_id: null,
    delivery_date: '',
    actual_bar_count: byBar ? remainingBarCount(line, remaining) : '',
    actual_purchase_quantity: byBar ? '' : (remaining ?? ''),
    unit_price: ''
  };
}

/** 订单或打样单来源的一行转成待填写的采购行 */
export function sourceDraft(line: PurchaseOrderSourceLine, fillPipeWeight: boolean): PurchaseLineDraft {
  return {
    ...line,
    supplier_id: null,
    delivery_date: '',
    actual_bar_count: String(line.suggested_bar_count ?? ''),
    actual_purchase_quantity:
      fillPipeWeight && line.section_type === 'PROFILE' ? line.suggested_purchase_weight_kg || '' : '',
    unit_price: ''
  };
}

function groupBatchLines(rows: PurchaseLineDraft[], keyOf: (line: PurchaseLineDraft) => string) {
  const groups = new Map<string, PurchaseLineDraft[]>();
  for (const line of rows) {
    const key = keyOf(line);
    const group = groups.get(key);
    if (group) group.push(line);
    else groups.set(key, [line]);
  }
  return groups;
}

/** 按分区、品名、规格聚拢；多款产品合并采购时分区用 BOM 的固定顺序 */
export function sortedBatchLines(rows: PurchaseLineDraft[], multipleProducts: boolean): PurchaseLineDraft[] {
  // 每次从需求行号确定首次出现的位置，刷新加入的新行也沿用同一顺序。
  const sourceOrder = rows.slice().sort((a, b) => a.line_number! - b.line_number!);
  const sections = groupBatchLines(sourceOrder, line => line.section_title.trim());
  const sectionOrder = multipleProducts
    ? new Set([...fixedSectionDefinitions.map(section => section.title), ...sections.keys()])
    : sections.keys();
  const sorted: PurchaseLineDraft[] = [];
  for (const title of sectionOrder) {
    const names = groupBatchLines(sections.get(title) ?? [], line => materialTitle(line).trim());
    for (const sameName of names.values()) {
      const specs = groupBatchLines(sameName, line => materialSpecificationValue(line).toUpperCase());
      for (const sameSpec of specs.values()) sorted.push(...sameSpec);
    }
  }
  return sorted;
}

/** 表格插槽里的行没有类型 */
export const asLine = (row: unknown) => row as PurchaseLineDraft;

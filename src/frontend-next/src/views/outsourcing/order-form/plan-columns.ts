import { componentSourceColumns } from '@/utils/componentSourceColumns';
import type { PlanColumn } from './plan-types';

interface ColumnMode {
  cutting: boolean;
  printPieces: boolean;
  /** 按部位（来源布料）展开的新 BOM */
  parts: boolean;
}

function partColumns(printPieces: boolean): PlanColumn[] {
  return [
    ...(printPieces
      ? [
          { key: 'select_piece', label: '丝印', width: 56 },
          { key: 'parent_name', label: '所属部位', width: 120 }
        ]
      : []),
    { key: 'part_name', label: printPieces ? '裁片' : '目标部位', width: 150 },
    { key: 'specification', label: '规格', width: 150 },
    ...componentSourceColumns,
    { key: 'unit', label: '单位', width: 60 },
    { key: 'order_required', label: printPieces ? '订单应印数量' : 'BOM需求', width: 110, num: true },
    ...(printPieces ? [] : [{ key: 'quantity', label: '计划回货数量', width: 128, num: true }]),
    { key: 'factory', label: '加工厂', width: 168 },
    { key: 'unit_price', label: printPieces ? '丝印单价' : '部位单价', width: 128, num: true },
    { key: 'planned_amount', label: '计划金额（元）', width: 120, num: true }
  ];
}

const legacyCuttingColumns: PlanColumn[] = [
  { key: 'part_name', label: '部位', width: 120 },
  { key: 'fabric_material', label: '材质', width: 90 },
  { key: 'specification', label: '规格', width: 140 },
  { key: 'fabric_color', label: '颜色', width: 90 },
  { key: 'pieces_per_set', label: '每套片数', width: 88, num: true },
  { key: 'completed_craft_name', label: '加工状态', width: 100 },
  { key: 'order_required', label: '订单需求（套）', width: 116, num: true },
  { key: 'max_quantity', label: 'BOM参考（套）', width: 116, num: true },
  { key: 'purchase_reference', label: '采购入库参考（套）', width: 144, num: true },
  { key: 'quantity', label: '计划委外（套）', width: 128, num: true },
  { key: 'factory', label: '加工厂', width: 168 },
  { key: 'unit_price', label: '加工单价（元/套）', width: 132, num: true },
  { key: 'planned_amount', label: '计划金额（元）', width: 120, num: true }
];

const tubeColumns: PlanColumn[] = [
  { key: 'part_name', label: '部位', width: 88 },
  { key: 'material', label: '材质', width: 60 },
  { key: 'shape', label: '形状', width: 60 },
  { key: 'specification', label: '规格', width: 96 },
  { key: 'thickness', label: '厚度 mm', width: 72 },
  { key: 'cutting_length_mm', label: '切割长度 mm', width: 100 },
  { key: 'raw_color', label: '原料颜色', width: 76 },
  { key: 'order_required', label: '订单需求（支）', width: 108, num: true },
  { key: 'max_quantity', label: 'BOM参考（支）', width: 108, num: true },
  { key: 'purchase_reference', label: '采购入库参考（支）', width: 136, num: true },
  { key: 'quantity', label: '计划委外（支）', width: 112, num: true },
  { key: 'factory', label: '加工厂', width: 148 },
  { key: 'unit_area_sqm', label: '喷塑面积', width: 84, num: true },
  { key: 'price_unit', label: '计价方式', width: 88 },
  { key: 'unit_price', label: '加工单价', width: 128, num: true },
  { key: 'planned_amount', label: '计划金额（元）', width: 112, num: true },
  { key: 'spray_color', label: '喷塑颜色', width: 80 }
];

function sourceColumns(mode: ColumnMode): PlanColumn[] {
  if (mode.parts) return partColumns(mode.printPieces);
  return mode.cutting ? legacyCuttingColumns : tubeColumns;
}

const insertAt = (columns: PlanColumn[], index: number, added: PlanColumn[]) => [
  ...columns.slice(0, index),
  ...added,
  ...columns.slice(index)
];

interface PlanColumnMode extends ColumnMode {
  combined: boolean;
  /** 新旧两种 BOM 同表 */
  mixed: boolean;
  /** 同布料同部位的几款并成一行，颜色列写各款数量，布料颜色在悬浮说明里 */
  fabricPlan: boolean;
}

export function planColumns(mode: PlanColumnMode): PlanColumn[] {
  const source = sourceColumns(mode);
  const factoryIndex = source.findIndex(column => column.key === 'factory');
  let columns = insertAt(source, factoryIndex + 1, [{ key: 'return_date', label: '预计回货日期', width: 136 }]);
  if (!mode.combined) return columns;
  if (mode.mixed) {
    // 新旧 BOM 的共同字段用同一列，旧版独有的每套片数及采购参考仍可查看。
    const partKeys = new Set([...columns.map(column => column.key), 'fabric_material', 'fabric_color']);
    const legacy = sourceColumns({ ...mode, parts: false })
      .filter(column => !partKeys.has(column.key))
      .map(column => ({ ...column, legacyOnly: true }));
    // 丝印没有计划数量列，仍插在最后一列之前。
    const quantityIndex = columns.findIndex(column => column.key === 'quantity');
    columns = insertAt(columns, quantityIndex < 0 ? columns.length - 1 : quantityIndex, legacy);
  }
  if (mode.fabricPlan) columns = columns.filter(column => !['source_color', 'fabric_color'].includes(column.key));
  return [
    { key: 'product_label', label: '产品', width: 190 },
    { key: 'product_color', label: '产品颜色', width: 128 },
    ...columns
  ];
}

export function partConfirmColumns(printPieces: boolean, feesDeferred: boolean): PlanColumn[] {
  return [
    ...(printPieces ? [{ key: 'parent_name', label: '所属部位', width: 120 }] : []),
    { key: 'part_name', label: printPieces ? '裁片' : '部位', width: 150 },
    { key: 'specification', label: '规格', width: 150 },
    ...componentSourceColumns,
    { key: 'factory', label: '加工厂', width: 160 },
    { key: 'return_date', label: '预计回货日期', width: 120 },
    { key: 'quantity', label: printPieces ? '订单应印数量' : '计划回货数量', width: 120, num: true },
    ...(feesDeferred
      ? []
      : [
          { key: 'unit_price', label: '加工单价', width: 120, num: true },
          { key: 'planned_amount', label: '计划金额（元）', width: 120, num: true }
        ])
  ];
}

/** 几款同单时的确认表：同布料同部位的几款仍并成一行 */
export function groupConfirmColumns(printEntry: boolean): PlanColumn[] {
  return [
    { key: 'product_label', label: '产品', width: 190 },
    { key: 'product_color', label: '产品颜色', width: 128 },
    ...(printEntry ? [{ key: 'parent_name', label: '所属部位', width: 120 }] : []),
    { key: 'part_name', label: printEntry ? '裁片' : '部位', width: 150 },
    { key: 'factory', label: '加工厂', width: 160 },
    { key: 'return_date', label: '预计回货日期', width: 120 },
    { key: 'quantity', label: '计划数量', width: 110, num: true },
    { key: 'unit_price', label: '加工单价', width: 120, num: true }
  ];
}

/** 不按部位展开来源布料的单款确认表 */
export function legacyConfirmColumns(cutting: boolean, feesDeferred: boolean): PlanColumn[] {
  return [
    { key: 'part_name', label: '部位', width: 88 },
    { key: cutting ? 'fabric_material' : 'material', label: '材质', width: 80 },
    ...(cutting
      ? []
      : [
          { key: 'shape', label: '形状', width: 64 },
          { key: 'thickness', label: '厚度 mm', width: 76 },
          { key: 'spray_color', label: '喷塑颜色', width: 84 }
        ]),
    { key: 'factory', label: '加工厂', width: 144 },
    { key: 'return_date', label: '预计回货日期', width: 104 },
    { key: 'quantity', label: `计划委外（${cutting ? '套' : '支'}）`, width: 120, num: true },
    ...(cutting
      ? []
      : [
          { key: 'line_area', label: '喷塑面积（㎡）', width: 120, num: true },
          { key: 'price_unit', label: '计价方式', width: 80 }
        ]),
    ...(feesDeferred
      ? []
      : [
          { key: 'unit_price', label: '加工单价', width: 100, num: true },
          { key: 'planned_amount', label: '计划金额（元）', width: 120, num: true }
        ])
  ];
}

export const columnsWidth = (columns: PlanColumn[]) => columns.reduce((sum, column) => sum + column.width, 0);

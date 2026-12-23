import type { TubeSourceKind } from '@/types/tubeOutsourcing';

export interface DetailColumn {
  key: string;
  label: string;
  width: number;
  num?: boolean;
}

export interface LineColumnOptions {
  cutting: boolean;
  /** 是否列出面积计价、单价和金额 */
  priced: boolean;
  source: TubeSourceKind | undefined;
  quantityLabel: string;
  quantityUnit: string;
  /** 已扣、原单折算或待扣 */
  stockLabel: string;
}

const tubeColumns: DetailColumn[] = [
  { key: 'part_name', label: '部位', width: 100 },
  { key: 'material', label: '材质', width: 75 },
  { key: 'shape', label: '形状', width: 80 },
  { key: 'specification', label: '规格', width: 140 },
  { key: 'thickness', label: '厚度 mm', width: 85 },
  { key: 'cutting_length_mm', label: '切割长度 mm', width: 110 },
  { key: 'raw_color', label: '原料颜色', width: 100 },
  { key: 'spray_color', label: '喷塑颜色', width: 90 },
  { key: 'factory_name', label: '加工厂', width: 130 }
];

const cuttingColumns: DetailColumn[] = [
  { key: 'part_name', label: '部位', width: 100 },
  { key: 'fabric_material', label: '材质', width: 90 },
  { key: 'specification', label: '规格', width: 140 },
  { key: 'fabric_color', label: '颜色', width: 90 },
  { key: 'pieces_per_set', label: '每套片数', width: 90, num: true },
  { key: 'completed_craft_name', label: '加工状态', width: 100 },
  { key: 'factory_name', label: '加工厂', width: 130 }
];

const barColumns: DetailColumn[] = [
  { key: 'pieces_per_bar', label: '切割支数 支/根', width: 115, num: true },
  { key: 'raw_bar_length_m', label: '原材料长度 m/根', width: 130, num: true }
];

const areaColumns: DetailColumn[] = [
  { key: 'unit_area_sqm', label: '单支面积（㎡）', width: 120, num: true },
  { key: 'line_area_sqm', label: '本行面积（㎡）', width: 120, num: true },
  { key: 'price_unit', label: '计价方式', width: 95 }
];

function priceColumns(cutting: boolean, quantityUnit: string): DetailColumn[] {
  return [
    ...(cutting ? [] : areaColumns),
    { key: 'unit_price', label: cutting ? `加工单价（元/${quantityUnit}）` : '加工单价', width: 145, num: true },
    { key: 'planned_amount', label: '计划金额（元）', width: 135, num: true }
  ];
}

/** 批次单明细的列：只有原材料管材才有支、根、米的折算 */
export function lineColumns(options: LineColumnOptions): DetailColumn[] {
  const { cutting, priced, source, quantityLabel, quantityUnit, stockLabel } = options;
  const rawPipe = source === 'RAW_PIPE';
  return [
    ...(cutting ? cuttingColumns : tubeColumns),
    ...(rawPipe ? barColumns : []),
    { key: 'quantity', label: `${quantityLabel}（${quantityUnit}）`, width: 130, num: true },
    ...(rawPipe
      ? [
          { key: 'stock_quantity', label: `${stockLabel}（根）`, width: 105, num: true },
          { key: 'meters', label: `${stockLabel}（米）`, width: 115, num: true }
        ]
      : []),
    ...(priced ? priceColumns(cutting, quantityUnit) : [])
  ];
}

export const materialColumns: DetailColumn[] = [
  { key: 'name', label: '材料名称', width: 150 },
  { key: 'specification', label: '规格', width: 120 },
  { key: 'material', label: '材质', width: 90 },
  { key: 'color', label: '颜色', width: 90 },
  { key: 'factory_name', label: '加工厂', width: 140 },
  { key: 'quantity', label: '外发数量', width: 120, num: true },
  { key: 'unit', label: '单位', width: 70 },
  { key: 'warehouse_name', label: '来源仓库', width: 130 },
  { key: 'zone_name', label: '来源库区', width: 120 }
];

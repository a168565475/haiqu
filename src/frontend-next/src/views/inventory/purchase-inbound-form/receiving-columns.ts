import type { ReceivingMode } from './receiving-line';

export interface ReceivingColumn {
  key: string;
  label: string;
  width: number;
  num?: boolean;
}

interface ColumnContext {
  mode: ReceivingMode;
  /** 本组材料用到的属性，每项一列 */
  attributes: string[];
  /** 全部按根点收时，「已收」其实是合格加待检 */
  allRowsByRoots: boolean;
}

const attributeWidth = (label: string) => (label === '颜色' ? 104 : 88);

/** 表头和列宽；单元格在 line-row.vue 里按同样的条件和顺序排列 */
export function receivingColumns({ mode, attributes, allRowsByRoots }: ColumnContext): ReceivingColumn[] {
  const direct = mode === 'DIRECT';
  const sample = mode === 'SAMPLE';
  const when = (shown: boolean, column: ReceivingColumn) => (shown ? [column] : []);
  return [
    { key: 'select', label: '', width: 44 },
    { key: 'number', label: '序号', width: 48 },
    { key: 'material', label: '物料信息', width: 152 },
    ...when(sample, { key: 'specification', label: '规格', width: 200 }),
    ...when(!direct, { key: 'supplier', label: '供应商', width: 124 }),
    ...(sample ? [] : attributes.map(label => ({ key: `attribute-${label}`, label, width: attributeWidth(label) }))),
    ...when(direct, { key: 'supplier', label: '供应商', width: 148 }),
    ...when(direct, { key: 'demand', label: '需求数量', width: 80, num: true }),
    { key: 'purchase', label: '采购数量', width: direct ? 80 : 92, num: true },
    {
      key: 'received',
      label: allRowsByRoots && !direct ? '合格及待检' : '累计已收',
      width: direct ? 80 : 96,
      num: true
    },
    ...when(!sample && !direct, { key: 'remaining', label: '待收数量', width: 92, num: true }),
    { key: 'quantity', label: sample ? '本次入库数量' : '本次到货数量', width: 128, num: sample },
    ...when(direct, { key: 'place', label: '存放位置', width: 176 }),
    ...when(!direct, { key: 'warehouse', label: '材料仓', width: 136 }),
    ...when(!direct, { key: 'zone', label: '库区', width: 116 }),
    { key: 'remark', label: direct ? '备注' : '差异说明', width: direct ? 112 : 152 },
    { key: 'status', label: '状态', width: 80 }
  ];
}

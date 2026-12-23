import { formatQuantity } from '@/utils/format';
import type { MaterialTrackingRow, TrackingStage } from '@/types/materialTracking';

export type TableStage = TrackingStage | 'coating_factories';
export type DetailSection = TableStage | 'packaging_requirements';

export interface StageLine {
  stage: TableStage;
  label: string;
}

/** 各环节的完整名称，用于明细窗口标题和无障碍名称 */
export const columns: Record<DetailSection, string> = {
  steel_purchase: '钢管下单日',
  metal_issue: '管材仓库出库日',
  metal_completion: '最近金工合格完成日',
  metal_report: '最近金工报工日',
  coating_dispatch: '最近交喷塑日',
  coating_factories: '喷塑厂家',
  coating_receipt: '最近喷塑回厂日',
  fabric_purchase: '布料下单日',
  fabric_arrival: '布料到齐日',
  sewn_receipt: '最近布面入库日',
  plastic_purchase: '塑料件下单日',
  plastic_receipt: '塑料件最近入库日',
  hardware_purchase: '五金下单日',
  hardware_receipt: '五金最近入库日',
  packaging_purchase: '包材下单日',
  packaging_receipt: '包材最近入库日',
  assembly_first: '首次装配报工日期／线号',
  assembly_completion: '装配完工登记日',
  finished_receipt: '成品已入库数量',
  packaging_requirements: '包装要求'
};

/** 十九个环节按材料归成六列，一列里逐行写短名称和日期，1440 宽也能一屏看完 */
export const groups: Array<{ label: string; width: number; lines: StageLine[] }> = [
  {
    label: '管材 / 金工',
    width: 132,
    lines: [
      { stage: 'steel_purchase', label: '钢管下单' },
      { stage: 'metal_issue', label: '仓库出库' },
      { stage: 'metal_completion', label: '金工合格' },
      { stage: 'metal_report', label: '金工报工' }
    ]
  },
  {
    label: '喷塑',
    width: 108,
    lines: [
      { stage: 'coating_dispatch', label: '交出' },
      { stage: 'coating_receipt', label: '回厂' },
      { stage: 'coating_factories', label: '厂家' }
    ]
  },
  {
    label: '布料 / 布面',
    width: 132,
    lines: [
      { stage: 'fabric_purchase', label: '布料下单' },
      { stage: 'fabric_arrival', label: '布料到齐' },
      { stage: 'sewn_receipt', label: '布面入库' }
    ]
  },
  {
    label: '塑料件 / 五金',
    width: 132,
    lines: [
      { stage: 'plastic_purchase', label: '塑料下单' },
      { stage: 'plastic_receipt', label: '塑料入库' },
      { stage: 'hardware_purchase', label: '五金下单' },
      { stage: 'hardware_receipt', label: '五金入库' }
    ]
  },
  {
    label: '包材',
    width: 108,
    lines: [
      { stage: 'packaging_purchase', label: '下单' },
      { stage: 'packaging_receipt', label: '入库' }
    ]
  },
  {
    label: '装配 / 成品',
    width: 150,
    lines: [
      { stage: 'assembly_first', label: '首次装配' },
      { stage: 'assembly_completion', label: '装配完工' },
      { stage: 'finished_receipt', label: '成品入库' }
    ]
  }
];

export function cellText(row: MaterialTrackingRow, stage: TableStage): string {
  if (stage === 'coating_factories') return row.coating_factories.join('、') || '—';
  if (stage === 'finished_receipt') {
    return row.finished_quantities.map(item => formatQuantity(item.quantity, item.unit)).join(' / ') || '0';
  }
  const { date, note, batch_count: batchCount } = row.stages[stage];
  if (stage === 'assembly_completion' && !date && batchCount) return '部分工序已完工';
  if (stage === 'assembly_first' && date && row.assembly_lines.length) {
    return `${date} / ${row.assembly_lines.join('、')} 号线`;
  }
  return date || note || '—';
}

/** 鼠标停留时的说明；列窄放不下时也靠它看全 */
export function cellTitle(row: MaterialTrackingRow, stage: TableStage): string {
  const text = cellText(row, stage);
  if (stage === 'coating_factories') return text;
  const { note } = row.stages[stage];
  return note && note !== text ? `${text}\n${note}` : text;
}

export function hasDetail(row: MaterialTrackingRow, stage: TableStage): boolean {
  if (stage === 'coating_factories') return row.coating_factories.length > 0;
  const { batch_count: batchCount, note } = row.stages[stage];
  return batchCount > 0 || (stage === 'fabric_arrival' && Boolean(note));
}

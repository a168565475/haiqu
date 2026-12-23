import type { WorkshopDailyRow, WorkshopDailyTable } from '@/types/workshopDailyReport';

export interface DailyColumn {
  field: Exclude<keyof WorkshopDailyRow, 'products'>;
  label: string;
  width?: number;
  minWidth?: number;
  numeric?: boolean;
}

interface DailyTable {
  title: string;
  unitNote?: string;
  note?: string;
  columns: DailyColumn[];
}

const task: DailyColumn = { field: 'task_number', label: '生产任务单号', minWidth: 124 };
const product: DailyColumn = { field: 'product_name', label: '产品名称', minWidth: 130 };
const color: DailyColumn = { field: 'color', label: '颜色', minWidth: 130 };
const orderQuantity: DailyColumn = { field: 'order_quantity', label: '订单量', width: 112, numeric: true };
const today: DailyColumn = { field: 'today', label: '当日完成', width: 112, numeric: true };
const cumulative: DailyColumn = { field: 'cumulative', label: '累计完成', width: 112, numeric: true };
const remaining: DailyColumn = { field: 'remaining', label: '还差', width: 112, numeric: true };

export const dailyTables: Record<WorkshopDailyTable, DailyTable> = {
  metal: {
    title: '管件完成进度',
    unitNote: '单位：支',
    columns: [
      task,
      product,
      color,
      { field: 'part_name', label: '管件名称', minWidth: 120 },
      { field: 'specification', label: '管子规格（mm）', minWidth: 130 },
      { ...orderQuantity, label: '应做', width: 96 },
      { ...today, width: 96 },
      { ...cumulative, width: 96 },
      { ...remaining, width: 96 }
    ]
  },
  'sewing-detail': {
    title: '员工工序明细',
    columns: [
      task,
      product,
      color,
      { field: 'employee', label: '员工', width: 88 },
      { field: 'operation', label: '工序', minWidth: 110 },
      { ...today, label: '当日工序数量' }
    ]
  },
  // 接口还没有车缝的累计和还差数据，先不放这两列
  'sewing-orders': {
    title: '订单进度',
    note: '“累计完成”和“还差”的统计方式待核对，暂不显示。',
    columns: [task, product, color, orderQuantity]
  },
  assembly: {
    title: '产品装配进度',
    note: '按车间提交成品入库申请的日期统计。',
    columns: [task, product, color, orderQuantity, today, cumulative, remaining]
  }
};

/** 装配没有数量是因为当前账号不能看入库；其他为空显示“—” */
export function displayDaily(report: WorkshopDailyTable, row: WorkshopDailyRow, column: DailyColumn) {
  const value = row[column.field];
  if (!column.numeric) return value || '—';
  if (value === null || value === undefined) return report === 'assembly' ? '无查看权限' : '—';
  const [whole = '', fraction] = value.split('.');
  const formatted = whole.replace(/\B(?=(\d{3})+(?!\d))/g, ',') + (fraction ? `.${fraction}` : '');
  const unit = report === 'metal' ? '' : row.order_unit || row.unit;
  return unit ? `${formatted} ${unit}` : formatted;
}

import type { BoardColumn } from './types';

const number = (key: string, label: string, width: string): BoardColumn => ({ key, label, width, align: 'right' });

/** 任务执行进度：每行是一道已排产、还没做完的工序 */
export const taskColumns: BoardColumn[] = [
  { key: 'order', label: '工单编号', width: '16%' },
  { key: 'product', label: '产品', width: '26%', tone: 'strong' },
  { key: 'process', label: '工序', width: '10%', tone: 'strong' },
  { ...number('percent', '进度', '19%'), tone: 'accent' },
  number('due', '计划完成', '13%'),
  { ...number('late', '逾期', '16%'), tone: 'bad' }
];

export const workReportColumns: BoardColumn[] = [
  { key: 'time', label: '时间', width: '13%' },
  { key: 'worker', label: '报工人', width: '14%' },
  { key: 'process', label: '工序', width: '20%', tone: 'strong' },
  { key: 'product', label: '产品', width: '21%', tone: 'strong' },
  { key: 'order', label: '工单编号', width: '17%' },
  { ...number('quantity', '报工数', '15%'), tone: 'accent' }
];

export const qualityColumns: BoardColumn[] = [
  { key: 'date', label: '回货日期', width: '14%' },
  { key: 'factory', label: '加工厂', width: '22%' },
  { key: 'process', label: '工序', width: '12%', tone: 'strong' },
  { key: 'part', label: '部件', width: '22%', tone: 'strong' },
  { ...number('received', '实收数', '16%'), tone: 'accent' },
  { ...number('defective', '不良数', '14%'), tone: 'bad' }
];

export const employeeColumns: BoardColumn[] = [
  { key: 'name', label: '员工', width: '25%', tone: 'strong' },
  { ...number('today', '今日报工数', '25%'), tone: 'accent' },
  number('week', '本周报工数', '25%'),
  number('month', '本月报工数', '25%')
];

export const stockColumns: BoardColumn[] = [
  { key: 'name', label: '材料名', width: '22%', tone: 'strong' },
  { key: 'specification', label: '规格', width: '28%' },
  { key: 'category', label: '分类', width: '18%' },
  { key: 'warehouse', label: '仓库', width: '16%' },
  { ...number('quantity', '库存数', '16%'), tone: 'accent' }
];

export const movementColumns: BoardColumn[] = [
  { key: 'date', label: '日期', width: '9%' },
  { key: 'number', label: '单号', width: '19%' },
  { key: 'name', label: '材料名', width: '17%', tone: 'strong' },
  { key: 'specification', label: '规格', width: '14%' },
  { ...number('quantity', '数量', '14%'), tone: 'accent' },
  { key: 'type', label: '类型', width: '12%' },
  { key: 'warehouse', label: '仓库', width: '15%' }
];

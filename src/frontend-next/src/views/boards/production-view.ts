import type {
  BoardStage,
  ProductionBoardOrder,
  ProductionBoardOrders,
  ProductionBoardPayload,
  ProductionBoardQuality,
  ProductionBoardReports,
  QualityDay
} from '@/types/boards';
import { clockTime, percentOf, shortDate, withUnit } from './format';
import type { BoardMetric, BoardOrder, BoardProcess, BoardRow } from './types';

const stageStates = { DONE: 'done', WORKING: 'working', WAITING: 'waiting', UNKNOWN: 'unknown' } as const;

/** 较昨日的变化；两天都是 0 时不显示 */
function comparison(today: number, yesterday: number, options: { moreIsGood: boolean; unit?: string }) {
  const change = Number((today - yesterday).toFixed(2));
  if (!change) return undefined;
  const direction = change > 0 ? ('up' as const) : ('down' as const);
  return {
    text: `${Math.abs(change)}${options.unit ?? ''}`,
    direction,
    good: change > 0 === options.moreIsGood
  };
}

const defectRate = (day: QualityDay) => (day.checked ? percentOf(day.defective, day.checked) : null);

function qualityMetrics(quality: ProductionBoardQuality | null | undefined): BoardMetric[] {
  const rate = quality ? defectRate(quality.today) : null;
  const before = quality ? defectRate(quality.yesterday) : null;
  return [
    {
      label: '今日外发不良数',
      value: quality?.today.defective ?? null,
      tone: 'bad',
      comparison: quality
        ? comparison(quality.today.defective, quality.yesterday.defective, { moreIsGood: false })
        : undefined
    },
    {
      label: '今日外发不良率',
      value: rate === null ? null : `${rate.toFixed(2)}%`,
      tone: 'bad',
      comparison:
        rate === null || before === null ? undefined : comparison(rate, before, { moreIsGood: false, unit: '%' })
    }
  ];
}

const overdueStages = (orders: ProductionBoardOrders) =>
  orders.schedules_readable ? orders.items.flatMap(order => order.stages).filter(stage => stage.overdue).length : null;

export function productionMetrics(data: ProductionBoardPayload | undefined): BoardMetric[] {
  const orders = data?.orders.data;
  const reports = data?.reports.data;
  return [
    { label: '待生产工单数', value: orders?.counts.waiting ?? null },
    { label: '进行中工单数', value: orders?.counts.working ?? null, tone: 'warn' },
    { label: '今日完成工单数', value: orders?.counts.completed_today ?? null, tone: 'accent' },
    {
      label: '今日报工数',
      value: reports?.today ?? null,
      tone: 'accent',
      comparison: reports ? comparison(reports.today, reports.yesterday, { moreIsGood: true }) : undefined
    },
    ...qualityMetrics(data?.quality.data),
    { label: '七天内待交货工单', value: orders?.counts.due_soon ?? null },
    { label: '逾期工单数', value: orders?.counts.overdue ?? null, tone: 'bad' },
    { label: '逾期工序数', value: orders ? overdueStages(orders) : null, tone: 'bad' }
  ];
}

function stageNote(stage: BoardStage) {
  if (stage.state === 'DONE') return '已完成';
  if (stage.due_date) return `${shortDate(stage.due_date)} ${stage.overdue ? '已逾期' : '应完成'}`;
  return '';
}

const process = (stage: BoardStage): BoardProcess => ({
  label: stage.label,
  state: stageStates[stage.state],
  percent: stage.state === 'DONE' ? 100 : stage.percent,
  note: stageNote(stage),
  reason: stage.percent === null && stage.state !== 'DONE' ? stage.note : '',
  overdue: stage.overdue
});

const productName = (order: ProductionBoardOrder) =>
  order.product_count > 1 ? `${order.product} 等 ${order.product_count} 款` : order.product;

function emptyStages(order: ProductionBoardOrder, schedulesReadable: boolean) {
  if (!schedulesReadable) return '无权查看排产';
  return order.scheduled ? '没有厂内工序' : '还没排产';
}

/** 工单太多时只显示交期最早的一批，要写明 */
export const orderScope = (orders: ProductionBoardOrders | null | undefined) =>
  orders && orders.total > orders.items.length
    ? `交期最早的 ${orders.items.length} 单，共 ${orders.total} 单`
    : undefined;

export const orderRows = (orders: ProductionBoardOrders | null | undefined): BoardOrder[] =>
  (orders?.items ?? []).map(order => ({
    id: order.id,
    number: order.task_number,
    productCode: order.product_number || '—',
    product: productName(order),
    specification: order.specification || '—',
    planned: withUnit(order.quantity, order.unit),
    priority: order.priority_display,
    processes: order.stages.map(process),
    status: emptyStages(order, orders!.schedules_readable)
  }));

const daysBetween = (from: string, to: string) => Math.round((Date.parse(to) - Date.parse(from)) / 86_400_000);

/** 已排产、还没做完的工序，计划日期早的在前 */
export function taskRows(orders: ProductionBoardOrders | null | undefined, today: string): BoardRow[] {
  return (orders?.items ?? [])
    .flatMap(order => order.stages.map(stage => ({ order, stage })))
    .filter(({ stage }) => stage.key !== 'RECEIPT' && stage.state !== 'DONE')
    .sort((left, right) => (left.stage.due_date ?? '9999').localeCompare(right.stage.due_date ?? '9999'))
    .map(({ order, stage }) => ({
      order: order.task_number,
      product: productName(order),
      process: stage.label,
      percent: stage.percent === null ? stage.note : `${stage.percent}%`,
      due: shortDate(stage.due_date),
      late: stage.overdue ? `逾期 ${daysBetween(stage.due_date!, today)} 天` : '—'
    }));
}

export const reportRows = (reports: ProductionBoardReports | null | undefined): BoardRow[] =>
  (reports?.recent ?? []).map(row => ({
    time: clockTime(row.reported_at),
    worker: row.worker,
    process: row.process,
    product: row.product,
    order: row.task_number,
    quantity: withUnit(row.quantity, row.unit)
  }));

export const employeeRows = (reports: ProductionBoardReports | null | undefined): BoardRow[] =>
  (reports?.employees ?? []).map(({ name, today, week, month }) => ({ name, today, week, month }));

export const employeeRanking = (reports: ProductionBoardReports | null | undefined) =>
  (reports?.employees ?? []).filter(row => row.month).map(row => ({ id: row.id, name: row.name, value: row.month }));

/** 没有报工时说明最近一次是哪天，看得出是没人报还是没接上 */
export function noReports(reports: ProductionBoardReports | null | undefined, period: '今日' | '本月') {
  const latest = reports?.latest_date;
  return latest ? `${period}暂无报工，最近一次是 ${shortDate(latest)}` : `${period}暂无报工`;
}

export const qualityRows = (quality: ProductionBoardQuality | null | undefined): BoardRow[] =>
  (quality?.recent ?? []).map(row => ({
    date: shortDate(row.date),
    factory: row.factory || '—',
    process: row.process,
    part: row.part,
    received: withUnit(row.received, row.unit),
    defective: row.defective ?? '待检'
  }));

export function noChecks(quality: ProductionBoardQuality | null | undefined) {
  return quality?.pending ? `本月还没有检验过外发回货，${quality.pending} 单待检` : '本月还没有检验过外发回货';
}

import type { StatusTone } from '@/components/list/status-tone';
import type {
  ProductionDashboardPayload,
  ProductionDashboardSection,
  ProductionDashboardTask
} from '@/types/productionDashboard';

const businessDate = new Intl.DateTimeFormat('sv-SE', {
  timeZone: 'Asia/Shanghai',
  year: 'numeric',
  month: '2-digit',
  day: '2-digit'
});
const clock = new Intl.DateTimeFormat('zh-CN', {
  timeZone: 'Asia/Shanghai',
  hour: '2-digit',
  minute: '2-digit',
  second: '2-digit'
});
const numberFormat = new Intl.NumberFormat('zh-CN', { maximumFractionDigits: 6 });

/** 上海时间的日期，工厂按这个日期算“今天” */
export const dateInShanghai = (value: Date | string = new Date()) => businessDate.format(new Date(value));

export function clockText(value: string) {
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? '' : clock.format(date);
}

export function quantity(value: string | number | null | undefined) {
  if (value === null || value === undefined || value === '') return '—';
  const number = Number(value);
  return Number.isFinite(number) ? numberFormat.format(number) : '—';
}

export const shortDate = (value: string | null | undefined) =>
  value ? value.slice(5, 10).replace('-', '/') : '未设日期';

/** 能看的分区才给数据；无权限和未知都当作没有，不能显示成 0 */
export function readable<T>(section: ProductionDashboardSection<T> | undefined): T | null {
  return section && ['READY', 'EMPTY'].includes(section.state) ? section.data : null;
}

export function sectionMessage(section: ProductionDashboardSection<unknown> | undefined, emptyText: string) {
  if (!section) return '数据暂不可用';
  if (section.state === 'FORBIDDEN') return section.reason || '没有此区域的查看权限';
  if (section.state === 'UNKNOWN') return section.reason || '数据暂不可用，请稍后刷新';
  return section.reason || emptyText;
}

/** 接口给的地址只认这几个业务页，其他一律不做成链接 */
export function safeHref(href: string): string | undefined {
  const known =
    /^\/(?:production-tasks|workshop\/(?:scheduling|plans|outsourcing|work-reports)|inventory\/finished-goods)(?:[/?#]|$)/;
  return known.test(href) && !/[\\\s]/.test(href) && !href.includes('..') ? href : undefined;
}

const isClosed = (task: ProductionDashboardTask) => ['COMPLETED', 'CANCELLED'].includes(task.status);

export const isOverdue = (task: ProductionDashboardTask) =>
  task.days_to_due !== null && task.days_to_due < 0 && !isClosed(task);

export function dueText(task: ProductionDashboardTask) {
  if (task.days_to_due === null) return '未设交期';
  if (isClosed(task)) return task.status_display;
  if (task.days_to_due < 0) return `已逾期 ${Math.abs(task.days_to_due)} 天`;
  return task.days_to_due === 0 ? '今天到期' : `剩余 ${task.days_to_due} 天`;
}

/** 已暂停或已过交期的前三单 */
export const attentionTasks = (tasks: ProductionDashboardTask[]) =>
  tasks.filter(task => task.status === 'PAUSED' || isOverdue(task)).slice(0, 3);

export const concern = (task: ProductionDashboardTask) =>
  task.status === 'PAUSED' ? '任务已暂停，请查看任务记录。' : `${dueText(task)}，请核对任务与计划。`;

/** 没有排产权限时接口也给空的 schedule_id，不能当成没排产 */
export function scheduleText(task: ProductionDashboardTask) {
  if (task.schedule_id) return '已有排产';
  const unscheduled = Object.values(task.stages).some(stage => stage.label === '尚未排产');
  return unscheduled ? '尚未排产' : '排产情况待核实';
}

const taskTones: Record<string, StatusTone> = {
  COMPLETED: 'done',
  PAUSED: 'waiting',
  DRAFT: 'neutral',
  PENDING_VALIDATION: 'neutral',
  READY: 'neutral',
  CANCELLED: 'neutral'
};
export const taskTone = (status: string): StatusTone => taskTones[status] ?? 'active';

const jobStatuses: Record<string, { label: string; tone: StatusTone }> = {
  COMPLETED: { label: '已完成', tone: 'done' },
  IN_PROGRESS: { label: '执行中', tone: 'active' },
  PAUSED: { label: '已暂停', tone: 'waiting' },
  CANCELLED: { label: '已取消', tone: 'neutral' }
};
export const jobStatus = (status: string) =>
  jobStatuses[status] ?? { label: '状态待核实', tone: 'neutral' as StatusTone };

/**
 * 日期明细的响应里如果某个分区已经没有权限，主页面也要立即撤掉这部分内容。
 * 只撤权，不用明细的数据覆盖主页面；没有变化时返回 null。
 */
export function withRevokedSections(current: ProductionDashboardPayload, latest: ProductionDashboardPayload) {
  type Sections = ProductionDashboardPayload['sections'];
  const revoked = (Object.keys(current.sections) as Array<keyof Sections>).filter(
    key => latest.sections[key].state === 'FORBIDDEN' && current.sections[key].state !== 'FORBIDDEN'
  );
  const sections: Sections = {
    ...current.sections,
    ...Object.fromEntries(
      revoked.map(key => [key, { state: 'FORBIDDEN', reason: latest.sections[key].reason, data: null }])
    )
  };
  const receipts = sections.receipts.data;
  const gapsRevoked =
    latest.sections.receipts.data?.pending_state === 'FORBIDDEN' &&
    receipts !== null &&
    receipts.pending_state !== 'FORBIDDEN';
  if (gapsRevoked) {
    sections.receipts = {
      ...sections.receipts,
      data: { ...receipts, pending_state: 'FORBIDDEN', pending_products: [] }
    };
  }
  return revoked.length || gapsRevoked ? { ...current, sections } : null;
}

import type { LocationQueryRaw } from 'vue-router';
import type { StatusTone } from '@/components/list/status-tone';
import type { PlanCategory } from '@/types/productionScheduling';
import { issueEntry } from '../plan-list/plan-issue';
import { taskJobStatus, taskWageStatus } from '../plan-list/plan-status';
import { clothEntry, finishedEntry, inProduction, metalEntry } from '../plan-list/plan-receipt';
import { productQuery, reportTargets, wageTargets } from '../plan-list/plan-wage';
import type { WageStatuses } from '../plan-list/plan-wage';
import type { PendingReceipt } from '../plan-list/use-pending-receipt';
import type { WorkshopPlanTask } from '../workshopPlanTasks';

export type GuideTopic = 'wage' | 'report' | 'issue' | 'semi' | 'finished';

export interface GuideTarget {
  key: string;
  label: string;
  query: LocationQueryRaw;
}

/** 判断一张单能不能做，要看的资料 */
export interface GuideSource {
  statuses: WageStatuses;
  category: PlanCategory;
  pending: PendingReceipt;
}

interface TopicConfig {
  /** 入口按钮和窗口标题 */
  title: string;
  question: string;
  route: string;
  /** 只有这些车间有；不写就是都有 */
  categories?: PlanCategory[];
  targets: (task: WorkshopPlanTask, source: GuideSource) => GuideTarget[];
  /** 这张单不能做时写明原因 */
  status: (task: WorkshopPlanTask, source: GuideSource) => { label: string; tone: StatusTone };
  empty: string;
  note: string;
}

const crafts = (names: string[]) => names.join('、');
const wageLabel = (task: WorkshopPlanTask, { statuses }: GuideSource) =>
  taskWageStatus(task, { statuses, failed: false });
const jobLabel = (task: WorkshopPlanTask, { statuses }: GuideSource) =>
  taskJobStatus(task, { statuses, failed: false });
const isCompleted = (task: WorkshopPlanTask, { statuses }: GuideSource) =>
  task.members.some(row => statuses[row.id]?.plan_status === 'COMPLETED');
/** 金工、装配报了工才能入库；报完的不能再报工，但正等着入库 */
const hasReported = (task: WorkshopPlanTask, { statuses }: GuideSource) =>
  task.members.some(row => Number(statuses[row.id]?.progress_percent) > 0);

function receiptStatus(task: WorkshopPlanTask, source: GuideSource): { label: string; tone: StatusTone } {
  if (!task.members.some(inProduction)) return { label: '还没开始生产', tone: 'neutral' };
  const approved = task.members.some(row => source.statuses[row.id]?.status === 'APPROVED');
  return approved ? { label: '还没报工', tone: 'waiting' } : wageLabel(task, source);
}

export const guideTopics: Record<GuideTopic, TopicConfig> = {
  wage: {
    title: '教我新建工价',
    question: '给哪张生产任务单定工价？点一下就开始。',
    route: 'wage-scheme-new',
    targets: ({ members }, { statuses }) =>
      wageTargets(members, statuses).map(row => ({
        key: row.id,
        label: crafts(row.craft_names),
        query: productQuery(row, statuses[row.id])
      })),
    status: wageLabel,
    empty: '最近的任务单都定过工价了。',
    note: '这里只列最近还没定工价的。没看到你要的，就在上面打单号找。'
  },
  report: {
    title: '教我报工',
    question: '给哪张生产任务单报工？点一下就开始。',
    route: 'work-report-new',
    targets: ({ members }, { statuses }) =>
      reportTargets(members, statuses)
        .filter(row => statuses[row.id]?.plan_status !== 'COMPLETED')
        .map(row => ({
          key: row.id,
          label: crafts(row.craft_names),
          query: productQuery(row, statuses[row.id])
        })),
    status: (task, source) =>
      isCompleted(task, source) ? { ...jobLabel(task, source), label: '已经报完' } : wageLabel(task, source),
    empty: '现在没有能报工的单。工价定好、厂长批准以后，才能报工。',
    note: '这里只列工价已批准、还没报完的。没看到你要的，就在上面打单号找。'
  },
  issue: {
    title: '教我领料',
    question: '给哪张生产任务单领料？点一下就开始。',
    route: 'material-issue-new',
    targets: (task, { category }) => {
      const { members, byTask, taskQuery, productQuery: query } = issueEntry(task, category);
      if (byTask) return [{ key: task.id, label: '整张单', query: taskQuery }];
      return members.map(row => ({ key: row.id, label: crafts(row.craft_names), query: query(row) }));
    },
    status: jobLabel,
    empty: '现在没有可以领料的任务单。',
    note: '这里列的是最近的任务单。没看到你要的，就在上面打单号找。'
  },
  semi: {
    title: '教我半成品入库',
    question: '哪张生产任务单的货要入库？点一下就开始。',
    route: 'internal-semi-receipt',
    categories: ['METAL', 'CUTTING', 'SEWING'],
    targets: (task, source) => {
      const { category, pending } = source;
      if (category === 'METAL' && !hasReported(task, source)) return [];
      const { query, reason } = category === 'METAL' ? metalEntry(task, pending) : clothEntry(task, category, pending);
      return reason ? [] : [{ key: task.id, label: '整张单', query }];
    },
    status: receiptStatus,
    empty: '现在没有能入库的单。金工要先领料、报工，才能入库。',
    note: '金工只列报过工的，裁剪、车缝列的是生产中的。没看到你要的，就在上面打单号找。'
  },
  finished: {
    title: '教我成品入库',
    question: '哪张生产任务单的成品要入库？点一下就开始。',
    route: 'workshop-assembly-plan',
    categories: ['ASSEMBLY'],
    targets: (task, source) => {
      const { planId, reason } = finishedEntry(task, source.pending);
      if (reason || !planId || !hasReported(task, source)) return [];
      return [{ key: task.id, label: '整张单', query: { receipt_plan_id: planId } }];
    },
    status: receiptStatus,
    empty: '现在没有能入库的单。装配先报了工，才能入库。',
    note: '这里只列报过工的装配单。没看到你要的，就在上面打单号找。'
  }
};

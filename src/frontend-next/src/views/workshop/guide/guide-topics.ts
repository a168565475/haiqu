import type { LocationQueryRaw } from 'vue-router';
import type { StatusTone } from '@/components/list/status-tone';
import type { PlanCategory } from '@/types/productionScheduling';
import { issueEntry } from '../plan-list/plan-issue';
import { taskJobStatus, taskWageStatus } from '../plan-list/plan-status';
import { productQuery, reportTargets, wageTargets } from '../plan-list/plan-wage';
import type { WageStatuses } from '../plan-list/plan-wage';
import type { WorkshopPlanTask } from '../workshopPlanTasks';

export type GuideTopic = 'wage' | 'report' | 'issue';

export interface GuideTarget {
  key: string;
  label: string;
  query: LocationQueryRaw;
}

interface TopicConfig {
  /** 入口按钮和窗口标题 */
  title: string;
  question: string;
  route: string;
  targets: (task: WorkshopPlanTask, statuses: WageStatuses, category: PlanCategory) => GuideTarget[];
  /** 这张单不能做时写明原因 */
  status: (task: WorkshopPlanTask, statuses: WageStatuses) => { label: string; tone: StatusTone };
  empty: string;
  note: string;
}

const crafts = (names: string[]) => names.join('、');

export const guideTopics: Record<GuideTopic, TopicConfig> = {
  wage: {
    title: '教我新建工价',
    question: '给哪张生产任务单定工价？点一下就开始。',
    route: 'wage-scheme-new',
    targets: ({ members }, statuses) =>
      wageTargets(members, statuses).map(row => ({
        key: row.id,
        label: crafts(row.craft_names),
        query: productQuery(row, statuses[row.id])
      })),
    status: (task, statuses) => taskWageStatus(task, { statuses, failed: false }),
    empty: '最近的任务单都定过工价了。',
    note: '这里只列最近还没定工价的。没看到你要的，就在上面打单号找。'
  },
  report: {
    title: '教我报工',
    question: '给哪张生产任务单报工？点一下就开始。',
    route: 'work-report-new',
    targets: ({ members }, statuses) =>
      reportTargets(members, statuses)
        .filter(row => statuses[row.id]?.plan_status !== 'COMPLETED')
        .map(row => ({
          key: row.id,
          label: crafts(row.craft_names),
          query: productQuery(row, statuses[row.id])
        })),
    status: (task, statuses) => {
      const reported = task.members.some(row => statuses[row.id]?.can_report);
      return reported
        ? { ...taskJobStatus(task, { statuses, failed: false }), label: '已经报完' }
        : taskWageStatus(task, { statuses, failed: false });
    },
    empty: '现在没有能报工的单。工价定好、厂长批准以后，才能报工。',
    note: '这里只列工价已批准、还没报完的。没看到你要的，就在上面打单号找。'
  },
  issue: {
    title: '教我领料',
    question: '给哪张生产任务单领料？点一下就开始。',
    route: 'material-issue-new',
    targets: (task, _statuses, category) => {
      const { members, byTask, taskQuery, productQuery: query } = issueEntry(task, category);
      if (byTask) return [{ key: task.id, label: '整张单', query: taskQuery }];
      return members.map(row => ({ key: row.id, label: crafts(row.craft_names), query: query(row) }));
    },
    status: (task, statuses) => taskJobStatus(task, { statuses, failed: false }),
    empty: '现在没有可以领料的任务单。',
    note: '这里列的是最近的任务单。没看到你要的，就在上面打单号找。'
  }
};

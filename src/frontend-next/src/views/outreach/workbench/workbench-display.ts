import type { StatusTone } from '@/components/list/status-tone';
import type { WorkbenchMailbox, WorkbenchSummary } from '@/types/outreach';

export function greetingText(hour = new Date().getHours()) {
  if (hour < 11) return '早上好';
  if (hour < 13) return '中午好';
  return hour < 18 ? '下午好' : '晚上好';
}

export const todayText = () =>
  new Date().toLocaleDateString('zh-CN', { month: 'long', day: 'numeric', weekday: 'long' });

export function ago(value: string) {
  const minutes = Math.max(0, Math.round((Date.now() - new Date(value).getTime()) / 60000));
  if (minutes < 1) return '刚刚';
  if (minutes < 60) return `${minutes} 分钟前`;
  const hours = Math.round(minutes / 60);
  return hours < 24 ? `${hours} 小时前` : `${Math.round(hours / 24)} 天前`;
}

export const weekday = (date: string) => '日一二三四五六'[new Date(`${date}T00:00:00`).getDay()];

export const mailboxStates: Record<WorkbenchMailbox['state'], { label: string; tone: StatusTone }> = {
  OK: { label: '正常', tone: 'done' },
  PAUSED: { label: '已暂停', tone: 'danger' },
  OFF: { label: '未启用', tone: 'neutral' },
  RECEIVE_ERROR: { label: '收信异常', tone: 'waiting' }
};

/** 来信的 AI 判断：有兴趣最先处理，提问其次 */
export function replyTone(label: string): StatusTone {
  if (label === 'INTERESTED') return 'waiting';
  return label === 'QUESTION' ? 'active' : 'neutral';
}

export const leadTone = (grade: string): StatusTone => (grade === 'A' ? 'done' : 'active');

/** 分级理由里的证据编号只在详情里有用 */
export const plainReason = (reason: string) => reason.replace(/\s*\[E\d+\]/g, '');

export function runningJobs(jobs: WorkbenchSummary['jobs'] | undefined) {
  if (!jobs) return [];
  return [
    { label: '核验官网', count: jobs.verifying },
    { label: '生成开发信', count: jobs.generating },
    { label: '搜索客户', count: jobs.searching },
    { label: '业务助手', count: jobs.assistant }
  ].filter(item => item.count > 0);
}

export type TaskKey = 'replies' | 'review' | 'leads';

export interface WorkTask {
  key: TaskKey;
  title: string;
  tabLabel: string;
  count: number;
  unit: string;
  note: string;
  /** 有客户表示感兴趣，要马上处理 */
  hot: boolean;
  action: string;
  route: { name: string; query?: Record<string, string> };
}

function replyNote({ interested, question }: WorkbenchSummary['replies']) {
  if (interested) return `${interested} 封有兴趣`;
  return question ? `${question} 封在提问` : '';
}

export function buildTasks(data: WorkbenchSummary | null): WorkTask[] {
  if (!data) return [];
  const { replies, review, leads } = data;
  return [
    {
      key: 'replies',
      title: '回复客户',
      tabLabel: '客户回信',
      count: replies.total,
      unit: '封',
      note: replyNote(replies),
      hot: Boolean(replies.interested),
      action: '去回复',
      route: { name: 'outreach-inbound', query: { handled: 'false' } }
    },
    {
      key: 'review',
      title: '审核开发信',
      tabLabel: '待审核',
      count: review.total,
      unit: '封',
      note: review.drafting ? `${review.drafting} 封生成中` : '',
      hot: false,
      action: '去审核',
      route: { name: 'outreach-sequences' }
    },
    {
      key: 'leads',
      title: '开发新客户',
      tabLabel: '好客户',
      count: leads.total,
      unit: '家',
      note: leads.total ? `A ${leads.a} · B ${leads.b}` : '',
      hot: false,
      action: '去开发',
      route: { name: 'outreach-companies', query: { grade: 'A,B', developed: 'false', ordering: 'score' } }
    }
  ];
}

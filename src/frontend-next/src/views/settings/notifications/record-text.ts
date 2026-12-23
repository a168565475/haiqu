import type { StatusTone } from '@/components/list/status-tone';
import type {
  NotificationChannelStatus,
  NotificationRecordSource,
  NotificationSendRecord
} from '@/types/notifications';

/** 受理只代表企业微信收下了，不等于送达 */
export const recordStatuses: Record<NotificationChannelStatus, { label: string; tone: StatusTone }> = {
  PENDING: { label: '待发送', tone: 'neutral' },
  PROCESSING: { label: '正在处理', tone: 'active' },
  ACCEPTED: { label: '企业微信已受理', tone: 'done' },
  FAILED: { label: '发送失败', tone: 'danger' },
  UNCERTAIN: { label: '结果未确认', tone: 'waiting' },
  SKIPPED: { label: '已跳过', tone: 'neutral' }
};

export const sourceLabels: Record<NotificationRecordSource, string> = {
  BUSINESS: '自动通知',
  RULE_PREVIEW: '规则试发',
  MESSAGE_TEST: '消息测试'
};

const allStatuses = Object.keys(recordStatuses) as NotificationChannelStatus[];

/** 待发送和已跳过只有自动通知才有 */
export const statusesFor = (source: NotificationRecordSource | null) =>
  allStatuses.filter(status => source === 'BUSINESS' || !['PENDING', 'SKIPPED'].includes(status));

const timeFormat = new Intl.DateTimeFormat('zh-CN', {
  year: 'numeric',
  month: '2-digit',
  day: '2-digit',
  hour: '2-digit',
  minute: '2-digit',
  second: '2-digit',
  hour12: false,
  timeZone: 'Asia/Shanghai'
});

/** 排查发送问题要看到秒，所以不用通用的到分钟格式 */
export function formatSecond(value: string | null, missing = '—') {
  if (!value) return missing;
  const date = new Date(value);
  return Number.isFinite(date.getTime()) ? timeFormat.format(date) : '时间未知';
}

export const contentSummary = (row: NotificationSendRecord) =>
  [row.title, row.body].filter(Boolean).join(' · ') || '未保存发送内容';

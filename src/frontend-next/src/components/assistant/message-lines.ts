import { formatDateTime } from '@/utils/format';
import type { AssistantMessage } from '@/types/assistant';

/** 冒泡时说的一句话。盯的、定时报的、交代的优先；ERP 通知有几条就只说有几条 */
export function headline(fresh: AssistantMessage[]): { text: string; message?: AssistantMessage } | null {
  const mine = fresh.find(row => row.source !== 'ERP');
  // 到点报的那一份好了；“停了”“没做成”这类没有对话，标题里已经说清楚
  if (mine) {
    return {
      text: mine.source === 'SCHEDULE' && mine.conversation_id ? `${mine.title}好了` : mine.title,
      message: mine
    };
  }
  const [first, ...others] = fresh;
  if (!first) return null;
  return others.length ? { text: `有 ${fresh.length} 条新消息` } : { text: first.title, message: first };
}

export interface MessageGroup {
  key: string;
  rows: AssistantMessage[];
}

/** 都按厂里的时间算，电脑时区不对也不会错 */
const dayOf = (value: string) => formatDateTime(value).slice(0, 10);
const now = () => formatDateTime(new Date().toISOString());

/** 今天的只写几点，别的写几月几号 */
export function shortTime(value: string) {
  const text = formatDateTime(value);
  return text.startsWith(now().slice(0, 10)) ? text.slice(11) : text.slice(5);
}

/** 几点以前说什么 */
const greetings: [number, string][] = [
  [11, '早上好'],
  [13, '中午好'],
  [18, '下午好'],
  [24, '晚上好']
];

export function greeting() {
  const hour = Number(now().slice(11, 13));
  return greetings.find(([until]) => hour < until)![1];
}

/** 挨着的、同一天同一种的 ERP 通知叠在一起，别的一条一行 */
export function groupMessages(rows: AssistantMessage[]): MessageGroup[] {
  const groups: MessageGroup[] = [];
  for (const row of rows) {
    const last = groups.at(-1)?.rows[0];
    const same =
      last &&
      row.source === 'ERP' &&
      last.source === 'ERP' &&
      last.event_code === row.event_code &&
      dayOf(last.created_at) === dayOf(row.created_at);
    if (same) groups.at(-1)!.rows.push(row);
    else groups.push({ key: row.id, rows: [row] });
  }
  return groups;
}

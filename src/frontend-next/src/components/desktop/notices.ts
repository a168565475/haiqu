import type { AssistantMessage } from '@/types/assistant';

export type NoticeRow = Pick<AssistantMessage, 'id' | 'title' | 'event_code' | 'created_at' | 'read_at'> &
  Partial<Pick<AssistantMessage, 'source' | 'source_label'>>;

interface Notice {
  key: string;
  text: string;
}

interface Batch {
  code: string;
  first: number;
  last: number;
  count: number;
  one?: Notice;
}

/** 两个入口共用收件编号。只存进度和待发的 BOM 摘要，不存正文。 */
export interface Held {
  after: number;
  ids: string[];
  batches: Batch[];
  unread?: number;
}

const quiet = 10 * 60_000;
const longest = 30 * 60_000;
const groups = new Map([
  ['BOM_UPDATED', 'BOM资料变更'],
  ['PRODUCTION_TASK_BOMS_CONFIRMED', '任务BOM全部确认'],
  ['PACKAGING_BOMS_CONFIRMED', '包材采购待办理']
]);
const gone = new Set(['通知内容不可访问', '通知已过期', '通知已停用']);

function title(row: NoticeRow) {
  if (row.event_code === 'OUTREACH_CUSTOMER_REPLIED') return '客户回信';
  // 铃铛里没有 source_label，不能退回员工自己写的标题。
  if (row.source === 'WATCH' || row.source === 'TASK' || row.source === 'SCHEDULE') {
    return row.source_label || '企业智能体';
  }
  return row.event_code === 'ASSISTANT_TASK' ? '企业智能体' : row.title;
}

/** 接口时间带微秒，Date.parse 只保留到毫秒。 */
function timestamp(value: string) {
  const rest = value.match(/\.\d{3}(\d{1,3})/)?.[1] ?? '';
  return Date.parse(value) * 1000 + Number(rest.padEnd(3, '0'));
}

function releaseBatches(batches: Map<string, Batch>, notices: Notice[], now: number) {
  let total = notices.length;
  for (const [code, batch] of batches) {
    if (now - batch.last >= quiet || now - batch.first >= longest) {
      batches.delete(code);
      total += batch.count;
      notices.push(batch.one ?? { key: 'list', text: `${groups.get(code)} ${batch.count} 条` });
    }
  }
  return total;
}

export function noticesFor(rows: NoticeRow[], now: number, held: Held = { after: 0, ids: [], batches: [] }) {
  const notices: Notice[] = [];
  const batches = new Map(held.batches.map(batch => [batch.code, { ...batch }]));
  const known = new Set(held.ids);
  let after = held.after;
  let ids = [...held.ids];
  let added = 0;

  function collect(row: NoticeRow) {
    const at = timestamp(row.created_at);
    if (!Number.isFinite(at) || at < held.after || known.has(row.id)) return;
    known.add(row.id);
    if (at > after) {
      after = at;
      ids = [];
    }
    if (at === after) ids.push(row.id);
    if (row.read_at || gone.has(row.title)) return;

    const line = title(row).replace(/[\r\n\u2028\u2029]/g, '').trim();
    if (!line) return;
    added += 1;
    const one = { key: row.id, text: Array.from(line).slice(0, 100).join('') };
    const code = row.event_code;
    if (!groups.has(code)) {
      notices.push(one);
      return;
    }
    const time = Math.min(now, Math.floor(at / 1000));
    const batch = batches.get(code);
    if (batch) {
      batch.first = Math.min(batch.first, time);
      batch.last = Math.max(batch.last, time);
      batch.count += 1;
      delete batch.one;
    } else {
      batches.set(code, { code, first: time, last: time, count: 1, one });
    }
  }

  rows.forEach(collect);
  const total = releaseBatches(batches, notices, now);
  return {
    added,
    notices: notices.length < 3 ? notices : [{ key: 'list', text: `有 ${total} 条新消息` }],
    held: { ...held, after, ids, batches: [...batches.values()] }
  };
}

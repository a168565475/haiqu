import type { AssistantMessage, AssistantTurn } from '@/types/assistant';

let number = 0;

/** 测试用的一条消息 */
export function message(values: Partial<AssistantMessage> = {}): AssistantMessage {
  number += 1;
  return {
    id: `m${number}`,
    source: 'ERP',
    source_label: 'ERP 通知',
    event_code: 'BOM_UPDATED',
    event_name: 'BOM 更新',
    title: 'HT90001 的 BOM 改了',
    body: '管材用量改了',
    created_at: '2026-12-26T01:00:00Z',
    read_at: null,
    target_accessible: true,
    conversation_id: null,
    ...values
  };
}

/** 测试用的、还没答完的一问 */
export const runningTurn = (answer = ''): AssistantTurn => ({
  id: 't1',
  conversation_id: 'c1',
  number: 1,
  question: '圆管还有多少？',
  about: null,
  status: 'RUNNING',
  status_label: '处理中',
  active: true,
  queue_ahead: 0,
  answer,
  error: '',
  links: {},
  actions: [],
  followups: [],
  warnings: [],
  steps: [],
  memories: [],
  uploads: [],
  exports: [],
  drafts: [],
  picks: [],
  proposals: [],
  tasks: [],
  watches: [],
  schedules: [],
  unfinished: false,
  reported: false,
  useful: null,
  report_note: '',
  created_at: '2026-12-26T01:00:00Z',
  finished_at: null
});

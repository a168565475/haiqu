export interface AssistantStatus {
  can_use: boolean;
  can_manage: boolean;
  enabled: boolean;
  /** 管理员正以某员工的身份测试 */
  testing: boolean;
  /** 开放了“记住习惯和叫法” */
  remembers: boolean;
  /** 可以上传表格、Word 和文本 */
  reads_files: boolean;
  /** 可以上传 PDF 和图片（原样发给模型公司） */
  reads_originals: boolean;
  /** 关着时的说明 */
  reason: string;
}

export interface AssistantStep {
  position: number;
  tool: string;
  label: string;
  detail: string;
  row_count: number | null;
  succeeded: boolean;
}

export interface AssistantAction {
  title: string;
  path: string;
  /** 用户明说要打开的，直接打开；其余只给按钮 */
  now: boolean;
}

export interface AssistantFile {
  id: string;
  kind: 'UPLOAD' | 'EXPORT';
  name: string;
  size_bytes: number;
  state: 'NEW' | 'READY' | 'FAILED';
  /** 读不了的原因 */
  error: string;
  created_at: string;
  expires_at: string;
}

export interface AssistantRemembered {
  id: string;
  kind: 'HABIT' | 'ALIAS';
  text: string;
}

export interface AssistantDraft {
  id: string;
  form: 'PURCHASE' | 'ISSUE';
  title: string;
  /** OPEN 等他核对保存，SAVED 已保存，EXPIRED 过期了没有保存 */
  state: 'OPEN' | 'SAVED' | 'EXPIRED';
  saved_numbers: string[];
  expires_at: string;
}

/** 页面要填的几格；没有单价、金额、供应商 */
export interface AssistantDraftContent {
  id: string;
  form: AssistantDraft['form'];
  task_number: string;
  /** 这些行在哪张采购需求里；空是还没建 */
  group_id: string | null;
  bom_ids: string[];
  /** 现在应该在哪个页面填 */
  path: string;
  lines: Array<{ key: string; name: string; unit: string; quantity: string | null; delivery_date: string | null }>;
  skipped: Array<{ material: string; why: string }>;
  notes: string[];
  /** 整份都没填的原因 */
  problem: string;
}

export type AssistantTurnStatus = 'QUEUED' | 'RUNNING' | 'DONE' | 'STOPPED' | 'FAILED' | 'INTERRUPTED';

export interface AssistantTurn {
  id: string;
  conversation_id: string;
  number: number;
  question: string;
  status: AssistantTurnStatus;
  status_label: string;
  active: boolean;
  queue_ahead: number;
  answer: string;
  error: string;
  links: Record<string, string>;
  actions: AssistantAction[];
  warnings: string[];
  steps: AssistantStep[];
  /** 这一问记下、还没撤销的 */
  memories: AssistantRemembered[];
  uploads: AssistantFile[];
  exports: AssistantFile[];
  /** 替他备好的表 */
  drafts: AssistantDraft[];
  reported: boolean;
  report_note: string;
  created_at: string;
  finished_at: string | null;
}

export interface AssistantConversation {
  id: string;
  title: string;
  last_turn_at: string;
  active: boolean;
}

export interface AssistantConversationDetail extends AssistantConversation {
  turns: AssistantTurn[];
}

export interface AssistantAsk {
  question: string;
  conversation_id?: string;
  page?: string;
  file_ids?: string[];
}

export interface AssistantSettings {
  enabled: boolean;
  model_name: string;
  reasoning_effort: string;
  disabled_tools: string[];
  raw_files_enabled: boolean;
  daily_limit_usd: string;
  monthly_limit_usd: string;
}

export interface AssistantSettingsPage extends AssistantSettings {
  month_cost_usd: string;
  updated_at: string;
  updated_by: string;
  models: Array<{ value: string; label: string }>;
  efforts: string[];
  tools: Array<{ name: string; label: string }>;
}

export interface AssistantUsage {
  month_cost_usd: string;
  days: Array<{ day: string; questions: number; cost_usd: string }>;
  people: Array<{ id: string; name: string; questions: number; cost_usd: string }>;
}

export type AssistantIssueKind = 'MISSING_TOOL' | 'ALIAS' | 'DATA' | 'MODEL' | 'NOT_AN_ISSUE' | '';

export interface AssistantIssue {
  id: string;
  employee: string;
  question: string;
  answer: string;
  error: string;
  steps: AssistantStep[];
  unverified: string[];
  model_name: string;
  prompt_version: string;
  created_at: string;
  reported_at: string;
  report_note: string;
  issue_kind: AssistantIssueKind;
  issue_kind_label: string;
  issue_note: string;
  closed: boolean;
}

export interface AssistantHabit {
  id: string;
  text: string;
  created_at: string;
  last_used_at: string | null;
}

export type AssistantAliasStatus = 'PRIVATE' | 'PROPOSED' | 'APPROVED' | 'REJECTED';

export interface AssistantAlias {
  id: string;
  phrase: string;
  meaning: string;
  status: AssistantAliasStatus;
  status_label: string;
  created_at: string;
  last_used_at: string | null;
}

export interface AssistantMine {
  habits: AssistantHabit[];
  aliases: AssistantAlias[];
  /** 习惯加叫法最多多少条 */
  limit: number;
}

export interface AssistantCompanyAlias extends AssistantAlias {
  proposer: string;
  reviewer: string;
  reviewed_at: string | null;
}

export interface AssistantStatus {
  can_use: boolean;
  can_manage: boolean;
  enabled: boolean;
  /** 管理员正以某员工的身份测试 */
  testing: boolean;
  /** 开放了“记住习惯和叫法” */
  remembers: boolean;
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

export interface AssistantRemembered {
  id: string;
  kind: 'HABIT' | 'ALIAS';
  text: string;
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
}

export interface AssistantSettings {
  enabled: boolean;
  model_name: string;
  reasoning_effort: string;
  disabled_tools: string[];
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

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
  /** 可以转到后台慢慢查 */
  runs_tasks: boolean;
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

export interface AssistantGuide {
  name: string;
  key: string;
  keyword: string;
}

export interface AssistantAction {
  title: string;
  path: string;
  /** 用户明说要打开的，直接打开；其余只给按钮 */
  now: boolean;
  /** 说要办事时接上页面上的操作引导；name 是办哪件事，keyword 先填进选单窗口 */
  guide?: AssistantGuide;
  /** 有这一项的是待办卡，不是按钮 */
  todos?: AssistantTodoGroup[];
  /** 待办卡是别人的时，写明是谁的；自己的没有 */
  whose?: string;
  /** 有这一项的是资料来源：回答用到了资料库的哪几页 */
  sources?: string[];
  /** 有这一项的是写给客户的草稿，本人自己复制去发 */
  draft?: AssistantLetter;
  /** 有这一项的是上网查到的网页 */
  pages?: Array<{ title: string; url: string }>;
}

/** 写给客户的草稿：程序检查过，只放出来，不发送 */
export interface AssistantLetter {
  kind: string;
  language: string;
  subject: string;
  text: string;
  /** 正文的中文意思 */
  meaning: string;
  /** 不能这样发、必须改的 */
  must_fix: string[];
  /** 发之前要核对的 */
  look_at: string[];
}

/** 一类待办：条数和菜单角标是同一个数，只列前几条 */
export interface AssistantTodoGroup {
  label: string;
  count: number;
  /** “去办”打开的页面；别人的待办是空的，只看 */
  path: string;
  /** number 是生产任务单号，没挂的是空的；本人看不到的单据没有地址 */
  rows: Array<{ number: string; title: string; note: string; path: string }>;
  /** 接着可以怎么说；本人不能在对话里办的是空的 */
  hint: string;
  /** 打开页面后接着带他办；没有引导或他办不了的不给 */
  guide?: AssistantGuide;
}

/** 小助手上的数字：每类只有条数，没有明细。菜单角标已经有的不再算，写明用哪一个 */
export interface AssistantTodoNumbers {
  groups: Array<
    Pick<AssistantTodoGroup, 'label' | 'path' | 'guide'> & {
      count?: number;
      /** 在菜单角标的哪一份里、叫什么 */
      badge?: ['counts' | 'plans' | 'outsourcing', string];
    }
  >;
  /** 没看的消息有几条 */
  unread: number;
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
  /** 现在应该在哪个页面填 */
  path: string;
  lines: Array<{ key: string; name: string; unit: string; quantity: string | null; delivery_date: string | null }>;
  skipped: Array<{ material: string; why: string }>;
  notes: string[];
  /** 整份都没填的原因 */
  problem: string;
}

/** 受影响的单据；办完后开着它的页面重新取数 */
export interface AssistantRecord {
  type: string;
  id: string;
  path: string;
  title: string;
}

/** EXPIRED 是过了 15 分钟没确认；PRICING 只有以前要填单价的卡有 */
export type AssistantProposalState = 'PRICING' | 'WAITING' | 'EXPIRED' | 'DONE' | 'FAILED' | 'CANCELLED';

export interface AssistantProposalItem {
  number: number;
  title: string;
  /** before 为空表示只写改成什么 */
  changes: Array<{ name: string; before: string; after: string }>;
  /** 几条的卡里：FAILED 是办不了或没执行成，CANCELLED 是没选 */
  status: Exclude<AssistantProposalState, 'EXPIRED'>;
  error: string;
  /** 新建的单据执行前还没有编号，id 和 path 是空的 */
  record: Omit<AssistantRecord, 'title'> & { date?: string };
}

/** 卡片上的按钮 */
export type AssistantProposalPress = 'confirm' | 'cancel' | 'refresh' | 'undo';

/** 看过就办的卡上的一个按钮 */
export interface AssistantChoice {
  key: string;
  label: string;
  /** 要写原因 */
  reason: boolean;
}

/** 点了哪个按钮：seen 是他看到的那一版，改过了就不能按原来的办 */
export interface AssistantDecision {
  decision: string;
  comment: string;
  seen: string;
  /** 报完就完工的，他又确认过一次 */
  finish: boolean;
}

/** 确认卡：AI 只拟，本人点了才执行 */
export interface AssistantProposal {
  id: string;
  label: string;
  impact: string;
  /** 能不能改回，去哪改回 */
  change_back: string;
  /** 改不回来，要醒目 */
  final: boolean;
  /** 本人明说要办的，几条时默认全选；别处带出来的建议默认不选 */
  by_request: boolean;
  state: AssistantProposalState;
  can_undo: boolean;
  /** 看过就办的：卡上放单据的内容，下面是这几个按钮；别的卡是空的 */
  choices: AssistantChoice[];
  /** 确认之前能勾掉的，例如排产的工艺 */
  picks: { label: string; rows: Array<{ value: string; label: string; on: boolean }> } | null;
  /** 他说过的退回原因，先放进框里 */
  reason: string;
  /** 看过就办的，办成以后写的一句：到谁了、哪天生效 */
  outcome: string;
  /** 撤回的是哪张卡 */
  reverses_id: string | null;
  expires_at: string;
  finished_at: string | null;
  items: AssistantProposalItem[];
}

export type AssistantTurnStatus = 'QUEUED' | 'RUNNING' | 'DONE' | 'STOPPED' | 'FAILED' | 'INTERRUPTED';

export type AssistantTaskStatus = 'QUEUED' | 'RUNNING' | 'DONE' | 'STOPPED' | 'FAILED';

/** 转到后台慢慢做的活 */
export interface AssistantTask {
  id: string;
  goal: string;
  status: AssistantTaskStatus;
  status_label: string;
  active: boolean;
  /** PART 是这一步没查完 */
  steps: Array<{ title: string; state: 'WAITING' | 'DONE' | 'PART' }>;
  answer: string;
  /** 没做完的原因 */
  error: string;
  links: Record<string, string>;
  created_at: string;
  finished_at: string | null;
}

export type AssistantWatchStatus = 'ACTIVE' | 'DONE' | 'ENDED' | 'CANCELLED' | 'EXPIRED';

/** 替他盯着的一件事 */
export interface AssistantWatch {
  id: string;
  kind: string;
  kind_label: string;
  task_number: string;
  what: string;
  status: AssistantWatchStatus;
  status_label: string;
  active: boolean;
  /** 结束时跟他说的那句话 */
  result: string;
  expires_at: string;
  created_at: string;
  finished_at: string | null;
}

/** 到点报一次的：每日简报或某个固定检查 */
export interface AssistantSchedule {
  id: string;
  what: string;
  label: string;
  /** 例如 每天 08:00 */
  when: string;
  active: boolean;
  stopped_why: string;
  next_at: string;
  last_run_at: string | null;
  created_at: string;
}

/** 他接着哪条消息问的 */
export interface AssistantQuote {
  id: string;
  title: string;
  body: string;
  source_label: string;
  at: string;
}

/** 智能体里的一条消息：就是 ERP 的站内通知，另外标明是谁交代的 */
export interface AssistantMessage {
  id: string;
  source: 'WATCH' | 'SCHEDULE' | 'TASK' | 'ERP';
  source_label: string;
  event_code: string;
  event_name: string;
  title: string;
  body: string;
  created_at: string;
  read_at: string | null;
  target_accessible: boolean;
  /** 本来就是一段对话的，直接打开那一段 */
  conversation_id: string | null;
}

export interface AssistantOpenedMessage extends AssistantMessage {
  /** 盯的那张单在哪 */
  link: { title: string; path: string; label: string } | null;
}

export interface AssistantMessagePage {
  data: AssistantMessage[];
  count: number;
  page: number;
  unread: number;
}

/** 点了就打开页面、一步步带着办 */
export interface AssistantShortcut {
  title: string;
  path: string;
  guide: AssistantGuide;
}

/** 停在某一页时搭的话 */
export interface AssistantHint {
  path: string;
  text: string;
  do: AssistantShortcut[];
  ask: string;
}

export interface AssistantShortcuts {
  do: AssistantShortcut[];
  ask: string[];
  hints: AssistantHint[];
}

/** 选项卡上的一项 */
export interface AssistantPickField {
  name: string;
  label: string;
  kind: 'CHOICE' | 'TEXT' | 'DATE' | 'TIME';
  many: boolean;
  optional: boolean;
  /** 写在名字旁边的一句，例如不选会怎样 */
  aside: string;
  /** 能自己打字时，框里的提示 */
  typed: string;
  hint: string;
  rows: { value: string; label: string; note: string }[];
  more: number;
}

export type AssistantPickAnswer = { values: string[]; text: string };

/** 选项卡：办事还缺哪几项，点完程序接着办 */
export interface AssistantPick {
  id: string;
  label: string;
  state: 'WAITING' | 'CHOSEN' | 'VOID' | 'EXPIRED';
  expires_at: string;
  fields_to_pick: AssistantPickField[];
  chosen: { label: string; text: string }[];
  outcome: string;
  proposal_id: string | null;
  /** 这一批办完以后还有几个 */
  left: number;
}

export interface AssistantTurn {
  id: string;
  conversation_id: string;
  number: number;
  question: string;
  about: AssistantQuote | null;
  status: AssistantTurnStatus;
  status_label: string;
  active: boolean;
  queue_ahead: number;
  answer: string;
  error: string;
  links: Record<string, string>;
  actions: AssistantAction[];
  /** 下一步按钮；点了只传是哪一个 */
  followups: { key: string; title: string; used: boolean }[];
  warnings: string[];
  steps: AssistantStep[];
  /** 这一问记下、还没撤销的 */
  memories: AssistantRemembered[];
  uploads: AssistantFile[];
  exports: AssistantFile[];
  /** 替他备好的表 */
  drafts: AssistantDraft[];
  picks: AssistantPick[];
  /** 确认卡 */
  proposals: AssistantProposal[];
  tasks: AssistantTask[];
  watches: AssistantWatch[];
  schedules: AssistantSchedule[];
  /** 查询次数用完了，还没查完 */
  unfinished: boolean;
  reported: boolean;
  /** 点过“有用”；空的是管理员没有开放，不显示按钮 */
  useful: boolean | null;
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
  /** 接着哪条消息问的 */
  message_id?: string;
  page?: string;
  file_ids?: string[];
}

export interface AssistantSettings {
  enabled: boolean;
  model_name: string;
  reasoning_effort: string;
  disabled_tools: string[];
  raw_files_enabled: boolean;
  role_notes_enabled: boolean;
  /** 能在对话里办的事 */
  enabled_actions: string[];
  daily_limit_cny: string;
  monthly_limit_cny: string;
}

export interface AssistantSettingsPage extends AssistantSettings {
  month_cost_cny: string;
  updated_at: string;
  updated_by: string;
  models: Array<{ value: string; label: string }>;
  efforts: string[];
  tools: Array<{ name: string; label: string }>;
  actions: Array<{ name: string; label: string; impact: string }>;
}

export interface AssistantUsage {
  month_cost_cny: string;
  days: Array<{ day: string; questions: number; cost_cny: string }>;
  people: Array<{ id: string; name: string; questions: number; cost_cny: string }>;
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
  /** 提问人现在的岗位 */
  roles: AssistantRole[];
}

export interface AssistantRole {
  id: string;
  name: string;
}

/** WAY 是程序从办成的事里提的做法，页面上只能审，不能新写 */
export type AssistantRoleNoteKind = 'NOTE' | 'ALIAS' | 'WAY';
export type AssistantRoleNoteStatus = 'PROPOSED' | 'APPROVED' | 'REJECTED' | 'DISABLED';

/** 员工看到的本岗位的约定 */
export interface AssistantRoleRule {
  id: string;
  kind: AssistantRoleNoteKind;
  /** 只有叫法才有 */
  phrase: string;
  text: string;
}

export interface AssistantRoleNote extends AssistantRoleRule {
  kind_label: string;
  roles: AssistantRole[];
  /** 对所有岗位生效 */
  everyone: boolean;
  status: AssistantRoleNoteStatus;
  status_label: string;
  proposer: string;
  reviewer: string;
  reviewed_at: string | null;
  created_at: string;
  /** 像是现在的数时，提醒管理员确认 */
  hint: string;
  /** 做法才有：最近出现了几次、几个人 */
  seen: string;
  /** 做法待审核时才有：员工点过“有用”的问法，去掉了名字和单号 */
  examples: string[];
}

export interface AssistantRoleNotes {
  rows: AssistantRoleNote[];
  /** 可以选的岗位 */
  roles: AssistantRole[];
}

export interface AssistantRoleNoteInput {
  kind: AssistantRoleNoteKind;
  phrase: string;
  text: string;
  role_ids: string[];
  everyone: boolean;
  /** 从哪条错题来的 */
  issue_id?: string;
}

export interface AssistantHabit {
  id: string;
  text: string;
  created_at: string;
  last_used_at: string | null;
  /** 提议给本岗位后到哪一步了；空是没有提议 */
  role_status: AssistantRoleNoteStatus | '';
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

export interface AssistantOwnAlias extends AssistantAlias {
  role_status: AssistantRoleNoteStatus | '';
}

export interface AssistantMine {
  habits: AssistantHabit[];
  aliases: AssistantOwnAlias[];
  /** 习惯加叫法最多多少条 */
  limit: number;
  role_notes_enabled: boolean;
  roles: AssistantRole[];
  role_notes: AssistantRoleRule[];
}

export interface AssistantCompanyAlias extends AssistantAlias {
  proposer: string;
  reviewer: string;
  reviewed_at: string | null;
}

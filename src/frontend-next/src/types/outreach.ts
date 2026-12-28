import type { PageMeta } from '@/types/customer'

export interface OutreachChoice {
  value: string
  label: string
}

export interface OutreachContact {
  id: string
  full_name: string
  title: string
  email: string
  email_status: string
  email_status_label: string
  phone: string
  linkedin_url: string
  is_decision_maker: boolean
  language_code: string
  sequence: ContactSequence | null
  email_check_detail: string
  is_generic_email: boolean
  email_checked_at: string | null
  generate_status: string
  generate_step?: string
  generate_error: string
}

export interface LeadCompany {
  id: string
  name: string
  website_url: string
  website_domain: string
  country_code: string
  company_type: string
  company_type_label: string
  grade: string
  grade_label: string
  status: string
  status_label: string
  /** 标了「不合适」的原因和说明；没标的为空 */
  unfit_reason_label: string
  unfit_note: string
  owner: { id: string; display_name: string } | null
  contact_count: number
  created_at: string
  grade_source: string
  score: number | null
  score_max: number | null
  verify_status: string
  verify_status_label: string
  verify_error: string
  verified_at: string | null
  import_batch_id: string | null
  import_file_name: string
  source_channel_name: string
  /** 哪种搜索找来的；导入、手工新建的为空 */
  search_method: '' | 'NORMAL' | 'GUIDED' | 'LOOKALIKE' | 'AUTO'
  search_method_label: string
  search_direction_label: string
  letter_stage: '' | 'QUEUED' | 'RESEARCHING' | 'GENERATING' | 'FAILED' | 'GENERATED' | 'SENT' | 'REPLIED' | 'NO_EMAIL'
  letter_stage_label: string
  letter_error: string | null
  /** 没发成时可以换谁重发，没有能换的为空 */
  resend_contact: Pick<OutreachContact, 'id' | 'full_name' | 'title' | 'email'> | null
  contact_form_url: string
}

export interface VerifyPage {
  ref: string
  url: string
  title: string
  evidence_id: string
}

export interface VerifyResult {
  method?: string
  suggested_grade?: string
  reason_zh?: string
  website_matches_company?: string
  sells_outdoor_furniture?: string
  scale_signals?: string[]
  evidence_ids?: string[]
  pages?: VerifyPage[]
  fetch_error?: string
  fetch_error_text?: string
  score?: CompanyScore
}

export interface CompanyScoreDim {
  key: string
  label: string
  weight: number
  points: number | null
  reason: string
  evidence_ids: string[]
}

export interface CompanyScore {
  total: number
  assessed_max: number
  band: string
  dims: CompanyScoreDim[]
}

export interface LeadCompanyDetail extends LeadCompany {
  unfit_by_name: string
  unfit_at: string | null
  grade_reason: string
  notes: string
  contacts: OutreachContact[]
  updated_at: string
  verify_result: VerifyResult
  product_categories: string[]
  social_links: Partial<Record<'linkedin' | 'facebook' | 'instagram', { url: string; source: string }>>
}

export interface LeadCompanyInput {
  name: string
  website_url?: string
  country_code?: string
  company_type?: string
  notes?: string
  contact?: { full_name?: string; title?: string; email?: string }
}

export interface LeadCompanyOptions {
  company_types: OutreachChoice[]
  grades: OutreachChoice[]
  statuses: OutreachChoice[]
  unfit_reasons: OutreachChoice[]
  verify_statuses: OutreachChoice[]
  letter_stages: OutreachChoice[]
  owners: OutreachChoice[]
  source_channels: OutreachChoice[]
  search_methods: OutreachChoice[]
  contact_finders: { code: string; name: string }[]
}

export interface Suppression {
  id: string
  email: string
  domain: string
  reason: string
  reason_label: string
  detail: string
  source_system: string
  created_at: string
}

export interface SuppressionInput {
  email?: string
  domain?: string
  detail?: string
}

export interface OutboundMessage {
  id: string
  from_address: string
  to_address: string
  subject: string
  status: string
  status_label: string
  scheduled_at: string | null
  sent_at: string | null
  error_code: string
  error_text: string
  created_at: string
  open_tracked: boolean
  opened_at: string | null
  open_count: number
  channel: '' | SendChannel
  provider_text: string
  delivered_at: string | null
  owner_name: string
}

export interface OutboundMessageOptions {
  statuses: OutreachChoice[]
  owners: OutreachChoice[]
}

export interface OutreachQuery {
  page?: number
  page_size?: number
  q?: string
  [key: string]: string | number | undefined
}

export interface OutreachPage<T> {
  data: T[]
  meta: PageMeta
}

export interface OutboundMessageDetail extends OutboundMessage {
  from_name: string
  reply_to: string
  recipient_country: string
  text_body: string
  html_body: string
  attempt_count: number
  error_detail: string
  message_id: string
  provider_id: string
  updated_at: string
}

export interface Versioned<T> {
  data: T
  etag: string | null
}

export interface SendSettings {
  daily_limit: number
  window_start_hour: number
  window_end_hour: number
  min_gap_seconds: number
  max_gap_seconds: number
  fallback_timezone: string
  mailbox_daily_cap: number
  imap_interval_minutes: number
  track_opens: boolean
  updated_at: string
}

export type SendSettingsInput = Partial<Omit<SendSettings, 'updated_at'>>

export type MailSecurity = 'SSL' | 'STARTTLS' | 'NONE'
export type SendChannel = 'SMTP' | 'CHANGYOU'

export interface SendingMailbox {
  id: string
  email_address: string
  display_name: string
  username: string
  smtp_host: string
  smtp_port: number
  smtp_security: MailSecurity
  is_active: boolean
  daily_limit: number
  sent_today: number
  version: string
  use_for_sending: boolean
  send_channel: SendChannel
  imap_enabled: boolean
  imap_host: string
  imap_port: number
  imap_security: 'SSL' | 'STARTTLS' | 'NONE'
  imap_checked_at: string | null
  imap_error_code: string
  imap_error_detail: string
  signature: string
  paused_at: string | null
  pause_reason: string
  owner_name: string
  is_mine: boolean
}

export interface SendingMailboxCreate {
  email_address: string
  display_name: string
  username: string
  password: string
  smtp_host: string
  smtp_port: number
  smtp_security: MailSecurity
  imap_host: string
  imap_port: number
  imap_security: MailSecurity
}

export interface SendingMailboxInput {
  display_name?: string
  username?: string
  password?: string
  smtp_host?: string
  smtp_port?: number
  smtp_security?: MailSecurity
  is_active?: boolean
  daily_limit?: number
  use_for_sending?: boolean
  send_channel?: SendChannel
  imap_enabled?: boolean
  imap_host?: string
  imap_port?: number
  imap_security?: 'SSL' | 'STARTTLS' | 'NONE'
  signature?: string
  resume?: boolean
}

export interface MailboxSendTest {
  ok: boolean
  message: string
}

export interface MailboxReceiveTest {
  ok: boolean
  error_code: string
  message: string
  new_messages: number
}

export interface InboundMail {
  id: string
  inbound_id: string
  mailbox_address: string
  from_address: string
  from_name: string
  subject: string
  received_at: string
  category: string
  category_label: string
  classified_by: string
  classify_reason: string
  action_taken: string
  counterpart_email: string
  company_id: string | null
  company_name: string
  contact_id: string | null
  contact_name: string
  sequence_id: string | null
  owner_name: string
  handled: boolean
  handled_at: string | null
  ai_label: string
  ai_label_text: string
  ai_summary_zh: string
}

export interface InboundMailDetail extends InboundMail {
  text_body: string
  to_address: string
  attachment_names: string[]
  bounce_status: string
  bounce_diagnostic: string
  handled_by_name: string
  outbound_subject: string
  outbound_sent_at: string | null
  reply_subject: string
  reply_body: string
  reply_check_zh: string[]
  reply_drafted_at: string | null
  reply_sent: { status: string; status_label: string; sent_at: string | null; error: string } | null
  can_reply: boolean
}

export interface InboundSummary {
  unhandled: number
  categories: OutreachChoice[]
}

export interface SendSettingsPage {
  settings: SendSettings
  today: { sent: number; limit: number; remaining: number }
  queued: number
  mailboxes: SendingMailbox[]
  is_admin: boolean
  changyou: ChangyouConfig | null
  stats: SendDailyStat[]
}

export interface ChangyouSummary {
  white_ips: string | null
  balance_count: number | null
  today_count: number | null
  yesterday_count: number | null
  week_count: number | null
  track_url: string | null
  log_url: string | null
  task_url: string | null
  forward_url: string | null
  updated_at: string | null
}

export interface ChangyouConfig {
  user_id: string
  key_hint: string
  configured: boolean
  from_mailbox: boolean
  summary: ChangyouSummary | null
  checked_at: string | null
  check_error: string
  callback_urls: { kind: string; label: string; url: string }[]
}

export interface ChangyouInput {
  user_id?: string
  key?: string
  from_mailbox?: boolean
}

export interface SendDailyStat {
  date: string
  mailbox_id: string
  sent: number
  bounced: number
  unsubscribed: number
  replied: number
  interested: number
  complaints: number
  bounce_rate: number | null
  reply_rate: number | null
}

export type LlmProvider = 'openai' | 'deepseek' | 'fake'

export interface AiSettings {
  provider: LlmProvider | string
  provider_source: 'page' | 'env'
  openai_model: string
  openai_base_url: string
  reasoning_effort: string
  input_price_per_m: number | null
  output_price_per_m: number | null
  cached_price_per_m: number | null
  /** 写信、检查、翻译这些用哪家；上网搜的另选一家 */
  write_provider: 'openai' | 'deepseek'
  search_provider: 'openai' | 'deepseek'
  /** 写信选 DeepSeek 时用的型号和思考强度 */
  write_model: string
  write_effort: string
  classify_replies: boolean
  grading_rules: string
  default_grading_rules: string
  env_key_available: boolean
  updated_at: string | null
  updated_by_name: string
}

export interface AiKey {
  id: string
  provider: string
  name: string
  hint: string
  is_active: boolean
  priority: number
  last_used_at: string | null
  last_error_code: string
  last_error_at: string | null
  calls_30d: number
  input_tokens: number
  output_tokens: number
  /** 花费、余额一律按人民币看；OpenAI 的余额是照它后台的美元抄的 */
  cost_cny: number | null
  balance_usd: number | null
  balance_cny: number | null
  balance_recorded_at: string | null
  spent_since_balance_cny: number | null
  remaining_cny: number | null
  version: string
}

export interface AiUsage { calls: number; failed: number; input_tokens: number; output_tokens: number; cost_cny: number | null }

export interface AiModelOption {
  id: string
  name: string
  /** 人民币，每百万 tokens；DeepSeek 是高峰价 */
  input_price_cny: number
  cached_price_cny: number
  output_price_cny: number
}

export interface AiSettingsPage {
  settings: AiSettings
  keys: AiKey[]
  reasoning_choices: string[]
  models: AiModelOption[]
  deepseek_models?: AiModelOption[]
  deepseek_efforts?: string[]
  usage_today: AiUsage
  usage_30d: AiUsage
}

export interface AiSettingsInput {
  provider?: LlmProvider
  openai_model?: string
  openai_base_url?: string
  reasoning_effort?: string
  write_provider?: 'openai' | 'deepseek'
  search_provider?: 'openai' | 'deepseek'
  write_model?: string
  write_effort?: string
  classify_replies?: boolean
  grading_rules?: string
}

export interface AiKeyInput {
  name?: string
  is_active?: boolean
  api_key?: string
  balance_usd?: number | null
  make_primary?: boolean
}

export interface AiConnectionTest {
  ok: boolean
  models: string[]
  error_code: string
  error: string
  reply: string
  model: string
  key_name: string
  latency_ms: number
  input_tokens: number
  output_tokens: number
  /** 账号还剩多少钱；只有 DeepSeek 查得到 */
  balance?: string
}

export type TemplateStatus = 'DRAFT' | 'APPROVED' | 'ACTIVE'
export type LetterVariantCode = 'STANDARD' | 'EXPLORATORY'

export interface TemplateSetSummary {
  id: string
  version: string
  name: string
  day_offsets: number[]
  is_sample: boolean
  is_active: boolean
  status: TemplateStatus
  languages: string[]
  letter_count: number
  approved_at: string | null
  approved_by_name: string
  updated_at: string
}

export interface TemplateLetter {
  id: string
  step_number: number
  language_code: string
  variant: LetterVariantCode
  subject: string
  body: string
  emphasis: string[]
  placeholders: string[]
  updated_at: string
}

export interface TemplateIssue {
  level: 'error' | 'warning'
  message: string
  step_number: number | null
  language_code: string
  variant: string
}

export interface TemplateSetDetail extends TemplateSetSummary {
  notes: string
  letters: TemplateLetter[]
  issues: TemplateIssue[]
  /** 点 AI 翻译之前要提醒的话；用 OpenAI 时是空的 */
  translate_caution?: string
}

export interface TemplatePlaceholder {
  name: string
  label: string
  filled_by: 'ai' | 'system'
  example: string
  evidence_required: boolean
}

export interface TemplateOptions { placeholders: TemplatePlaceholder[]; required_language: string; max_steps: number }

export interface TemplateLetterInput {
  step_number: number
  language_code: string
  variant: LetterVariantCode
  subject: string
  body: string
  emphasis: string[]
}

// ---- 开发信序列（审核） ----
export type SequenceStatus = 'DRAFTING' | 'PENDING_REVIEW' | 'ACTIVE' | 'PAUSED' | 'COMPLETED' | 'STOPPED' | 'LEGACY_ACTIVE'
export type LetterVariant = 'STANDARD' | 'EXPLORATORY'

export interface ContactSequence {
  id: string
  status: SequenceStatus
  status_label: string
  created_at: string
}

export type SequenceKind = 'STANDARD' | 'SUPER'

export interface SequenceSummary {
  id: string
  kind: SequenceKind
  kind_label: string
  company_id: string
  company_name: string
  contact_id: string
  contact_name: string
  to_email: string
  language_code: string
  status: SequenceStatus
  status_label: string
  stop_reason: string
  owner_name: string
  variant: LetterVariant | ''
  needs_attention: boolean
  step_count: number
  created_at: string
  started_at: string | null
}

export interface SequenceDraft {
  id: string
  step_number: number
  day_offset: number
  subject: string
  body: string
  emphasis: string[]
  subject_zh: string
  body_zh: string
  subject_local: string
  body_local: string
  review_status: string
  scheduled_at: string | null
  message_id: string | null
  message_status: string
  message_status_label: string
  sent_at: string | null
}

export type SequenceValueName = 'brand' | 'product_category' | 'buyer_need' | 'custom_paragraph' | 'review_paragraph'

export interface SequenceGeneration {
  values: Record<string, string>
  values_zh: Record<string, string>
  evidence_refs: Record<string, string[]>
  variant: LetterVariant
  issues: string[]
  warnings: string[]
  /** 这一份是 DeepSeek 写的、翻的时候，审核前要提醒的话 */
  cautions?: { SUPER?: string; TRANSLATE?: string }
  needs_attention: boolean
  notes_zh: string
  template_version: string
  language: string
  edited_by_reviewer: string[]
  edited_letters?: number[]
  /** 超级开发信：业务员给的指令，和选的痛点 */
  instruction_zh?: string
  super?: { wait_days: number; pain: { text_zh: string; own: boolean; proof: { text_zh: string; url: string }[] } }
}

/** 超级开发信第 2 封的海报；图片用 sequencePosterUrl 取 */
export interface SequencePoster {
  photo: string
  photos: { id: string; caption: string }[]
  kicker: string
  headline: string[]
  sub: string
  zh: { kicker?: string; headline?: string; sub?: string }
  has_local: boolean
  version: string
}

export type SequencePosterInput = Partial<Pick<SequencePoster, 'photo' | 'kicker' | 'headline' | 'sub'>>

/** 两种开发信各自的结果，按公司数 */
export interface SequenceResult {
  kind: SequenceKind
  label: string
  sent: number
  replied: number
  interested: number
}

/** 超级开发信（M10）：指令窗口里能选的内容 */
export interface SuperPain {
  problem_zh: string
  product: string
  answer: string
  fit: 'STRONG' | 'WEAK' | 'NONE'
  fit_label: string
  proof: { text: string; url: string }[]
}

export interface SuperPainList {
  status: '' | 'PENDING' | 'RUNNING' | 'DONE' | 'FAILED'
  items: SuperPain[]
  error: string
  finished_at: string | null
}

export interface SuperLetterPage {
  contact: Pick<OutreachContact, 'id' | 'full_name' | 'title' | 'email'>
  blocked_reason: string
  products: { value: string; label: string; has_photo: boolean }[]
  models: OutreachChoice[]
  hooks: OutreachChoice[]
  tones: OutreachChoice[]
  follow_ups: OutreachChoice[]
  tone: string
  conditions: string[]
  pains: SuperPainList
}

export interface SuperLetterInput {
  /** 痛点清单里的第几个；自己写时为空 */
  pain: number | null
  own_pain: string
  product: string
  second_product: string
  model: string
  hook: string
  tone: string
  follow_up: string
  wait_days: number
  note: string
}

export interface SequenceResearch {
  summary_zh: string
  business_type: string
  products: { name: string; evidence_ids: string[] }[]
  buyer_needs: { need: string; evidence_ids: string[] }[]
  brand: { value: string; evidence_ids: string[] } | null
  notes_zh: string
  created_at: string
  model_name: string
}

export interface SequenceEvidence {
  ref: string
  source: string
  url: string
  text: string
}

export interface SequenceDetail extends SequenceSummary {
  email_status: string
  email_status_label: string
  poster: SequencePoster | null
  local_language: string
  local_language_label: string
  send_english: boolean
  drafts: SequenceDraft[]
  generation: SequenceGeneration
  research: SequenceResearch | null
  evidence: SequenceEvidence[]
  mailbox: string
  reply_to: string
  template_version: string | null
  reviewed_by_name: string
  reviewed_at: string | null
  ai_check: SequenceAiCheck | null
}

export interface SequenceAiCheck {
  checked_at: string
  summary_zh: string
  problems: { step: number; kind: string; kind_label: string; severity: 'error' | 'warn'; quote: string; problem_zh: string }[]
}

export type SequenceValuesInput = Partial<Record<SequenceValueName, string>> & { variant?: LetterVariant }

// ---- 名单导入（M5） ----
export interface ImportRow {
  index: number
  company_name: string
  website: string
  domain: string
  country_code: string
  contact_name: string
  title: string
  email: string
  phone: string
  notes: string
  problems: string[]
  warnings: string[]
  group: number | null
}

export interface ImportGroup {
  index: number
  company_name: string
  domain: string
  country_code: string
  row_indexes: number[]
  match_kind: 'NEW' | 'DOMAIN' | 'SUSPECT' | 'TAKEN'
  match_company_id: string | null
  match_company_name: string
  decision: string
  contacts_new: number
  contacts_existing: number
}

export interface ImportCounts {
  rows: number
  problem_rows: number
  warning_rows: number
  new: number
  existing: number
  suspect: number
  undecided: number
  skipped: number
  contacts_new: number
  contacts_existing: number
}

export interface ImportBatchSummary {
  id: string
  file_name: string
  status: string
  status_label: string
  uploaded_by_name: string
  owner_id: string | null
  owner_name: string
  counts: Partial<ImportCounts>
  result: Record<string, number>
  created_at: string
  imported_at: string | null
}

export interface ImportBatchDetail extends ImportBatchSummary {
  headers: string[]
  mapping: Record<string, number | null>
  decisions: Record<string, string>
  analysis: { ready: boolean; missing: string[]; rows: ImportRow[]; groups: ImportGroup[]; counts: Partial<ImportCounts> }
  fields_info: { value: string; label: string; required: boolean }[]
  source_channel_id: string | null
  source_options: OutreachChoice[]
}

export interface LeadBulkResult {
  action: string
  count: number
  skipped: number
  message: string
}

// ── 客户搜索（M5-T7） ──

export type SearchChannelKind = 'AUTO_SEARCH' | 'EMAIL_FINDER' | 'IMPORT' | 'MANUAL'
export type SearchChannelState = 'READY' | 'DISABLED' | 'PAUSED' | 'NOT_READY' | 'LIMIT' | 'LINK'

export interface SearchChannel {
  id: string
  code: string
  name: string
  kind: SearchChannelKind
  kind_label: string
  url: string
  is_builtin: boolean
  is_enabled: boolean
  automated: boolean
  daily_limit: number
  monthly_limit: number
  price_per_1k: string | null
  paused_at: string | null
  pause_reason: string
  last_ok_at: string | null
  last_error: string
  state: SearchChannelState
  state_reason: string
  usage: { today: number; month: number; month_cost_cny: string | null; month_credits?: number | null }
  companies: number
  companies_good: number
  version: string
  credential_fields: string[]
  has_credentials: boolean
  oauth: boolean
  accounts: XfindlyAccount[]
  auto_limits: XfindlyAutoLimit[]
}

export interface XfindlyAutoLimit {
  employee_id: string
  name: string
  daily_limit: number
  used_today: number
  queued: number
}

export interface XfindlyAccount {
  id: string
  label: string
  tenant_id: string
  owner_id: string | null
  owner_name: string
  connected_by_name: string
  needs_reauth: boolean
  exhausted: boolean
  quota: { limit: number | null; used: number | null; remaining: number | null; resets_at: string | null; expires_at: string | null; type: string | null }
  quota_checked_at: string | null
  last_error: string
  created_at: string
  crm_write: boolean
}

export interface SearchChannelInput {
  name?: string
  url?: string
  is_enabled?: boolean
  daily_limit?: number
  monthly_limit?: number
  price_per_1k?: string | null
  resume?: boolean
  credentials?: Record<string, string>
}

export interface SearchSettings {
  markets: string[]
  products: string[]
  buyer_types: string[]
  exclude_domains: string[]
  companies_per_search: number
  max_markets_per_search: number
  auto_enabled: boolean
  auto_searches_per_day: number
  repeat_after_days: number
  owner_id: string | null
  guided_presets: GuidedPreset[]
  /** 背调卡：每个业务员每天最多几家 */
  research_daily_limit: number
  /** 新进来的 A 级客户自动背调：开关、每天最多几家 */
  research_auto_enabled: boolean
  research_auto_daily_limit: number
  /** 在合作客户的网站：不能写超级开发信 */
  active_customers: string[]
  updated_at: string
}

export type SearchSettingsInput = Partial<Omit<SearchSettings, 'updated_at' | 'guided_presets'>>

/** 指令搜索（M8）：点选的内容；现成指令 = 预先填好的一套 */
interface GuidedChoice {
  products: string[]
  buyer_types: string[]
  size: string
  pains: string[]
  directions: string[]
}

export interface GuidedPreset extends GuidedChoice {
  id: string
  name: string
}

export interface GuidedRequest extends GuidedChoice {
  preset: string
  markets: string[]
  note: string
  count: number
}

/** 「自己写一句」认出来的选项：国家、品类没说到就是空的，其他没说到就没有 */
export type GuidedSentence = Partial<GuidedRequest> & Pick<GuidedRequest, 'markets' | 'products'>

export interface GuidedOptions {
  directions: OutreachChoice[]
  sizes: OutreachChoice[]
  pains: (OutreachChoice & { group: string })[]
  conditions: { label: string; text: string }[]
  last: GuidedRequest | null
  /** 估算搜索费（人民币）：每次搜索 + 每找一家 */
  cost_rates_cny: { per_run: number; per_company: number }
  max_per_country: number
  max_total: number
}

export interface SearchRunSeed {
  id: string
  name: string
  domain: string
  country_code: string
}

export interface SearchRun {
  id: string
  kind: 'COMBO' | 'LOOKALIKE' | 'GUIDED'
  /** 指令搜索：这次用的搜索方向、整段中文指令；其他搜索为空 */
  direction_label: string
  instruction: string
  seeds: SearchRunSeed[]
  dimensions: string[]
  status: 'QUEUED' | 'RUNNING' | 'DONE' | 'FAILED' | 'SKIPPED'
  status_label: string
  trigger: 'MANUAL' | 'AUTO'
  trigger_label: string
  market: string
  product: string
  buyer_type: string
  target_count: number | null
  search_terms: Record<string, Record<string, string[]>>
  requested_by_name: string
  created_at: string
  started_at: string | null
  finished_at: string | null
  search_calls: number
  cost_cny: string | null
  counts: Partial<Record<'found' | 'CREATED' | 'DUPLICATE' | 'EXCLUDED' | 'UNSOURCED' | 'INVALID' | 'contacts', number>>
  error: string
  notes: string
}

export interface SearchCandidate {
  id: string
  name: string
  website: string
  domain: string
  country_code: string
  company_type: string
  products: string[]
  public_email: string
  reason: string
  /** 指令搜索：从哪找到、规模、线索，都带网页 */
  proof: Partial<Record<'found' | 'size' | 'pain', { text: string; url: string }>>
  result: 'CREATED' | 'DUPLICATE' | 'EXCLUDED' | 'UNSOURCED' | 'INVALID'
  result_label: string
  company_id: string | null
  company_grade: string
  /** 已经标了「不合适」的原因 */
  company_unfit: string
}

export interface SearchRunDetail extends SearchRun {
  candidates: SearchCandidate[]
}

export interface SearchPage {
  settings: SearchSettings
  channels: SearchChannel[]
  runs: SearchRun[]
  next_auto: { market?: string; product?: string; buyer_type?: string }
  guided: GuidedOptions
  options: {
    kinds: OutreachChoice[]
    owners: OutreachChoice[]
    run_statuses: OutreachChoice[]
    lookalike_dimensions: OutreachChoice[]
    lookalike_default: string[]
    unfit_reasons: OutreachChoice[]
    countries: { value: string; en: string; zh: string }[]
    products: { value: string; zh: string; group: string }[]
    buyer_types: { value: string; zh: string; group: string }[]
  }
}

export interface SearchTermRow {
  english: string
  terms: string[]
  source: '' | 'KB' | 'AI' | 'MANUAL'
  source_label: string
}

export interface SearchTermsPage {
  language: string
  languages: { value: string; en: string; zh: string }[]
  rows: SearchTermRow[]
}

export interface SearchRunInput {
  markets: string[]
  products: string[]
  buyer_types?: string[]
  count?: number
}

// ── 业务助手（M7-T1） ──

export type AssistantStatus = 'QUEUED' | 'RUNNING' | 'DONE' | 'FAILED'

export interface AssistantScenario {
  id: string
  /** 业务员遇到的情况 */
  title: string
  group: string
  /** 要给什么 → 会得到什么 */
  give: string
  get: string
  need: 'PASTE' | 'COMPANY' | 'WRITE' | 'FORM'
  /** 输入框里的例子 */
  hint: string
  web: boolean
}

export interface AssistantMeta {
  scenarios: AssistantScenario[]
  scenario_groups: string[]
  method_groups: { code: string; name: string; count: number }[]
  method_total: number
  reactivation: ReactivationOptions
}

/** 激活沉睡客户：能选的内容，和业务员填的 */
export interface ReactivationOptions {
  products: { value: string; label: string; has_photo: boolean }[]
  reasons: OutreachChoice[]
  channels: OutreachChoice[]
  hooks: OutreachChoice[]
}

export interface ReactivationInput {
  customer: string
  last_product: string
  last_month: string
  last_price: string
  now_price: string
  reason: string
  change: string
  product: string
  hook: string
  channel: string
  note: string
}

export interface AssistantMethod {
  id: string
  title: string
  group: string
  group_name: string
}

export interface AssistantMethodDetail extends AssistantMethod {
  content: string
}

export interface AssistantResult {
  conclusion: string
  evidence: { point: string; source: string }[]
  missing: string[]
  next_actions: string[]
  draft: string
  draft_language: string
  stage: string
  explanation: string
  /** 激活沉睡客户：第 2 条、海报、程序算出来的提醒 */
  second_draft?: string
  poster?: { photo: string; product: string; texts: { headline: string[] } } | null
  warnings?: string[]
}

export interface AssistantMessage {
  id: string
  question: string
  attachment: string
  use_web: boolean
  status: AssistantStatus
  status_label: string
  result: Partial<AssistantResult>
  methods: { id: string; title: string }[]
  kb_refs: { id: string; title: string }[]
  sources: string[]
  model_name: string
  cost_usd: string | null
  error: string
  created_at: string
  finished_at: string | null
  files: AssistantFileRef[]
}

export interface AssistantFileRef {
  id: string
  filename: string
  size: number
}

export type AssistantUpload =
  | ({ kind: 'pdf' | 'image' } & AssistantFileRef)
  | { kind: 'text'; filename: string; text: string; characters: number; truncated: boolean }

export interface AssistantThread {
  id: string
  scenario: string
  title: string
  company_id: string | null
  company_name: string
  last_status: AssistantStatus | ''
  created_at: string
  updated_at: string
}

export interface AssistantThreadDetail extends AssistantThread {
  messages: AssistantMessage[]
}

export interface AssistantAsk {
  scenario?: string
  question?: string
  attachment?: string
  company_id?: string | null
  use_web?: boolean
  file_id?: string | null
  file_ids?: string[]
  details?: ReactivationInput
}

// ── 今日工作台（M7-T2） ──

export interface WorkbenchReply {
  id: string
  company_id: string | null
  company_name: string
  from_name: string
  from_address: string
  subject: string
  ai_label: string
  ai_label_text: string
  summary: string
  received_at: string
}

export interface WorkbenchMailbox {
  id: string
  email: string
  name: string
  state: 'OK' | 'PAUSED' | 'OFF' | 'RECEIVE_ERROR'
  note: string
  sent_today: number
  daily_limit: number
  checked_at: string | null
}

export interface WorkbenchSummary {
  scope: 'all' | 'mine'
  name: string
  now: string
  replies: { total: number; hot: number; interested: number; question: number; items: WorkbenchReply[] }
  review: {
    total: number
    drafting: number
    items: { id: string; company_name: string; contact_name: string; to_email: string; language: string; created_at: string }[]
  }
  leads: {
    total: number
    a: number
    b: number
    new_this_week: number
    ungraded: number
    items: {
      id: string; name: string; country_code: string; grade: string; grade_reason: string; website_domain: string
      score: number | null; score_max: number | null
    }[]
  }
  sending: {
    sent_today: number
    queued_today: number
    failed_today: number
    capacity: number
    active_sequences: number
    week: { date: string; sent: number; replied: number }[]
  }
  mailboxes: WorkbenchMailbox[]
  jobs: { verifying: number; generating: number; searching: number; assistant: number }
  assistant: { id: string; title: string; scenario: string; updated_at: string }[]
}

export interface FoundPerson {
  full_name: string
  title: string
  email: string
  email_status: 'VALID' | 'RISKY' | 'UNVERIFIED' | 'INVALID'
  confidence: number | null
  linkedin_url: string
  department: string
  seniority: string
  decision_maker: boolean
  source_url: string
  added: boolean
  email_lookup?: string
  email_missing?: boolean
  phone?: string
}

export interface LookupExtra {
  matched_name: string
  linkedin_url: string
  exhibitions: { fair: string; company: string; country: string }[]
  customs: {
    matched: string[]
    period: { start?: string; end?: string }
    trade_count: number | null
    total_price: number | null
    peak_month: string
    main_countries: string[]
    top_products: { hs_code: string; product: string }[]
    suppliers: { company: string; country: string; trade_count: number | null; latest_trade_date: string }[]
  } | null
}

/** 背调卡（M9）：ids 是用到的资料编号，在 refs 里查出处 */
export interface ResearchCard {
  id: string
  verdict: 'GOOD' | 'TRY' | 'HOLD' | 'UNKNOWN'
  verdict_label: string
  reason_zh: string
  checks: { key: string; label: string; answer: 'yes' | 'no' | 'unknown'; why_zh: string; ids: string[] }[]
  watch_zh: string
  timing: { text_zh: string; ids: string[] }[]
  topics: { fact_zh: string; offer_zh: string; ids: string[] }[]
  products: string[]
  next_steps: string[]
  findings: {
    id: string
    kind: 'OWNER' | 'SOURCING' | 'SCALE' | 'RISK' | 'GROWTH'
    text: string
    date: string
    severity: 'HIGH' | 'MEDIUM' | 'LOW' | ''
    url: string
    same_company: boolean
  }[]
  searched: Record<'owner' | 'sourcing' | 'scale' | 'insolvency' | 'lawsuits' | 'complaints' | 'growth', boolean>
  refs: Record<string, { label: string; url: string }>
  finished_at: string
  /** 系统自动查的，没有发起人 */
  auto: boolean
  requested_by_name: string
}

export interface ResearchCardPage {
  card: ResearchCard | null
  /** 正在查时的进度，空 = 没在查 */
  running: string
  /** 自动排着、还没轮到；业务员可以自己点，马上查 */
  auto_waiting: boolean
  error: string
  blocked_reason: string
  material: { label: string; text: string; url: string }[]
  extra: LookupExtra | null
}

export interface ContactLookupPage {
  lookup: {
    id: string
    status: 'QUEUED' | 'RUNNING' | 'DONE' | 'FAILED'
    status_label: string
    channel: string
    channel_code: string
    domain: string
    created_at: string
    finished_at: string | null
    credits_used: number
    error: string
    people: FoundPerson[]
    extra: LookupExtra | null
  } | null
  domain: string
  finders: { code: string; name: string }[]
  email_finder: string
  added?: number
}


// ---- 每周简报 ----
export interface WeeklyRow { key: string; contacted: number; replies: number; hot: number; contacted_4w: number; replies_4w: number }
export interface WeeklyStats {
  week_start: string
  week_end: string
  totals: Record<'sent' | 'first' | 'followups' | 'opened' | 'open_tracked' | 'replies' | 'hot' | 'interested' | 'question'
    | 'not_interested' | 'auto_replies' | 'bounces' | 'unsubscribes' | 'replied_by_us' | 'new_companies' | 'new_ab' | 'searches'
    | 'pending_review' | 'unhandled_hot' | 'ai_cost_cny' | 'first_4w' | 'replies_4w', number>
  breakdown: Record<'country' | 'company_type' | 'product' | 'source', WeeklyRow[]>
  hot_replies: { company: string; country: string; label: string; summary_zh: string }[]
  searched: string[]
}
export interface WeeklyReport {
  week_start: string
  stats: WeeklyStats
  summary_zh: string
  findings: string[]
  next_searches: { market: string; product: string; buyer_type: string; reason_zh: string }[]
  error: string
  updated_at: string
  ready: boolean
}
export interface WeeklyReportPage { report: WeeklyReport | null; weeks: string[]; last_week: string; can_generate: boolean }

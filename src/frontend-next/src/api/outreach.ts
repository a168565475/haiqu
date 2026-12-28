import { AxiosError, type AxiosResponse } from 'axios'

import { apiClient } from './request'
import type { ApiDataResponse } from '@/types/customer'
import type {
  WeeklyReport,
  WeeklyReportPage,
  ImportBatchDetail,
  ImportBatchSummary,
  LeadBulkResult,
  InboundMail,
  InboundMailDetail,
  InboundSummary,
  MailboxReceiveTest,
  MailboxSendTest,
  SendingMailboxCreate,
  SendingMailboxInput,
  LeadCompany,
  AssistantUpload,
  ContactLookupPage,
  LeadCompanyDetail,
  LeadCompanyInput,
  LeadCompanyOptions,
  OutboundMessage,
  OutboundMessageDetail,
  OutboundMessageOptions,
  OutreachChoice,
  OutreachPage,
  OutreachQuery,
  SendSettingsInput,
  AiConnectionTest,
  TemplateLetterInput,
  TemplateOptions,
  TemplateSetDetail,
  TemplateSetSummary,
  AiKeyInput,
  AiSettingsInput,
  AiSettingsPage,
  SendSettingsPage,
  ChangyouInput,
  SequenceDetail,
  SequenceSummary,
  SequenceValuesInput,
  Suppression,
  SuppressionInput,
  SequencePosterInput,
  SequenceResult,
  SuperLetterInput,
  SuperLetterPage,
  SuperPainList,
  Versioned,
  SearchChannelInput,
  SearchChannelKind,
  SearchPage,
  SearchRun,
  SearchRunDetail,
  SearchRunInput,
  GuidedPreset,
  ResearchCardPage,
  GuidedRequest,
  GuidedSentence,
  SearchTermsPage,
  SearchSettingsInput,
  AssistantAsk,
  AssistantMeta,
  AssistantMethod,
  AssistantMethodDetail,
  AssistantThread,
  AssistantThreadDetail,
  WorkbenchSummary,
} from '@/types/outreach'

const base = '/api/v1/outreach'
const companyListTimeout = 15_000

export async function fetchLeadCompanies(params: OutreachQuery): Promise<OutreachPage<LeadCompany>> {
  return (await apiClient.get<OutreachPage<LeadCompany>>(`${base}/companies/`, { params, timeout: companyListTimeout })).data
}

export async function fetchLeadCompany(id: string): Promise<LeadCompanyDetail> {
  return (await apiClient.get<ApiDataResponse<LeadCompanyDetail>>(`${base}/companies/${encodeURIComponent(id)}/`)).data.data
}

export async function fetchLeadCompanyOptions(): Promise<LeadCompanyOptions> {
  return (await apiClient.get<ApiDataResponse<LeadCompanyOptions>>(`${base}/companies/options/`, { timeout: companyListTimeout })).data.data
}

export async function createLeadCompany(payload: LeadCompanyInput): Promise<LeadCompanyDetail> {
  return (await apiClient.post<ApiDataResponse<LeadCompanyDetail>>(`${base}/companies/`, payload)).data.data
}

export async function verifyLeadCompany(id: string): Promise<LeadCompanyDetail> {
  return (await apiClient.post<ApiDataResponse<LeadCompanyDetail>>(`${base}/companies/${encodeURIComponent(id)}/verify/`)).data.data
}

export async function fetchResearchCard(companyId: string): Promise<ResearchCardPage> {
  return (await apiClient.get<ApiDataResponse<ResearchCardPage>>(`${base}/companies/${encodeURIComponent(companyId)}/research-card/`)).data.data
}

export async function startResearchCard(companyId: string, force = false): Promise<ResearchCardPage> {
  return (await apiClient.post<ApiDataResponse<ResearchCardPage>>(`${base}/companies/${encodeURIComponent(companyId)}/research-card/start/`, { force })).data.data
}

export async function fetchContactLookup(companyId: string): Promise<ContactLookupPage> {
  return (await apiClient.get<ApiDataResponse<ContactLookupPage>>(`${base}/companies/${encodeURIComponent(companyId)}/contact-lookup/`)).data.data
}

export async function findContacts(companyId: string, payload: { channel?: string; force?: boolean } = {}): Promise<ContactLookupPage> {
  return (await apiClient.post<ApiDataResponse<ContactLookupPage>>(`${base}/companies/${encodeURIComponent(companyId)}/find-contacts/`, payload)).data.data
}

export async function findPersonEmail(companyId: string, lookupId: string, index: number): Promise<ContactLookupPage> {
  return (await apiClient.post<ApiDataResponse<ContactLookupPage>>(
    `${base}/companies/${encodeURIComponent(companyId)}/contact-lookup/${encodeURIComponent(lookupId)}/find-email/`, { index },
    { timeout: 60000 })).data.data
}

export async function addFoundContacts(companyId: string, lookupId: string, emails: string[]): Promise<ContactLookupPage> {
  return (await apiClient.post<ApiDataResponse<ContactLookupPage>>(
    `${base}/companies/${encodeURIComponent(companyId)}/contact-lookup/${encodeURIComponent(lookupId)}/add/`, { emails })).data.data
}

export async function setLeadGrade(id: string, grade: string, reason: string): Promise<LeadCompanyDetail> {
  return (await apiClient.post<ApiDataResponse<LeadCompanyDetail>>(`${base}/companies/${encodeURIComponent(id)}/grade/`, { grade, reason })).data.data
}

/** 标「不合适」：不再写开发信，指令搜索下次避开同类 */
export async function markLeadUnfit(id: string, reason: string, note: string): Promise<LeadCompanyDetail> {
  return (await apiClient.post<ApiDataResponse<LeadCompanyDetail>>(`${base}/companies/${encodeURIComponent(id)}/unfit/`, { reason, note })).data.data
}

export async function restoreLead(id: string): Promise<LeadCompanyDetail> {
  return (await apiClient.post<ApiDataResponse<LeadCompanyDetail>>(`${base}/companies/${encodeURIComponent(id)}/restore/`)).data.data
}

export async function leadBulkAction(ids: string[], action: 'verify' | 'assign' | 'generate', ownerId?: string | null): Promise<LeadBulkResult> {
  return (await apiClient.post<LeadBulkResult>(`${base}/companies/bulk/`, { ids, action, owner_id: ownerId ?? null })).data
}

// ---- 名单导入 ----
const importUrl = (id: string) => `${base}/imports/${encodeURIComponent(id)}/`

export async function fetchImports(params: OutreachQuery): Promise<OutreachPage<ImportBatchSummary>> {
  return (await apiClient.get<OutreachPage<ImportBatchSummary>>(`${base}/imports/`, { params })).data
}

export async function uploadImport(file: File, ownerId?: string): Promise<Versioned<ImportBatchDetail>> {
  const form = new FormData()
  form.append('file', file)
  if (ownerId) form.append('owner_id', ownerId)
  return versioned(await apiClient.post<ApiDataResponse<ImportBatchDetail>>(`${base}/imports/`, form, { timeout: 120000 }))
}

export async function fetchImport(id: string): Promise<Versioned<ImportBatchDetail>> {
  return versioned(await apiClient.get<ApiDataResponse<ImportBatchDetail>>(importUrl(id)))
}

export async function updateImport(
  id: string, payload: { mapping?: Record<string, number | null>; decisions?: Record<string, string>; owner_id?: string; source_channel_id?: string | null }, etag: string,
): Promise<Versioned<ImportBatchDetail>> {
  return versioned(await apiClient.patch<ApiDataResponse<ImportBatchDetail>>(importUrl(id), payload, { headers: { 'If-Match': etag }, timeout: 120000 }))
}

export async function importAction(id: string, action: 'confirm' | 'cancel', etag: string): Promise<Versioned<ImportBatchDetail>> {
  return versioned(await apiClient.post<ApiDataResponse<ImportBatchDetail>>(`${importUrl(id)}${action}/`, null, { headers: { 'If-Match': etag }, timeout: 300000 }))
}

export async function downloadImportTemplate(): Promise<void> {
  const response = await apiClient.get<Blob>(`${base}/imports/template/`, { responseType: 'blob' })
  const url = URL.createObjectURL(response.data)
  const link = document.createElement('a')
  link.href = url
  link.download = '名单导入模板.xlsx'
  link.click()
  URL.revokeObjectURL(url)
}

export async function fetchSuppressions(params: OutreachQuery): Promise<OutreachPage<Suppression>> {
  return (await apiClient.get<OutreachPage<Suppression>>(`${base}/suppressions/`, { params })).data
}

export async function fetchSuppressionReasons(): Promise<OutreachChoice[]> {
  return (await apiClient.get<ApiDataResponse<{ reasons: OutreachChoice[] }>>(`${base}/suppressions/options/`)).data.data.reasons
}

export async function createSuppression(payload: SuppressionInput): Promise<Suppression> {
  return (await apiClient.post<ApiDataResponse<Suppression>>(`${base}/suppressions/`, payload)).data.data
}

export async function fetchOutboundMessages(params: OutreachQuery): Promise<OutreachPage<OutboundMessage>> {
  return (await apiClient.get<OutreachPage<OutboundMessage>>(`${base}/outbound-messages/`, { params })).data
}

export async function fetchOutboundOptions(): Promise<OutboundMessageOptions> {
  return (await apiClient.get<ApiDataResponse<OutboundMessageOptions>>(`${base}/outbound-messages/options/`)).data.data
}

function versioned<T>(response: AxiosResponse<ApiDataResponse<T>>): Versioned<T> {
  return { data: response.data.data, etag: typeof response.headers.etag === 'string' ? response.headers.etag : null }
}

export async function fetchOutboundMessage(id: string): Promise<Versioned<OutboundMessageDetail>> {
  return versioned(await apiClient.get<ApiDataResponse<OutboundMessageDetail>>(`${base}/outbound-messages/${encodeURIComponent(id)}/`))
}

export async function cancelOutboundMessage(id: string, etag: string): Promise<Versioned<OutboundMessageDetail>> {
  return versioned(await apiClient.post<ApiDataResponse<OutboundMessageDetail>>(
    `${base}/outbound-messages/${encodeURIComponent(id)}/cancel/`, null, { headers: { 'If-Match': etag } }))
}

export async function fetchSendSettings(): Promise<Versioned<SendSettingsPage>> {
  return versioned(await apiClient.get<ApiDataResponse<SendSettingsPage>>(`${base}/send-settings/`))
}

export async function updateSendSettings(payload: SendSettingsInput, etag: string): Promise<Versioned<SendSettingsPage>> {
  return versioned(await apiClient.patch<ApiDataResponse<SendSettingsPage>>(
    `${base}/send-settings/settings/`, payload, { headers: { 'If-Match': etag } }))
}

export async function updateSendingMailbox(
  id: string, payload: SendingMailboxInput, version: string,
): Promise<Versioned<SendSettingsPage>> {
  return versioned(await apiClient.patch<ApiDataResponse<SendSettingsPage>>(
    `${base}/send-settings/mailboxes/${encodeURIComponent(id)}/`, payload, { headers: { 'If-Match': version } }))
}

export async function createSendingMailbox(payload: SendingMailboxCreate): Promise<Versioned<SendSettingsPage>> {
  return versioned(await apiClient.post<ApiDataResponse<SendSettingsPage>>(`${base}/send-settings/mailboxes/`, payload))
}

export async function updateChangyou(payload: ChangyouInput): Promise<Versioned<SendSettingsPage>> {
  return versioned(await apiClient.patch<ApiDataResponse<SendSettingsPage>>(`${base}/send-settings/changyou/`, payload))
}

export async function testChangyou(): Promise<Versioned<SendSettingsPage>> {
  return versioned(await apiClient.post<ApiDataResponse<SendSettingsPage>>(`${base}/send-settings/changyou/test/`, {}, { timeout: 60000 }))
}

export async function testMailboxSend(id: string, to: string): Promise<MailboxSendTest> {
  const response = await apiClient.post<MailboxSendTest>(
    `${base}/send-settings/mailboxes/${encodeURIComponent(id)}/test-send/`, { to }, { timeout: 60000 })
  return response.data
}

export async function testMailboxReceive(id: string): Promise<MailboxReceiveTest> {
  const response = await apiClient.post<MailboxReceiveTest>(
    `${base}/send-settings/mailboxes/${encodeURIComponent(id)}/test-receive/`, {}, { timeout: 60000 })
  return response.data
}

export type InboundQuery = OutreachQuery & {
  handled?: string
  category?: string
  contact_id?: string
  company_id?: string
  sequence_id?: string
}

export async function fetchInboundMails(params: InboundQuery): Promise<OutreachPage<InboundMail>> {
  return (await apiClient.get<OutreachPage<InboundMail>>(`${base}/inbound/`, { params })).data
}

export async function fetchInboundSummary(): Promise<InboundSummary> {
  return (await apiClient.get<ApiDataResponse<InboundSummary>>(`${base}/inbound/summary/`)).data.data
}

export async function fetchInboundMail(id: string): Promise<Versioned<InboundMailDetail>> {
  return versioned(await apiClient.get<ApiDataResponse<InboundMailDetail>>(`${base}/inbound/${encodeURIComponent(id)}/`))
}

export async function handleInboundMail(id: string, handled: boolean, etag: string): Promise<Versioned<InboundMailDetail>> {
  return versioned(await apiClient.post<ApiDataResponse<InboundMailDetail>>(
    `${base}/inbound/${encodeURIComponent(id)}/handle/`, { handled }, { headers: { 'If-Match': etag } }))
}

export async function draftInboundReply(id: string): Promise<Versioned<InboundMailDetail>> {
  return versioned(await apiClient.post<ApiDataResponse<InboundMailDetail>>(
    `${base}/inbound/${encodeURIComponent(id)}/draft-reply/`, null, { timeout: 180000 }))
}

export async function sendInboundReply(id: string, payload: { subject: string; body: string }): Promise<Versioned<InboundMailDetail>> {
  return versioned(await apiClient.post<ApiDataResponse<InboundMailDetail>>(
    `${base}/inbound/${encodeURIComponent(id)}/send-reply/`, payload))
}

export async function reclassifyInboundMail(id: string, category: string, etag: string): Promise<Versioned<InboundMailDetail>> {
  return versioned(await apiClient.post<ApiDataResponse<InboundMailDetail>>(
    `${base}/inbound/${encodeURIComponent(id)}/reclassify/`, { category }, { headers: { 'If-Match': etag } }))
}

export async function fetchAiSettings(): Promise<Versioned<AiSettingsPage>> {
  return versioned(await apiClient.get<ApiDataResponse<AiSettingsPage>>(`${base}/ai-settings/`))
}

export async function updateAiSettings(payload: AiSettingsInput, etag: string): Promise<Versioned<AiSettingsPage>> {
  return versioned(await apiClient.patch<ApiDataResponse<AiSettingsPage>>(
    `${base}/ai-settings/settings/`, payload, { headers: { 'If-Match': etag } }))
}

export async function testAiConnection(keyId?: string): Promise<AiConnectionTest> {
  // 连通测试最多要等两次 OpenAI 请求，放宽超时。
  const response = await apiClient.post<ApiDataResponse<AiConnectionTest>>(
    `${base}/ai-settings/test/`, keyId ? { key_id: keyId } : {}, { timeout: 150_000 })
  return response.data.data
}

export async function createAiKey(payload: { name: string; api_key: string; provider: string }): Promise<Versioned<AiSettingsPage>> {
  return versioned(await apiClient.post<ApiDataResponse<AiSettingsPage>>(`${base}/ai-settings/keys/`, payload))
}

/** 当场查 DeepSeek 账号还剩多少；查不到是空的 */
export async function fetchAiKeyBalance(id: string): Promise<string> {
  const url = `${base}/ai-settings/keys/${encodeURIComponent(id)}/balance/`
  return (await apiClient.get<ApiDataResponse<{ balance: string }>>(url)).data.data.balance
}

export async function updateAiKey(id: string, payload: AiKeyInput, version: string): Promise<Versioned<AiSettingsPage>> {
  return versioned(await apiClient.patch<ApiDataResponse<AiSettingsPage>>(
    `${base}/ai-settings/keys/${encodeURIComponent(id)}/`, payload, { headers: { 'If-Match': version } }))
}

export async function deleteAiKey(id: string, version: string): Promise<Versioned<AiSettingsPage>> {
  return versioned(await apiClient.delete<ApiDataResponse<AiSettingsPage>>(
    `${base}/ai-settings/keys/${encodeURIComponent(id)}/`, { headers: { 'If-Match': version } }))
}

const templateUrl = (id: string) => `${base}/templates/${encodeURIComponent(id)}/`

export async function fetchTemplateSets(): Promise<OutreachPage<TemplateSetSummary>> {
  return (await apiClient.get<OutreachPage<TemplateSetSummary>>(`${base}/templates/`, { params: { page_size: 100 } })).data
}

export async function fetchTemplateOptions(): Promise<TemplateOptions> {
  return (await apiClient.get<ApiDataResponse<TemplateOptions>>(`${base}/templates/options/`)).data.data
}

export async function fetchTemplateSet(id: string): Promise<Versioned<TemplateSetDetail>> {
  return versioned(await apiClient.get<ApiDataResponse<TemplateSetDetail>>(templateUrl(id)))
}

export async function createTemplateSet(payload: { version: string; name: string; day_offsets: number[]; notes?: string }): Promise<Versioned<TemplateSetDetail>> {
  return versioned(await apiClient.post<ApiDataResponse<TemplateSetDetail>>(`${base}/templates/`, payload))
}

export async function updateTemplateSet(
  id: string, payload: { name?: string; day_offsets?: number[]; notes?: string }, etag: string,
): Promise<Versioned<TemplateSetDetail>> {
  return versioned(await apiClient.patch<ApiDataResponse<TemplateSetDetail>>(templateUrl(id), payload, { headers: { 'If-Match': etag } }))
}

export async function saveTemplateLetter(id: string, payload: TemplateLetterInput, etag: string): Promise<Versioned<TemplateSetDetail>> {
  return versioned(await apiClient.post<ApiDataResponse<TemplateSetDetail>>(`${templateUrl(id)}letters/`, payload, { headers: { 'If-Match': etag } }))
}

export async function deleteTemplateLetter(id: string, letterId: string, etag: string): Promise<Versioned<TemplateSetDetail>> {
  return versioned(await apiClient.delete<ApiDataResponse<TemplateSetDetail>>(
    `${templateUrl(id)}letters/${encodeURIComponent(letterId)}/`, { headers: { 'If-Match': etag } }))
}

export async function templateSetAction(
  id: string, action: 'approve' | 'activate' | 'deactivate', etag: string,
): Promise<Versioned<TemplateSetDetail>> {
  return versioned(await apiClient.post<ApiDataResponse<TemplateSetDetail>>(`${templateUrl(id)}${action}/`, null, { headers: { 'If-Match': etag } }))
}

export async function copyTemplateSet(id: string, version: string): Promise<Versioned<TemplateSetDetail>> {
  return versioned(await apiClient.post<ApiDataResponse<TemplateSetDetail>>(`${templateUrl(id)}copy/`, { version }))
}

/** 把接口错误转成一句中文提示。 */
export function outreachErrorMessage(error: unknown): string {
  if (!(error instanceof AxiosError)) return error instanceof Error && error.message ? error.message : '请求失败，请稍后重试。'
  if (!error.response) return '网络连接异常，请检查后端服务。'
  if (error.response.status === 403) return '当前账号没有此操作的权限。'
  if (error.response.status === 412) return '数据已被其他人修改，请刷新后重试。'
  const body = error.response.data as { detail?: string; errors?: Record<string, unknown>; error?: { message?: string; field_errors?: Record<string, unknown> } }
  const first = (value: unknown): string | undefined => {
    if (typeof value === 'string') return value
    if (Array.isArray(value)) return value.map(first).find(Boolean)
    if (value && typeof value === 'object') return Object.values(value).map(first).find(Boolean)
    return undefined
  }
  return body.error?.message || body.detail || first(body.errors || body.error?.field_errors) || '请求失败，请检查填写内容。'
}

export function outreachDate(value?: string | null): string {
  if (!value) return '—'
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? '—' : date.toLocaleString('zh-CN', { hour12: false }).replaceAll('/', '-')
}

// ---- 开发信序列（审核） ----
const sequenceUrl = (id: string) => `${base}/sequences/${encodeURIComponent(id)}/`

export async function fetchSequences(params: OutreachQuery & { status?: string }): Promise<OutreachPage<SequenceSummary>> {
  return (await apiClient.get<OutreachPage<SequenceSummary>>(`${base}/sequences/`, { params })).data
}

export async function fetchSequence(id: string): Promise<Versioned<SequenceDetail>> {
  return versioned(await apiClient.get<ApiDataResponse<SequenceDetail>>(sequenceUrl(id)))
}

/** 没发成：换这家别的联系人重新写一组 */
export async function resendToAnother(companyId: string): Promise<string> {
  return (await apiClient.post<{ message: string }>(`${base}/companies/${companyId}/resend/`)).data.message
}

const superLetterUrl = (companyId: string) => `${base}/companies/${encodeURIComponent(companyId)}/super-letter/`

/** 超级开发信的指令窗口 */
export async function fetchSuperLetter(companyId: string, contactId: string): Promise<SuperLetterPage> {
  return (await apiClient.get<ApiDataResponse<SuperLetterPage>>(superLetterUrl(companyId), { params: { contact: contactId } })).data.data
}

export async function findSuperPains(companyId: string, force = false): Promise<SuperPainList> {
  return (await apiClient.post<ApiDataResponse<SuperPainList>>(`${superLetterUrl(companyId)}pains/`, { force })).data.data
}

/** 「自己写一句」：认成表单上的选项，没说到的不返回 */
export async function readSuperSentence(companyId: string, text: string): Promise<Partial<SuperLetterInput>> {
  return (await apiClient.post<ApiDataResponse<Partial<SuperLetterInput>>>(`${superLetterUrl(companyId)}sentence/`, { text }, { timeout: 60000 })).data.data
}

export async function startSuperLetter(companyId: string, contactId: string, payload: SuperLetterInput): Promise<string> {
  return (await apiClient.post<{ message: string }>(`${superLetterUrl(companyId)}start/`, { ...payload, contact_id: contactId })).data.message
}

/** 单个「生成开发信」：排到后台，先网上背调再写信。返回提示语。 */
export async function queueSequence(contactId: string): Promise<string> {
  return (await apiClient.post<{ message: string }>(`${base}/sequences/queue/`, { contact_id: contactId })).data.message
}

export async function updateSequenceValues(id: string, payload: SequenceValuesInput, etag: string): Promise<Versioned<SequenceDetail>> {
  return versioned(await apiClient.patch<ApiDataResponse<SequenceDetail>>(`${sequenceUrl(id)}values/`, payload, { headers: { 'If-Match': etag }, timeout: 120000 }))
}

export async function editSequenceLetter(id: string, step: number, payload: { subject: string; body: string }, etag: string): Promise<Versioned<SequenceDetail>> {
  return versioned(await apiClient.patch<ApiDataResponse<SequenceDetail>>(`${sequenceUrl(id)}letters/${step}/`, payload, { headers: { 'If-Match': etag } }))
}

export async function fetchSequenceResults(): Promise<SequenceResult[]> {
  return (await apiClient.get<ApiDataResponse<SequenceResult[]>>(`${base}/sequences/results/`)).data.data
}

/** 海报图片地址；version 变了浏览器才会重新取图 */
export function sequencePosterUrl(id: string, options: { version: string; local?: boolean; tall?: boolean; download?: boolean }): string {
  const query = new URLSearchParams({ v: options.version })
  if (options.local) query.set('local', '1')
  if (options.tall) query.set('shape', 'tall')
  if (options.download) query.set('download', '1')
  return `${(apiClient.defaults.baseURL || '').replace(/\/$/, '')}${sequenceUrl(id)}poster/?${query}`
}

export async function editSequencePoster(id: string, payload: SequencePosterInput, etag: string): Promise<Versioned<SequenceDetail>> {
  return versioned(await apiClient.patch<ApiDataResponse<SequenceDetail>>(`${sequenceUrl(id)}poster/`, payload, { headers: { 'If-Match': etag }, timeout: 120000 }))
}

export async function sequenceAction(
  id: string, action: 'approve' | 'discard' | 'stop' | 'regenerate' | 'ai-check' | 'retranslate' | 'send-language', etag: string, payload: Record<string, unknown> = {},
): Promise<Versioned<SequenceDetail>> {
  return versioned(await apiClient.post<ApiDataResponse<SequenceDetail>>(
    `${sequenceUrl(id)}${action}/`, payload,
    { headers: { 'If-Match': etag }, timeout: action === 'regenerate' || action === 'ai-check' ? 300000 : undefined }))
}

// ── 客户搜索（M5-T7） ──

export async function fetchSearchPage(): Promise<Versioned<SearchPage>> {
  return versioned(await apiClient.get<ApiDataResponse<SearchPage>>(`${base}/search/`))
}

export async function updateSearchSettings(payload: SearchSettingsInput | { guided_presets: GuidedPreset[] }, etag: string): Promise<Versioned<SearchPage>> {
  return versioned(await apiClient.patch<ApiDataResponse<SearchPage>>(`${base}/search/settings/`, payload, { headers: { 'If-Match': etag } }))
}

export async function fetchSearchTerms(language: string): Promise<SearchTermsPage> {
  const { data } = await apiClient.get<ApiDataResponse<SearchTermsPage>>(`${base}/search/terms/`, { params: { language } })
  return data.data
}

export async function updateSearchTerm(payload: { language: string; english: string; terms: string[] }): Promise<SearchTermsPage> {
  const { data } = await apiClient.patch<ApiDataResponse<SearchTermsPage>>(`${base}/search/terms/word/`, payload)
  return data.data
}

export async function fillSearchTerms(language: string): Promise<SearchTermsPage> {
  const { data } = await apiClient.post<ApiDataResponse<SearchTermsPage>>(`${base}/search/terms/fill/`, { language }, { timeout: 120000 })
  return data.data
}

export async function createSearchChannel(payload: { name: string; kind: SearchChannelKind; url?: string }): Promise<Versioned<SearchPage>> {
  return versioned(await apiClient.post<ApiDataResponse<SearchPage>>(`${base}/search/channels/`, payload))
}

export async function connectXfindly(): Promise<{ url: string }> {
  return (await apiClient.post<{ url: string }>(`${base}/search/xfindly/connect/`, {})).data
}

export async function updateXfindlyAccount(id: string, ownerId: string | null): Promise<Versioned<SearchPage>> {
  return versioned(await apiClient.patch<ApiDataResponse<SearchPage>>(`${base}/search/xfindly/accounts/${encodeURIComponent(id)}/`, { owner_id: ownerId }))
}

export async function removeXfindlyAccount(id: string): Promise<Versioned<SearchPage>> {
  return versioned(await apiClient.delete<ApiDataResponse<SearchPage>>(`${base}/search/xfindly/accounts/${encodeURIComponent(id)}/`))
}

export async function updateXfindlyAutoLimit(employeeId: string, dailyLimit: number): Promise<Versioned<SearchPage>> {
  return versioned(await apiClient.patch<ApiDataResponse<SearchPage>>(`${base}/search/xfindly/auto-limits/`, { employee_id: employeeId, daily_limit: dailyLimit }))
}

export async function refreshXfindlyAccount(id: string): Promise<Versioned<SearchPage>> {
  return versioned(await apiClient.post<ApiDataResponse<SearchPage>>(`${base}/search/xfindly/accounts/${encodeURIComponent(id)}/refresh/`, {}, { timeout: 60000 }))
}

export async function updateSearchChannel(id: string, payload: SearchChannelInput, version: string): Promise<Versioned<SearchPage>> {
  return versioned(await apiClient.patch<ApiDataResponse<SearchPage>>(
    `${base}/search/channels/${encodeURIComponent(id)}/`, payload, { headers: { 'If-Match': version } }))
}

export async function deleteSearchChannel(id: string): Promise<Versioned<SearchPage>> {
  return versioned(await apiClient.delete<ApiDataResponse<SearchPage>>(`${base}/search/channels/${encodeURIComponent(id)}/`))
}

export async function testSearchChannel(id: string): Promise<{ ok: boolean; message: string }> {
  const { data } = await apiClient.post<{ ok: boolean; message: string }>(
    `${base}/search/channels/${encodeURIComponent(id)}/test/`, null, { timeout: 300000 })
  return data
}

export async function createSearchRun(payload: SearchRunInput): Promise<SearchRun[]> {
  const { data } = await apiClient.post<ApiDataResponse<SearchRun[]>>(`${base}/search/runs/`, payload)
  return data.data
}

/** 「自己写一句」：认成表单上的选项，不开始搜 */
export async function readGuidedSentence(text: string): Promise<GuidedSentence> {
  return (await apiClient.post<ApiDataResponse<GuidedSentence>>(`${base}/search/guided/sentence/`, { text }, { timeout: 60000 })).data.data
}

export async function createGuidedRun(payload: GuidedRequest): Promise<SearchRun[]> {
  const { data } = await apiClient.post<ApiDataResponse<SearchRun[]>>(`${base}/search/guided/`, payload)
  return data.data
}

export async function createLookalikeRun(payload: { seed_ids: string[]; market?: string; dimensions?: string[] }): Promise<SearchRun> {
  const { data } = await apiClient.post<ApiDataResponse<SearchRun>>(`${base}/search/lookalike/`, payload)
  return data.data
}

export async function downloadSearchRun(id: string, filename: string): Promise<void> {
  const response = await apiClient.get<Blob>(`${base}/search/runs/${encodeURIComponent(id)}/download/`, { responseType: 'blob', timeout: 120000 })
  const url = URL.createObjectURL(response.data)
  const link = document.createElement('a')
  link.href = url
  link.download = filename
  link.click()
  URL.revokeObjectURL(url)
}

export async function fetchSearchRun(id: string): Promise<SearchRunDetail> {
  const { data } = await apiClient.get<ApiDataResponse<SearchRunDetail>>(`${base}/search/runs/${encodeURIComponent(id)}/`)
  return data.data
}

// ── 业务助手 ──

export async function fetchAssistantMeta(): Promise<AssistantMeta> {
  return (await apiClient.get<ApiDataResponse<AssistantMeta>>(`${base}/assistant/meta/`)).data.data
}

export async function fetchAssistantMethods(params: { group?: string; q?: string } = {}): Promise<AssistantMethod[]> {
  return (await apiClient.get<ApiDataResponse<AssistantMethod[]>>(`${base}/assistant/methods/`, { params })).data.data
}

export async function fetchAssistantMethod(id: string): Promise<AssistantMethodDetail> {
  return (await apiClient.get<ApiDataResponse<AssistantMethodDetail>>(`${base}/assistant/methods/${id}/`)).data.data
}

export async function fetchAssistantWebsites(): Promise<{ title: string; content: string }[]> {
  return (await apiClient.get<ApiDataResponse<{ title: string; content: string }[]>>(`${base}/assistant/websites/`)).data.data
}

export async function fetchAssistantThreads(params: { company_id?: string } = {}): Promise<AssistantThread[]> {
  return (await apiClient.get<ApiDataResponse<AssistantThread[]>>(`${base}/assistant/`, { params })).data.data
}

export async function fetchAssistantThread(id: string): Promise<AssistantThreadDetail> {
  return (await apiClient.get<ApiDataResponse<AssistantThreadDetail>>(`${base}/assistant/${id}/`)).data.data
}

export async function uploadAssistantFile(file: File): Promise<AssistantUpload> {
  const body = new FormData()
  body.append('file', file)
  return (await apiClient.post<ApiDataResponse<AssistantUpload>>(`${base}/assistant/files/`, body, { timeout: 120000 })).data.data
}

export async function askAssistant(payload: AssistantAsk): Promise<AssistantThreadDetail> {
  return (await apiClient.post<ApiDataResponse<AssistantThreadDetail>>(`${base}/assistant/`, payload)).data.data
}

export async function followUpAssistant(id: string, payload: AssistantAsk): Promise<AssistantThreadDetail> {
  return (await apiClient.post<ApiDataResponse<AssistantThreadDetail>>(`${base}/assistant/${id}/follow_up/`, payload)).data.data
}

/** 激活沉睡客户的海报 */
export function assistantPosterUrl(threadId: string, messageId: string, options: { tall?: boolean; download?: boolean } = {}): string {
  const query = new URLSearchParams()
  if (options.tall) query.set('shape', 'tall')
  if (options.download) query.set('download', '1')
  return `${(apiClient.defaults.baseURL || '').replace(/\/$/, '')}${base}/assistant/${threadId}/messages/${messageId}/poster/?${query}`
}

export async function fetchWeeklyReport(week = ''): Promise<WeeklyReportPage> {
  return (await apiClient.get<ApiDataResponse<WeeklyReportPage>>(`${base}/weekly-reports/`, { params: week ? { week } : {} })).data.data
}

export async function generateWeeklyReport(week: string): Promise<WeeklyReport | null> {
  return (await apiClient.post<ApiDataResponse<{ report: WeeklyReport | null }>>(
    `${base}/weekly-reports/generate/`, { week }, { timeout: 180000 })).data.data.report
}

export async function fetchWorkbench(): Promise<WorkbenchSummary> {
  return (await apiClient.get<ApiDataResponse<WorkbenchSummary>>(`${base}/workbench/`)).data.data
}

export async function translateTemplateLetter(id: string, payload: { language: string; step_number: number; variant: string }, etag: string): Promise<Versioned<TemplateSetDetail>> {
  return versioned(await apiClient.post<ApiDataResponse<TemplateSetDetail>>(`${templateUrl(id)}translate/`, payload, { headers: { 'If-Match': etag } }))
}

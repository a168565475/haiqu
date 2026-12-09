import { AxiosError } from 'axios'

import { apiClient } from './request'
import type { ApiDataResponse } from '@/types/customer'
import type {
  LeadCompany,
  LeadCompanyDetail,
  LeadCompanyInput,
  LeadCompanyOptions,
  OutboundMessage,
  OutreachChoice,
  OutreachPage,
  OutreachQuery,
  Suppression,
  SuppressionInput,
} from '@/types/outreach'

const base = '/api/v1/outreach'

export async function fetchLeadCompanies(params: OutreachQuery): Promise<OutreachPage<LeadCompany>> {
  return (await apiClient.get<OutreachPage<LeadCompany>>(`${base}/companies/`, { params })).data
}

export async function fetchLeadCompany(id: string): Promise<LeadCompanyDetail> {
  return (await apiClient.get<ApiDataResponse<LeadCompanyDetail>>(`${base}/companies/${encodeURIComponent(id)}/`)).data.data
}

export async function fetchLeadCompanyOptions(): Promise<LeadCompanyOptions> {
  return (await apiClient.get<ApiDataResponse<LeadCompanyOptions>>(`${base}/companies/options/`)).data.data
}

export async function createLeadCompany(payload: LeadCompanyInput): Promise<LeadCompanyDetail> {
  return (await apiClient.post<ApiDataResponse<LeadCompanyDetail>>(`${base}/companies/`, payload)).data.data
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

export async function fetchOutboundStatuses(): Promise<OutreachChoice[]> {
  return (await apiClient.get<ApiDataResponse<{ statuses: OutreachChoice[] }>>(`${base}/outbound-messages/options/`)).data.data.statuses
}

/** 把接口错误转成一句中文提示。 */
export function outreachErrorMessage(error: unknown): string {
  if (!(error instanceof AxiosError)) return error instanceof Error && error.message ? error.message : '请求失败，请稍后重试。'
  if (!error.response) return '网络连接异常，请检查后端服务。'
  if (error.response.status === 403) return '当前账号没有此操作的权限。'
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

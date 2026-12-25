import type { AxiosResponse } from 'axios'

import { apiClient } from './request'
import type { DataResponse } from '@/types/referenceData'
import type {
  PurchaseSkipReason,
  TaskOrderLineInput,
  TaskOrderList,
  TaskOrderPage,
  TaskOrderPlaceInput,
  TaskOrderTab,
  VersionedTaskOrder,
} from '@/types/taskOrder'

const basePath = '/api/v1/purchase-task-orders/'

const versioned = (response: AxiosResponse<DataResponse<TaskOrderPage>>): VersionedTaskOrder => ({
  data: response.data.data,
  etag: typeof response.headers?.etag === 'string' ? response.headers.etag : '',
})

const post = async (taskId: string, name: string, data?: unknown, etag?: string) =>
  versioned(await apiClient.post<DataResponse<TaskOrderPage>>(`${basePath}${taskId}/${name}/`, data, {
    headers: etag ? { 'If-Match': etag } : {},
    timeout: 60000,
  }))

export async function fetchTaskOrders(params: {
  tab: TaskOrderTab
  older?: boolean
  search?: string
  page: number
  page_size: number
}): Promise<TaskOrderList> {
  const { data } = await apiClient.get<TaskOrderList>(basePath, { params })
  return data
}

/** 只读，不建采购单；没有填写权限的账号用 */
export const fetchTaskOrder = async (taskId: string) =>
  versioned(await apiClient.get<DataResponse<TaskOrderPage>>(`${basePath}${taskId}/`))

/** 打开时自动建好采购单，并跟最新确认的 BOM 对齐 */
export const openTaskOrder = (taskId: string) => post(taskId, 'open')

export const saveTaskOrder = (taskId: string, lines: TaskOrderLineInput[], etag: string) =>
  post(taskId, 'save', { lines }, etag)

export const placeTaskOrder = (taskId: string, input: TaskOrderPlaceInput, etag: string) =>
  post(taskId, 'place', input, etag)

/** reason 为空就是撤销“这行不买” */
export const skipTaskOrderLine = (taskId: string, lineId: string, reason: PurchaseSkipReason | '', etag: string) =>
  post(taskId, 'skip', { line_id: lineId, reason }, etag)

export const setTaskOffline = (taskId: string, offline: boolean) => post(taskId, 'offline', { offline })

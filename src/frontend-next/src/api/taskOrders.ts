import type { AxiosResponse } from 'axios';
import type { DataResponse } from '@/types/referenceData';
import type {
  PurchaseProblemReason,
  PurchaseSkipReason,
  TaskOrderFilter,
  TaskOrderLineInput,
  TaskOrderList,
  TaskOrderPage,
  TaskOrderPlaceInput,
  VersionedTaskOrder
} from '@/types/taskOrder';
import { apiClient } from './request';

const basePath = '/api/v1/purchase-task-orders/';

const versioned = (response: AxiosResponse<DataResponse<TaskOrderPage>>): VersionedTaskOrder => ({
  data: response.data.data,
  etag: typeof response.headers?.etag === 'string' ? response.headers.etag : ''
});

const post = async (path: string, data?: unknown, etag?: string) =>
  versioned(
    await apiClient.post<DataResponse<TaskOrderPage>>(`${basePath}${path}/`, data, {
      headers: etag ? { 'If-Match': etag } : {},
      timeout: 60000
    })
  );

export async function fetchTaskOrders(params: {
  status?: TaskOrderFilter;
  search?: string;
  page: number;
  page_size: number;
}): Promise<TaskOrderList> {
  const { data } = await apiClient.get<TaskOrderList>(basePath, { params });
  return data;
}

/** 只读，不建采购单；没有填写权限的账号用 */
export const fetchTaskOrder = async (taskId: string) =>
  versioned(await apiClient.get<DataResponse<TaskOrderPage>>(`${basePath}${taskId}/`));

/** 打开时自动建好采购单，并跟最新确认的 BOM 对齐 */
export const openTaskOrder = (taskId: string) => post(`${taskId}/open`);

export const saveTaskOrder = (taskId: string, lines: TaskOrderLineInput[], etag: string) =>
  post(`${taskId}/save`, { lines }, etag);

export const placeTaskOrder = (taskId: string, input: TaskOrderPlaceInput, etag: string) =>
  post(`${taskId}/place`, input, etag);

/** 标“不买”，可以一次标几行；reason 为空就是撤销 */
export const skipTaskOrderLines = (
  taskId: string,
  data: { line_ids: string[]; reason: PurchaseSkipReason | '' },
  etag: string
) => post(`${taskId}/skip`, data, etag);

/** 标“有问题”，等 BOM 改好，可以一次标几行；reason 为空就是撤销 */
export const flagTaskOrderLines = (
  taskId: string,
  data: { line_ids: string[]; reason: PurchaseProblemReason | ''; note?: string },
  etag: string
) => post(`${taskId}/flag`, data, etag);

/** 收起看过的 BOM 修改提示；until 是页面上最新一条的时间 */
export const markBomChangesSeen = (taskId: string, until: string) => post(`${taskId}/bom-changes-seen`, { until });

export const setTaskOffline = (taskId: string, offline: boolean) => post(`${taskId}/offline`, { offline });

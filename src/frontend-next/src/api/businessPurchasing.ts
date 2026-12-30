import type { AxiosResponse } from 'axios';
import { createClientUuid } from '@/utils/clientUuid';
import type {
  ApprovalSetting,
  BizFile,
  BizOptions,
  BizPage,
  BizSettings,
  BizSupplier,
  BizWorkbench,
  BuyerCompany,
  LastPrices,
  OrderContent,
  OrderDetail,
  OrderRow,
  Payment,
  PaymentAction,
  PaymentPage,
  Phrase,
  RecordKind,
  ReminderRule,
  RobotSetting,
  Sample,
  TemplateContent,
  TemplateVersion,
  Versioned
} from '@/types/businessPurchasing';
import { fetchProtectedResource } from './protectedResources';
import { apiClient } from './request';

const root = '/api/v1/business-purchasing/';
type Data<T> = { data: T };

const versioned = <T>(response: AxiosResponse<Data<T>>): Versioned<T> => ({
  data: response.data.data,
  etag: typeof response.headers.etag === 'string' ? response.headers.etag : ''
});
/** 存单子要重算整张，图多的合同更慢，给足时间 */
const match = (etag: string) => ({ headers: { 'If-Match': etag }, timeout: 30000 });
/** 同一次提交重试时用同一个编号，后端只建一张 */
const once = (key: string) => ({ headers: { 'Idempotency-Key': key }, timeout: 30000 });
export const newSubmitKey = createClientUuid;

const read = async <T>(path: string, params?: object) =>
  (await apiClient.get<Data<T>>(root + path, { params })).data.data;

export const fetchBizOptions = () => read<BizOptions>('options/');

export async function uploadBizFile(file: File, kind: 'image' | 'document'): Promise<BizFile> {
  const body = new FormData();
  body.append('file', file);
  body.append('kind', kind);
  return (await apiClient.post<Data<BizFile>>(`${root}files/`, body, { timeout: 120000 })).data.data;
}

export const fetchBizSuppliers = async (params: object) =>
  (await apiClient.get<BizPage<BizSupplier>>(`${root}suppliers/`, { params })).data;
export const fetchBizSupplier = async (id: string) =>
  versioned(await apiClient.get<Data<BizSupplier>>(`${root}suppliers/${id}/`));
export const createBizSupplier = async (body: object, key: string) =>
  versioned(await apiClient.post<Data<BizSupplier>>(`${root}suppliers/`, body, once(key)));
export const updateBizSupplier = async (id: string, body: object, etag: string) =>
  versioned(await apiClient.patch<Data<BizSupplier>>(`${root}suppliers/${id}/`, body, match(etag)));

export const deleteBizSupplier = (id: string, etag: string) => apiClient.delete(`${root}suppliers/${id}/`, match(etag));

export const fetchBizSettings = () => read<BizSettings>('settings/');
export const createBuyer = async (body: object) =>
  (await apiClient.post<Data<BuyerCompany>>(`${root}buyers/`, body)).data.data;
export const updateBuyer = async (id: string, body: object, etag: string) =>
  (await apiClient.patch<Data<BuyerCompany>>(`${root}buyers/${id}/`, body, match(etag))).data.data;
export const deleteBuyer = (id: string, etag: string) => apiClient.delete(`${root}buyers/${id}/`, match(etag));
export const saveTemplate = async (content: TemplateContent, base_version: number) =>
  (await apiClient.post<Data<TemplateVersion>>(`${root}template/`, { content, base_version })).data.data;
export const saveAliases = (aliases: { employee_id: string; alias: string }[]) =>
  apiClient.put(`${root}staff-aliases/`, { aliases });

export const savePhrase = async (id: string, body: Omit<Phrase, 'id' | 'used_count'>) =>
  (
    await (id
      ? apiClient.put<Data<Phrase>>(`${root}phrases/${id}/`, body)
      : apiClient.post<Data<Phrase>>(`${root}phrases/`, body))
  ).data.data;
export const deletePhrase = (id: string) => apiClient.delete(`${root}phrases/${id}/`);

export const fetchBizWorkbench = () => read<BizWorkbench>('orders/workbench/');
export const fetchBizOrders = async (params: object) =>
  (await apiClient.get<BizPage<OrderRow>>(`${root}orders/`, { params })).data;
export const fetchBizOrder = async (id: string) =>
  versioned(await apiClient.get<Data<OrderDetail>>(`${root}orders/${id}/`));
export const fetchBizOrderCopy = (id: string) => read<OrderContent>(`orders/${id}/copy/`);
export const createBizOrder = async (body: object, key: string) =>
  versioned(await apiClient.post<Data<OrderDetail>>(`${root}orders/`, body, once(key)));
export const updateBizOrder = async (id: string, body: object, etag: string) =>
  versioned(await apiClient.put<Data<OrderDetail>>(`${root}orders/${id}/`, body, match(etag)));
/** 返回要告诉他的话，没有就是空的 */
export const deleteBizOrder = async (id: string, etag: string) =>
  (await apiClient.delete<Data<{ notice: string }> | ''>(`${root}orders/${id}/`, match(etag))).data || null;
export const generateBizContract = async (id: string, etag: string) =>
  versioned(await apiClient.post<Data<OrderDetail>>(`${root}orders/${id}/contracts/`, {}, match(etag)));
export const changeBizOrder = async (
  id: string,
  change: 'complete' | 'cancel' | 'reopen',
  { reason, etag }: { reason: string; etag: string }
) => versioned(await apiClient.post<Data<OrderDetail>>(`${root}orders/${id}/${change}/`, { reason }, match(etag)));
export const sendSignedContract = async (id: string, fileIds: string[], etag: string) =>
  versioned(
    await apiClient.post<Data<OrderDetail>>(`${root}orders/${id}/signed-contract/`, { file_ids: fileIds }, match(etag))
  );
/** 不给原因就是通过，给了就是退回 */
export const reviewContract = async (id: string, etag: string, reason?: string) =>
  versioned(
    reason === undefined
      ? await apiClient.post<Data<OrderDetail>>(`${root}orders/${id}/review/approve/`, {}, match(etag))
      : await apiClient.post<Data<OrderDetail>>(`${root}orders/${id}/review/reject/`, { reason }, match(etag))
  );
export const fetchLastPrices = (params: { product_name: string; supplier?: string; exclude_order?: string }) =>
  read<LastPrices>('orders/last-prices/', params);

/** 合同是当场生成的，图多时要等几秒 */
const slow = { timeout: 60000 };
export const fetchContractPreview = (id: string) => fetchProtectedResource(`${root}orders/${id}/preview/`, slow);
export const fetchContractFile = (id: string, version: number, kind: 'pdf' | 'xlsx') =>
  fetchProtectedResource(`${root}orders/${id}/contracts/${version}/${kind}/`, slow);
/** 按现在的筛选条件导出 */
const exported = (path: string, params: Record<string, string>) =>
  fetchProtectedResource(`${root}${path}/export/?${new URLSearchParams(params)}`, slow);
export const exportBizOrders = (params: Record<string, string>) => exported('orders', params);

type Body = Record<string, unknown>;
export const applyOrderPayment = async (id: string, body: Body, key: string) =>
  versioned(await apiClient.post<Data<OrderDetail>>(`${root}orders/${id}/payments/`, body, once(key)));
export const addOrderRecord = async (id: string, kind: RecordKind, { body, key }: { body: Body; key: string }) =>
  versioned(await apiClient.post<Data<OrderDetail>>(`${root}orders/${id}/records/${kind}/`, body, once(key)));
export const removeOrderRecord = async (id: string, kind: RecordKind, recordId: string) =>
  versioned(await apiClient.delete<Data<OrderDetail>>(`${root}orders/${id}/records/${kind}/${recordId}/`));

export const fetchBizPayments = async (params: object) =>
  (await apiClient.get<PaymentPage>(`${root}payments/`, { params })).data;
export const actOnPayment = async (payment: Payment, action: PaymentAction, body: Body = {}) =>
  (await apiClient.post<Data<Payment>>(`${root}payments/${payment.id}/${action}/`, body, match(payment.etag))).data
    .data;
export const fetchReminderRule = () => read<ReminderRule>('reminders/');
export const saveReminderRule = async (body: Pick<ReminderRule, 'enabled' | 'delivery_days' | 'invoice_days'>) =>
  (await apiClient.put<Data<ReminderRule>>(`${root}reminders/`, body)).data.data;
export const sendReminders = async () =>
  (await apiClient.post<Data<{ sent: number }>>(`${root}reminders/send/`)).data.data.sent;
export const saveReviewers = (employee_ids: string[]) => apiClient.put(`${root}reviewers/`, { employee_ids });
export const saveApprovers = (employee_ids: string[]) => apiClient.put(`${root}approvers/`, { employee_ids });

export const fetchBizSamples = async (params: object) =>
  (await apiClient.get<BizPage<Sample>>(`${root}samples/`, { params })).data;
export const fetchBizSample = (id: string) => read<Sample>(`samples/${id}/`);
export const createBizSample = async (body: Body, key: string) =>
  (await apiClient.post<Data<Sample>>(`${root}samples/`, body, once(key))).data.data;
export const updateBizSample = async (sample: Sample, body: Body) =>
  (await apiClient.put<Data<Sample>>(`${root}samples/${sample.id}/`, body, match(sample.etag))).data.data;
export const deleteBizSample = (sample: Sample) => apiClient.delete(`${root}samples/${sample.id}/`, match(sample.etag));
export const fetchApprovalForm = () => read<ApprovalSetting>('approval-form/');
export const saveApprovalForm = async (
  body: Pick<ApprovalSetting, 'enabled' | 'client_id' | 'process_code' | 'mapping'> & { secret: string }
) => (await apiClient.put<Data<ApprovalSetting>>(`${root}approval-form/`, body)).data.data;
export const readApprovalForm = async () =>
  (await apiClient.post<Data<ApprovalSetting>>(`${root}approval-form/read/`)).data.data;
export const readApprovalPeople = async () =>
  (await apiClient.post<Data<ApprovalSetting & { missing: string[] }>>(`${root}approval-people/read/`)).data.data;
export const saveApprovalPeople = async (people: { employee_id: string; mobile: string }[]) =>
  (await apiClient.put<Data<ApprovalSetting & { missing: string[] }>>(`${root}approval-people/`, { people })).data.data;
export const fetchRobot = () => read<RobotSetting>('robot/');
export const saveRobot = async (body: { enabled: boolean; webhook: string; secret: string }) =>
  (await apiClient.put<Data<RobotSetting>>(`${root}robot/`, body)).data.data;
export const tryRobot = () => apiClient.post(`${root}robot/test/`);
export const applySampleFee = async (id: string, body: Body, key: string) =>
  (await apiClient.post<Data<Sample>>(`${root}samples/${id}/payments/`, body, once(key))).data.data;
export const fetchOffsetOrders = (id: string) =>
  read<{ id: string; order_no: string; product_name: string }[]>(`samples/${id}/offset-orders/`);
export const fetchSampleSheet = (id: string, kind: 'pdf' | 'xlsx') =>
  fetchProtectedResource(`${root}samples/${id}/sheet/${kind}/`, slow);
export const exportBizSamples = (params: Record<string, string>) => exported('samples', params);

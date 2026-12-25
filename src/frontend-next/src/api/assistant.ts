import { downloadBlob } from '@/utils/download';
import type { ApiDataResponse } from '@/types/customer';
import type {
  AssistantAsk,
  AssistantCompanyAlias,
  AssistantConversation,
  AssistantConversationDetail,
  AssistantDraft,
  AssistantDraftContent,
  AssistantFile,
  AssistantHabit,
  AssistantIssue,
  AssistantIssueKind,
  AssistantMine,
  AssistantOwnAlias,
  AssistantPriceInput,
  AssistantProposal,
  AssistantProposalPress,
  AssistantRemembered,
  AssistantRoleNote,
  AssistantRoleNoteInput,
  AssistantRoleNotes,
  AssistantSchedule,
  AssistantSettings,
  AssistantSettingsPage,
  AssistantStatus,
  AssistantTask,
  AssistantTurn,
  AssistantUsage,
  AssistantWatch
} from '@/types/assistant';
import { apiClient } from './request';

const base = '/api/v1/assistant';

async function read<T>(request: Promise<{ data: ApiDataResponse<T> }>): Promise<T> {
  return (await request).data.data;
}

export const fetchAssistantStatus = () => read<AssistantStatus>(apiClient.get(`${base}/status/`));

export const fetchConversations = () => read<AssistantConversation[]>(apiClient.get(`${base}/conversations/`));

export const fetchConversation = (id: string) =>
  read<AssistantConversationDetail>(apiClient.get(`${base}/conversations/${id}/`));

export async function deleteConversation(id: string) {
  await apiClient.delete(`${base}/conversations/${id}/`);
}

export const askAssistant = (payload: AssistantAsk) => read<AssistantTurn>(apiClient.post(`${base}/turns/`, payload));

export const pollTurn = (id: string, signal?: AbortSignal) =>
  read<AssistantTurn>(apiClient.get(`${base}/poll/`, { params: { turn: id }, signal }));

export const stopTurn = (id: string) => read<AssistantTurn>(apiClient.post(`${base}/turns/${id}/stop/`));

export const stopTask = (id: string) => read<AssistantTask>(apiClient.post(`${base}/tasks/${id}/stop/`));

export const fetchWatches = () => read<AssistantWatch[]>(apiClient.get(`${base}/watches/`));

export const changeWatch = (id: string, what: 'stop' | 'renew') =>
  read<AssistantWatch>(apiClient.post(`${base}/watches/${id}/${what}/`));

export const fetchSchedules = () => read<AssistantSchedule[]>(apiClient.get(`${base}/schedules/`));

export const stopSchedule = (id: string) => read<AssistantSchedule>(apiClient.post(`${base}/schedules/${id}/stop/`));

export const reportTurn = (id: string, wrong: boolean, note = '') =>
  read<AssistantTurn>(apiClient.post(`${base}/turns/${id}/feedback/`, { wrong, note }));

export const fetchAssistantSettings = () => read<AssistantSettingsPage>(apiClient.get(`${base}/settings/`));

export const updateAssistantSettings = (payload: Partial<AssistantSettings>) =>
  read<AssistantSettingsPage>(apiClient.patch(`${base}/settings/`, payload));

export const fetchAssistantUsage = () => read<AssistantUsage>(apiClient.get(`${base}/usage/`));

export const fetchAssistantIssues = () => read<AssistantIssue[]>(apiClient.get(`${base}/issues/`));

export const updateAssistantIssue = (
  id: string,
  payload: { issue_kind: AssistantIssueKind; issue_note: string; closed: boolean }
) => read<AssistantIssue>(apiClient.patch(`${base}/issues/${id}/`, payload));

export const fetchDraft = (id: string) => read<AssistantDraftContent>(apiClient.get(`${base}/drafts/${id}/`));

export const reportDraftSaved = (id: string) => read<AssistantDraft>(apiClient.post(`${base}/drafts/${id}/saved/`));

/** 单据正被别人改着时服务器最多等 5 秒，页面要等得比它久，不然会以为没成功 */
const SLOW = { timeout: 60_000 };

/** 确认卡上的按钮；服务器只认拟卡时存下的那份，确认时只多带勾了哪几条的序号 */
export const pressProposal = (id: string, action: AssistantProposalPress, items?: number[]) =>
  read<AssistantProposal>(apiClient.post(`${base}/proposals/${id}/${action}/`, items && { items }, SLOW));

/** 本人填的单价；填完服务器重新预览，确认时不再带单价 */
export const priceProposal = (id: string, prices: AssistantPriceInput[]) =>
  read<AssistantProposal>(apiClient.post(`${base}/proposals/${id}/price/`, { prices }, SLOW));

export const fetchMine = () => read<AssistantMine>(apiClient.get(`${base}/memories/`));

export async function forget(kind: AssistantRemembered['kind'], id: string) {
  await apiClient.delete(`${base}/${kind === 'HABIT' ? 'memories' : 'aliases'}/${id}/`);
}

/** toRole 为真是提议给本岗位，否则提议全厂用 */
export const proposeAlias = (id: string, proposed: boolean, toRole = false) =>
  read<AssistantOwnAlias>(apiClient.patch(`${base}/aliases/${id}/`, { proposed, to_role: toRole }));

export const proposeHabit = (id: string, proposed: boolean) =>
  read<AssistantHabit>(apiClient.patch(`${base}/memories/${id}/`, { proposed }));

export const fetchRoleNotes = () => read<AssistantRoleNotes>(apiClient.get(`${base}/role-notes/`));

/** 叫法选了“全厂”会变成公司叫法，返回空 */
export const addRoleNote = (payload: AssistantRoleNoteInput) =>
  read<AssistantRoleNote | null>(apiClient.post(`${base}/role-notes/`, payload));

export const saveRoleNote = (id: string, payload: AssistantRoleNoteInput) =>
  read<AssistantRoleNote | null>(apiClient.patch(`${base}/role-notes/${id}/`, payload));

/** 待审核的不通过，生效的停用 */
export const turnDownRoleNote = (id: string) =>
  read<AssistantRoleNote>(apiClient.post(`${base}/role-notes/${id}/turn-down/`));

export const fetchCompanyAliases = () => read<AssistantCompanyAlias[]>(apiClient.get(`${base}/company-aliases/`));

export const addCompanyAlias = (payload: { phrase: string; meaning: string }) =>
  read<AssistantCompanyAlias>(apiClient.post(`${base}/company-aliases/`, payload));

export const reviewCompanyAlias = (id: string, payload: { approve: boolean; phrase?: string; meaning?: string }) =>
  read<AssistantCompanyAlias>(apiClient.patch(`${base}/company-aliases/${id}/`, payload));

export async function deleteCompanyAlias(id: string) {
  await apiClient.delete(`${base}/company-aliases/${id}/`);
}

/** 10 MB 在慢网络上要传一会儿 */
const FILE_TIMEOUT = 120_000;

export function uploadFile(file: File, consent: boolean, signal?: AbortSignal) {
  const form = new FormData();
  form.append('file', file);
  form.append('consent', String(consent));
  return read<AssistantFile>(apiClient.post(`${base}/files/`, form, { timeout: FILE_TIMEOUT, signal }));
}

export const fetchFiles = () => read<AssistantFile[]>(apiClient.get(`${base}/files/`));

export async function deleteFile(id: string) {
  await apiClient.delete(`${base}/files/${id}/`);
}

export async function downloadFile(file: Pick<AssistantFile, 'id' | 'name'>) {
  const response = await apiClient.get<Blob>(`${base}/files/${file.id}/download/`, {
    responseType: 'blob',
    timeout: FILE_TIMEOUT
  });
  downloadBlob(response.data, file.name);
}

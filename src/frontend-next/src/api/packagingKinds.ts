import { apiClient } from './request';

/** 一张单一般都要有的包材种类：品名里有 keywords 里的字、又没有 excluded 里的字，就算这一类 */
export interface PackagingKind {
  name: string;
  keywords: string[];
  excluded: string[];
}
export interface PackagingKindTask {
  production_task_id: string;
  task_number: string;
  /** BOM 里没录、采购时也没加的 */
  missing: string[];
  /** 有人点了“这单不要”的 */
  skipped: { name: string; by: string }[];
}
export interface PackagingKindStatus {
  kinds: PackagingKind[];
  tasks: PackagingKindTask[];
}

const path = '/api/v1/packaging-purchase-groups/kinds/';

export async function fetchPackagingKinds(taskIds: string[]): Promise<PackagingKindStatus> {
  const params = new URLSearchParams(taskIds.map(id => ['production_task_ids', id]));
  return (await apiClient.get<{ data: PackagingKindStatus }>(path, { params })).data.data;
}

export async function skipPackagingKind(taskId: string, name: string, skipped: boolean): Promise<PackagingKindStatus> {
  const payload = { production_task_id: taskId, name, skipped };
  return (await apiClient.post<{ data: PackagingKindStatus }>(`${path}skip/`, payload)).data.data;
}

export async function savePackagingKinds(kinds: PackagingKind[]): Promise<PackagingKind[]> {
  return (await apiClient.put<{ data: PackagingKindStatus }>(path, { kinds })).data.data.kinds;
}

import type { OperationPrice, OperationScheme, OperationSchemeInput } from '@/types/operationScheme';
import type { DataResponse } from '@/types/referenceData';
import type { Craft, Operation } from '@/types/workshopConfig';
import { apiClient } from './request';
import { fetchWorkshopConfigList } from './workshopConfig';

const path = '/api/v1/workshop-config/operations/';
const PAGE_SIZE = 100;

async function fetchAll<T extends Craft | Operation>(kind: 'crafts' | 'operations', query: Record<string, string>) {
  const read = (page: number) => fetchWorkshopConfigList<T>(kind, { ...query, page, page_size: PAGE_SIZE });
  const first = await read(1);
  const rest = await Promise.all(Array.from({ length: first.meta.total_pages - 1 }, (_, index) => read(index + 2)));
  return [first, ...rest].flatMap(result => result.data);
}

export const fetchInternalCrafts = () => fetchAll<Craft>('crafts', { craft_type: 'INTERNAL', status: 'ACTIVE' });

/** 某道工艺下在用的全部工序，按方案分组由页面做 */
export const fetchCraftOperations = (craft: string) =>
  fetchAll<Operation & OperationPrice>('operations', { craft, status: 'ACTIVE' });

export async function fetchOperationScheme(craft: string, name: string) {
  const { data } = await apiClient.get<DataResponse<OperationScheme>>(`${path}scheme/`, { params: { craft, name } });
  return data.data;
}

export async function saveOperationScheme(input: OperationSchemeInput) {
  const { data } = await apiClient.post<DataResponse<OperationScheme>>(`${path}scheme/`, input);
  return data.data;
}

/** 新建工价时改过的单价和次数存回方案 */
export async function saveOperationPrices(craft: string, rows: OperationPrice[]) {
  await apiClient.post(`${path}scheme-prices/`, { craft, rows });
}

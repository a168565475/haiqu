import type { DataResponse } from '@/types/referenceData';
import type { MyTodoNumber, MyTodos } from '@/types/myTodos';
import { apiClient } from './request';

const url = '/api/v1/my-todos/';

export async function fetchMyTodoNumbers(): Promise<MyTodoNumber[]> {
  const params = { own: 1 };
  return (await apiClient.get<DataResponse<{ groups: MyTodoNumber[] }>>(url, { params })).data.data.groups;
}

export async function fetchMyTodos(signal?: AbortSignal): Promise<MyTodos> {
  return (await apiClient.get<DataResponse<MyTodos>>(url, { signal })).data.data;
}

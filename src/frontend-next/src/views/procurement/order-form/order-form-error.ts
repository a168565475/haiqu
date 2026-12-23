interface FormErrorResponse {
  status?: number;
  data?: { error?: { message?: string; field_errors?: Record<string, string[]> }; detail?: string };
}

const responseOf = (error: unknown) => (error as { response?: FormErrorResponse } | null)?.response;

export const responseStatus = (error: unknown) => responseOf(error)?.status;

const statusMessages: Record<number, string> = {
  401: '登录状态已失效，请刷新页面或重新登录。',
  403: '当前账号没有新建采购订单的权限。',
  412: '采购需求已有更新，输入已保留。请重新读取采购需求版本后核对并重试。'
};

/** 采购填写页自己的报错说明：优先字段错误，412 和 409 提示重新读取需求 */
export function apiErrorMessage(error: unknown, fallback: string): string {
  const response = responseOf(error);
  const statusMessage = statusMessages[response?.status ?? 0];
  if (statusMessage) return statusMessage;
  const data = response?.data;
  const serverMessage = data?.error?.message || data?.detail;
  if (response?.status === 409) return serverMessage || '采购来源已变化，请重新读取采购需求。';

  const { production_task_number: taskNumbers, ...fields } = data?.error?.field_errors ?? {};
  const message = Object.values(fields)[0]?.[0] || serverMessage || fallback;
  return taskNumbers?.[0] ? `${taskNumbers[0]} · ${message}` : message;
}

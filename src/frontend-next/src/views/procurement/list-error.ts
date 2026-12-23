interface ErrorResponse {
  status?: number;
  data?: { error?: { message?: string; field_errors?: Record<string, string[]> }; detail?: string };
}

export const errorResponse = (error: unknown) => (error as { response?: ErrorResponse } | null)?.response;

/** 采购列表的报错顺序：具体字段的原因、后端说明、本页提示 */
export function listErrorMessage(error: unknown, fallback: string): string {
  const data = errorResponse(error)?.data;
  const [fieldError] = Object.values(data?.error?.field_errors ?? {}).flat();
  return fieldError || data?.error?.message || data?.detail || fallback;
}

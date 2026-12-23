import { isAxiosError } from 'axios';

interface ErrorPayload {
  error?: { message?: string };
  detail?: string;
}

interface ErrorText {
  /** 后端没有给出原因时的提示 */
  fallback?: string;
  /** 403 时的固定提示；不填则优先用后端说明 */
  forbidden?: string;
}

function payloadMessage(data: unknown) {
  const payload = data as ErrorPayload | null | undefined;
  return payload?.error?.message || payload?.detail || '';
}

/** 把接口错误转成给用户看的一句话 */
export function apiErrorMessage(error: unknown, text: ErrorText = {}): string {
  const fallback = text.fallback ?? '请求失败，请稍后重试。';
  if (!isAxiosError(error)) return fallback;
  if (!error.response) return '网络连接异常，请检查后端服务。';
  const { status, data } = error.response;
  if (status === 401) return '登录状态已失效，请重新登录。';
  if (status === 403) return text.forbidden || payloadMessage(data) || '当前账号没有执行此操作的权限。';
  return payloadMessage(data) || (status >= 500 ? '后端服务暂时异常，请稍后重试。' : fallback);
}

/** 下载接口出错时，错误说明包在 Blob 里 */
export async function downloadErrorMessage(error: unknown, text: ErrorText = {}): Promise<string> {
  if (isAxiosError(error) && error.response?.data instanceof Blob) {
    try {
      const message = payloadMessage(JSON.parse(await error.response.data.text()));
      if (message) return message;
    } catch {
      // 不是 JSON，用通用提示
    }
  }
  return apiErrorMessage(error, text);
}

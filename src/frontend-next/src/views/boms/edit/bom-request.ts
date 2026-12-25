import { AxiosError } from 'axios';
import { fetchBomForEdit } from '@/api/boms';
import type { VersionedBom } from '@/types/bom';

export function apiError(error: unknown, fallback = 'BOM 请求失败，请稍后重试。') {
  if (!(error instanceof AxiosError)) return error instanceof Error ? error.message : '请求失败，请稍后重试。';
  if (!error.response) return '网络连接异常，请检查后端服务。';
  const data = error.response.data as { error?: { message?: string }; detail?: string };
  const message = data.error?.message || data.detail;
  if (error.response.status === 412)
    return message && message !== '数据已被其他人修改，请刷新后重试。'
      ? message
      : '该 BOM 的版本已更新。当前填写已保留，请先在 BOM 列表核对本单。';
  if (error.response.status === 428)
    return message && message !== '修改请求必须携带 If-Match。'
      ? `${message} 请重新读取对应资料后重试；当前草稿仍保留。`
      : '当前 BOM 页面缺少版本信息，请重新打开 BOM 后重试；当前草稿仍保留。';
  if (error.response.status === 403) return '当前账号没有执行此操作的权限。';
  return message || fallback;
}

/** 后端逐行列出的采购用不了的原因；不是这类错误时为空 */
export function lineProblemTexts(error: unknown): string[] {
  const data =
    error instanceof AxiosError ? (error.response?.data as { error?: { field_errors?: unknown } }) : undefined;
  const lines = (data?.error?.field_errors as { purchase_lines?: unknown } | undefined)?.purchase_lines;
  return Array.isArray(lines) ? lines.map(String) : [];
}

/** 断网或服务端临时故障：不能确定写入是否成功 */
export function isTemporaryBomRequestError(error: unknown) {
  if (!(error instanceof AxiosError)) return false;
  if (!error.response) return true;
  return [500, 502, 503, 504].includes(error.response.status);
}

/** 等一会儿再重试；期间离开页面则返回 false */
function waitBeforeBomReload(attempt: number, signal: AbortSignal) {
  if (signal.aborted) return Promise.resolve(false);
  return new Promise<boolean>(resolve => {
    const retryDelays = [0, 750, 1500, 2500];
    let timer: number | undefined;
    const cancel = () => {
      window.clearTimeout(timer);
      resolve(false);
    };
    timer = window.setTimeout(() => {
      signal.removeEventListener('abort', cancel);
      resolve(true);
    }, retryDelays[attempt] ?? 2500);
    signal.addEventListener('abort', cancel, { once: true });
  });
}

/** 只对临时故障重试，最多 4 次；离开页面后返回 undefined */
export async function fetchBomForEditWithRetry(
  bomId: string,
  signal: AbortSignal,
  attempt = 1
): Promise<VersionedBom | undefined> {
  const maximumAttempts = 4;
  if (signal.aborted) return undefined;
  try {
    return await fetchBomForEdit(bomId, signal);
  } catch (error) {
    if (signal.aborted) return undefined;
    if (!isTemporaryBomRequestError(error) || attempt === maximumAttempts) throw error;
  }
  const ready = await waitBeforeBomReload(attempt, signal);
  return ready ? fetchBomForEditWithRetry(bomId, signal, attempt + 1) : undefined;
}

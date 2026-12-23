import type { CodexConnectionSnapshot, CodexConnectionStatus } from '@/types/codexConnection';

/** 浏览器定时器能接受的最长毫秒数，超过会立即触发 */
export const longestDelay = 2_147_483_647;

export const connectionStatusText: Record<CodexConnectionStatus, string> = {
  DISCONNECTED: '未连接',
  CONNECTED: '已连接，模型尚未验证',
  READY: '已连接，所选模型最小测试通过',
  LOGIN_PENDING: '等待官方授权',
  DRAINING: '正在暂停新任务并等待当前任务结束',
  ERROR: '连接异常',
  UNKNOWN: '连接状态未知'
};

export const accountConfirms = {
  switch: {
    title: '更换 Codex 账号',
    message:
      '更换账号会暂停新任务，等待当前任务结束后退出旧账号。新账号完成授权并通过模型测试后才恢复待处理任务。继续吗？'
  },
  disconnect: {
    title: '断开 Codex 连接',
    message: '断开连接会暂停新任务，并等待当前任务结束。已有解析结果和生产单据会保留。继续吗？'
  }
};

export function connectionTime(value: string | null | undefined) {
  if (!value) return '未知';
  const time = new Date(value);
  return Number.isNaN(time.getTime()) ? '未知' : time.toLocaleString('zh-CN', { hour12: false });
}

export function creditText(limits: CodexConnectionSnapshot['rate_limits']) {
  const credits = limits?.credits;
  if (credits?.unlimited === true) return '不设限';
  return credits?.balance ?? '未知';
}

export function creditAvailableText(limits: CodexConnectionSnapshot['rate_limits']) {
  const available = limits?.credits?.has_credits;
  if (available === undefined || available === null) return '未知';
  return available ? '可用' : '不可用';
}

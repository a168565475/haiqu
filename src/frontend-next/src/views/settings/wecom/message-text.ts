import type { WeComMessageAttempt } from '@/types/wecom';
import type { StatusTone } from '@/components/list/status-tone';

export const messageVariables = ['接收人', '消息内容', '发送时间', '系统地址'] as const;
export type MessageVariable = (typeof messageVariables)[number];

/** 企业微信单条消息的字节上限 */
export const MAX_BYTES = 2048;

const variablePattern = /\{\{(接收人|消息内容|发送时间|系统地址)\}\}/g;

export function templateProblem(name: string, body: string) {
  if (!name.trim()) return '请填写模板名称。';
  if (name.trim().length > 50) return '模板名称最多 50 个字符。';
  if (!body.trim()) return '请填写消息正文。';
  const unknown = [...body.matchAll(/\{\{([^{}]*)\}\}/g)].find(
    match => !(messageVariables as readonly string[]).includes(match[1])
  );
  if (unknown) return `不支持的变量：${unknown[1]}。`;
  const remaining = body.replace(variablePattern, '');
  if (remaining.includes('{{') || remaining.includes('}}')) return '变量格式不完整，请使用下方变量按钮插入。';
  return '';
}

export const renderMessage = (body: string, values: Record<MessageVariable, string>) =>
  body.replace(variablePattern, (_, key: MessageVariable) => values[key]);

export const byteLength = (value: string) => new TextEncoder().encode(value).length;

/** 受理只代表企业微信收下了，不等于送达 */
export const attemptStatuses: Record<WeComMessageAttempt['status'], { label: string; tone: StatusTone }> = {
  PROCESSING: { label: '正在处理', tone: 'waiting' },
  ACCEPTED: { label: '企业微信已受理', tone: 'done' },
  FAILED: { label: '发送失败', tone: 'danger' },
  UNCERTAIN: { label: '结果未确认', tone: 'waiting' }
};

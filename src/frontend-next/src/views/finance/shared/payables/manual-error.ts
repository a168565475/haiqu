import { loadMessage, serverError } from '../request-error';

function texts(value: unknown): string[] {
  if (typeof value === 'string') return [value];
  return value && typeof value === 'object' ? Object.values(value).flatMap(texts) : [];
}

/** 手录应付接口把逐行原因放在 details 里，有就全部列出 */
export const manualError = (error: unknown, fallback: string) =>
  texts(serverError(error)?.details).join('；') || loadMessage(error, fallback);

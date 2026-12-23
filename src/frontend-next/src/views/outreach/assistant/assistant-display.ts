import type { AssistantMessage } from '@/types/outreach';

/** 这几类问题要先有客户来信或资料，资料框一直开着 */
export const PASTE_FIRST = ['deal', 'inquiry', 'negotiation'];

const languages: Record<string, string> = {
  en: 'English',
  de: 'Deutsch',
  fr: 'Français',
  es: 'Español',
  it: 'Italiano',
  pt: 'Português',
  nl: 'Nederlands',
  pl: 'Polski',
  ru: 'Русский',
  ja: '日本語',
  zh: '中文',
  sv: 'Svenska',
  da: 'Dansk',
  no: 'Norsk',
  fi: 'Suomi',
  cs: 'Čeština'
};
export const languageName = (code: string) => languages[code] || code;

export const isBusy = (status: string) => status === 'QUEUED' || status === 'RUNNING';

export function fileSize(bytes: number) {
  if (bytes >= 1024 * 1024) return `${(bytes / 1024 / 1024).toFixed(1)} MB`;
  return `${Math.max(1, Math.round(bytes / 1024))} KB`;
}

export function host(url: string) {
  try {
    return new URL(url).hostname.replace(/^www\./, '');
  } catch {
    return url;
  }
}

export function elapsed(message: Pick<AssistantMessage, 'created_at'>, now: number) {
  const seconds = Math.max(0, Math.round((now - new Date(message.created_at).getTime()) / 1000));
  return seconds < 60 ? `${seconds} 秒` : `${Math.floor(seconds / 60)} 分 ${seconds % 60} 秒`;
}

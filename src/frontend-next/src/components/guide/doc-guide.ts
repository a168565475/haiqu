import type { StatusTone } from '@/components/list/status-tone';

/** 选单窗口里的一行。只有一项可做时整行能点，有几项时逐个列出 */
export interface PickerItem {
  key: string;
  title: string;
  note: string;
  choices: Array<{ key: string; label: string }>;
  /** 没有可做的事时写明原因 */
  status?: { label: string; tone: StatusTone };
}

/** 一张等着办的单子；一张单有几项要办时放进 choices */
export interface GuideDoc<Value> {
  key: string;
  title: string;
  note: string;
  choices: Array<{ key: string; label: string; value: Value }>;
}

/** 从一张待办的单子开始的引导 */
export interface DocGuide<Value> {
  key: string;
  /** 入口按钮和窗口标题 */
  title: string;
  question: string;
  placeholder: string;
  empty: string;
  note?: string;
  /** 一张单有几项可办时，按钮前面的话 */
  choiceLabel?: string;
  load: (keyword: string) => Promise<GuideDoc<Value>[]>;
}

export const singleDoc = <Value>(
  doc: Pick<GuideDoc<Value>, 'key' | 'title' | 'note'>,
  value: Value
): GuideDoc<Value> => ({ ...doc, choices: [{ key: doc.key, label: '', value }] });

/** 选单窗口里一次最多列这么多张，更早的打单号找 */
export const DOC_LIMIT = 50;

export const joinNote = (parts: Array<string | null | undefined | false>) => parts.filter(Boolean).join(' · ');

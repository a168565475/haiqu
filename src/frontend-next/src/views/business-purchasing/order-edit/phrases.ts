import { inject, provide } from 'vue';
import type { InjectionKey, Ref } from 'vue';
import type { Phrase, PhraseKind } from '@/types/businessPurchasing';
import { plainText } from '../shared/emphasis';

const KEY: InjectionKey<Ref<Phrase[]>> = Symbol('order-phrases');
export const providePhrases = (phrases: Ref<Phrase[]>) => provide(KEY, phrases);
export const usePhrases = () => inject(KEY, undefined);

/** LABEL 是规格的名称，从常用的规格里归出来 */
export type PhraseSource = PhraseKind | 'LABEL';
export interface PhraseQuery {
  kind: PhraseSource;
  label?: string;
  text: string;
  /** 点进来以后打过字 */
  typed: boolean;
  /** 已经填好的，点进来也列出来 */
  always?: boolean;
  /** 已经用掉的，不再列 */
  used?: string[];
}

/** 空着时全列出来，打了字就只留对得上的；已经填好、没在改的不打扰 */
export function matchPhrases(
  phrases: Phrase[],
  { kind, label = '', text, typed, always, used }: PhraseQuery
): string[] {
  const written = plainText(text).trim();
  if (written && !typed && !always) return [];
  const texts =
    kind === 'LABEL'
      ? [...new Set(phrases.filter(row => row.kind === 'SPEC').map(row => row.label))]
      : phrases.filter(row => row.kind === kind && row.label === label).map(row => row.text);
  const left = texts.filter(item => !used?.includes(item));
  if (!written || !typed) return left;
  const wanted = written.toLowerCase();
  return left.filter(item => item !== written && item.toLowerCase().includes(wanted));
}

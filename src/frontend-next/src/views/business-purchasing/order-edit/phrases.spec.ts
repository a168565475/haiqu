import { describe, expect, it } from 'vitest';
import type { Phrase, PhraseKind } from '@/types/businessPurchasing';
import { matchPhrases } from './phrases';

const phrase = (kind: PhraseKind, text: string, label = ''): Phrase => ({
  id: text,
  kind,
  label,
  text,
  used_count: 1,
  is_default: false
});
const phrases = [
  phrase('SPEC', '600D牛津布', '布料'),
  phrase('SPEC', '特斯林', '布料'),
  phrase('SPEC', '150kg', '承重'),
  phrase('PACKING', '五层纸箱')
];

describe('常用内容什么时候列出来', () => {
  const cloth = { kind: 'SPEC', label: '布料' } as const;
  it('空着全列；打了字只留对得上的；已经填好的不打扰', () => {
    expect(matchPhrases(phrases, { ...cloth, text: '', typed: false })).toEqual(['600D牛津布', '特斯林']);
    expect(matchPhrases(phrases, { ...cloth, text: '600d', typed: true })).toEqual(['600D牛津布']);
    expect(matchPhrases(phrases, { ...cloth, text: '特斯林', typed: true })).toEqual([]);
    expect(matchPhrases(phrases, { ...cloth, text: '特斯林', typed: false })).toEqual([]);
    expect(matchPhrases(phrases, { ...cloth, text: '[[红:600D]]', typed: true })).toEqual(['600D牛津布']);
  });

  it('包装已经填好也能换；规格名称不重复列', () => {
    expect(matchPhrases(phrases, { kind: 'PACKING', text: '五层纸箱', typed: false, always: true })).toEqual([
      '五层纸箱'
    ]);
    expect(matchPhrases(phrases, { kind: 'LABEL', text: '', typed: false, used: ['布料'] })).toEqual(['承重']);
  });
});

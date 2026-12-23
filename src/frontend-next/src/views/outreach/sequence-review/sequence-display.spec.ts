import { describe, expect, it } from 'vitest';
import { issueText, markSentences } from '@/views/outreach/sequenceDisplay';

describe('markSentences', () => {
  it('marks sentences even when line breaks differ', () => {
    const pieces = markSentences('Hi Anna,\n\nWould it help\nif I sent designs? Thanks', [
      'Would it help if I sent designs?'
    ]);
    expect(pieces).toEqual([
      { text: 'Hi Anna,\n\n', mark: false },
      { text: 'Would it help\nif I sent designs?', mark: true },
      { text: ' Thanks', mark: false }
    ]);
  });

  it('treats special characters literally and leaves text alone without sentences', () => {
    expect(
      markSentences('Price (a+b)?', ['(a+b)?'])
        .filter(p => p.mark)
        .map(p => p.text)
    ).toEqual(['(a+b)?']);
    expect(markSentences('Hello', [])).toEqual([{ text: 'Hello', mark: false }]);
  });
});

describe('issueText', () => {
  it('shows old field names in Chinese and leaves other lines alone', () => {
    expect(issueText('buyer_need 在引用的证据里找不到依据，已去掉：space-saving folding designs')).toBe(
      '「对方的需求」在引用的证据里找不到依据，已去掉：space-saving folding designs'
    );
    expect(issueText('对方在卖什么或需求没有足够证据，用询问版。')).toBe('对方在卖什么或需求没有足够证据，用询问版。');
  });
});

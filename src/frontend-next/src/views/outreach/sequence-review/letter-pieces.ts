import type { SequenceGeneration, SequenceValueName } from '@/types/outreach';
import { markSentences } from '../sequenceDisplay';

export interface LetterPiece {
  text: string;
  /** 模板标的重点句 */
  mark: boolean;
  /** 填空填进去的内容 */
  filled: boolean;
}

const wordCharacter = /[\p{L}\p{N}]/u;

/** 逐字标出命中的位置；wholeWords 时不把单词中间的一段算进去（品牌 Sun 不标 Sunday） */
function hits(body: string, texts: string[], wholeWords = false): boolean[] {
  const result: boolean[] = [];
  markSentences(body, texts).forEach(({ text, mark }) => {
    const start = result.length;
    const inWord =
      wholeWords && (wordCharacter.test(body[start - 1] ?? '') || wordCharacter.test(body[start + text.length] ?? ''));
    for (let index = 0; index < text.length; index += 1) result.push(mark && !inWord);
  });
  return result;
}

/** 把英文正文切成片段，分别标出重点句和填进去的内容，两者可以重叠 */
export function letterPieces(body: string, emphasis: string[], values: string[]): LetterPiece[] {
  const marked = hits(body, emphasis);
  // 长的在前，免得短内容先占住长内容的开头
  const filled = hits(
    body,
    [...values].sort((a, b) => b.length - a.length),
    true
  );
  const pieces: LetterPiece[] = [];
  for (let index = 0; index < body.length; index += 1) {
    const last = pieces.at(-1);
    if (last && last.mark === marked[index] && last.filled === filled[index]) last.text += body[index];
    else pieces.push({ text: body[index], mark: marked[index], filled: filled[index] });
  }
  return pieces;
}

export const valueNames: SequenceValueName[] = [
  'brand',
  'product_category',
  'buyer_need',
  'custom_paragraph',
  'review_paragraph'
];
export const paragraphNames: SequenceValueName[] = ['custom_paragraph', 'review_paragraph'];

const emptyEffect: Record<SequenceValueName, string> = {
  brand: '信里用公司名',
  product_category: '',
  buyer_need: '',
  custom_paragraph: '整段去掉',
  review_paragraph: '整段去掉'
};

/** 还空着的填空，以及空着时信里会怎样；询问版本来就不提品类和需求，不算缺 */
export function missingValues({ values, variant }: Pick<SequenceGeneration, 'values' | 'variant'>) {
  return valueNames
    .filter(name => !values?.[name]?.trim())
    .filter(name => variant === 'STANDARD' || !['product_category', 'buyer_need'].includes(name))
    .map(name => ({ name, effect: emptyEffect[name] }));
}

const POSTER = '[POSTER]';

/** 超级开发信第 2 封：正文在海报前后各一段；没有海报时整封都在前面 */
export function splitAtPoster(body: string) {
  const [before, ...rest] = body.split(POSTER);
  return { before: before.trim(), after: rest.join(POSTER).trim(), hasPoster: rest.length > 0 };
}

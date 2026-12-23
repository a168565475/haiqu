import type { LetterVariantCode, TemplateIssue, TemplateLetter, TemplatePlaceholder } from '@/types/outreach';
import { languageLabel, variantLabel } from '../templateDisplay';

/** AI 能从英文翻过去的语言 */
export const TRANSLATABLE = ['de', 'fr', 'es', 'it', 'pt', 'nl', 'pl', 'ru', 'ja'];

export interface LetterPosition {
  step: number;
  language: string;
  variant: LetterVariantCode;
}

export function findLetter(letters: TemplateLetter[], { step, language, variant }: LetterPosition) {
  return letters.find(
    letter => letter.step_number === step && letter.language_code === language && letter.variant === variant
  );
}

/** 对照用的英文原文；没有同版本的就用标准版 */
export function findEnglish(letters: TemplateLetter[], position: LetterPosition) {
  const english = { ...position, language: 'en' };
  return findLetter(letters, english) ?? findLetter(letters, { ...english, variant: 'STANDARD' });
}

/** 英语排最前，其余按代码排 */
export function sortLanguages(codes: string[]) {
  const others = [...new Set(codes)].filter(code => code !== 'en').sort((a, b) => a.localeCompare(b));
  return ['en', ...others];
}

export const emphasisLines = (text: string) =>
  text
    .split('\n')
    .map(line => line.trim())
    .filter(Boolean);

export function issueWhere(issue: TemplateIssue) {
  if (!issue.step_number) return '整套';
  const variant = variantLabel[issue.variant as LetterVariantCode] || issue.variant;
  return `第 ${issue.step_number} 封 · ${languageLabel(issue.language_code)} · ${variant}`;
}

/** 用示例值替换 {{填空}}，不认识的填空原样保留 */
export function fillExamples(text: string, placeholders: TemplatePlaceholder[]) {
  const examples = Object.fromEntries(placeholders.map(item => [item.name, item.example]));
  return text.replace(/\{\{\s*([A-Za-z0-9_]+)\s*\}\}/g, (match, name: string) => examples[name] ?? match);
}

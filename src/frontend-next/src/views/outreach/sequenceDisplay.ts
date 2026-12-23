import type { SequenceStatus } from '@/types/outreach'

export interface TextPiece {
  text: string
  mark: boolean
}

function escapeRegExp(text: string) {
  return text.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')
}

/** 把正文切成普通文字和重点句两种片段（重点句之间的空白、换行可以和正文不同）。 */
export function markSentences(body: string, sentences: string[]): TextPiece[] {
  const words = sentences.map((item) => item.trim().split(/\s+/).filter(Boolean)).filter((item) => item.length)
  if (!words.length) return [{ text: body, mark: false }]
  const pattern = new RegExp(words.map((item) => item.map(escapeRegExp).join('\\s+')).join('|'), 'g')
  const pieces: TextPiece[] = []
  let last = 0
  for (const match of body.matchAll(pattern)) {
    const start = match.index ?? 0
    if (start > last) pieces.push({ text: body.slice(last, start), mark: false })
    pieces.push({ text: match[0], mark: true })
    last = start + match[0].length
  }
  if (last < body.length) pieces.push({ text: body.slice(last), mark: false })
  return pieces
}

type TagType = 'primary' | 'success' | 'info' | 'warning' | 'danger'

const statusTypes: Record<SequenceStatus, TagType> = {
  DRAFTING: 'info',
  PENDING_REVIEW: 'warning',
  ACTIVE: 'primary',
  PAUSED: 'info',
  COMPLETED: 'success',
  STOPPED: 'info',
  LEGACY_ACTIVE: 'info',
}

export function sequenceStatusType(status: SequenceStatus | string): TagType {
  return statusTypes[status as SequenceStatus] ?? 'info'
}

export const valueLabels: Record<string, string> = {
  brand: '对方品牌',
  product_category: '对方在卖的品类',
  buyer_need: '对方的需求',
  custom_paragraph: '定制段落',
  review_paragraph: '差评段落',
}

/** 以前存下来的提醒开头是英文字段名（buyer_need …），显示时换成中文。 */
export function issueText(line: string): string {
  const match = /^(brand|product_category|buyer_need|custom_paragraph|review_paragraph) /.exec(line)
  return match ? `「${valueLabels[match[1]]}」${line.slice(match[0].length)}` : line
}

export const valueLimits: Record<string, number> = {
  brand: 60,
  product_category: 80,
  buyer_need: 120,
  custom_paragraph: 600,
  review_paragraph: 400,
}

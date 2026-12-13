import type { LetterVariantCode, TemplateStatus } from '@/types/outreach'

export const templateStatusLabel: Record<TemplateStatus, string> = { DRAFT: '草稿', APPROVED: '已审定', ACTIVE: '使用中' }
export const templateStatusType: Record<TemplateStatus, 'info' | 'warning' | 'success'> = { DRAFT: 'info', APPROVED: 'warning', ACTIVE: 'success' }
export const variantLabel: Record<LetterVariantCode, string> = { STANDARD: '标准版', EXPLORATORY: '询问版' }

export const languageNames: Record<string, string> = {
  en: '英语', de: '德语', fr: '法语', es: '西班牙语', it: '意大利语', pt: '葡萄牙语', nl: '荷兰语',
  pl: '波兰语', ru: '俄语', ja: '日语', ko: '韩语', ar: '阿拉伯语', tr: '土耳其语', sv: '瑞典语',
}

export function languageLabel(code: string) {
  return languageNames[code] ? `${languageNames[code]}（${code}）` : code
}

export function formatDayOffsets(days: number[]) {
  return days.map(day => `第 ${day} 天`).join('、')
}

/** "0, 3, 8" → [0, 3, 8]；格式不对返回 null（顺序等规则由后端检查）。 */
export function parseDayOffsets(text: string): number[] | null {
  const parts = text.split(/[,，、\s]+/).filter(Boolean)
  if (!parts.length || !parts.every(part => /^\d+$/.test(part))) return null
  return parts.map(Number)
}

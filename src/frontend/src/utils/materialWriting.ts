/**
 * 物料属性的写法统一，与后端 apps/material_catalog/writing.py 同口径，两边要一起改。
 * 显示值是存下来给人看的；比较值只用来判断是不是同一个。
 */
const DIAMETER = 'ΦΦФφϕфøØ⌀⌽'

export function displayWriting(text: string, fieldKey = ''): string {
  const half = text.replace(/[\uFF01-\uFF5E]/g, char => String.fromCharCode(char.charCodeAt(0) - 0xFEE0)).replace(/\u3000/g, ' ').trim()
  // 形状里单独一个直径符号就是圆管，沿用全系统已有的叫法。
  if (fieldKey === 'shape') return half.length === 1 && `${DIAMETER}∅`.includes(half) ? '圆管' : half.replace(/\s+/g, ' ')
  return half
    .replace(new RegExp(`[${DIAMETER}]`, 'g'), '∅')
    .replace(/(?<=\d)\s*[×xX*]\s*(?=[\d∅])/g, '*')
    .replace(/∅\s+(?=\d)/g, '∅')
    .replace(/[^\S\n]+/g, ' ')
}

export function writingKey(text: string, fieldKey = ''): string {
  return displayWriting(text, fieldKey).toLowerCase()
    .replace(/(?<=\d)\s*(?:mm|毫米)(?![a-z])/g, '')
    .replace(/(?<=\d)\s*\*\s*(?=[\d∅])/g, '*')
    .replace(/(?<![\d.])(\d+)\.(\d*?)0+(?![\d.])/g, (_match, whole: string, fraction: string) => fraction ? `${whole}.${fraction}` : whole)
}

export const sameWriting = (left: string, right: string, fieldKey = '') => writingKey(left, fieldKey) === writingKey(right, fieldKey)

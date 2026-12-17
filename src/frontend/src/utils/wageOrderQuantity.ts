import type { WageSchemeLine } from '@/types/workshopReporting'
import { compactDecimal } from './compactDecimal'

export function wageOrderQuantity(line: WageSchemeLine) {
  const sources = line.source_products ?? []
  if (!sources.length) return compactDecimal(line.order_quantity)
  const totals = new Map<string, number>()
  for (const source of sources) {
    if (source.quantity == null) return '—'
    totals.set(source.unit, (totals.get(source.unit) ?? 0) + source.quantity)
  }
  return [...totals].map(([unit, qty]) => [qty.toLocaleString('zh-CN'), unit].filter(Boolean).join(' ')).join(' / ')
}

import type { OutsourcingQualityStatus } from '@/types/outsourcingQuality'
import type { UnifiedOutsourcingOrder } from '@/types/unifiedOutsourcing'

export function receiptQualitySuffix(status?: OutsourcingQualityStatus): string {
  if (status === 'PENDING') return ' · 待检'
  if (status === 'CHECKED') return ' · 已检验'
  return ''
}

export function unifiedPlanProgress(row: UnifiedOutsourcingOrder, field: 'dispatch_progress' | 'receipt_progress'): number | null {
  // 发出和入库的计量单位可能不同，进度均按服务端逐行核算结果显示。
  const value = row.is_plan ? row.plan_summary?.[field] : null
  if (value == null || String(value).trim() === '') return null
  const percent = Number(value)
  return Number.isFinite(percent) ? Math.round(Math.min(100, Math.max(0, percent)) * 10) / 10 : null
}

export function unifiedProductAttribute(row: UnifiedOutsourcingOrder, field: 'product_number' | 'item_number' | 'color_name' | 'material'): string {
  if (field === 'color_name' && row.sewing_products?.length) {
    return row.sewing_products.map(product => product.product_color_display || `第${product.line_number}行`).join('、')
  }
  if (row.product_count > 1) return '多款'
  return row.product[field] || '—'
}

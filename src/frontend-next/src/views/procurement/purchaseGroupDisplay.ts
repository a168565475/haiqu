import type { PurchaseGroup } from '@/types/purchaseGroup'

export function groupProductRows(group: PurchaseGroup) {
  const products = group.products?.length ? group.products : group.product ? [group.product] : []
  return products.map(product => ({
    name: product.product_name || '来源待核对',
    specification: product.specification || '—',
    color: [product.color_card, product.color_name, product.color_code].filter(Boolean).join(' / ') || '—',
    material: product.material || '—',
    quantity: product.order_quantity ? [product.order_quantity, product.order_unit].filter(Boolean).join(' ') : '—',
  }))
}

export function groupProductSummary(group: PurchaseGroup) {
  const products = groupProductRows(group)
  const column = (field: keyof (typeof products)[number], empty = '—') => products.map(product => product[field]).join('\n') || empty
  return {
    name: column('name', '来源待核对'), specification: column('specification'), color: column('color'),
    material: column('material'), quantity: column('quantity'),
  }
}

export function purchaseGroupBatchCount(group: PurchaseGroup): number {
  return new Set(group.batches.map(batch => batch.batch_number)).size
}

export function canFillFirstPurchaseBatch(group: PurchaseGroup, packaging = false): boolean {
  if (group.batches.length || group.combined_into_group_id || group.manual_completed_at || group.progress.status === 'UNKNOWN') return false
  return packaging || (group.progress.line_count > 0 && (group.display_status ?? group.progress.status) !== 'COMPLETED')
}

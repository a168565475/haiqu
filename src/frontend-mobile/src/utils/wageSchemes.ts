import type { CuttingDisplayPart, SavedWageLine } from '@/types/wageSchemes'

export function cuttingPartName(part: CuttingDisplayPart) {
  return part.source_label ? `${part.name}（${part.source_label}）` : part.name
}

export function cuttingPartQuantity(part: CuttingDisplayPart, spacer = '') {
  return 'quantity_text' in part ? part.quantity_text : `${part.quantity_per_group}${spacer}${part.unit}`
}

export function canEnterWageSchemes(hasPermission: (permission: string) => boolean) {
  return hasPermission('workshop_reporting.view_wagescheme')
    && hasPermission('workshop_reporting.submit_wagescheme')
    && (hasPermission('workshop_reporting.add_wagescheme') || hasPermission('workshop_reporting.change_wagescheme'))
}

export function wageOrderQuantity(line: Pick<SavedWageLine, 'source_products' | 'order_quantity'>) {
  if (!line.source_products?.length) return line.order_quantity?.toLocaleString('zh-CN') ?? '—'
  const totals = new Map<string, number>()
  for (const { quantity, unit } of line.source_products) {
    if (quantity == null) return '—'
    totals.set(unit, (totals.get(unit) ?? 0) + quantity)
  }
  return [...totals].map(([unit, quantity]) => [quantity.toLocaleString('zh-CN'), unit].filter(Boolean).join(' ')).join(' / ')
}

import type { PurchaseGroupProgressLine } from '@/types/purchaseGroup'

function decimal(value: string | null | undefined) {
  const match = /^(\d+)(?:\.(\d{1,4})0*)?$/.exec(value?.trim() || '')
  return match ? BigInt(match[1]! + (match[2] || '').padEnd(4, '0')) : null
}

export function currentUnitsPerBox(line?: PurchaseGroupProgressLine) {
  const snapshot = line?.source_snapshot
  return snapshot?.units_per_box || (snapshot?.source_quantity_field === 'units_per_box' ? snapshot.source_quantity_text : '')
}

export function packagingRequirementSuggestion(line: PurchaseGroupProgressLine | undefined, productQuantity: string | null | undefined,
  keepQuantity: string, unitsPerBox: string) {
  const keep = decimal(keepQuantity || '0')
  if (keep === null) return ''
  const remaining = decimal(line?.remaining_purchase_quantity)
  const newPack = decimal(unitsPerBox)
  const oldPack = decimal(currentUnitsPerBox(line))
  if (line && (!unitsPerBox || (newPack !== null && newPack === oldPack))) {
    if (remaining === null || keep >= remaining) return ''
    const result = remaining - keep
    return String(result / 10000n) + ('.' + String(result % 10000n).padStart(4, '0')).replace(/0+$/, '').replace(/\.$/, '')
  }
  if (!newPack || (line && remaining !== null && keep >= remaining)) return ''
  const allocated = decimal(line?.source_snapshot.packaging_product_quantity ?? productQuantity)
  if (allocated === null) return ''
  const planned = decimal(line?.planned_purchase_quantity ?? line?.purchased_quantity ?? '0')
  if (planned === null || (line && !oldPack)) return ''
  const required = decimal(line?.required_quantity)
  const total = allocated * 10000n
  const lineCapacity = required !== null && oldPack ? required * oldPack : total
  const coverage = (total < lineCapacity ? total : lineCapacity) - (planned + keep) * (oldPack || 0n)
  const capacity = newPack * 10000n
  return coverage > 0n ? String((coverage + capacity - 1n) / capacity) : ''
}

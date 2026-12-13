import type { PurchaseGroupProgressLine } from '@/types/purchaseGroup'

function decimal(value: string | null | undefined) {
  const match = /^(\d+)(?:\.(\d{1,4})0*)?$/.exec(value?.trim() || '')
  return match ? BigInt(match[1]! + (match[2] || '').padEnd(4, '0')) : null
}

function quantityText(quantity: bigint) {
  const fraction = String(quantity % 10000n).padStart(4, '0').replace(/0+$/, '')
  return String(quantity / 10000n) + (fraction ? '.' + fraction : '')
}

export function canKeepQuantity(keep: string, remaining: string | null | undefined) {
  const retained = decimal(keep)
  const available = decimal(remaining)
  return retained !== null && available !== null && retained < available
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
    return quantityText(result)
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

function sourceUnits(row: PurchaseGroupProgressLine) {
  const contributions = row.source_snapshot.source_contributions
  return contributions?.length && contributions.some(item => item.units_per_box !== undefined)
    ? contributions.map(item => item.units_per_box ?? '')
    : [currentUnitsPerBox(row)]
}

export function defaultPackagingUnits(rows: PurchaseGroupProgressLine[]) {
  const units = new Set(rows.flatMap(sourceUnits).map(value => value.replace(/(\.\d*?)0+$/, '$1').replace(/\.$/, '')))
  return units.size === 1 ? [...units][0]! : ''
}

function sumAmounts(values: string[]) {
  let total = 0n
  for (const value of values) {
    const parsed = decimal(value)
    if (parsed === null) return ''
    total += parsed
  }
  return quantityText(total)
}

export function taskPackagingSuggestion(rows: PurchaseGroupProgressLine[], products: Map<string, string | null>,
  keep: string, units: string) {
  const perProduct = (quantities: (string | null | undefined)[]) =>
    quantities.length ? sumAmounts(quantities.map(quantity => packagingRequirementSuggestion(undefined, quantity, '', units))) : ''
  if (!rows.length) return perProduct([...products.values()])
  const retained = decimal(keep || '0')
  if (retained === null) return ''
  if (!units || rows.every(row => sourceUnits(row).every(size => !!size && decimal(size) === decimal(units)))) {
    const total = sumAmounts(rows.map(row => row.remaining_purchase_quantity ?? ''))
    const remaining = decimal(total)
    if (remaining === null || retained >= remaining) return ''
    const left = remaining - retained
    return quantityText(left)
  }
  if (rows.length > 1 && retained) return ''
  return sumAmounts(rows.map(row => {
    const snapshot = row.source_snapshot
    const quantities = snapshot.packaging_product_quantities
      ?? snapshot.source_contributions?.map(item => products.get(item.product_line_id))
    if (quantities && quantities.length > 1) {
      if (retained || decimal(row.planned_purchase_quantity ?? row.purchased_quantity) !== 0n
        || snapshot.packaging_required_quantity !== undefined || sourceUnits(row).some(size => !size)) return ''
      return perProduct(quantities)
    }
    if (snapshot.packaging_origin === 'MANUAL' && !quantities?.length && !snapshot.packaging_product_quantity) return ''
    const productQuantity = quantities?.[0] ?? (row.product_line_id_snapshot ? products.get(row.product_line_id_snapshot) : null)
    return packagingRequirementSuggestion(row, productQuantity, keep, units)
  }))
}

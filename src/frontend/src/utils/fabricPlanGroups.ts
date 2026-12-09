import type { OutsourcingPriceUnit, TubeFactory, TubeProduct, TubeSourceContext, TubeSourceRow } from '@/types/tubeOutsourcing'
import { compactDecimal } from './compactDecimal'
import { outsourcingLineAmount, outsourcingPriceError, sumOutsourcingAmounts } from './outsourcingPrices'

export interface PlanEntry extends TubeSourceRow {
  quantity: string
  omittedQuantity?: string
  factoryId: string
  returnDate: string | null
  priceUnit: OutsourcingPriceUnit
  unitPrice: string
}
interface ProductGroup {
  id: string
  product?: TubeProduct
  rows: PlanEntry[]
  context: TubeSourceContext | null
  factories: TubeFactory[]
  loadError?: unknown
}
interface Member { group: ProductGroup; row: PlanEntry }
export interface ColorCount { label: string; quantity: number; fabrics: Set<string> }

function fabricUnitUse(row: TubeSourceRow, product?: TubeProduct) {
  return product && Number(product.quantity) > 0 ? Number(row.order_required) / Number(product.quantity) : null
}

function fabricColorCounts(members: Member[]): ColorCount[] {
  const counts = new Map<string, ColorCount>()
  for (const { group, row } of members) {
    const label = group.product?.product_color_display || '颜色未填'
    const item = counts.get(label) ?? { label, quantity: 0, fabrics: new Set<string>() }
    const fabric = row.component_source_materials?.map(source => [source.color, source.color_code].filter(Boolean).join(' ') || '未记录').join(' / ') || row.fabric_color
    if (fabric && fabric !== label) item.fabrics.add(fabric)
    item.quantity += Number(row.quantity || 0)
    counts.set(label, item)
  }
  return [...counts.values()]
}

function groupKey({ row, group }: Member, defaultDate: string) {
  const { product, context } = group
  if (!row.fabric_plan_part_key || !product?.product_color_display || !context?.ready || group.loadError || row.blockers.length) return
  return JSON.stringify([row.fabric_plan_part_key, product.item_number || product.product_number, product.product_name,
    product.specification_display || product.specification, product.unit, row.unit,
    fabricUnitUse(row, product), context.source_kind, context.fees_deferred,
    context.internal_sewing_factory_id, group.factories.map(factory => factory.id).sort(),
    row.factoryId, row.returnDate ?? defaultDate, row.priceUnit,
    outsourcingPriceError(row.unitPrice) ? row.unitPrice : compactDecimal(row.unitPrice)])
}

export function groupFabricPlanRows(groups: ProductGroup[], defaultDate: string) {
  const buckets = new Map<string | PlanEntry, Member[]>()
  for (const group of groups) {
    for (const row of group.rows) {
      const member = { row, group }
      const key = groupKey(member, defaultDate) ?? row
      const bucket = buckets.get(key)
      if (bucket) bucket.push(member)
      else buckets.set(key, [member])
    }
  }
  return [...buckets.values()].flatMap(members =>
    // 同一款出现两个无法区分的部位时，保留原行，避免替用户猜对应关系。
    new Set(members.map(m => m.group.id)).size === members.length ? [members] : members.map(m => [m])
  ).map(members => {
    const { row, group } = members[0]!
    const rows = members.map(member => member.row)
    const entered = rows.filter(item => Number(item.quantity) > 0)
    return { row, group, members, rows, colors: fabricColorCounts(members),
      materials: { ...row, component_source_materials: rows.flatMap(item => item.component_source_materials || []) },
      demand: rows.reduce((total, item) => total + Number(item.order_required), 0),
      quantity: entered.reduce((total, item) => total + Number(item.quantity), 0),
      amount: entered.length ? sumOutsourcingAmounts(entered.map(item =>
        outsourcingLineAmount(item.quantity, item.unitPrice, item.priceUnit, item.unit_area_sqm))) : null }
  })
}

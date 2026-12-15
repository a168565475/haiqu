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

// 车缝建单只按目标部位和来源布料、材质的对应关系选厂。原 BOM 行仍分别提交。
function sewingPart(row: PlanEntry, context: TubeSourceContext) {
  if (!context.sewing_inputs || context.screen_print_pieces) return
  const part = row.part_name.trim()
  const sources = row.component_source_materials
  if (!part || !sources?.length || sources.some(s => !s.name.trim() || !s.material.trim())) return
  const pairs = sources.map(s => JSON.stringify([s.name.trim(), s.material.trim()]))
  return [part, [...new Set(pairs)].sort()]
}

function groupKey({ row, group }: Member, defaultDate: string) {
  const { product, context } = group
  if (!product || !context?.ready || group.loadError || row.blockers.length) return
  const part = sewingPart(row, context)
  if (!part && (!row.fabric_plan_part_key || !product.product_color_display)) return
  const identity = part ?? [row.fabric_plan_part_key, product.item_number || product.product_number,
    product.product_name, product.specification_display || product.specification, product.unit, fabricUnitUse(row, product)]
  return JSON.stringify([identity, row.unit, context.source_kind, context.fees_deferred,
    context.internal_sewing_factory_id, group.factories.map(factory => factory.id).sort(),
    row.factoryId, row.returnDate ?? defaultDate, row.priceUnit,
    outsourcingPriceError(row.unitPrice) ? row.unitPrice : compactDecimal(row.unitPrice)])
}

function displaySources(rows: PlanEntry[]) {
  const first = rows[0]!.component_source_materials
  if (rows.length === 1 || !first?.length) return first
  const all = rows.flatMap(row => row.component_source_materials || [])
  return first.map(source => {
    const specs = all.filter(s => s.name.trim() === source.name.trim() && s.material.trim() === source.material.trim())
      .map(s => s.fabric_spec || '未记录')
    return { ...source, fabric_spec: [...new Set(specs)].join(' / ') }
  })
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
    const productLabel = [...new Set(members.map(m => {
      const product = m.group.product
      return [product?.product_name, product?.item_number || product?.product_number].filter(Boolean).join(' · ')
    }))].join('、')
    return { row, group, members, rows, productLabel, colors: fabricColorCounts(members),
      specification: [...new Set(rows.map(item => item.specification || '未知'))].join(' / '),
      sources: displaySources(rows),
      materials: { ...row, component_source_materials: rows.flatMap(item => item.component_source_materials || []) },
      demand: rows.reduce((total, item) => total + Number(item.order_required), 0),
      quantity: entered.reduce((total, item) => total + Number(item.quantity), 0),
      amount: entered.length ? sumOutsourcingAmounts(entered.map(item =>
        outsourcingLineAmount(item.quantity, item.unitPrice, item.priceUnit, item.unit_area_sqm))) : null }
  })
}

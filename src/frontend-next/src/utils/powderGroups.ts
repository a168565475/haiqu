import type { TubeDetailLine, TubeOrderDetail, TubeSourceRow } from '@/types/tubeOutsourcing'
import { formatOutsourcingMoney, sumOutsourcingAmounts, sumOutsourcingAreas } from './outsourcingPrices'
import { tubeMaterialColumn, tubeOrderStatusLabel } from './tubeOutsourcing'

/** 同一实物还要按加工约定分行；老单缺少冻结身份时保留原行。 */
interface TubeTerms {
  powder_stock_key?: string | null
  factory_id?: string
  expected_return_date?: string | null
  price_unit?: string
  unit_price?: string | null
  unit_area_sqm?: string | null
}

function decimal(value?: string | null) {
  return value == null || value === '' ? null : Number(value)
}

export function groupPowderLines<T>(rows: T[], terms: (row: T) => TubeTerms, source?: (row: T) => string): T[][] {
  const groups = new Map<string, T[]>()
  rows.forEach((row, index) => {
    const t = terms(row)
    const key = t.powder_stock_key ? JSON.stringify([t.powder_stock_key, t.factory_id, t.expected_return_date,
      t.price_unit, decimal(t.unit_price), t.price_unit === 'SQUARE_METER' ? decimal(t.unit_area_sqm) : null,
      source?.(row)]) : 'line-' + index
    if (!groups.has(key)) groups.set(key, [])
    groups.get(key)!.push(row)
  })
  return [...groups.values()]
}

export function distinctPowderText(values: string[]) {
  return [...new Set(values)].join('、')
}

export function sumPowderCounts(values: (string | null | undefined)[]) {
  if (values.some(value => value == null || value === '')) return undefined
  return String(values.reduce<number>((sum, value) => sum + Number(value), 0))
}

export function powderPurchaseReference(rows: { purchase_reference?: TubeSourceRow['purchase_reference'] }[]): TubeSourceRow['purchase_reference'] {
  const refs = rows.map(row => row.purchase_reference)
  const first = refs.find(ref => ref != null)
  if (!first) return undefined
  return { ...first, quantity: sumPowderCounts(refs.map(ref => ref?.unit === '支' ? ref.quantity : null)) ?? null,
    purchased_quantity: sumPowderCounts(refs.map(ref => ref?.purchase_unit === first.purchase_unit ? ref.purchased_quantity : null)) ?? null,
    conversion_note: distinctPowderText(refs.map(ref => ref?.conversion_note || '暂无采购入库参考数据')) }
}

export function powderPlanOverview(members: TubeOrderDetail[]) {
  const original = members.flatMap(member => member.lines.map(line => ({
    ...line, expected_return_date: line.expected_return_date || member.expected_return_date,
  })))
  const lines = groupPowderLines(original, line => line).map(sources => {
    const first = sources[0]!
    return { ...first, sources, part_name: distinctPowderText(sources.map(line => line.part_name)),
      material: distinctPowderText(sources.map(line => line.material)), specification: distinctPowderText(sources.map(line => line.specification)),
      quantity: sumPowderCounts(sources.map(line => line.quantity))!, bom_quantity: sumPowderCounts(sources.map(line => line.bom_quantity)),
      dispatched_quantity: sumPowderCounts(sources.map(line => line.dispatched_quantity)),
      received_quantity: sumPowderCounts(sources.map(line => line.received_quantity)),
      purchase_reference: powderPurchaseReference(sources),
      line_area_sqm: sumOutsourcingAreas(sources.map(line => line.line_area_sqm)),
      planned_amount: sumOutsourcingAmounts(sources.map(line => line.planned_amount)) }
  })
  const summaries = members.flatMap(member => member.plan_summary || [])
  const bom = summaries.reduce((sum, item) => sum + Number(item.bom_quantity), 0)
  // 服务端的入库进度已对每个部件封顶。按各款 BOM 加权，才能保留超收与欠收的口径。
  const progress = (field: 'receipt_progress' | 'dispatch_progress') => bom
    ? summaries.reduce((sum, item) => sum + Number(item[field]) * Number(item.bom_quantity), 0) / bom : 0
  const summary = summaries.length === members.length ? {
    bom_quantity: String(bom), planned_quantity: sumPowderCounts(summaries.map(item => item.planned_quantity))!,
    dispatched_quantity: sumPowderCounts(summaries.map(item => item.dispatched_quantity)) ?? null,
    received_quantity: sumPowderCounts(summaries.map(item => item.received_quantity))!,
    dispatch_progress: summaries.some(item => item.dispatch_progress == null) ? null : progress('dispatch_progress'),
    receipt_progress: progress('receipt_progress'),
  } : undefined
  return { lines, plan_summary: summary, total_area_sqm: sumOutsourcingAreas(members.map(member => member.total_area_sqm)),
    planned_amount: sumOutsourcingAmounts(members.map(member => member.planned_amount)),
    product_name: distinctPowderText(members.map(member => member.product_name)),
    statusLabel: distinctPowderText(members.map(member => tubeOrderStatusLabel(member.status, true))),
    planned_dispatch_date: distinctPowderText(members.map(member => member.planned_dispatch_date)),
    expected_return_date: distinctPowderText(members.map(member => member.expected_return_date)),
    remark: distinctPowderText(members.map(member => member.remark).filter(Boolean)) }
}

export function powderDetailAttribute(row: TubeDetailLine & { sources?: TubeDetailLine[] }, key: 'shape' | 'thickness' | 'spray_color' | 'unit_area_sqm') {
  return distinctPowderText((row.sources || [row]).map(line => key === 'unit_area_sqm'
    ? formatOutsourcingMoney(line.unit_area_sqm, '—') : tubeMaterialColumn(line, key)))
}

/** 最大余数法，包含分批和超收；相同尾数按原明细顺序。 */
export function allocateTubeQuantity(total: number, weights: number[]): number[] {
  const sum = weights.reduce((n, v) => n + v, 0)
  if (!sum) return weights.map((_, i) => i === 0 ? total : 0)
  const shares = weights.map(value => total * value / sum)
  const counts = shares.map(Math.floor)
  const remaining = total - counts.reduce((n, v) => n + v, 0)
  const order = shares.map((v, i) => ({ i, remainder: v - counts[i] })).sort((a, b) => b.remainder - a.remainder)
  order.slice(0, remaining).forEach(({ i }) => { counts[i]++ })
  return counts
}

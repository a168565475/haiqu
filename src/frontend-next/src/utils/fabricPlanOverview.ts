import type { ProcessingMaterialPair } from '@/types/processingMaterial'
import type { ColorCount } from './fabricPlanGroups'
import type { TubeDetailLine, TubeOrderDetail, SewingPlanPiece } from '@/types/tubeOutsourcing'
import { compactDecimal } from './compactDecimal'
import { sumOutsourcingAmounts } from './outsourcingPrices'

type InternalPart = NonNullable<TubeOrderDetail['internal_sewing_parts']>[number]
type Part = TubeDetailLine | InternalPart
type MemberRow<T> = { member: TubeOrderDetail; row: T }

function buckets<T>(members: TubeOrderDetail[], rows: (member: TubeOrderDetail) => T[],
  key: (row: T, member: TubeOrderDetail) => string | undefined) {
  const groups = new Map<string | T, MemberRow<T>[]>()
  for (const member of members) {
    for (const row of rows(member)) {
      const id = key(row, member) ?? row
      const bucket = groups.get(id)
      if (bucket) bucket.push({ member, row })
      else groups.set(id, [{ member, row }])
    }
  }
  return [...groups.values()]
}

function partKey(row: Part, member: TubeOrderDetail) {
  if (!row.fabric_plan_part_key) return
  return JSON.stringify([row.fabric_plan_part_key, member.unit, row.unit || member.output_unit,
    Number(member.quantity) > 0 && row.bom_quantity != null ? Number(row.bom_quantity) / Number(member.quantity) : null,
    row.factory_id || row.factory_name,
    row.expected_return_date || member.expected_return_date, compactDecimal(row.unit_price),
    'price_unit' in row ? row.price_unit : 'PIECE'])
}

function colors<T extends ProcessingMaterialPair>(items: MemberRow<T>[], quantity: (row: T) => string | number) {
  const counts = new Map<string, ColorCount>()
  for (const { member, row } of items) {
    const label = member.sewing_products?.find(p => p.id === member.id)?.product_color_display || member.color || '颜色未填'
    const item = counts.get(label) ?? { label, quantity: 0, fabrics: new Set<string>() }
    for (const fabric of row.component_source_materials || []) {
      const shade = [fabric.color, fabric.color_code].filter(Boolean).join(' ')
      if (shade && shade !== label) item.fabrics.add(shade)
    }
    item.quantity += Number(quantity(row))
    counts.set(label, item)
  }
  return [...counts.values()]
}

export function sewingDisplayInputs(member: TubeOrderDetail): SewingPlanPiece[] {
  return [...(member.inputs || []), ...(member.internal_sewing_parts || []).flatMap(part => part.pieces || [])]
}

export function fabricPlanOverview(members: TubeOrderDetail[]) {
  const parentKeys = new Map<string, string>()
  const lines = buckets(members, m => m.lines, partKey).map(items => {
    const first = items[0]!.row
    const rows = items.map(({ member, row }) => {
      parentKeys.set(member.id + ':' + row.component_identity, first.id)
      return row
    })
    const count = (field: keyof TubeDetailLine) => rows.every(row => row[field] != null)
      ? String(rows.reduce((n, row) => n + Number(row[field]), 0)) : undefined
    return { ...first, colors: colors(items, row => row.quantity),
      productLabel: [...new Set(items.map(({ member }) => member.product_name))].join('、'),
      quantity: count('quantity')!, bom_quantity: count('bom_quantity'),
      received_quantity: count('received_quantity'), dispatched_quantity: count('dispatched_quantity'),
      transferred_quantity: count('transferred_quantity'), receivable_quantity: count('receivable_quantity'),
      planned_amount: sumOutsourcingAmounts(rows.map(row => row.planned_amount)),
      received_amount: sumOutsourcingAmounts(rows.map(row => row.received_amount ?? null)),
      has_unknown_receipt_amount: rows.some(row => row.has_unknown_receipt_amount) }
  })
  const internal = buckets(members, m => m.internal_sewing_parts || [], partKey).map(items => {
    const first = items[0]!
    for (const { member, row } of items) {
      parentKeys.set(member.id + ':' + row.component_identity, 'internal:' + first.member.id + ':' + first.row.component_identity)
    }
    return { ...first.row, planned_amount: sumOutsourcingAmounts(items.map(item => item.row.planned_amount ?? null)),
      colors: colors(items, row => row.quantity),
      quantity: items.reduce((n, item) => n + Number(item.row.quantity), 0),
      bom_quantity: String(items.reduce((n, item) => n + Number(item.row.bom_quantity), 0)) }
  })
  const inputs = buckets(members, sewingDisplayInputs, (row, member) => {
    const parent = parentKeys.get(member.id + ':' + row.parent_component_identity)
    if (!parent) return
    return JSON.stringify([parent, row.part_name, row.specification, row.unit, row.pieces_per_part, row.factory_id,
      Object.entries(row.component_material_selection_snapshot?.attributes || {}).filter(([key, value]) =>
        key !== 'color' && !(['size', 'specification'].includes(key) && [row.specification, '未知', '—', ''].includes(value)))
        .sort(([a], [b]) => a.localeCompare(b)),
      row.component_source_materials?.map(s => [s.name, s.material, s.fabric_spec, s.width, s.unit])])
  }).map(items => ({
    ...items[0]!.row, target_quantity: String(items.reduce((n, v) => n + Number(v.row.target_quantity), 0)),
    dispatched_quantity: items[0]!.row.dispatched_quantity === null ? null
      : String(items.reduce((n, v) => n + Number(v.row.dispatched_quantity), 0)),
    colors: colors(items, row => row.target_quantity),
  }))
  return { lines, internal, inputs }
}

import type { MaterialRequirement } from '@/types/materialIssue'
import type { ColorCount } from './fabricPlanGroups'
import { compactDecimal } from './compactDecimal'
import { decimalText, decimalUnits } from './outsourcingQuantities'

export type SewingPieceChoice = MaterialRequirement & {
  members?: MaterialRequirement[]
  colors?: ColorCount[]
}

function product(row: MaterialRequirement) {
  return row.product_color_option ?? (row.product_color_options?.length === 1 ? row.product_color_options[0] : undefined)
}

function pieceKey(row: MaterialRequirement) {
  const snapshot = row.conversion_snapshot?.public_identity?.identity_snapshot
  const material = row.bom_attributes?.find(field => field.key === 'material')?.value || row.material
  const spec = (row.bom_attributes?.find(field => field.key === 'specification')?.value || row.specification).trim()
  return JSON.stringify([
    row.material_name.trim(), row.parent_part_name?.trim(), material?.trim(), spec === '未知' ? '' : spec,
    row.section_code, row.component_kind, snapshot?.semi_kind, snapshot?.completed_craft?.code,
    row.completed_craft, row.processing_status, row.quality, row.stock_mode, row.unit,
  ])
}

function pool(row: MaterialRequirement) {
  return row.conversion_snapshot?.public_identity?.identity_key || row.stock_item_id || row.requirement_id
}

function total(rows: MaterialRequirement[], field: 'available_stock' | 'max_issue_quantity' | 'direct_available_quantity') {
  // 公共库存可被多个产品同时引用，裁剪直交则按各自的裁片来源累计。
  const amounts = new Map<string, bigint>()
  for (const row of rows) {
    const key = field === 'direct_available_quantity' ? row.requirement_id : pool(row)
    const amount = decimalUnits(row[field]) ?? 0n
    if (amount > (amounts.get(key) ?? 0n)) amounts.set(key, amount)
  }
  return compactDecimal(decimalText([...amounts.values()].reduce((sum, amount) => sum + amount, 0n)))
}

function colorInfo(row: MaterialRequirement): ColorCount {
  const label = product(row)!.label
  const actual = row.color.trim()
  return {
    label: !actual || actual === label || actual.startsWith(label + '款 · ') ? actual || label : label + '款 · ' + actual,
    quantity: Number(row.available_stock),
    fabrics: new Set<string>(),
  }
}

// 只合并候选展示。确认选择时仍用 members 中每条需求的原始 ID、库存和单耗。
export function sewingPieceChoices(rows: MaterialRequirement[]): SewingPieceChoice[] {
  const groups = new Map<string, MaterialRequirement[]>()
  for (const row of rows) {
    if (!product(row)?.id || row.line_type !== 'SEMI' || row.component_kind === 'SEWN_PART') continue
    const key = pieceKey(row)
    const group = groups.get(key)
    if (group) group.push(row)
    else groups.set(key, [row])
  }
  const choices = new Map<MaterialRequirement, SewingPieceChoice>()
  const hidden = new Set<MaterialRequirement>()
  for (const members of groups.values()) {
    // 同款色出现多条同名同规格来源时不能凭顺序配对。
    if (members.length < 2 || new Set(members.map(row => product(row)!.id)).size !== members.length) continue
    const first = members[0]!
    choices.set(first, {
      ...first, members, colors: members.map(colorInfo),
      available_stock: total(members, 'available_stock'),
      max_issue_quantity: total(members, 'max_issue_quantity'),
      direct_available_quantity: members.some(row => row.direct_available_quantity !== undefined)
        ? total(members, 'direct_available_quantity') : undefined,
    })
    for (const member of members.slice(1)) hidden.add(member)
  }
  return rows.filter(row => !hidden.has(row)).map(row => choices.get(row) ?? row)
}

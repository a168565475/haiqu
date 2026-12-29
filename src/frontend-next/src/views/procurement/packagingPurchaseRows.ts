import type { PurchaseGroupProgressLine } from '@/types/purchaseGroup'
import { compactDecimal } from '@/utils/compactDecimal'

export interface PackagingLine {
  purchase_group_line_id: string
  group_id: string
  task_id: string
  task_number: string
  source: PurchaseGroupProgressLine
  material_name: string
  supplier_id: string | null
  delivery_date: string
  actual_purchase_quantity: string
  unit_price: string
  /** 按整单计价：whole_total 是这一行合起来的总价，几张任务单填的是同一个数 */
  whole_order?: boolean
  whole_total?: string
}

function units(value: string | null | undefined) {
  if (!value || !/^\d+(\.\d{1,4})?$/.test(value)) return null
  const [whole, fraction = ''] = value.split('.')
  return BigInt(whole! + fraction.padEnd(4, '0'))
}

function quantityText(value: bigint) {
  return compactDecimal(`${value / 10000n}.${String(value % 10000n).padStart(4, '0')}`)
}

export function sumQuantities(values: (string | null | undefined)[]) {
  let total = 0n
  for (const value of values) {
    const scaled = units(value)
    if (scaled === null) return null
    total += scaled
  }
  return quantityText(total)
}

export function allocateTaskQuantity(members: PackagingLine[], value: string) {
  if (members.length === 1) {
    members[0]!.actual_purchase_quantity = value
    return ''
  }
  let rest = units(value || '0')
  if (rest === null) return '数量最多保留四位小数。'
  const amounts: string[] = []
  for (const member of members) {
    const available = units(member.source.remaining_purchase_quantity)
    if (available === null) return '请核对此任务的剩余数量。'
    const selected = rest < available ? rest : available
    amounts.push(quantityText(selected))
    rest -= selected
  }
  if (rest) return '本批数量超过此任务的剩余量。'
  members.forEach((member, index) => { member.actual_purchase_quantity = amounts[index]! })
  return ''
}

export function combinedSource(members: PackagingLine[]): PurchaseGroupProgressLine {
  const first = members[0]!.source
  const names = members.flatMap(({ source }) => {
    const snapshot = source.source_snapshot
    return snapshot.source_contributions?.length
      ? snapshot.source_contributions.map(part => part.product_name)
      : [snapshot.product_name_snapshot]
  })
  const productName = [...new Set(names.filter(Boolean))].join('、') || '整单共用'
  const snapshot = { ...first.source_snapshot, product_name_snapshot: productName }
  if (members.length === 1) return { ...first, source_snapshot: snapshot }
  const sum = (key: 'remaining_purchase_quantity' | 'required_quantity' | 'purchased_quantity' | 'planned_purchase_quantity') =>
    sumQuantities(members.map(row => row.source[key]))
  return { ...first, remaining_purchase_quantity: sum('remaining_purchase_quantity'),
    required_quantity: sum('required_quantity'), purchased_quantity: sum('purchased_quantity'),
    planned_purchase_quantity: sum('planned_purchase_quantity'),
    source_snapshot: { ...snapshot,
      source_contributions: members.flatMap(row => row.source.source_snapshot.source_contributions || []),
    },
  }
}

export function groupPackagingRows(lines: PackagingLine[], blockedGroups: Set<string>) {
  const grouped = new Map<string, PackagingLine[]>()
  for (const line of lines) {
    const key = line.source.packaging_material_key && !blockedGroups.has(line.group_id)
      ? 'material:' + line.source.packaging_material_key : 'line:' + line.purchase_group_line_id
    const members = grouped.get(key)
    if (members) members.push(line)
    else grouped.set(key, [line])
  }
  return [...grouped.values()].map(members => {
    const byTask = new Map<string, PackagingLine[]>()
    for (const member of members) {
      const list = byTask.get(member.task_id)
      if (list) list.push(member)
      else byTask.set(member.task_id, [member])
    }
    const tasks = [...byTask.values()].map(rows => ({ id: rows[0]!.task_id, number: rows[0]!.task_number, members: rows }))
    return { ...members[0]!, members, tasks, source: combinedSource(members), task_number: tasks.map(task => task.number).join('、') }
  })
}

import type { ScheduleItem } from '@/types/productionScheduling'

export function compactValues(values: (string | null | undefined)[]) {
  const unique = [...new Set(values.map(value => value || '—'))]
  return unique.length > 1 ? `${unique[0]} +${unique.length - 1}` : unique[0]
}

export function workshopPlanTasks(items: ScheduleItem[]) {
  const groups = new Map<string, ScheduleItem[]>()
  for (const item of items) {
    const members = groups.get(item.production_task_id)
    if (members) members.push(item)
    else groups.set(item.production_task_id, [item])
  }
  return Array.from(groups, ([id, members]) => {
    const quantities = new Map<string, number>()
    for (const item of members) {
      quantities.set(item.unit_name, (quantities.get(item.unit_name) ?? 0) + item.planned_quantity)
    }
    const dates = [...new Set(members.map(item => item.plan_date))].sort()
    const colorMaterials = members.map(({ product, planned_quantity, unit_name }) => ({
      color: product.color_name || '—',
      material: product.material || '—',
      quantity: `${planned_quantity.toLocaleString('zh-CN')} ${unit_name}`,
    }))
    return {
      id, taskNumber: members[0]!.task_number, members,
      schedules: compactValues(members.map(item => item.schedule_number)),
      products: compactValues(members.map(item => item.product.product_name || '未命名产品')),
      specifications: compactValues(members.map(item => item.product.specification_display ?? item.product.specification)),
      colorMaterials,
      colorMaterialLabel: `${colorMaterials[0]!.color} / ${colorMaterials[0]!.material}`,
      quantity: Array.from(quantities, ([unit, count]) => `${count.toLocaleString('zh-CN')} ${unit}`).join(' / '),
      crafts: [...new Set(members.flatMap(item => item.craft_names))].join('、'),
      date: dates.length > 1 ? `${dates[0]} ～ ${dates[dates.length - 1]}` : dates[0],
    }
  })
}

export type WorkshopPlanTask = ReturnType<typeof workshopPlanTasks>[number]

export interface WorkshopPlanAction {
  label: string
  reason?: string
  testId?: string
  memberLabel?: (row: ScheduleItem) => string
  members?: ScheduleItem[]
  run: (member: ScheduleItem) => void
}

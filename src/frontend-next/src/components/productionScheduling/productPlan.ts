import type { ScheduleCraftOption, ScheduleProduct, ScheduleTaskPlanDates, ScheduleWriteItem } from '@/types/productionScheduling'

export type PlanCraftOption = Pick<ScheduleCraftOption, 'id' | 'name' | 'craft_type'> & { disabled?: boolean }

export const milestoneFields = [
  { key: 'material_inbound_date', label: '材料入库时间' },
  { key: 'metal_return_date', label: '金工回货时间' },
  { key: 'sewing_return_date', label: '车缝回货时间' },
  { key: 'finished_inbound_date', label: '成品入库时间' },
] as const

export const craftFields = [
  { key: 'internal_craft_ids', type: 'INTERNAL', label: '厂内工艺' },
  { key: 'external_craft_ids', type: 'EXTERNAL', label: '厂外工艺' },
] as const

export type ProductPlan = Pick<ScheduleWriteItem, typeof milestoneFields[number]['key']> & {
  internal_craft_ids: string[]
  external_craft_ids: string[]
}

export type BatchPlanFields = Partial<ProductPlan & ScheduleTaskPlanDates>

export function productPlan(saved?: ScheduleProduct): ProductPlan {
  return {
    material_inbound_date: saved?.material_inbound_date ?? '',
    metal_return_date: saved?.metal_return_date ?? '',
    sewing_return_date: saved?.sewing_return_date ?? '',
    finished_inbound_date: saved?.finished_inbound_date ?? '',
    internal_craft_ids: saved?.crafts.filter(craft => craft.craft_type === 'INTERNAL').map(craft => craft.id) ?? [],
    external_craft_ids: saved?.crafts.filter(craft => craft.craft_type === 'EXTERNAL').map(craft => craft.id) ?? [],
  }
}

// 旧单省略有差异的字段，保存时这些字段继续取各产品自己的值。
export function commonProductPlan(plans: ProductPlan[]): Partial<ProductPlan> {
  const first = plans[0]
  if (!first) return productPlan()
  const common: Partial<ProductPlan> = {}
  for (const { key } of milestoneFields) {
    if (plans.every(plan => plan[key] === first[key])) common[key] = first[key]
  }
  for (const { key } of craftFields) {
    const ids = new Set(first[key])
    if (plans.every(plan => plan[key].length === ids.size && plan[key].every(id => ids.has(id)))) {
      common[key] = [...first[key]]
    }
  }
  return common
}

export function planValidationMessage(plan: ProductPlan) {
  if (milestoneFields.some(({ key }) => !plan[key])) return '请填齐四个入库、回货日期。'
  if (!plan.internal_craft_ids.length && !plan.external_craft_ids.length) return '请至少选择一项厂内或厂外工艺。'
  return ''
}

export function scheduleWriteItem(line: Pick<ScheduleWriteItem, 'product_line_id' | 'planned_quantity'>, plan: ProductPlan): ScheduleWriteItem {
  const { internal_craft_ids, external_craft_ids, ...dates } = plan
  return { product_line_id: line.product_line_id, planned_quantity: line.planned_quantity,
    ...dates, craft_ids: [...internal_craft_ids, ...external_craft_ids] }
}

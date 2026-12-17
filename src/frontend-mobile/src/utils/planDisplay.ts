import type { MobilePlan } from '@/types/mobilePlan'

export function semiReceiptTitle(category: unknown) {
  if (category === 'CUTTING') return '裁片入库'
  if (category === 'SEWING') return '车缝入库'
  return '半成品入库'
}

export function semiReceiptQuery(plan: MobilePlan, taskMetal = false) {
  const source = plan.plan_category === 'METAL' && !taskMetal
    ? { schedule_product_id: plan.schedule_product_id } : { production_task_id: plan.production_task_id }
  return { ...source, plan_category: plan.plan_category }
}

export function displayProductColor(value: string | undefined): string {
  const color = value?.trim() ?? ''
  // 早期任务的潘通号和中文色名共用一个字段；手填的其他颜色保留原文。
  const embedded = /^(?:潘通(?:色号|色卡)?|PANTONE)\s*[:：]?\s*(\d+(?:-\d+)?(?:\s*(?:TCX|TPX|TPG|C|U))?)\s*(\p{Script=Han}.*)$/iu.exec(color)
  return embedded ? `${embedded[2]}（${embedded[1].replace(/\s/g, '').toUpperCase()}）` : color
}

export function displayQuantity(value: string | number | null | undefined): string {
  if (value === null || value === undefined || value === '') return '—'
  return String(value).replace(/(\.\d*?[1-9])0+$/, '$1').replace(/\.0+$/, '')
}
export function planQuery(plan: MobilePlan): Record<string, string> {
  return {
    schedule_product_id: plan.schedule_product_id,
    production_task_id: plan.production_task_id,
    product_line_id: plan.product_line_id,
    plan_category: plan.plan_category,
    workshop_id: plan.workshop.id,
  }
}
export function usesTaskMaterials(category: string) {
  return ['CUTTING', 'SEWING', 'ASSEMBLY'].includes(category)
}
export function taskIssueQuery(plan: MobilePlan) {
  return {
    production_task_id: plan.production_task_id, workshop_id: plan.workshop.id, plan_category: plan.plan_category,
    issue_scope: `TASK_${plan.plan_category}`,
  }
}
export function progressLabel(plan: MobilePlan): string {
  if (!plan.progress) return '进度不可查看'
  if (plan.progress.percentage !== null) return `${displayQuantity(plan.progress.percentage)}%`
  return plan.progress.status === 'NOT_CONFIGURED' ? '待配置工序' : '暂无进度'
}

export function productQuantities(items: { unit?: string; quantity?: string | number }[]) {
  const units = new Map<string, number>()
  for (const { unit, quantity } of items) {
    if (!unit || quantity == null) return []
    units.set(unit, (units.get(unit) ?? 0) + Number(quantity))
  }
  return Array.from(units, ([unit, count]) => ({
    unit, quantity: items.length === 1 ? displayQuantity(items[0]!.quantity) : count.toLocaleString('zh-CN'),
  }))
}

export function mobilePlanSummary(members: MobilePlan[]) {
  // 同一排产产品可出现在多个车间，套数按排产产品只加一次。
  const products = new Map(members.map(plan => [plan.schedule_product_id, plan.product]))
  const items = [...products.values()]
  const distinct = (values: string[]) => [...new Set(values)].filter(Boolean)
  const colors = distinct(items.map(item => item.color || (items.length > 1 ? '未填颜色' : '')))
  const dates = distinct(members.map(plan => plan.plan_date || '未安排')).sort()
  const progress = distinct(members.map(progressLabel))
  return {
    name: distinct(items.map(item => item.name)).join('、'),
    caption: distinct(items.map(item => item.number)).join('、') || (items.length > 1 ? `${items.length} 个款色` : ''),
    specification: distinct(items.map(item => item.specification)).join('、'),
    color: colors.length > 1 ? `${colors[0]} +${colors.length - 1}` : colors[0],
    image: items.find(item => item.image_url)?.image_url ?? null,
    quantities: productQuantities(items),
    date: dates.length > 1 ? `${dates[0]} ～ ${dates[dates.length - 1]}` : dates[0],
    workshops: distinct(members.map(plan => plan.workshop.name)).join('、'),
    categories: distinct(members.map(plan => plan.plan_category_label)).join('、'),
    progress: progress.length === 1 ? progress[0] : '分款查看',
    percentage: progress.length === 1 ? members[0]!.progress?.percentage ?? null : null,
  }
}

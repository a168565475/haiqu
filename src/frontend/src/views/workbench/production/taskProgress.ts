import type { ProductionDashboardTask } from '@/types/productionDashboard'

const columns = [
  ['metal', '金工'], ['cutting', '裁剪'], ['sewing', '车缝'], ['assembly_report', '装配报工'], ['assembly', '成品入库'],
] as const

export function taskStages(task: ProductionDashboardTask) {
  return columns.flatMap(([key, label]) => {
    const stage = task.stages[key]
    return stage ? [{ ...stage, key, title: label, receipt: key === 'assembly' }] : []
  })
}

export function taskName(task: ProductionDashboardTask) {
  return [...new Set(task.products.map(product => product.name))].join('、') || task.task_number
}

export function taskProducts(task: ProductionDashboardTask) {
  return task.products.map(product => ({
    ...product, color: product.color || '', material: product.material || '', specification: product.specification || '',
  }))
}

export function taskQuantities(task: ProductionDashboardTask) {
  const quantities = new Map<string, number>()
  for (const product of task.products) {
    quantities.set(product.unit, (quantities.get(product.unit) ?? 0) + Number(product.quantity))
  }
  return [...quantities.entries()]
}

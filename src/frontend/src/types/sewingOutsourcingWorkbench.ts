import type { OutsourcingQuantitySummary } from './unifiedOutsourcing'

export type SewingTodo = 'send' | 'working' | 'soon' | 'today' | 'overdue'
export type SewingFollow = 'late_send' | 'today_send' | 'partial'
export type SewingQueue = SewingTodo | SewingFollow | 'upcoming'
export type SewingPeriod = 'month' | 'quarter' | 'year'

export interface SewingUrgentRow {
  id: string
  order_number: string
  task_number: string
  product_name: string
  action: 'send' | 'return'
  date: string
  factories: string[]
}

export interface SewingUnorderedTask {
  task_id: string
  task_number: string
  products: string
  product_count: number
  /** 新建外协单时带入的第一款 */
  schedule_product_id: string
  /** 计划车缝回货日，取各款最早 */
  sewing_return_date: string
  delivery_date: string | null
}

export interface SewingWorkbenchOverview {
  as_of: string
  /** 排产要外发车缝、还没开外协单的任务；late 张已过计划车缝回货日 */
  unordered?: { late: number; tasks: SewingUnorderedTask[] }
  /** 已到或已过日期的发料、回货，日期早的在前 */
  urgent?: SewingUrgentRow[]
  counts: Record<SewingTodo | SewingFollow, number>
  upcoming: { date: string; count: number }[]
}

export interface SewingWorkbenchActivity {
  start_date: string
  end_date: string
  dispatch_orders: number
  dispatch_factories: number
  receipt_orders: number
  receipt_factories: number
  receipt_events: number
  quantities: OutsourcingQuantitySummary[]
  factories: { id: string; name: string; order_count: number; quantities: OutsourcingQuantitySummary[] }[]
}

export interface SewingQuantityLine {
  expected_return_date?: string
  name: string
  factory_name: string
  unit: string
  target: string
  actual: string
  remaining: string
}

export interface SewingWorkbenchOrder {
  id: string
  is_plan: boolean
  order_number: string
  task_number: string
  product_name: string
  planned_dispatch_date: string
  expected_return_date: string
  last_dispatch_date: string | null
  last_receipt_date: string | null
  factories: string[]
  materials: SewingQuantityLine[]
  parts: SewingQuantityLine[]
}

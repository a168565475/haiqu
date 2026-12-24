export type MerchandiserTodo = 'need' | 'soon' | 'late' | 'owing' | 'past'
export type MerchandiserFollow = 'unsent' | 'returns' | 'ordinary'
export type MerchandiserCategory = MerchandiserTodo | MerchandiserFollow | 'day' | 'period_tasks' | 'period_purchases' | 'supplier'
export type MerchandiserPeriod = 'month' | 'quarter' | 'year'

export interface MerchandiserFirstTask {
  task_id: string
  task_number: string
  products: string
  status: string
  delivery_date: string
  days_to_due: number
  /** 还没下单的包材项数；交期清单不带 */
  count: number | null
}

export interface MerchandiserOverview {
  as_of: string
  /** ALL：管理员自己没有跟单任务，看的是全部任务 */
  scope?: 'OWN' | 'ALL'
  /** 已过交期、最先该跟的任务 */
  past_tasks?: MerchandiserFirstTask[]
  /** 包材还没买齐、交期最早的任务 */
  need_tasks?: MerchandiserFirstTask[]
  counts: Record<MerchandiserTodo | MerchandiserFollow, number | null>
  upcoming: { date: string; count: number }[]
}

export interface MerchandiserAmount {
  currency: string
  amount: string
}

export interface MerchandiserSupplier {
  id: string
  name: string
  order_count: number
  unpriced_count: number
  amounts: MerchandiserAmount[]
}

export interface MerchandiserActivity {
  start_date: string
  end_date: string
  as_of: string
  task_count: number
  purchase_order_count: number | null
  supplier_count: number | null
  amounts: MerchandiserAmount[]
  suppliers: MerchandiserSupplier[]
  unpriced_count: number
  undated_count: number
  unknown_supplier_count: number
}

export interface MerchandiserItemsQuery {
  category: MerchandiserCategory
  date?: string
  period?: MerchandiserPeriod
  supplier_id?: string
}

export interface MerchandiserSelection extends MerchandiserItemsQuery {
  title: string
  unit: string
}

export interface MerchandiserItems {
  data: {
    columns: { key: string; label: string }[]
    rows: { task_id: string; task_number: string; cells: Record<string, string> }[]
  }
  meta: { total: number; page: number; page_size: number; total_pages: number }
}

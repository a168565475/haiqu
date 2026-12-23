export const outsourcePayableStatuses = {
  WAITING_PRICE: '待核价',
  WAITING_FINANCE_CONFIRM: '待财务确认',
  WAITING_PAYMENT: '待付款',
  PARTIALLY_PAID: '部分已付',
  PAID: '已结清',
  VOID: '已作废',
} as const

export const outsourcePayableSources = { QUALITY: '回仓质检', DIRECT: '丝印直送' } as const

export type OutsourcePayableStatus = keyof typeof outsourcePayableStatuses
export type OutsourcePayableSource = keyof typeof outsourcePayableSources

export interface OutsourcePayableQuery {
  q?: string
  month?: string
  source_kind?: OutsourcePayableSource
  status: OutsourcePayableStatus
  page: number
  page_size: number
}

export interface OutsourcePayable {
  id: string
  number: string
  source_kind: OutsourcePayableSource
  source_id: string
  source_line_id: string
  source_number: string
  order_id: string
  order_number: string
  production_task_id: string | null
  production_task_number: string
  factory_id: string | null
  factory_name: string
  product_name: string
  part_name: string
  craft_name: string
  unit: string
  quantity: string
  business_date: string
  business_month: string
  price_unit: 'PIECE' | 'SQUARE_METER'
  unit_area_sqm: string | null
  reference_unit_price: string | null
  unit_price: string | null
  amount: string | null
  paid_amount?: string
  remaining_amount?: string | null
  payment_status?: OutsourcePayableStatus
  coverage_reference: string
  coverage_quantity: string | null
  coverage_amount: string | null
  paper_coverage_difference: string | null
  manual_coverage_difference: string | null
  manual_coverage_quantity: string
  manual_coverage_amount: string
  status: OutsourcePayableStatus
  adjustment_of_id: string | null
  prior_quantity: string
  prior_amount: string
  payment_term_months: number | null
  due_month: string | null
  confirmed_by_name: string
  confirmed_at: string | null
  etag: string
  source_snapshot: {
    source_order_kind: 'PLAN' | 'DIRECT'
    actor_name: string
    craft_id: string | null
    billing_factory_id: string
    billing_unit_area_sqm: string | null
    checked_at?: string | null
    checked_by_name?: string
    received_quantity?: string
    accepted_quantity?: string
    defective_quantity?: string
    receiver_factory_name?: string
    dispatched_quantity?: string
    sewing_order_number?: string
  }
}

export interface OutsourcePayablePricing {
  unit_price: string
  unit_area_sqm?: string
  factory_id?: string
  coverage_reference?: string
  coverage_quantity?: string | null
  coverage_amount?: string | null
  manual_reviews?: ManualPayableReview[]
  confirm?: boolean
}

export interface PayableFactoryOption { id: string; name: string }

export interface ManualPayableReview {
  id: string
  manual_etag: string
  decision: 'COVER' | 'INDEPENDENT'
  quantity?: string
  amount?: string
}

export interface ManualPayableCandidate {
  id: string
  etag: string
  number: string
  line_number: number
  item_name: string
  unit: string
  quantity: string
  amount: string | null
  status: string
  decision: '' | ManualPayableReview['decision']
  covered_quantity: string | null
  covered_amount: string | null
  editable: boolean
}

export interface OutsourcePayableDetail extends OutsourcePayable {
  offset_amount: string | null
  remaining_amount: string | null
  manual_candidates: ManualPayableCandidate[]
}

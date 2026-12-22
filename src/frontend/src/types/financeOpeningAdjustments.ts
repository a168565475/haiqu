export type OpeningPayableDirection = 'PAYABLE' | 'PREPAYMENT'
export type AdjustmentReasonKind = 'DEDUCTION' | 'ROUNDING' | 'PRICE_DIFF' | 'OTHER'

export const adjustmentReasonLabels: Record<AdjustmentReasonKind, string> = {
  DEDUCTION: '质量/损耗扣款',
  ROUNDING: '抹零/让利',
  PRICE_DIFF: '补差',
  OTHER: '其他调账',
}

export interface OpeningPayable {
  id: string
  number: string
  party_type: 'SUPPLIER' | 'FACTORY'
  supplier_id: string | null
  factory_id: string | null
  party_name: string
  direction: OpeningPayableDirection
  direction_display: string
  cut_off_date: string
  amount: string
  paid_amount: string
  remaining_amount: string
  payment_status: string
  source_code: string
  note: string
  status: 'ACTIVE' | 'VOID'
  status_display: string
  recorded_by_name: string
  created_at: string
  voided_at: string | null
  void_reason: string
  etag: string
}

export interface PayableAdjustment {
  id: string
  number: string
  party_type: 'SUPPLIER' | 'FACTORY'
  supplier_id: string | null
  factory_id: string | null
  party_name: string
  business_date: string
  amount: string
  reason_kind: AdjustmentReasonKind
  reason_kind_display: string
  reason: string
  status: 'ACTIVE' | 'VOID'
  status_display: string
  recorded_by_name: string
  created_at: string
  voided_at: string | null
  void_reason: string
  etag: string
}

export interface CreatePayableAdjustmentInput {
  supplier_id?: string | null
  factory_id?: string | null
  business_date: string
  amount: string
  reason_kind: AdjustmentReasonKind
  reason: string
}

export interface PaginatedFinanceList<T> {
  data: T[]
  meta: { total: number; page: number; page_size: number }
}

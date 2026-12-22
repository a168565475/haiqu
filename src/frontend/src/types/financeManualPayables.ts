export interface ManualPayableInputLine {
  line_number: number
  task_number: string
  item_name: string
  specification: string
  quantity: string
  unit: string
  unit_price: string | null
  amount: string | null
}

export interface ManualPayableInput {
  request_key: string
  supplier_id: string | null
  factory_id: string | null
  business_date: string
  document_number: string
  note: string
  confirm?: boolean
  lines: ManualPayableInputLine[]
}

export interface ManualPayable {
  id: string
  number: string
  supplier_id: string | null
  factory_id: string | null
  party_name: string
  business_date: string
  document_number: string
  note: string
  status: 'DRAFT' | 'CONFIRMED'
  payment_status?: 'DRAFT' | 'WAITING_PAYMENT' | 'PARTIALLY_PAID' | 'PAID'
  amount: string | null
  paid_amount?: string
  remaining_amount?: string
  due_month: string | null
  payment_term_months: number | null
  recorded_by_name: string
  confirmed_by_name: string
  lines: Array<ManualPayableInputLine & {id: string}>
}

export interface ManualPartyOption { id: string; name: string; number: string }
export interface ManualPayableOptions { suppliers: ManualPartyOption[]; factories: ManualPartyOption[] }
export interface ManualPricingLine { id: string; unit_price: string | null; amount: string | null }
export interface ManualPayableList {
  data: ManualPayable[]
  meta: { total: number; page_size: number }
}

export interface PayableReconciliationRow {
  manual_id: string
  manual_number: string
  manual_line_id: string
  manual_date: string
  manual_etag: string
  manual_task_number: string
  manual_document_number: string
  manual_item: string
  manual_status: string
  manual_specification: string
  manual_quantity: string
  manual_unit: string
  manual_amount: string | null
  warehouse_id: string
  warehouse_etag: string
  warehouse_number: string
  warehouse_line_id: string
  warehouse_date: string
  warehouse_task_number: string
  warehouse_inbound_number: string
  warehouse_item: string
  warehouse_status: string
  warehouse_specification: string
  warehouse_quantity: string | null
  warehouse_unit: string
  warehouse_amount: string | null
  decision: '' | 'COVER' | 'INDEPENDENT'
  reason: string
  needs_review: boolean
  quantity: string | null
  amount: string | null
}

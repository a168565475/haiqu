import type { PageMeta } from './referenceData'

export type FinancePartyFilter = { supplier_id: string } | { factory_id: string }
export type PayableKind = 'PURCHASE' | 'OUTSOURCE' | 'MANUAL' | 'OPENING'

export interface FinanceParty {
  party_type: 'SUPPLIER' | 'FACTORY'
  supplier_id: string | null
  factory_id: string | null
}

export interface SupplierLedgerOption {
  can_settle?: boolean
  party_type?: 'SUPPLIER' | 'FACTORY'
  id: string
  supplier_name: string
  supplier_number: string
}

export interface SupplierLedgerQuery {
  month: string
  party_type?: 'SUPPLIER' | 'FACTORY'
  with_balance?: boolean
  supplier_id?: string
  factory_id?: string
  page: number
  page_size: number
}

export interface SupplierLedgerSummary extends FinanceParty {
  supplier_name: string
  supplier_number: string
  opening_amount: string
  current_amount: string
  paid_amount: string
  offset_amount: string
  closing_amount: string
  unused_prepayment: string
  invoiced_amount?: string
  pending_invoice_amount?: string
  pending_count: number
}

export interface SupplierLedgerEntry {
  id: string
  entry_kind: 'PAYABLE' | 'PAYMENT' | 'OFFSET' | 'MANUAL' | 'COVERAGE' | 'OUTSOURCE' | 'OPENING' | 'ADJUSTMENT'
  type_display: string
  business_date: string
  document_id: string | null
  payable_id: string | null
  outsource_payable_id: string | null
  order_number: string
  manual_id: string | null
  source_number: string
  number: string
  status: string
  status_display: string
  amount: string | null
  paid_amount: string | null
  offset_amount: string | null
  inbound_date: string | null
  confirmed_date: string | null
  confirmed_by: string
  purchase_order_id: string | null
  purchase_order_number: string
  inbound_id: string | null
  inbound_number: string
  production_task_id: string | null
  production_task_number: string
  material: string
  specification: string
  quantity: string | null
  unit: string
  unit_price: string | null
}

export interface SupplierLedgerSummaryPage {
  data: SupplierLedgerSummary[]
  meta: PageMeta
}

export interface SupplierLedgerEntryPage {
  data: SupplierLedgerEntry[]
  meta: PageMeta & { supplier_name: string }
}

export type SupplierPaymentNature = 'GOODS' | 'PREPAYMENT'
export type SupplierSettlementKind = 'payments' | 'offsets'

interface SupplierSettlementDocument {
  id: string
  number: string
  business_date: string
  status: 'ACTIVE' | 'VOID'
  status_display: string
  supplier_name: string
  recorded_by_name: string
  voided_by_name: string | null
  voided_at: string | null
  void_reason: string
  replaces_id: string | null
  replaces_number: string | null
  replacement_id: string | null
  replacement_number: string | null
}

export interface SupplierPayment extends SupplierSettlementDocument, FinanceParty {
  account_id: string
  account_name: string
  nature: SupplierPaymentNature
  nature_display: string
  payee: string
  amount: string
  available_amount: string
  voucher: string
}

export interface SupplierOffset extends SupplierSettlementDocument {
  payment_id: string
  payment_number: string
  allocations: Array<{ payable_id: string; payable_number: string; payable_kind: PayableKind; amount: string }>
}

export type SupplierSettlementDraft =
  | { kind: 'payments'; previous?: SupplierPayment }
  | { kind: 'offsets'; previous?: SupplierOffset }

export interface PaymentAccountOption { id: string; name: string; code: string; etag: string }
export interface SupplierPaymentOptions { suppliers: SupplierLedgerOption[]; accounts: PaymentAccountOption[] }
export interface EligibleSupplierPayment extends FinanceParty {
  id: string
  number: string
  business_date: string
  supplier_name: string
  nature_display: string
  available_amount: string
  etag: string
}
export interface EligibleSupplierPayable {
  payable_kind: PayableKind
  id: string
  number: string
  inbound_date: string
  confirmed_date: string
  amount: string
  available_amount: string
}

export type CreateSupplierPayment = FinancePartyFilter & {
  account_id: string
  nature: SupplierPaymentNature
  paid_on: string
  payee: string
  amount: string
  voucher: string
  replaces_id?: string
}

export interface CreateSupplierOffset {
  payment_id: string
  offset_on: string
  allocations: Array<{ payable_id: string; amount: string }>
  replaces_id?: string
}

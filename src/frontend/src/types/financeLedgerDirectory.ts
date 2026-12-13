export type DirectoryAmount = string | null
export type DirectoryKind = 'goods' | 'invoice' | 'payment' | 'balance'

export interface DirectoryYear {
  goods: DirectoryAmount
  source_goods: DirectoryAmount
  invoiced: DirectoryAmount
  dated_invoiced: DirectoryAmount
  paid: DirectoryAmount
  source_paid: DirectoryAmount
  balance: DirectoryAmount
  source_balance: DirectoryAmount
}

export interface DirectorySettlement {
  requested: DirectoryAmount
  paid: DirectoryAmount
  source_paid: DirectoryAmount
  planned: DirectoryAmount
  note: string | null
  month_paid: DirectoryAmount
  review_note: string | null
  source_matches: string | null
}

export interface DirectoryAccount {
  code: string
  name: string
  category: string | null
  material: string | null
  terms: string | null
  note: string | null
  years: Record<string, DirectoryYear>
  months: Record<string, DirectoryAmount>
  payable: DirectoryAmount
  settlements: Record<string, DirectorySettlement>
  row_count: number
  source_row: number
  party_type: 'SUPPLIER' | 'FACTORY' | null
  party_number: string | null
  party_id: string | null
}

export interface DirectoryResponse {
  data: DirectoryAccount[]
  meta: {
    source_name: string; source_sha256: string; reserved_codes: string[]; total: number
    totals: { payable: string; settlements: Record<string, Pick<DirectorySettlement,'requested' | 'source_paid' | 'planned' | 'paid'>> }
  }
}

export interface DirectoryEntry {
  source_row: number
  business_date: string | null
  source_business_date: string | null
  document_number: string | null
  task_number: string | null
  item: string | null
  specification: string | null
  color: string | null
  shape: string | null
  length: string | null
  width: string | null
  stock_length: string | null
  quantity: DirectoryAmount
  quantity_label: string | null
  measure_label: string | null
  measure: DirectoryAmount
  measure_text?: string | null
  unit_price: DirectoryAmount
  goods: DirectoryAmount
  balance_goods: DirectoryAmount
  balance_basis: string | null
  order_pricing?: { production: string | null; usage: string | null; area: string | null; amount: DirectoryAmount }
  invoice_date: string | null
  invoice_number: string | null
  invoiced: DirectoryAmount
  payment_date: string | null
  source_payment_date: string | null
  paid: DirectoryAmount
  fee: DirectoryAmount
  balance: DirectoryAmount
  note: string | null
  review_note: string | null
  handling: string | null
}

export interface DirectoryEntryQuery {
  page: number
  page_size: number
  year?: string
  month?: string
  kind?: DirectoryKind
  q?: string
}

export interface DirectoryEntriesResponse {
  data: DirectoryEntry[]
  meta: {
    code: string; name: string; page: number; page_size: number; total: number; total_pages: number
    directory_invoiced?: DirectoryAmount; detail_invoiced?: DirectoryAmount
  }
}

export type SupplierInvoiceRecordKind = 'INVOICE' | 'OPENING_PENDING'

export interface SupplierInvoice {
  id: string
  number: string
  party_type: 'SUPPLIER' | 'FACTORY'
  supplier_id: string | null
  factory_id: string | null
  party_name: string
  record_kind: SupplierInvoiceRecordKind
  record_kind_display: string
  invoice_date: string
  invoice_number: string
  amount: string
  tax_rate: string | null
  note: string
  status: 'ACTIVE' | 'VOID'
  status_display: string
  recorded_by_name: string
  created_at: string
  etag: string
}

export interface CreateSupplierInvoiceInput {
  supplier_id?: string | null
  factory_id?: string | null
  record_kind: SupplierInvoiceRecordKind
  invoice_date: string
  invoice_number?: string
  amount: string
  tax_rate?: string | null
  note?: string
}

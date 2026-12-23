import { apiClient } from './request'
import type { CreateSupplierInvoiceInput, SupplierInvoice } from '@/types/financeSupplierInvoices'

const root = '/api/v1/finance/supplier-invoices/'

export async function createSupplierInvoice(input: CreateSupplierInvoiceInput) {
  return (await apiClient.post<{ data: SupplierInvoice }>(root, input)).data.data
}

export async function voidSupplierInvoice(id: string, reason: string, etag: string) {
  return (await apiClient.post<{ data: SupplierInvoice }>(`${root}${encodeURIComponent(id)}/void/`, { reason }, {
    headers: { 'If-Match': etag },
  })).data.data
}

export async function listSupplierInvoices(params: {
  page?: number
  supplier_id?: string
  factory_id?: string
}, signal?: AbortSignal) {
  return (await apiClient.get<{ data: SupplierInvoice[]; meta: { total: number; page_size: number } }>(root, { params, signal })).data
}

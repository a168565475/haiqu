import { isAxiosError } from 'axios'
import type { FinanceParty, FinancePartyFilter, PayableKind, SupplierLedgerOption } from '@/types/financeSupplierLedger'

export function partyFilter(key: string): FinancePartyFilter {
  return key.startsWith('factory:') ? { factory_id: key.slice(8) } : { supplier_id: key }
}

export function optionKey(option: SupplierLedgerOption) {
  return option.party_type === 'FACTORY' ? 'factory:' + option.id : option.id
}

export function partyKey(row: Pick<FinanceParty, 'factory_id' | 'supplier_id'>) {
  return row.factory_id ? 'factory:' + row.factory_id : row.supplier_id!
}

export function optionLabel(option: Pick<SupplierLedgerOption, 'party_type' | 'supplier_name'>) {
  return option.party_type === 'FACTORY' ? option.supplier_name + '（加工厂）' : option.supplier_name
}

export function payableRoute(kind: PayableKind, id: string) {
  const name = kind === 'OUTSOURCE' ? 'finance-outsource-payables' : 'finance-purchase-payables'
  return { name, query: { payable_id: id } }
}

export function ledgerToday() {
  return new Intl.DateTimeFormat('sv-SE', { timeZone: 'Asia/Shanghai', year: 'numeric', month: '2-digit', day: '2-digit' }).format()
}

export function ledgerMoney(value: string | null) {
  return value === null ? '—' : value.replace(/\B(?=(\d{3})+\.)/g, ',')
}

export function amountInCents(value: string, wholeDigits = 20): bigint | null {
  value = value.trim()
  if (!/^\d+(\.\d{1,2})?$/.test(value)) return null
  const [whole, fraction = ''] = value.split('.')
  if (whole!.length > wholeDigits) return null
  return BigInt(whole!) * 100n + BigInt(fraction.padEnd(2, '0'))
}

export function moneyFromCents(cents: bigint) {
  return ledgerMoney((cents / 100n).toString() + '.' + (cents % 100n).toString().padStart(2, '0'))
}

export function ledgerRequestError(cause: unknown, fallback: string) {
  if (isAxiosError(cause)) return cause.response?.data?.error?.message || fallback
  return fallback
}

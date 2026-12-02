import { ElMessage } from 'element-plus'
import { useIdentityOwnedStorage } from '@/composables/useIdentityOwnedStorage'
import type { PurchaseBatchType, PurchaseSetPricing } from '@/types/purchaseOrder'

interface BatchInputs {
  supplier_id: string | null
  delivery_date: string
  actual_purchase_quantity: string
  actual_bar_count: string
  unit_price: string
  raw_bar_length_m?: string | null
  raw_bar_weight_kg?: string | null
  set_pricing?: PurchaseSetPricing | null
}

export function batchInputs(line: BatchInputs): BatchInputs {
  return {
    supplier_id: line.supplier_id ?? null, delivery_date: line.delivery_date || '',
    actual_purchase_quantity: line.actual_purchase_quantity, actual_bar_count: line.actual_bar_count,
    unit_price: line.unit_price, raw_bar_length_m: line.raw_bar_length_m,
    raw_bar_weight_kg: line.raw_bar_weight_kg, set_pricing: line.set_pricing ?? null,
  }
}

export interface PurchaseBatchDraft {
  sessionId: string
  batchType: PurchaseBatchType
  supplierCategory: string | null
  rows: { id: string; remaining: string | null; inputs: BatchInputs }[]
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return value !== null && typeof value === 'object' && !Array.isArray(value)
}

function validDraft(value: unknown): value is PurchaseBatchDraft {
  if (!isRecord(value) || typeof value.sessionId !== 'string'
    || !/^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$/i.test(value.sessionId)
    || !['NORMAL', 'SUPPLEMENT'].includes(String(value.batchType))
    || !(value.supplierCategory === null || typeof value.supplierCategory === 'string') || !Array.isArray(value.rows)) return false
  return value.rows.every((row: unknown) => {
    if (!isRecord(row) || typeof row.id !== 'string' || !(row.remaining === null || typeof row.remaining === 'string') || !isRecord(row.inputs)) return false
    const inputs = row.inputs
    const pricing = inputs.set_pricing
    return (inputs.supplier_id === null || typeof inputs.supplier_id === 'string')
      && ['delivery_date', 'actual_purchase_quantity', 'actual_bar_count', 'unit_price'].every(key => typeof inputs[key] === 'string')
      && ['raw_bar_length_m', 'raw_bar_weight_kg'].every(key => inputs[key] == null || typeof inputs[key] === 'string')
      && (pricing == null || isRecord(pricing) && typeof pricing.anchor_id === 'string' && Number.isSafeInteger(pricing.quantity) && typeof pricing.unit_price === 'string')
  })
}

export function usePurchaseBatchDraft(groupId: () => string) {
  const storage = useIdentityOwnedStorage({
    storage: 'local', key: uid => `purchase-batch-drafts:v1:${uid}:${groupId()}`,
  })
  function read(): PurchaseBatchDraft[] {
    if (!storage.isCurrent()) return []
    try {
      const raw = storage.read()
      if (!raw) return []
      const drafts = JSON.parse(raw)
      if (!Array.isArray(drafts)) throw new Error('草稿格式错误')
      return drafts.filter(validDraft)
    } catch {
      ElMessage.warning('无法读取此浏览器的采购填写记录。')
      return []
    }
  }
  function save(sessionId: string, draft: PurchaseBatchDraft | null) {
    if (!storage.isCurrent()) return
    const drafts = read()
    const remaining = drafts.filter(item => item.sessionId !== sessionId)
    if (draft) remaining.unshift(draft)
    else if (remaining.length === drafts.length) return
    try {
      if (remaining.length) storage.write(JSON.stringify(remaining))
      else {
        const raw = storage.read()
        if (raw !== null) storage.removeIfUnchanged(raw)
      }
    } catch {
      ElMessage.warning('此浏览器未能保存采购填写进度。')
    }
  }
  return { read, save, isCurrent: storage.isCurrent }
}

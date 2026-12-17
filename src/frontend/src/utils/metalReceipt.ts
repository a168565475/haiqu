import type { MetalReceiptSource } from '@/types/internalReceipt'
import { receiptPendingKey } from './internalReceipt'

export function metalReceiptPendingKey(source: MetalReceiptSource, direct = false) {
  const id = source.production_task_id !== undefined ? `task:${source.production_task_id}` : source.schedule_product_id
  return receiptPendingKey(id, 'METAL', direct)
}

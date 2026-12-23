export function internalReceiptTitle(category: unknown) {
  if (category === 'CUTTING') return '裁片入库'
  if (category === 'SEWING') return '车缝入库'
  return '半成品入库'
}

export const receiptCategoryLabels = { METAL: '金工', CUTTING: '裁剪', SEWING: '车缝' } as const
export function directReceiptTitle(category: unknown) {
  const label = category === 'METAL' || category === 'CUTTING' || category === 'SEWING' ? receiptCategoryLabels[category] : ''
  return label + '直接入库'
}

export function receiptPendingKey(id: string, category: string, direct = false) {
  return `${direct ? 'direct' : 'internal'}-receipt-pending:${id}:${category}`
}

// 统一选择的库区必须能接收每一个所选款色。
export function commonReceiptZones<T extends { id: string; warehouse_id?: string }>(lists: T[][]): T[] {
  const [first = [], ...rest] = lists
  return first.filter(zone => rest.every(list =>
    list.some(item => item.id === zone.id && item.warehouse_id === zone.warehouse_id)))
}

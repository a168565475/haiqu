const customerReadRoutes = new Set([
  'customer-detail', 'customer-contacts', 'customer-timeline', 'customer-tasks',
  'customer-inquiries', 'customer-quotations', 'customer-samples', 'customer-orders', 'customer-complaints',
])

export function pageInstanceKey(
  route: { name?: unknown; path: string; fullPath: string; params: Record<string, unknown> },
  userId?: string | number,
  identityGeneration?: number,
): string {
  const context = `${userId || ''}${identityGeneration === undefined ? '' : `@${identityGeneration}`}`
  const name = String(route.name || '')
  const customerId = route.params.customerId
  if (customerReadRoutes.has(name) && typeof customerId === 'string' && customerId) {
    return `${context}:customer-read:${customerId}`
  }
  if (name === 'packaging-purchase-create' || name === 'packaging-purchase-batch') {
    return `${context}:packaging-purchase-form`
  }
  // 这些页面自行处理查询参数，地址变化时保留筛选、页码或分配窗口。
  return `${context}:${name === 'inquiries' || name === 'access-management' || name === 'employee-list' || name === 'complaints' || name === 'finished-goods-inventory' ? route.path : route.fullPath}`
}

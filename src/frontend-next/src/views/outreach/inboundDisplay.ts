/** 收到的邮件：分类的颜色和说明。 */
export const inboundCategoryTone: Record<string, string> = {
  REPLY: 'success',
  AUTO_REPLY: 'info',
  BOUNCE: 'danger',
  UNSUBSCRIBE: 'warning',
  COMPLAINT: 'danger',
  OTHER: 'neutral',
  UNCLASSIFIED: 'neutral',
}

export const classifiedByLabel: Record<string, string> = { RULE: '规则', AI: 'AI', MANUAL: '人工' }

/** 人工改分类时可选的分类（不含「未分类」）。 */
export function reclassifyOptions(categories: { value: string; label: string }[], current: string) {
  return categories.filter(item => item.value !== 'UNCLASSIFIED' && item.value !== current)
}

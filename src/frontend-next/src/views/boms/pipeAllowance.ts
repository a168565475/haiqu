import { pipePurchaseIdentity } from './pipePurchaseIdentity'
import { defaultPurchaseAllowanceRule, purchaseAllowanceOptions } from '@/utils/materialFlow'
import type { BomDetail, BomLineInput, PurchaseAllowanceRule } from '@/types/bom'

/** 管材采购余量的选择和显示，编辑窗口与表格内编辑共用 */
export type PipeAllowanceChoice = PurchaseAllowanceRule | 'AUTO' | 'DEDUCT'

export function selectedPipeAllowance(line: BomLineInput | null): PipeAllowanceChoice | '' | undefined {
  if (line?.purchase_allowance_mode !== 'MANUAL') return line?.purchase_allowance_mode === 'AUTO' ? 'AUTO' : ''
  if (line.purchase_allowance_rule === 'CUSTOM' && String(line.purchase_allowance_custom_bar_count).startsWith('-')) return 'DEDUCT'
  return line.purchase_allowance_rule
}

/** 单独的负号只标记已选减余量，输入框留空，允许直接键入 -5。 */
export function customPipeAllowanceText(line: BomLineInput | null): string | number {
  const value = line?.purchase_allowance_custom_bar_count
  return value === '-' ? '' : value ?? ''
}

export function selectPipeAllowance(line: BomLineInput, value: PipeAllowanceChoice) {
  line.purchase_allowance_user_selected = true
  line.purchase_allowance_mode = value === 'AUTO' ? 'AUTO' : 'MANUAL'
  line.purchase_allowance_rule = value === 'DEDUCT' ? 'CUSTOM' : value === 'AUTO' ? '' : value
  line.purchase_allowance_custom_bar_count = value === 'DEDUCT' ? '-' : value === 'CUSTOM' ? '' : undefined
}

export function setCustomPipeAllowance(line: BomLineInput, value: string) {
  const text = value.trim().replace(/^[-−－—–]\s*/, '-')
  line.purchase_allowance_custom_bar_count = selectedPipeAllowance(line) === 'DEDUCT' && !text.startsWith('-')
    ? `-${text}` : text
}

export function automaticPipeAllowanceLabel(
  line: BomLineInput | null, bom: BomDetail | null,
  calculations: { base_purchase_bar_count?: string; purchase_allowance_bar_count?: string } | null,
): string {
  const order = bom?.pipe_allowance_order
  if (order && order.product_count > 1) {
    if (order.position < order.product_count) return '自动（前款不加）'
    const extra = calculations?.purchase_allowance_bar_count
    return selectedPipeAllowance(line) === 'AUTO' && extra && /^\d+$/.test(extra) ? `自动（整单补 ${extra} 根）` : '自动（按整单补余量）'
  }
  const baseCount = String(calculations?.base_purchase_bar_count || '')
  if (!/^\d+$/.test(baseCount)) return '自动（按采购根数选择）'
  const rule = defaultPurchaseAllowanceRule(BigInt(baseCount))
  return `自动（${purchaseAllowanceOptions.find(option => option.value === rule)?.label}）`
}

export const pipeIdentityKey = (line: BomLineInput) => JSON.stringify(pipePurchaseIdentity(line))

/** 换了管型或长度后余量回到自动；改回原来的管型时恢复已保存的规则；人工选过的不动 */
export function resetPipeAllowance(line: BomLineInput, bom: BomDetail) {
  if (line.purchase_allowance_user_selected || line.source_purchase_allowance_percent) return
  const key = pipeIdentityKey(line)
  const saved = line.id && bom.sections.flatMap(section => section.lines).find(item => item.id === line.id)
  if (saved && (key === JSON.stringify(pipePurchaseIdentity(saved)) || saved.raw_values?.workbook_pipe_fixed_quantity)) {
    if (line.purchase_allowance_user_selected === false) {
      line.purchase_allowance_mode = saved.purchase_allowance_mode || undefined
      line.purchase_allowance_rule = saved.purchase_allowance_rule || undefined
      line.purchase_allowance_custom_bar_count = saved.purchase_allowance_custom_bar_count
      delete line.purchase_allowance_user_selected
    }
    return
  }
  if (!saved && line.purchase_allowance_user_selected === undefined && line.purchase_allowance_mode === 'MANUAL') return
  if (key === 'null' && line.purchase_allowance_user_selected !== false) return
  line.purchase_allowance_user_selected = false
  line.purchase_allowance_mode = 'AUTO'
  line.purchase_allowance_rule = ''
  line.purchase_allowance_custom_bar_count = undefined
}

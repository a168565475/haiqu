import { decimalUnits } from './outsourcingQuantities'
import { pipeMeters } from './pipeQuantities'
import type { MaterialRequirement } from '@/types/materialIssue'

type IssueQuantityRow = Pick<MaterialRequirement, 'line_type' | 'unit' | 'conversion_snapshot'>

function scaledQuantityText(amount: bigint) {
  return issueQuantityText(`${amount / 10000n}.${String(amount % 10000n).padStart(4, '0')}`)
}

// 管材按实物和喷塑色领取，车缝部位才按产品颜色填写。
export function assemblySection(row: MaterialRequirement) {
  if (row.line_type === 'RAW') return 'RAW'
  const snapshot = row.conversion_snapshot
  const kind = snapshot?.public_identity?.identity_snapshot?.semi_kind || row.component_kind
  if (kind === 'PIPE' || snapshot?.kind === 'SEMI_PIPE_PIECES') return 'PIPE'
  if (kind) return kind === 'SEWN_PART' ? 'SEWN_PART' : 'OTHER'
  return row.product_color_option ? 'SEWN_PART' : 'PIPE'
}

export function validSetCount(value: string): boolean {
  return /^\d{1,10}$/.test(value) && Number(value) > 0 && Number(value) <= 2147483647
}

// 整单共用的实物仍只有一行。指定产品色后，只用该产品的 BOM 单耗。
export function issueSetUsage(row: Pick<MaterialRequirement, 'quantity_per_set' | 'product_color_options'>, productId?: string) {
  if (!productId || !row.product_color_options) return row.quantity_per_set
  return row.product_color_options.find(option => option.id === productId)?.quantity_per_set
}

// 共用管材不参与判断。已选物料只有一个共同适用的产品时，才按该款单耗计算。
export function uniqueIssueColor(rows: MaterialRequirement[]) {
  const scoped = rows.filter(row => row.product_color_options?.length)
  const options = scoped[0]?.product_color_options?.filter(option =>
    scoped.every(row => row.product_color_options?.some(item => item.id === option.id)))
  return options?.length === 1 ? options[0]!.id : ''
}

export function issueSetQuantity(row: Pick<MaterialRequirement, 'quantity_per_set' | 'packaging_sets_per_unit' | 'product_color_options'>, sets: number | null, productId?: string): string | null {
  const usage = issueSetUsage(row, productId)
  if (sets === null || !usage || !/^\d+(?:\.\d+)?$/.test(usage)) return null
  const count = BigInt(sets)
  const [whole, fraction = ''] = usage.split('.')
  const scale = 10n ** BigInt(fraction.length)
  // 单耗可超过四位小数，先按原精度乘套数，再按申请数量精度取舍。
  let quantity = (BigInt(whole + fraction) * count * 10000n + scale / 2n) / scale
  // 同一物料的多条包装 BOM 各自取整，才能满足每条包装要求。
  for (const capacity of row.packaging_sets_per_unit || []) {
    const perPack = decimalUnits(capacity)
    if (!perPack) return null
    quantity += ((count * 10000n + perPack - 1n) / perPack) * 10000n
  }
  return scaledQuantityText(quantity)
}

export function isRawIssuePipe(row: IssueQuantityRow) {
  return row.line_type === 'RAW' && row.conversion_snapshot?.kind === 'PIPE'
}

// 接口已汇总同色各部位单耗。逐色换算到领料精度，再合计同一种实物。
export function sewingSetQuantity(row: MaterialRequirement, counts: Record<string, string>) {
  const colors = row.product_color_options?.filter(option => option.id in counts)
  if (!colors?.length) return null
  let total = 0n
  for (const { id } of colors) {
    const value = counts[id]!
    if (!validSetCount(value)) return null
    const quantity = issueSetQuantity(row, Number(value), id)
    if (quantity === null) return null
    const units = decimalUnits(quantity)
    if (units === null) return null
    total += units
  }
  return scaledQuantityText(total)
}

export function issueQuantityUnit(row: IssueQuantityRow, pipeInRoots: boolean) {
  return pipeInRoots && isRawIssuePipe(row) ? '根' : row.unit
}

export function issuePipeRootCount(value: unknown, row: IssueQuantityRow): string | null {
  const pieces = decimalUnits(value)
  const perRoot = decimalUnits(row.conversion_snapshot?.pieces_per_bar)
  return pieces !== null && perRoot && pieces % perRoot === 0n ? String(pieces / perRoot) : null
}

export function issueRequestedQuantity(value: string, row: IssueQuantityRow, pipeInRoots: boolean): string {
  if (!pipeInRoots || !isRawIssuePipe(row)) return value
  const roots = decimalUnits(value)
  const cuts = BigInt(row.conversion_snapshot?.pieces_per_bar || 0)
  if (roots === null || roots <= 0n || roots % 10000n || cuts <= 0n) return ''
  const pieces = String(roots / 10000n * cuts)
  return decimalUnits(pieces) === null ? '' : pieces
}

export function issueLineQuantityText(value: string | null | undefined, row: IssueQuantityRow, pipeInRoots: boolean, withUnit = false) {
  if (value == null) return '—'
  if (pipeInRoots && isRawIssuePipe(row)) {
    const roots = issuePipeRootCount(value, row)
    // 旧订单的参考数量可能含零支，保留来源单位以免把它误作整根。
    return roots === null ? `${issueQuantityText(value)} ${row.unit}` : withUnit ? `${roots} 根` : roots
  }
  return withUnit ? `${issueQuantityText(value)} ${row.unit}` : issueQuantityText(value)
}

export function issueQuantityText(value: unknown): string {
  const text = String(value ?? '')
  return text.includes('.') ? text.replace(/0+$/, '').replace(/\.$/, '') : text
}

export function issuePipeLengthText(row: IssueQuantityRow, field: 'raw_bar_length_m' | 'cutting_length_mm'): string {
  if (!isRawIssuePipe(row)) return '—'
  const length = issueQuantityText(row.conversion_snapshot?.[field])
  const unit = field === 'raw_bar_length_m' ? 'm' : 'mm'
  return length ? `${length} ${unit}` : '—'
}

export function issueMeterText(value: unknown): string {
  const [whole, fraction = ''] = String(value ?? '').split('.')
  return whole ? `${whole}.${fraction.slice(0, 2).padEnd(2, '0')}` : '—'
}

export function issueOrderOverages(rows: MaterialRequirement[], selected: Record<string, string>, pipeInRoots = false) {
  const totals = new Map<string, { row: MaterialRequirement; requested: bigint; remaining: bigint }>()
  for (const row of rows) {
    // 包材的剩余需求是可领上限，不提供普通原料的超领确认。
    if (row.section_code === 'PACKAGING') continue
    const requested = decimalUnits(issueRequestedQuantity(selected[row.requirement_id] || '', row, pipeInRoots))
    if (!requested || row.product_order_remaining === null) continue
    // 旧半成品只有库存余额。公共半成品的不同工艺行共享同一部位的订单用量。
    if (row.line_type === 'SEMI' && row.stock_mode !== 'PUBLIC_V2') continue
    const component = row.line_type === 'SEMI' && row.conversion_snapshot?.component_identity
    const key = component ? `${component}:${row.unit}` : row.requirement_id
    const remaining = decimalUnits(row.product_order_remaining ?? row.component_order_remaining ?? row.order_remaining)
    if (remaining === null) throw new Error('领料需求数量无效')
    const total = totals.get(key)
    if (total) total.requested += requested
    else totals.set(key, { row, requested, remaining })
  }
  return [...totals.values()].filter(item => item.requested > item.remaining).map(({ row, requested, remaining }) => {
    const quantity = (amount: bigint) => issueLineQuantityText(scaledQuantityText(amount), row, pipeInRoots, true)
    return { material: row, remaining: quantity(remaining), requested: quantity(requested), excess: quantity(requested - remaining) }
  })
}

export function issuePipePlan(value: string, row: MaterialRequirement) {
  const input = decimalUnits(value)
  const cuts = BigInt(row.conversion_snapshot?.pieces_per_bar || 0)
  if (cuts <= 0n) {
    return { error: '管材换算规则缺失，请联系管理员核对每根切割支数。', bars: '—', meters: '—' }
  }
  if (input === null || input <= 0n || input % 10000n || input / 10000n % cuts) {
    return { error: `申请支数必须为 ${cuts} 的正整数倍（每根可切 ${cuts} 支）。`, bars: '—', meters: '—' }
  }
  const bars = String(input / 10000n / cuts)
  return { error: '', bars, meters: pipeMeters(bars, row.conversion_snapshot?.raw_bar_length_m) }
}

function shortageText(needed: bigint, available: bigint, unit: string) {
  return `需 ${scaledQuantityText(needed)} ${unit}，当前可领 ${scaledQuantityText(available)} ${unit}，还差 ${scaledQuantityText(needed - available)} ${unit}。`
}

export function issueQuantityError(value: string, row: MaterialRequirement, pipeInRoots = false, detailShortages = false) {
  const amount = decimalUnits(issueRequestedQuantity(value, row, pipeInRoots))
  if (amount === null || amount <= 0n) {
    return pipeInRoots && isRawIssuePipe(row) ? '请填写有效的整根数。' : '请输入大于零的数量，最多四位小数。'
  }
  if (row.section_code === 'PACKAGING') {
    if (row.conversion_snapshot?.integer_required && amount % 10000n) return '该包材按整数领用。'
    const remaining = decimalUnits(row.order_remaining)
    if (remaining !== null && amount > remaining) return `超过本任务包材剩余需求，剩余 ${scaledQuantityText(remaining)} ${row.unit}。`
  }
  const integerSemi = row.line_type === 'SEMI' && (
    ['支', '套', '片'].includes(row.unit) || Boolean(row.component_kind) || ['SEMI_PIPE', 'SEMI_PIPE_PIECES'].includes(row.conversion_snapshot?.kind || '')
    || row.conversion_snapshot?.integer_required === true
  )
  if (integerSemi && amount % 10000n) return row.component_kind ? '裁片和部位数量必须为正整数。' : '半成品支数和套数必须为正整数。'
  if (!pipeInRoots && isRawIssuePipe(row)) {
    const pipeError = issuePipePlan(value, row).error
    if (pipeError) return pipeError
  }
  const maximum = decimalUnits(row.source_kind === 'CUTTING_DIRECT' ? row.direct_available_quantity : row.max_issue_quantity)
  if (detailShortages && maximum !== null && amount > maximum) return shortageText(amount, maximum, row.unit)
  if (maximum === null || amount > maximum) return '申请数量超过当前可领上限。'
  return ''
}

export function issueSelectedQuantityError(value: string, row: MaterialRequirement,
  requirements: MaterialRequirement[], selected: Record<string, string>, pipeInRoots = false, detailShortages = false) {
  const error = issueQuantityError(value, row, pipeInRoots, detailShortages)
  if (error) return error
  if (row.source_kind === 'CUTTING_DIRECT') return ''
  if (!row.stock_item_id) return ''
  const isPipe = isRawIssuePipe(row)
  const cuts = isPipe ? BigInt(row.conversion_snapshot?.pieces_per_bar || 0) : 1n
  const maximum = decimalUnits(row.max_issue_quantity)
  if (maximum === null || cuts <= 0n) return '可用库存或换算规则缺失，请刷新后重试。'
  const identity = row.stock_mode === 'PUBLIC_V2' ? row.conversion_snapshot?.public_identity?.identity_key : undefined
  const requested = requirements.filter(item => item.source_kind !== 'CUTTING_DIRECT' && item.line_type === row.line_type
    // 公共物料档案可有多种规格，合计必须使用服务端返回的实物库存身份。
    && (identity && item.conversion_snapshot?.public_identity?.identity_key
      ? item.conversion_snapshot.public_identity.identity_key === identity
      : item.stock_item_id === row.stock_item_id) && item.unit === row.unit
    && item.stock_mode === row.stock_mode
    && (!isPipe || item.conversion_snapshot?.raw_bar_length_m === row.conversion_snapshot?.raw_bar_length_m))
    .reduce((total, item) => {
      const amount = decimalUnits(item.requirement_id === row.requirement_id ? value : selected[item.requirement_id] || '0')
      const itemCuts = isPipe && !pipeInRoots ? BigInt(item.conversion_snapshot?.pieces_per_bar || 0) : 1n
      return total + (amount !== null && amount > 0n && itemCuts > 0n ? amount / itemCuts : 0n)
    }, 0n)
  if (requested <= maximum / cuts) return ''
  return detailShortages ? `相同物料合计${shortageText(requested, maximum / cuts, isPipe ? '根' : row.unit)}` : '相同物料的合计申请数量超过扣除占用后的可用库存。'
}

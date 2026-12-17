import type { IssueWriteLine, MaterialAttribute, MaterialIssueLine, MaterialIssueSourceKind, MaterialRequirement } from '@/types/materialIssue'

type IssueQuantityRow = Pick<MaterialRequirement, 'line_type' | 'unit' | 'conversion_snapshot'>

export function decimalUnits(value: unknown): bigint | null {
  const text = String(value ?? '').trim()
  if (!/^\d{1,14}(?:\.\d{1,4})?$/.test(text)) return null
  const [whole = '0', fraction = ''] = text.split('.')
  return BigInt(whole) * 10000n + BigInt(fraction.padEnd(4, '0'))
}
export function quantityText(value: unknown): string {
  if (value === null || value === undefined || value === '') return '—'
  const text = String(value)
  return text.includes('.') ? text.replace(/0+$/, '').replace(/\.$/, '') : text
}
export function unitsText(value: bigint): string {
  return quantityText(`${value / 10000n}.${String(value % 10000n).padStart(4, '0')}`)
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

export function estimateIssueQuantity(row: MaterialRequirement, count: string, productId?: string): string | null {
  const usage = issueSetUsage(row, productId)
  if (!validSetCount(count) || !usage || !/^\d+(?:\.\d+)?$/.test(usage)) return null
  const sets = BigInt(count)
  const [whole, fraction = ''] = usage.split('.')
  const scale = 10n ** BigInt(fraction.length)
  // 保留 BOM 原精度计算，最后才按领料数量的四位小数取舍。
  let quantity = (BigInt(whole + fraction) * sets * 10000n + scale / 2n) / scale
  for (const capacity of row.packaging_sets_per_unit || []) {
    const perPack = decimalUnits(capacity)
    if (!perPack) return null
    quantity += ((sets * 10000n + perPack - 1n) / perPack) * 10000n
  }
  return unitsText(quantity)
}
export function omittedQuantity(value: unknown): boolean {
  return String(value ?? '').trim() === '' || decimalUnits(value) === 0n
}
export function isRawIssuePipe(row: IssueQuantityRow) {
  return row.line_type === 'RAW' && row.conversion_snapshot?.kind === 'PIPE'
}
export function issueQuantityUnit(row: IssueQuantityRow, pipeInRoots: boolean) {
  return pipeInRoots && isRawIssuePipe(row) ? '根' : row.unit
}
function issuePipeRootCount(value: unknown, row: IssueQuantityRow): string | null {
  const pieces = decimalUnits(value)
  const perRoot = pipeCuts(row) * 10000n
  return pieces !== null && perRoot && pieces % perRoot === 0n ? String(pieces / perRoot) : null
}
function issueRequestedQuantity(value: string, row: IssueQuantityRow, pipeInRoots: boolean): string {
  if (!pipeInRoots || !isRawIssuePipe(row)) return value
  const roots = decimalUnits(value)
  const cuts = pipeCuts(row)
  if (roots === null || roots <= 0n || roots % 10000n || cuts <= 0n) return ''
  const pieces = String(roots / 10000n * cuts)
  return decimalUnits(pieces) === null ? '' : pieces
}
export function issueLineQuantityText(value: string | null | undefined, row: IssueQuantityRow, pipeInRoots: boolean, withUnit = false) {
  if (value == null) return '—'
  if (pipeInRoots && isRawIssuePipe(row)) {
    const roots = issuePipeRootCount(value, row)
    // 旧订单的参考数量可能含零支，保留来源单位以免把它误作整根。
    return roots === null ? `${quantityText(value)} ${row.unit}` : withUnit ? `${roots} 根` : roots
  }
  return withUnit ? `${quantityText(value)} ${row.unit}` : quantityText(value)
}
export function issueOrderOverages(rows: MaterialRequirement[], selected: Record<string, string>, pipeInRoots = false) {
  const totals = new Map<string, { row: MaterialRequirement; requested: bigint; remaining: bigint }>()
  for (const row of rows) {
    const requested = decimalUnits(issueRequestedQuantity(selected[row.requirement_id] || '', row, pipeInRoots))
    if (!requested || row.product_order_remaining === null) continue
    // 旧半成品只有库存余额，公共半成品的不同工艺共享同一部位的订单需求。
    if (row.line_type === 'SEMI' && row.stock_mode !== 'PUBLIC_V2') continue
    const component = row.line_type === 'SEMI' && row.conversion_snapshot?.component_identity
    const key = component ? `${component}:${row.unit}` : row.requirement_id
    const remaining = decimalUnits(row.product_order_remaining ?? row.component_order_remaining ?? row.order_remaining)
    if (remaining === null) throw new Error('领料需求数量无效，请刷新后重试。')
    const total = totals.get(key)
    if (total) total.requested += requested
    else totals.set(key, { row, requested, remaining })
  }
  return [...totals.values()].filter(item => item.requested > item.remaining).map(({ row, requested, remaining }) => {
    const part = row.conversion_snapshot?.public_bom_snapshot?.line?.part_name || row.conversion_snapshot?.part_name || row.part_names?.join('、')
    const name = [...new Set([row.material_name, part, row.specification, row.line_type === 'RAW' ? row.color : ''].filter(Boolean))].join(' · ')
    const quantity = (amount: bigint) => issueLineQuantityText(unitsText(amount), row, pipeInRoots, true)
    return `${name}\n剩余需求 ${quantity(remaining)}，本次领 ${quantity(requested)}，超出 ${quantity(requested - remaining)}`
  })
}
function pipeCuts(row: IssueQuantityRow): bigint {
  const value = row.conversion_snapshot?.pieces_per_bar
  return Number.isSafeInteger(value) && Number(value) > 0 ? BigInt(value!) : 0n
}
export function pipePlan(value: string, row: MaterialRequirement) {
  const input = decimalUnits(value)
  const cuts = pipeCuts(row)
  const invalid = { error: '管材换算规则缺失，请联系管理员核对。', bars: '—', meters: '—' }
  if (cuts <= 0n) return invalid
  if (input === null || input <= 0n || input % 10000n || input / 10000n % cuts) {
    return { ...invalid, error: `申请支数须为 ${cuts} 的正整数倍（每根切 ${cuts} 支）。` }
  }
  const length = row.conversion_snapshot?.raw_bar_length_m || ''
  if (!/^\d{1,14}(?:\.\d{1,2})?$/.test(length)) return invalid
  const [whole, fraction = ''] = length.split('.')
  const cents = BigInt(whole!) * 100n + BigInt(fraction.padEnd(2, '0'))
  if (cents <= 0n) return invalid
  const bars = input / 10000n / cuts
  const meters = bars * cents
  return { error: '', bars: String(bars), meters: `${meters / 100n}.${String(meters % 100n).padStart(2, '0')}` }
}
function shortageText(amount: bigint, maximum: bigint, unit: string, direct = false) {
  return `需 ${unitsText(amount)} ${unit}，当前可${direct ? '直交' : '领'} ${unitsText(maximum)} ${unit}，还差 ${unitsText(amount - maximum)} ${unit}`
}
export function quantityError(value: string, row: MaterialRequirement, sourceKind: MaterialIssueSourceKind = 'STOCK', pipeInRoots = false, showShortage = false, compact = false): string {
  const amount = decimalUnits(issueRequestedQuantity(value, row, pipeInRoots))
  if (amount === null || amount <= 0n) {
    return pipeInRoots && isRawIssuePipe(row) ? '请填写有效的整根数。' : '请输入大于 0 的数量，最多四位小数。'
  }
  if (row.section_code === 'PACKAGING' && row.conversion_snapshot?.integer_required && amount % 10000n) {
    return '该包材按整数领用。'
  }
  const integerSemi = row.line_type === 'SEMI' && (['支', '套', '片'].includes(row.unit)
    || row.component_kind === 'CUT_PIECE' || row.component_kind === 'SEWN_PART'
    || ['SEMI_PIPE', 'SEMI_PIPE_PIECES', 'CUT_PIECE', 'SEWN_PART'].includes(row.conversion_snapshot?.kind || '')
    || row.conversion_snapshot?.integer_required === true)
  if (integerSemi && amount % 10000n) return '半成品数量必须为正整数。'
  if (!pipeInRoots && isRawIssuePipe(row)) {
    const error = pipePlan(value, row).error
    if (error) return error
  }
  const direct = sourceKind === 'CUTTING_DIRECT'
  if (direct && (row.line_type !== 'SEMI' || row.component_kind !== 'CUT_PIECE')) return '该明细不可选择裁剪直交。'
  const maximum = decimalUnits(direct ? row.direct_available_quantity : row.max_issue_quantity)
  if (maximum === null) return direct ? '裁剪直交余量缺失，请刷新材料后重试。' : '可领上限缺失，请刷新材料后重试。'
  if (amount > maximum && compact) {
    if (pipeInRoots && isRawIssuePipe(row)) {
      const piecesPerRoot = pipeCuts(row) * 10000n
      return `还差 ${amount / piecesPerRoot - maximum / piecesPerRoot} 根`
    }
    return `还差 ${unitsText(amount - maximum)} ${row.unit}`
  }
  if (amount > maximum) return showShortage ? shortageText(amount, maximum, row.unit, direct)
    : direct ? '申请数量超过当前裁剪直交余量。' : '申请数量超过当前可领上限。'
  return ''
}
export function selectedQuantityError(value: string, row: MaterialRequirement, rows: MaterialRequirement[], selected: Record<string, string>,
  sources: Record<string, MaterialIssueSourceKind> = {}, pipeInRoots = false, usesSets = false, compact = false): string {
  if (omittedQuantity(value)) return ''
  const source = sources[row.requirement_id] || 'STOCK'
  const error = quantityError(value, row, source, pipeInRoots, usesSets, compact)
  if (error || source === 'CUTTING_DIRECT' || !row.stock_item_id) return error
  const isPipe = isRawIssuePipe(row)
  const cuts = isPipe ? pipeCuts(row) : 1n
  const maximum = decimalUnits(row.max_issue_quantity)!
  const identity = row.conversion_snapshot?.public_identity?.identity_key
  const sharesStock = (item: MaterialRequirement) => {
    if (row.stock_mode === 'PUBLIC_V2') {
      const otherIdentity = item.conversion_snapshot?.public_identity?.identity_key
      if (identity && otherIdentity) return identity === otherIdentity
      if (pipeInRoots && isPipe) return (identity || row.stock_item_id) === (otherIdentity || item.stock_item_id)
    }
    return row.stock_item_id === item.stock_item_id
  }
  const total = rows.filter(item => item.line_type === row.line_type && sharesStock(item)
    && sources[item.requirement_id] !== 'CUTTING_DIRECT'
    && item.unit === row.unit && item.stock_mode === row.stock_mode
    && (!isPipe || item.conversion_snapshot?.raw_bar_length_m === row.conversion_snapshot?.raw_bar_length_m))
    .reduce((sum, item) => {
      const amount = decimalUnits(item.requirement_id === row.requirement_id ? value : selected[item.requirement_id])
      const itemCuts = isPipe && !pipeInRoots ? pipeCuts(item) : 1n
      return sum + (amount !== null && amount > 0n && itemCuts > 0n ? amount / itemCuts : 0n)
    }, 0n)
  if (total <= maximum / cuts) return ''
  if (compact) {
    const available = isPipe ? maximum / cuts / 10000n * 10000n : maximum
    return `合计还差 ${unitsText(total - available)} ${isPipe ? '根' : row.unit}`
  }
  return usesSets ? `相同物料合计${shortageText(total, maximum / cuts, isPipe ? '根' : row.unit)}` : '相同物料的合计申请数量超过扣除占用后的可用库存。'
}
export function buildIssueLines(rows: MaterialRequirement[], selected: Record<string, string>,
  sources: Record<string, MaterialIssueSourceKind> = {}, pipeInRoots = false, usesSets = false): IssueWriteLine[] {
  return rows.flatMap((row) => {
    const value = selected[row.requirement_id]
    if (omittedQuantity(value)) return []
    const error = selectedQuantityError(value!, row, rows, selected, sources, pipeInRoots, usesSets)
    if (error) throw new Error(`${row.material_name}：${error}`)
    if (sources[row.requirement_id] === 'CUTTING_DIRECT') {
      return [{ requirement_id: row.requirement_id, requested_quantity: value!.trim(), source_kind: 'CUTTING_DIRECT' }]
    }
    if (row.stock_mode === 'PUBLIC_V2' || row.line_type !== 'SEMI' || !row.semi_balance_allocations?.length) {
      return [{ requirement_id: row.requirement_id, requested_quantity: issueRequestedQuantity(value!.trim(), row, pipeInRoots) }]
    }
    let remaining = decimalUnits(value)!
    const lines: IssueWriteLine[] = []
    for (const allocation of row.semi_balance_allocations) {
      const capacity = decimalUnits(allocation.max_issue_quantity)
      if (capacity === null) throw new Error(`${row.material_name}：半成品库存分配数量无效，请刷新。`)
      const amount = remaining < capacity ? remaining : capacity
      if (amount > 0n) lines.push({ requirement_id: allocation.balance_id, requested_quantity: unitsText(amount) })
      remaining -= amount
      if (remaining === 0n) break
    }
    if (remaining > 0n) throw new Error(`${row.material_name}：半成品可分配库存不足，请刷新后重试。`)
    return lines
  })
}
export function restoreIssueSources(lines: MaterialIssueLine[], rows: MaterialRequirement[]): Record<string, MaterialIssueSourceKind> {
  const restored: Record<string, MaterialIssueSourceKind> = {}
  for (const line of lines) {
    const row = rows.find(item => item.requirement_id === line.requirement_id || (item.stock_mode !== 'PUBLIC_V2'
      && item.semi_balance_allocations?.some(allocation => allocation.balance_id === line.requirement_id)))
    if (!row) throw new Error('原申请有材料已不在当前可领范围，请在 ERP 核对。')
    const kind = line.source_kind || 'STOCK'
    if (!['STOCK', 'CUTTING_DIRECT'].includes(kind) || restored[row.requirement_id] && restored[row.requirement_id] !== kind) {
      throw new Error('原申请的同一明细有不同领取来源，请在 ERP 核对。')
    }
    restored[row.requirement_id] = kind
  }
  return restored
}
export function restoreIssueQuantities(lines: MaterialIssueLine[], rows: MaterialRequirement[], pipeInRoots = false): Record<string, string> {
  const restored: Record<string, string> = {}
  for (const line of lines) {
    const row = rows.find(item => item.requirement_id === line.requirement_id || (item.stock_mode !== 'PUBLIC_V2'
      && item.semi_balance_allocations?.some(allocation => allocation.balance_id === line.requirement_id)))
    if (!row) throw new Error('原申请有材料已不在当前可领范围。为避免丢失明细，已停止修改，请在 ERP 核对。')
    const requested = pipeInRoots && isRawIssuePipe(line)
      ? issuePipeRootCount(line.requested_quantity, line) : line.requested_quantity
    const amount = decimalUnits(requested)
    if (amount === null) throw new Error('原申请数量无效，请在 ERP 核对。')
    restored[row.requirement_id] = unitsText((decimalUnits(restored[row.requirement_id]) || 0n) + amount)
  }
  return restored
}

const attributeLabels: Record<string, string> = {
  material: '材质', color: '颜色', shape: '截面形状', section_size: '规格', thickness: '厚度', length: '长度',
  fabric_spec: '面料规格', width: '宽度', gram_weight: '克重', finish: '后处理', surface_finish: '表面处理',
  specification: '规格', size: '尺寸', thread: '螺纹规格', flow_unit: '流转单位', model: '型号', tube_size: '适配管材',
  layers: '层数', box_type: '箱子形状', printing: '印刷版本', bag_type: '袋型', process: '加工工艺',
}
export function materialAttributes(row: Pick<MaterialRequirement, 'material_selection_snapshot' | 'bom_attributes'>): MaterialAttribute[] {
  const snapshot = row.material_selection_snapshot
  if (snapshot?.schema_version === 1 && snapshot.attributes) {
    return [
      ...Object.entries(snapshot.attributes).map(([key, value]) => ({ key, label: attributeLabels[key] || key, value })),
      ...(snapshot.color_card ? [{ key: 'color_card', label: '色卡', value: snapshot.color_card }] : []),
      ...(snapshot.color_code ? [{ key: 'color_code', label: '色号', value: snapshot.color_code }] : []),
    ].filter(field => String(field.value).trim())
  }
  return row.bom_attributes || []
}

// 整单装配的管材没有产品归属。优先读取实物类别，旧单沿用领料接口的分色标记。
export function assemblySection(row: MaterialRequirement) {
  if (row.line_type === 'RAW') return row.section_code === 'PACKAGING' ? 'PACKAGING' : 'RAW'
  const snapshot = row.conversion_snapshot
  const kind = snapshot?.public_identity?.identity_snapshot?.semi_kind || row.component_kind
  if (kind === 'PIPE' || snapshot?.kind === 'SEMI_PIPE_PIECES') return 'PIPE'
  if (kind) return kind === 'SEWN_PART' ? 'SEWN_PART' : 'OTHER'
  return row.product_color_option ? 'SEWN_PART' : 'PIPE'
}

export function assemblySections(rows: MaterialRequirement[]) {
  const groups: Record<string, MaterialRequirement[]> = {}
  for (const row of rows) (groups[assemblySection(row)] ??= []).push(row)
  const labels = { RAW: '原材料', PACKAGING: '包材', PIPE: '管材', SEWN_PART: '车缝部位', OTHER: '其他半成品' }
  return Object.entries(labels).filter(([key]) => groups[key]).map(([key, label]) => ({ key, label, rows: groups[key]! }))
}

export function materialCardIdentity(row: Pick<MaterialRequirement, 'line_type' | 'specification' | 'material' | 'color' | 'material_selection_snapshot' | 'bom_attributes'>) {
  const attributes = Object.fromEntries(materialAttributes(row).map(field => [field.key, field.value.trim()]))
  const catalog = row.material_selection_snapshot?.schema_version === 1 && row.line_type === 'RAW'
  const unique = (values: (string | undefined)[]) => [...new Set(values.filter((v): v is string => Boolean(v)))]
  const dimension = (value: string) => /^\d+(?:\.\d+)?(?:\s*[*xX×]\s*\d+(?:\.\d+)?)+(?:\s*(?:mm|cm|m|毫米|厘米|米))?$/i.test(value)
    ? value.replace(/\s*[*xX×]\s*/g, '×') : value
  // 目录原材料的规格是全部属性的拼接；半成品的规格另含实物切长。
  const primary = catalog ? unique([
    attributes.size, attributes.specification, attributes.section_size, attributes.fabric_spec, attributes.model,
    attributes.thread, attributes.tube_size, attributes.shape,
    ...['width', 'thickness', 'length'].filter(key => attributes[key]).map(key => `${attributeLabels[key]} ${attributes[key]}`),
  ]).map(dimension) : []
  const specification = unique(primary).join(' / ') || row.specification?.trim() || attributes.specification || ''
  const colors = row.color?.trim() || attributes.color || attributes.spray_color || attributes.hardware_color
    || attributes.plastic_color || attributes.fabric_color_name || attributes.accessory_color || attributes.packaging_color
  const description = unique([attributes.material || row.material?.trim(), attributes.surface_finish, attributes.finish, colors])
    .filter(value => !specification.split(' / ').includes(value)).join(' · ')
  return { specification, description }
}

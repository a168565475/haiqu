import type {
  BomDetail,
  BomLine,
  BomLineInput,
  BomSection,
  BomSectionInput,
  BomSectionType,
  TaskPipeAllowance,
} from '@/types/bom'
import { bomCatalogCategories } from '@/components/products/materialSelection'
import { componentMaterialValue } from '@/utils/bomComposition'
import { pipePlan, pipePlanForBomLine } from '@/utils/materialFlow'
import { pipePurchaseIdentity } from './pipePurchaseIdentity'

export interface FixedSectionDefinition {
  title: string
  section_type: BomSectionType
}

export function fabricSourceLabel(source: BomLineInput) {
  const parts = [source.part_name, source.specification]
  for (const [field, label] of [['material', '材质'], ['color', '颜色'], ['width', '门幅']] as const) {
    const value = componentMaterialValue(source, [], field)
    if (value !== '—') parts.push(`${label} ${value}`)
  }
  return parts.filter(Boolean).join(' · ')
}

export function selectedSourceLabel(sources: BomLineInput[], key: unknown, fallback: string) {
  const source = sources.find(line => (line.id || line.client_key) === key)
  return source ? fabricSourceLabel(source) : fallback
}

export const fixedSectionDefinitions: FixedSectionDefinition[] = [
  { title: '管材类', section_type: 'PROFILE' },
  { title: '五金件', section_type: 'ACCESSORY' },
  { title: '塑料件类', section_type: 'ACCESSORY' },
  { title: '辅料类', section_type: 'FABRIC' },
  { title: '面料类', section_type: 'FABRIC' },
  { title: '包材类', section_type: 'ACCESSORY' },
  { title: '裁剪明细', section_type: 'FABRIC' },
]

export function createDraftKey() {
  if (globalThis.crypto?.randomUUID) return globalThis.crypto.randomUUID()
  const bytes = new Uint8Array(16)
  if (globalThis.crypto?.getRandomValues) globalThis.crypto.getRandomValues(bytes)
  else for (let index = 0; index < bytes.length; index += 1) bytes[index] = Math.floor(Math.random() * 256)
  bytes[6] = ((bytes[6] || 0) & 0x0f) | 0x40
  bytes[8] = ((bytes[8] || 0) & 0x3f) | 0x80
  const hex = Array.from(bytes, (value) => value.toString(16).padStart(2, '0')).join('')
  return `${hex.slice(0, 8)}-${hex.slice(8, 12)}-${hex.slice(12, 16)}-${hex.slice(16, 20)}-${hex.slice(20)}`
}

export function blankLine(defaultUnit = ''): BomLineInput {
  return {
    client_key: createDraftKey(),
    category: '', material: '', part_name: '', specification: '', raw_material: '', length_value: '',
    unit_consumption: '', total_consumption: '', unit: defaultUnit, hardness: '', original_material_length: '',
    branch_count: '', budget_quantity: '', inventory_quantity: '', weight_grams: '', cut_piece_quantity: '',
    purchase_consumption: '', source_order_quantity: '', total_purchase_quantity: '', notes: '',
    tube_shape: '', tube_diameter: '', tube_thickness: '', tube_coating_color: '',
    coating_unit_area_sqm: '', purchase_unit_weight_kg: '', long_material_unit_weight_kg: '', tube_cut_piece_count: '',
    source_inventory_material_id: null,
    source_raw_material_id: null, hardware_material_number: '', hardware_color: '', hardware_flow_unit: '',
    unit_material_weight_kg: '', powder_coating_color: '', powder_coating_unit_area_sqm: '',
    plastic_material_number: '', plastic_color: '',
    source_packaging_material_id: null, packaging_material_number: '', packaging_color: '', units_per_box: '',
    source_cutting_material_id: null, cutting_material_number: '', cutting_item_type: '',
    cutting_item_type_display: '', cutting_category: '', cutting_color: '', images: [],
    draft_key: '', draft_images: [],
    source_accessory_product_name_id: null, source_accessory_specification_id: null,
    source_accessory_color_id: null, source_accessory_material_id: null, accessory_color: '',
    source_fabric_material_id: null, source_fabric_specification_id: null,
    source_fabric_width_id: null, source_product_color_id: null, fabric_width: '',
    fabric_color_card: '', fabric_color_code: '', fabric_color_name: '',
  }
}

/** 新加后只填了一半就保存的行；旧单和导入的行带有原表内容，不算 */
export function neverFinished(line: BomLine) {
  return Boolean(line.unfinished) && !Object.keys(line.raw_values ?? {}).length
}

export function editableLine(line: BomLine): BomLineInput {
  return {
    ...(line.unfinished ? { material_selection: line.material_selection, never_finished: neverFinished(line) } : {}),
    purchase_required: line.purchase_required ?? true,
    component_kind: line.component_kind || '',
    parent_part_id: line.parent_part_id || null,
    pieces_per_part: line.pieces_per_part ?? null,
    parts_per_product: line.parts_per_product ?? null,
    material_catalog_id: line.material_catalog_id,
    material_catalog_archived: line.material_catalog_archived,
    material_quantity: line.material_quantity,
    material_selection_snapshot: line.material_selection_snapshot,
    id: line.id,
    category: line.category,
    material: line.material,
    part_name: line.part_name,
    specification: line.specification,
    raw_material: line.raw_material,
    length_value: line.length_value,
    unit_consumption: line.unit_consumption,
    total_consumption: line.total_consumption,
    unit: line.unit,
    hardness: line.hardness,
    original_material_length: line.original_material_length,
    branch_count: line.branch_count,
    budget_quantity: line.budget_quantity,
    inventory_quantity: line.inventory_quantity,
    weight_grams: line.weight_grams,
    cut_piece_quantity: line.cut_piece_quantity,
    purchase_consumption: line.purchase_consumption,
    source_order_quantity: line.source_order_quantity,
    total_purchase_quantity: line.total_purchase_quantity,
    notes: line.notes,
    tube_shape: line.tube_shape,
    tube_diameter: line.tube_diameter,
    tube_thickness: line.tube_thickness,
    tube_coating_color: line.tube_coating_color,
    manual_tube_metrics: line.manual_tube_metrics ?? false,
    coating_unit_area_sqm: line.coating_unit_area_sqm,
    purchase_unit_weight_kg: line.purchase_unit_weight_kg,
    long_material_unit_weight_kg: line.long_material_unit_weight_kg || '',
    tube_cut_piece_count: line.tube_cut_piece_count,
    purchase_allowance_mode: line.purchase_allowance_mode || undefined,
    purchase_allowance_rule: line.purchase_allowance_rule || undefined,
    purchase_allowance_custom_bar_count: line.purchase_allowance_custom_bar_count == null ? undefined : String(line.purchase_allowance_custom_bar_count),
    source_purchase_allowance_percent: line.source_purchase_allowance_percent ?? line.raw_values?.source_purchase_allowance_percent,
    source_raw_bar_length_m: line.source_raw_bar_length_m ?? line.raw_values?.source_raw_bar_length_m,
    source_inventory_material_id: line.source_inventory_material_id || null,
    fabric_source_line_id: line.fabric_source_line_id || null,
    fabric_meters_per_set: line.fabric_meters_per_set || null,
    cutting_pieces_per_set: line.cutting_pieces_per_set ?? null,
    fabric_meters_per_piece: line.fabric_meters_per_piece ?? null,
    cutting_sets_per_product: line.cutting_sets_per_product ?? null,
    source_raw_material_id: line.source_raw_material_id || null,
    hardware_material_number: line.hardware_material_number || '',
    hardware_color: line.hardware_color || '',
    hardware_flow_unit: line.hardware_flow_unit || '',
    unit_material_weight_kg: line.unit_material_weight_kg || '',
    hardware_weight_mode: line.hardware_weight_mode,
    hardware_weight_input: line.hardware_weight_input ? { ...line.hardware_weight_input } : undefined,
    hardware_weight_snapshot: line.hardware_weight_snapshot ? JSON.parse(JSON.stringify(line.hardware_weight_snapshot)) : undefined,
    hardware_weight_saved: line.hardware_weight_mode === 'AUTO' && line.hardware_weight_input && line.hardware_weight_snapshot
      ? { input_key: JSON.stringify({ ...line.hardware_weight_input, material: line.material, specification: line.specification }), unit_material_weight_kg: line.unit_material_weight_kg }
      : undefined,
    powder_coating_color: line.powder_coating_color || '',
    powder_coating_unit_area_sqm: line.powder_coating_unit_area_sqm || '',
    plastic_material_number: line.plastic_material_number || '',
    plastic_color: line.plastic_color || '',
    source_packaging_material_id: line.source_packaging_material_id || null,
    packaging_material_number: line.packaging_material_number || '',
    packaging_color: line.packaging_color || '',
    units_per_box: line.units_per_box || '',
    source_cutting_material_id: line.source_cutting_material_id || null,
    cutting_material_number: line.cutting_material_number || '',
    cutting_item_type: line.cutting_item_type || '',
    cutting_item_type_display: line.cutting_item_type_display || '',
    cutting_category: line.cutting_category || '',
    cutting_color: line.cutting_color || '',
    images: [...(line.images || [])],
    draft_key: '',
    draft_images: [],
    source_accessory_product_name_id: line.source_accessory_product_name_id || null,
    source_accessory_specification_id: line.source_accessory_specification_id || null,
    source_accessory_color_id: line.source_accessory_color_id || null,
    source_accessory_material_id: line.source_accessory_material_id || null,
    accessory_color: line.accessory_color || '',
    source_fabric_material_id: line.source_fabric_material_id || null,
    source_fabric_specification_id: line.source_fabric_specification_id || null,
    source_fabric_width_id: line.source_fabric_width_id || null,
    source_product_color_id: line.source_product_color_id || null,
    fabric_width: line.fabric_width || '',
    fabric_color_card: line.fabric_color_card || '',
    fabric_color_code: line.fabric_color_code || '',
    fabric_color_name: line.fabric_color_name || '',
  }
}

export function editableSection(section: BomSection): BomSectionInput {
  const lines = section.lines.map((line) => {
    const editable = editableLine(line)
    if (section.section_type === 'PROFILE') {
      if (!editable.unit) editable.unit = 'PCS'
      editable.tube_cut_piece_count = String(editable.tube_cut_piece_count || '').trim()
    }
    return editable
  })
  return {
    id: section.id,
    section_type: section.section_type,
    title: section.title,
    lines,
  }
}

export function defaultTubeSection(): BomSectionInput {
  return { section_type: 'PROFILE', title: '管材类', lines: [] }
}

export function emptyFixedSection(definition: FixedSectionDefinition): BomSectionInput {
  return definition.section_type === 'PROFILE'
    ? defaultTubeSection()
    : { section_type: definition.section_type, title: definition.title, lines: [] }
}

export function matchingFixedTitle(section: BomSectionInput, usedTitles: Set<string>) {
  if (section.section_type === 'PROFILE') return '管材类'
  const title = section.title.replace(/\s+/g, '')
  const keywordMatches = [
    { title: '裁剪明细', pattern: /裁剪|裁片/ },
    { title: '塑料件类', pattern: /塑料/ },
    { title: '包材类', pattern: /包材|包装/ },
    { title: '五金件', pattern: /五金|配件/ },
    { title: '面料类', pattern: /面料|面辅料/ },
    { title: '辅料类', pattern: /辅料/ },
  ]
  const keywordMatch = keywordMatches.find((item) => item.pattern.test(title) && !usedTitles.has(item.title))
  if (keywordMatch) return keywordMatch.title
  const candidates = section.section_type === 'FABRIC'
    ? ['面料类', '辅料类', '裁剪明细']
    : ['五金件', '塑料件类', '包材类']
  return candidates.find((candidate) => !usedTitles.has(candidate)) || section.title
}

export function fixedTitleFromLine(line: BomLineInput, fallbackTitle: string) {
  if (line.source_cutting_material_id || line.cutting_material_number || /裁剪|裁片/.test(line.category)) return '裁剪明细'
  if (line.source_packaging_material_id || line.packaging_material_number || line.units_per_box || /包材|包装/.test(line.category)) return '包材类'
  if (line.hardware_material_number || /五金/.test(line.category)) return '五金件'
  if (line.plastic_material_number || /塑料/.test(line.category)) return '塑料件类'
  if (line.source_fabric_material_id || line.fabric_width || line.fabric_color_card || line.fabric_color_code || line.fabric_color_name || /面料/.test(line.category)) return '面料类'
  if (line.source_accessory_product_name_id || line.source_accessory_material_id || line.accessory_color || /辅料/.test(line.category)) return '辅料类'
  return fallbackTitle
}

export function withFixedSections(sourceSections: BomSection[]) {
  const usedTitles = new Set<string>()
  const fixedOrder = new Map(fixedSectionDefinitions.map((item, index) => [item.title, index]))
  const sectionByTitle = new Map<string, BomSectionInput>()
  for (const sourceSection of sourceSections) {
    const section = editableSection(sourceSection)
    const fixedTitle = matchingFixedTitle(section, usedTitles)
    if (!fixedOrder.has(fixedTitle)) continue
    usedTitles.add(fixedTitle)
    const canonicalSection: BomSectionInput = {
      ...section,
      title: fixedTitle,
      lines: [...(sectionByTitle.get(fixedTitle)?.lines || [])],
    }
    sectionByTitle.set(fixedTitle, canonicalSection)
    for (const [index, line] of section.lines.entries()) {
      // 归档待核、选档快照或导入计划已明确分区。不能凭颜色、门幅把带色织带改成面料。
      const knownSection = sourceSection.lines[index]?.unfinished || line.material_catalog_archived || sourceSection.lines[index]?.raw_values?.import_plan
        || line.material_selection_snapshot?.category_key === bomCatalogCategories[fixedTitle]
      const lineTitle = knownSection ? fixedTitle : fixedTitleFromLine(line, fixedTitle)
      const target = sectionByTitle.get(lineTitle)
      if (target) target.lines.push(line)
      else {
        const definition = fixedSectionDefinitions.find((item) => item.title === lineTitle)
        if (definition) sectionByTitle.set(lineTitle, { section_type: definition.section_type, title: lineTitle, lines: [line] })
      }
    }
  }
  for (const definition of fixedSectionDefinitions) {
    if (!sectionByTitle.has(definition.title)) sectionByTitle.set(definition.title, emptyFixedSection(definition))
  }
  const preserved = [...sectionByTitle.values()]
  return preserved.sort((left, right) => (
    (fixedOrder.get(left.title) ?? fixedSectionDefinitions.length)
    - (fixedOrder.get(right.title) ?? fixedSectionDefinitions.length)
  ))
}

export function number(value: string | number | null | undefined) {
  if (value === null || value === undefined || value === '') return '—'
  const parsed = Number(value)
  return Number.isFinite(parsed) ? new Intl.NumberFormat('zh-CN', { maximumFractionDigits: 4 }).format(parsed) : String(value)
}

export function decimalValuesEqual(leftValue: string | number, rightValue: string | number) {
  const left = decimalFraction(leftValue)
  const right = decimalFraction(rightValue)
  return Boolean(left && right && left.numerator * right.denominator === right.numerator * left.denominator)
}

export function decimalDifferenceText(value: string | number, baseline: string | number) {
  const current = decimalFraction(value)
  const base = decimalFraction(baseline)
  if (!current || !base) return '—'
  const numerator = current.numerator * base.denominator - base.numerator * current.denominator
  const denominator = current.denominator * base.denominator
  const difference = halfUpFixedText(numerator, denominator, 4).replace(/\.?0+$/, '') || '0'
  return `${numerator > 0n ? '+' : ''}${number(difference)}`
}

export type TubeCalculationKey =
  | 'total_consumption'
  | 'tube_cut_length_m'
  | 'suggested_purchase_meters'
  | 'suggested_purchase_weight_kg'
  | 'branch_count'
  | 'base_purchase_bar_count'
  | 'purchase_allowance_bar_count'
  | 'purchase_allowance_rule'
  | 'long_material_unit_weight_kg'
  | 'tube_unit_weight_kg'
  | 'long_material_total_weight_kg'

export interface DecimalFraction {
  numerator: bigint
  denominator: bigint
}

export function decimalFraction(value: string | number | null | undefined): DecimalFraction | null {
  const text = String(value ?? '').trim()
  const match = text.match(/^([+-]?)(\d*)(?:\.(\d*))?(?:[eE]([+-]?\d+))?$/)
  if (!match || (!match[2] && !match[3])) return null
  const exponent = Number(match[4] || 0)
  if (!Number.isInteger(exponent) || Math.abs(exponent) > 100) return null
  const fractionDigits = match[3] || ''
  const digits = `${match[2] || '0'}${fractionDigits}`.replace(/^0+(?=\d)/, '')
  let numerator = BigInt(digits || '0')
  let scaleDigits = fractionDigits.length - exponent
  if (scaleDigits < 0) {
    numerator *= 10n ** BigInt(-scaleDigits)
    scaleDigits = 0
  }
  if (match[1] === '-') numerator = -numerator
  return { numerator, denominator: 10n ** BigInt(scaleDigits) }
}

export function halfUpFixedText(numerator: bigint, denominator: bigint, fractionDigits: number) {
  if (denominator <= 0n || fractionDigits < 0) return ''
  const negative = numerator < 0n
  const absoluteNumerator = negative ? -numerator : numerator
  const factor = 10n ** BigInt(fractionDigits)
  const scaledNumerator = absoluteNumerator * factor
  const quotient = scaledNumerator / denominator
  const remainder = scaledNumerator % denominator
  const rounded = quotient + (remainder * 2n >= denominator ? 1n : 0n)
  const whole = rounded / factor
  const fraction = fractionDigits ? `.${String(rounded % factor).padStart(fractionDigits, '0')}` : ''
  return `${negative && rounded !== 0n ? '-' : ''}${whole}${fraction}`
}

export function calculationText(value: number | null, fractionDigits = 4, keepTrailingZeros = false) {
  if (value === null || !Number.isFinite(value)) return '—'
  const fraction = decimalFraction(value)
  if (!fraction) return '—'
  const text = halfUpFixedText(fraction.numerator, fraction.denominator, fractionDigits)
  return keepTrailingZeros ? text : text.replace(/\.?0+$/, '')
}

export function supportsTubeFormula(line: BomLineInput): boolean {
  return ['圆', '圆管', '方', '方管', '矩形', '矩形管', '椭圆', '椭圆管', '扁圆', '扁圆管'].includes(String(line.tube_shape || '').trim())
}

export function manualTubeMetricError(line: BomLineInput): string {
  if (!line.manual_tube_metrics && supportsTubeFormula(line)) return ''
  for (const [field, label] of (line.manual_tube_metrics ? [['coating_unit_area_sqm', '喷塑单支面积'], ['purchase_unit_weight_kg', '单支重量']] as const : [])) {
    const text = String(line[field] ?? '').trim()
    const value = decimalFraction(text)
    if (text.length > 100 || !/^(?:\d+(?:\.\d{1,4})?|\.\d{1,4})$/.test(text) || !value || value.numerator < 0n
      || value.numerator * 10000n > 9999999999999999n * value.denominator) {
      return `请填写有效的${label}，范围为 0 至 999999999999.9999，最多保留 4 位小数。`
    }
  }
  const longWeight = String(line.long_material_unit_weight_kg ?? '').trim()
  if (longWeight) {
    const value = decimalFraction(longWeight)
    if (longWeight.length > 100 || !/^(?:\d+(?:\.\d{1,4})?|\.\d{1,4})$/.test(longWeight) || !value || value.numerator <= 0n
      || value.numerator * 10000n > 9999999999999999n * value.denominator) {
      return '请填写有效的长料单重，须大于 0 且不超过 999999999999.9999，最多保留 4 位小数。'
    }
  }
  return ''
}

function orderPipeBasis(line: BomLineInput, bom: BomDetail, rows: BomLineInput[]): TaskPipeAllowance | undefined {
  const order = bom.pipe_allowance_order
  const selection = line.material_selection ?? line.material_selection_snapshot
  if (!order || order.product_count < 2 || line.purchase_allowance_mode !== 'AUTO' || line.purchase_required === false
    || selection?.scope === 'SPRAY' || selection?.processing_state === 'PROCESSED') return undefined
  if (order.position < order.product_count) return { deferred: true }
  const key = JSON.stringify(pipePurchaseIdentity(line))
  const matches = key === 'null' ? [line] : rows.filter(row => JSON.stringify(pipePurchaseIdentity(row)) === key)
  if (matches.find(row => row.purchase_allowance_mode === 'AUTO') !== line) return { deferred: true }
  const previous = bom.previous_pipe_purchases?.find(item => JSON.stringify(item.identity) === key)
  let base = previous?.base_bars ?? 0
  let credited = previous?.added_bars ?? 0
  const quantity = String(bom.order_quantity)
  for (const row of matches) {
    const saved = row.id ? bom.sections.flatMap(section => section.lines).find(item => item.id === row.id) : undefined
    const plan = pipePlanForBomLine(row, quantity, saved)
    const roots = plan?.base_purchase_bar_count ?? pipePlan(row.length_value || '', row.unit_consumption || '', row.tube_cut_piece_count || '', quantity)?.branch_count
    if (!plan || !roots) return { pending: true }
    base += Number(roots)
    if (row.purchase_allowance_mode !== 'AUTO') credited += Math.max(0, Number(plan.branch_count) - Number(roots))
  }
  return { base_bars: base, credited_bars: credited, pending: previous?.incomplete ?? false }
}

export function tubeCalculations(line: BomLineInput, bom: BomDetail | null, rows: BomLineInput[] = [line]): Record<TubeCalculationKey, string> {
  const savedLine = line.id ? bom?.sections.flatMap(section => section.lines).find(saved => saved.id === line.id) : undefined
  const basis = bom && bom.status !== 'VERIFIED' && bom.pipe_allowance_order ? orderPipeBasis(line, bom, rows) ?? null : savedLine?.task_pipe_allowance
  const plan = pipePlanForBomLine(line, String(bom?.order_quantity || ''), savedLine, basis)
  const purchase = basis?.pending ? null : plan
  const basePlan = pipePlan(line.length_value || '', line.unit_consumption || '', line.tube_cut_piece_count || '', String(bom?.order_quantity || ''))
  const baseRoots = plan?.base_purchase_bar_count ?? basePlan?.branch_count
  const allowanceRoots = plan?.purchase_allowance_bar_count ?? (plan && baseRoots ? String(BigInt(plan.branch_count) - BigInt(baseRoots)) : undefined)
  const metrics = line.tube_calculation_preview
  const unchanged = savedLine && ['tube_shape', 'tube_diameter', 'tube_thickness', 'length_value', 'tube_cut_piece_count'].every(
    key => String(line[key as keyof BomLineInput] ?? '') === String(savedLine[key as keyof typeof savedLine] ?? ''),
  )
  const savedLength = savedLine?.source_raw_bar_length_m ?? savedLine?.raw_values?.source_raw_bar_length_m ?? ''
  const sameBarLength = line.source_raw_bar_length_m === undefined || line.source_raw_bar_length_m === savedLength
  const longWeight = line.manual_tube_metrics || !supportsTubeFormula(line) ? line.long_material_unit_weight_kg : metrics?.long_material_unit_weight_kg ?? (unchanged && sameBarLength ? savedLine.long_material_unit_weight_kg : '')
  const unitWeight = line.manual_tube_metrics ? line.purchase_unit_weight_kg : metrics?.purchase_unit_weight_kg ?? (unchanged && savedLine.raw_values?.tube_formula_snapshot ? savedLine.purchase_unit_weight_kg : '')
  return {
    total_consumption: plan?.total_consumption || '—', tube_cut_length_m: plan?.tube_cut_length_m || '—',
    branch_count: purchase?.branch_count || '—', suggested_purchase_meters: purchase?.suggested_purchase_meters || '—',
    base_purchase_bar_count: plan && baseRoots ? baseRoots : '—',
    purchase_allowance_bar_count: basis?.pending ? '待补' : allowanceRoots ?? '—',
    purchase_allowance_rule: purchase?.purchase_allowance_rule || '',
    long_material_unit_weight_kg: longWeight || '—',
    tube_unit_weight_kg: unitWeight || '—',
    long_material_total_weight_kg: calculationText(purchase && longWeight ? Number(purchase.branch_count) * Number(longWeight) : null),
    suggested_purchase_weight_kg: calculationText(purchase && longWeight ? Number(purchase.branch_count) * Number(longWeight) : null),
  }
}

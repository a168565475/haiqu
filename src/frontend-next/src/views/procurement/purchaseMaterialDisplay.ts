import { materialAttributeFields, materialSpecificationValue, type MaterialAttributeSource } from '@/utils/materialAttributes'
import { materialCategory } from '@/utils/receiptMaterialTables'

type PurchaseMaterial = MaterialAttributeSource & {
  section_type?: string; section_type_snapshot?: string
  section_title?: string; section_title_snapshot?: string
  category?: string; category_snapshot?: string
}

function present(value?: string | null) {
  const text = value?.trim() ?? ''
  return ['/', '-', '—'].includes(text) ? '' : text
}

function distinct(values: (string | null | undefined)[], separator: string) {
  return [...new Set(values.map(present).filter(Boolean))].join(separator)
}

export function purchaseMaterialCategory(source: PurchaseMaterial) {
  const section = source.material_attributes_snapshot
  const sectionType = source.section_type || source.section_type_snapshot || section?.section_type
  const category = materialCategory({ ...source, section_type: sectionType,
    section_title: source.section_title || source.section_title_snapshot || section?.section_title })
  return category === 'OTHER' ? source.material_selection_snapshot?.template_key || sectionType || '' : category
}

function savedFields(source: PurchaseMaterial) {
  return new Map(materialAttributeFields(source).map(field => [field.key, present(field.value)]))
}

function nameParts(source: PurchaseMaterial) {
  const fields = savedFields(source)
  const name = present(source.part_name || source.part_name_snapshot) || fields.get('part_name') || source.material_name
  const material = fields.get('material') || source.material || source.material_snapshot
  const category = purchaseMaterialCategory(source)
  const detail = category === 'TUBE' ? fields.get('shape') || fields.get('tube_shape')
    : category === 'HARDWARE' ? fields.get('surface_finish')
    : category === 'FABRIC' ? fields.get('finish') || fields.get('fabric_coating') : ''
  return { name: name || source.raw_material || source.raw_material_snapshot, material, detail }
}

export function purchaseMaterialName(source: PurchaseMaterial, baseName = source.part_name || source.material || source.raw_material || '未命名物料') {
  const { name, material, detail } = nameParts(source)
  return distinct([name, material, detail], ' + ') || baseName
}

/** 品名和材质分两列时用：材质里带管材形状、五金表面处理、面料涂层 */
export function purchaseMaterialColumns(source: PurchaseMaterial) {
  const { name, material, detail } = nameParts(source)
  return { name: present(name) || '未命名物料', material: distinct([material, detail], ' + ') || '—' }
}

function tubeSpecification(source: PurchaseMaterial, fields: Map<string, string>) {
  const saved = fields.get('specification') || source.specification || source.specification_snapshot
  const diameter = fields.get('tube_diameter')
  const diameterSymbol = saved?.match(/^[ΦФφØ∅⌀]/)?.[0] || ''
  const size = fields.get('section_size') || (diameter && /^\d+(?:\.\d+)?$/.test(diameter) ? diameterSymbol + diameter : diameter)
  const thickness = fields.get('thickness') || fields.get('tube_thickness')
  if (!thickness && diameter && saved && /\d/.test(saved)) return saved
  if (size) return thickness ? `${size}*${thickness}` : size
  if (!thickness) return materialSpecificationValue(source)
  if (!saved || ['/', '-', '—'].includes(saved)) return `壁厚 ${thickness}`
  // 有些旧单只留下完整规格和单独的壁厚，没有独立截面尺寸。
  const lastDimension = saved.match(/[*×xX]\s*(\d+(?:\.\d+)?)\s*(?:mm|毫米)?$/i)?.[1]
  if (lastDimension && Number(lastDimension) === Number(thickness.replace(/\s*(mm|毫米)$/i, ''))) return saved
  return `${saved}*${thickness}`
}

function withWidth(specification: string, width: string, label: string) {
  if (!width) return specification
  // 旧 BOM 曾把门幅附在规格最后，例如「210D / 1.5」。
  const prefix = /^(?:门幅|幅宽|宽度|宽)\s*[:：]?\s*/
  let value = width.replace(prefix, '')
  const parts = specification.split(/\s*[/／]\s*/)
  const tail = parts[parts.length - 1] || ''
  const dimension = /^(\d+(?:\.\d+)?)\s*(mm|cm|m|毫米|厘米|米)?$/i
  const old = tail.replace(prefix, '').match(dimension)
  const current = value.match(dimension)
  if (prefix.test(tail) || tail === value || (old && current && Number(old[1]) === Number(current[1]))) {
    parts.pop()
    if (old?.[2] && current && !current[2] && Number(old[1]) === Number(current[1])) value = tail.replace(prefix, '')
  }
  return [...parts.filter(Boolean), label + ' ' + value].join(' / ')
}

export function purchaseMaterialSpecification(source: PurchaseMaterial) {
  const fields = savedFields(source)
  const category = purchaseMaterialCategory(source)
  if (category === 'TUBE') return tubeSpecification(source, fields)
  const attributes = source.material_selection_snapshot?.attributes
  const projected = ['fabric_spec', 'specification', 'section_size', 'size', 'model', 'width']
    .map(key => attributes?.[key]).filter(Boolean).join(' / ')
  const saved = present(source.specification || source.specification_snapshot)
  const name = source.part_name || source.part_name_snapshot || fields.get('part_name')
  const specification = present(fields.get('fabric_spec') || fields.get('specification')) || (saved !== projected ? saved : '')
  const spec = specification === name ? '' : specification
  const size = fields.get('size')
  if (category === 'FABRIC') return withWidth(spec, fields.get('width') || fields.get('fabric_width') || '', '门幅') || '—'
  if (category === 'AUXILIARY' || category === 'TAPE' || category === 'COTTON' || category === 'AUXILIARY_GENERAL') {
    return withWidth(spec, fields.get('width') || '', '宽') || (fields.get('thickness') ? '厚度 ' + fields.get('thickness') : '—')
  }
  if (category === 'PLASTIC') {
    const tube = fields.get('tube_size')
    const fit = tube ? (tube.startsWith('适配') ? tube : '适配 ' + tube + (tube.endsWith('管') ? '' : ' 管')) : ''
    const description = spec || size || fields.get('model')
    return distinct([description === tube ? '' : description, fit], ' / ') || '—'
  }
  if (category === 'HARDWARE') return spec || distinct([fields.get('thread'), size], ' / ') || '—'
  if (['PACKAGING', 'CARTON', 'BAG', 'PACKAGING_GENERAL'].includes(category)) {
    return distinct([size, spec], ' / ') || fields.get('model') || '—'
  }
  return materialSpecificationValue(source)
}

export function purchaseMaterialColor(source: PurchaseMaterial, fallbackColor?: string) {
  const selected = source.material_selection_snapshot
  if (selected?.schema_version === 1) {
    return distinct([selected.color_card, selected.color_code, selected.attributes?.color || selected.color_name], ' / ') || present(fallbackColor) || '—'
  }
  // 普通采购行上的 color 和 product_color 都可能来自成品，只使用已保存的物料属性。
  const colors = (source.material_attributes_snapshot?.fields || [])
    .filter(field => ['颜色', '色卡', '色号'].includes(field.label))
    .map(field => field.value)
  return distinct(colors, ' / ') || present(fallbackColor) || '—'
}

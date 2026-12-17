import { materialAttributeFields } from '@/utils/materialAttributes'
import type { MaterialIssueLine } from '@/types/materialIssue'

export const isDirectLine = (line: Partial<MaterialIssueLine>) => (line.source_kind || line.conversion_snapshot?.source_kind) === 'CUTTING_DIRECT'
export const tooltipKeys = ['part_name', 'material', 'specification', 'hardware_color', 'plastic_color', 'fabric_color_name', 'accessory_color', 'packaging_color']
export const attributeFields = (row: Partial<MaterialIssueLine>) => row.material_catalog_id ? materialAttributeFields(row) : row.bom_attributes || []
const attributeValue = (row: Partial<MaterialIssueLine>, keys: string[], fallback = '') => {
  const field = attributeFields(row).find(item => keys.includes(item.key) && String(item.value || '').trim())
  return field?.value || fallback || '—'
}
export const materialValue = (row: Partial<MaterialIssueLine>) => attributeValue(row, ['material'], row.material || '')
export function specificationValue(row: Partial<MaterialIssueLine>, taskMaterials = false) {
  if (row.conversion_snapshot?.public_identity?.identity_snapshot?.semi_kind === 'PIPE' && row.specification) return row.specification
  if (taskMaterials && row.material_selection_snapshot?.attributes) {
    // 整单选料和超领核对都有独立的颜色、材质列，规格只保留其他实物属性。
    const details = attributeFields(row).filter(field => !['part_name', 'color', 'color_card', 'color_code', 'material', 'unit'].includes(field.key))
    return details.map(field => field.key === 'width' ? field.label + field.value : field.value).join(' / ') || '—'
  }
  return attributeValue(row, ['specification'], row.specification || '')
}
export const issueColor = (row: Partial<MaterialIssueLine>, preferActual = false) => {
  if (preferActual && row.color?.trim()) return row.color
  return attributeValue(row, ['color', 'hardware_color', 'plastic_color', 'fabric_color_name', 'accessory_color', 'packaging_color'], row.color || '')
}

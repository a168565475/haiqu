import type { BomLine, BomLineInput } from '@/types/bom'
import { pipePlan } from '@/utils/materialFlow'

function positiveDecimal(text: string) {
  if (!/^(?:\d+(?:\.\d*)?|\.\d+)$/.test(text) || !/[1-9]/.test(text)) return ''
  const [whole, fraction = ''] = text.split('.')
  return [whole!.replace(/^0+(?=\d)/, '') || '0', fraction.replace(/0+$/, '')].filter(Boolean).join('.')
}

function dimension(value = '') {
  const parts = value.toLowerCase().replace(/\s/g, '').replace(/(?:毫米|mm)$/, '').replace(/^[φфø∅⌀]+/, '').split(/[×x*]/).map(positiveDecimal)
  return parts.every(Boolean) ? parts.join('×') : ''
}

export function pipePurchaseIdentity(line: BomLineInput | BomLine): string[] | null {
  if (line.purchase_required === false) return null
  const meters = line.source_raw_bar_length_m || pipePlan(line.length_value || '', '1', line.tube_cut_piece_count || '', '1')?.tube_cut_length_m
    || ('raw_bar_length_m' in line ? line.raw_bar_length_m : '')
  const length = positiveDecimal(String(meters || '').trim())
  if (!length) return null
  if (line.material_catalog_id) {
    const selected = ('material_selection' in line && line.material_selection) || line.material_selection_snapshot
    if (!selected || selected.processing_state !== 'RAW' || selected.scope !== 'BASE') return null
    const attrs = selected.attributes
    const geometry = [attrs.material || '', attrs.shape || '', dimension(attrs.section_size), dimension(attrs.thickness)]
    if (!geometry.every(value => value && !['/', '-', '—'].includes(value))) return null
    const key = ['tube', ...geometry, length, attrs.color || '', selected.product_color_id || '', selected.color_card || '', selected.color_code || '']
    const catalogLength = attrs.length?.trim()
    if (catalogLength && positiveDecimal(catalogLength) !== length) key.push('catalog_length', positiveDecimal(catalogLength) || catalogLength)
    const grade = line.hardness?.trim()
    if (grade && !['/', '-', '—'].includes(grade)) key.push('hardness', grade)
    return key
  }
  return line.source_inventory_material_id ? ['stock', line.source_inventory_material_id, length] : null
}

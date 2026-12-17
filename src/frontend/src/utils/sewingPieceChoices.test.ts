import { describe, expect, it } from 'vitest'
import type { MaterialRequirement } from '@/types/materialIssue'
import { sewingPieceChoices } from './sewingPieceChoices'

function piece(id: string, label: string, changes: Partial<MaterialRequirement> = {}): MaterialRequirement {
  return {
    requirement_id: id, stock_item_id: 'stock-' + id, product_color_option: { id, label },
    line_type: 'SEMI', component_kind: 'CUT_PIECE', section_code: 'SEMI', stock_mode: 'PUBLIC_V2',
    material_number: '', material_name: '管套', parent_part_name: '椅面', material: '布料',
    specification: '13*13CM', color: label, unit: '片', completed_craft: '裁剪',
    required_quantity: '200', internal_issued_quantity: '0', outsourcing_issued_quantity: '0',
    order_remaining: '200', available_stock: '120', max_issue_quantity: '100', bom_version: 1,
    validation_errors: [], ...changes,
  }
}

describe('车缝裁片候选', () => {
  const navy = piece('navy', '藏青', { direct_available_quantity: '15' })
  const grey = piece('grey', '深灰', { available_stock: '50', max_issue_quantity: '40', direct_available_quantity: '25' })

  it('两色选一次，保留按色申请的原需求，公共库存和直交量分列合计', () => {
    const other = piece('other', '藏青', { material_name: '下贴' })
    const result = sewingPieceChoices([navy, other, grey])
    expect(result).toHaveLength(2)
    expect(result[0]).toMatchObject({
      requirement_id: 'navy', members: [navy, grey],
      colors: [{ label: '藏青', quantity: 120 }, { label: '深灰', quantity: 50 }],
      available_stock: '170', max_issue_quantity: '140', direct_available_quantity: '40',
    })
    expect(result[0]!.members![0]).toBe(navy)
    expect(result[1]).toBe(other)
    expect(navy.available_stock).toBe('120')
    expect(sewingPieceChoices([grey])[0]).toBe(grey)
  })

  it('不同款色共用一批白色裁片时只展示一份库存，保留实物色，直交量仍各自统计', () => {
    const common = { material: '珍珠棉', conversion_snapshot: { kind: 'PUBLIC_SEMI', public_identity: { identity_key: 'white' } } }
    const [choice] = sewingPieceChoices([
      { ...navy, ...common, specification: '未知', color: '藏青款 · 白色' },
      { ...grey, ...common, specification: '', color: '白色', available_stock: '120', max_issue_quantity: '100' },
    ])
    expect(choice).toMatchObject({ available_stock: '120', max_issue_quantity: '100', direct_available_quantity: '40' })
    expect(choice!.colors?.map(color => color.label)).toEqual(['藏青款 · 白色', '深灰款 · 白色'])
  })

  it('不跨部位、材质、规格、工序或单位合并，同色多条也不猜配对', () => {
    for (const difference of [
      { parent_part_name: '扶手' }, { material: '网布' }, { specification: '13*16CM' },
      { completed_craft: '丝印' }, { processing_status: '待丝印' }, { unit: '套' },
    ]) {
      const rows = [navy, { ...grey, ...difference }]
      expect(sewingPieceChoices(rows)).toEqual(rows)
    }
    const duplicate = { ...navy, requirement_id: 'navy-other', stock_item_id: 'separate' }
    expect(sewingPieceChoices([navy, grey, duplicate])).toEqual([navy, grey, duplicate])
  })
})

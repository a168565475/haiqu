import { describe, expect, it } from 'vitest'
import type { MaterialSelectionSnapshot } from '@/types/materialCatalog'
import { purchaseMaterialColor, purchaseMaterialName, purchaseMaterialSpecification } from './purchaseMaterialDisplay'

type Row = Parameters<typeof purchaseMaterialName>[0]

function selection(name: string, category: string, template: string, attributes: Record<string, string>) {
  const snapshot: MaterialSelectionSnapshot = { schema_version: 1, catalog_id: '1', catalog_version: '1',
    category_key: category, template_key: template, name, display_name: name, scope: 'BASE',
    processing_state: 'RAW', processing_stage: 'RAW', unit_id: '1', unit_name: '个', attributes }
  return { material_selection_snapshot: snapshot }
}

describe('采购物料信息、规格、颜色分列', () => {
  it.each<[Row, string, string, string]>([
    [selection('交叉管', 'TUBE', 'TUBE', { material: '铁-硬管', shape: '上圆管', section_size: '22', thickness: '0.8' }),
      '交叉管 + 铁-硬管 + 上圆管', '22*0.8', '—'],
    [selection('螺栓', 'HARDWARE', 'HARDWARE', { material: '碳钢', surface_finish: '镀锌', specification: 'M6*30', color: '银色' }),
      '螺栓 + 碳钢 + 镀锌', 'M6*30', '银色'],
    [selection('脚套', 'PLASTIC', 'PLASTIC', { material: 'PP', tube_size: 'Φ22', color: '黑色' }),
      '脚套 + PP', '适配 Φ22 管', '黑色'],
    [selection('布料', 'FABRIC', 'FABRIC', { material: 'PU', finish: 'PU', fabric_spec: '210D', width: '1.5 米', color: '蓝色' }),
      '布料 + PU', '210D / 门幅 1.5 米', '蓝色'],
    [selection('包边带', 'AUXILIARY', 'TAPE', { material: '涤纶', width: '2.3 厘米', color: '白色' }),
      '包边带 + 涤纶', '宽 2.3 厘米', '白色'],
    [selection('PE袋', 'PACKAGING', 'BAG', { material: 'PE', size: '108*79', color: '无颜色' }),
      'PE袋 + PE', '108*79', '无颜色'],
  ])('展示 %s 的三个字段', (row, name, spec, color) => {
    expect([purchaseMaterialName(row), purchaseMaterialSpecification(row), purchaseMaterialColor(row)])
      .toEqual([name, spec, color])
  })

  it('旧面料沿用已存门幅及颜色，不重复拼接规格里的宽度', () => {
    const row = { part_name_snapshot: '布料', section_title_snapshot: '面料类',
      material_attributes_snapshot: { fields: [
        { key: 'specification', label: '规格', value: '300*300D / 1.5' },
        { key: 'fabric_width', label: '门幅', value: '1.5' },
        { key: 'fabric_color_card', label: '色卡', value: '黄秀' },
        { key: 'fabric_color_code', label: '色号', value: '19' },
        { key: 'fabric_color_name', label: '颜色', value: '深灰' },
      ] }, color: '成品红色' }
    expect(purchaseMaterialSpecification(row)).toBe('300*300D / 门幅 1.5')
    expect(purchaseMaterialColor(row)).toBe('黄秀 / 19 / 深灰')
    row.material_attributes_snapshot.fields[1]!.value = '1.50 米'
    expect(purchaseMaterialSpecification(row)).toBe('300*300D / 门幅 1.50 米')
  })

  it('网布按所选面料分区显示门幅，尺寸单位沿用记录', () => {
    const row = selection('网布', 'FABRIC', 'AUXILIARY_GENERAL', { material: '涤纶', width: '150cm', specification: '粗孔' })
    expect(purchaseMaterialSpecification(row)).toBe('粗孔 / 门幅 150cm')
  })

  it('普通采购的成品色不会成为物料色，样品有明确行色时可沿用', () => {
    const row = { color: '成品红色', product_color: '成品红色' }
    expect(purchaseMaterialColor(row)).toBe('—')
    expect(purchaseMaterialColor(row, '样品料蓝色')).toBe('样品料蓝色')
    const material = selection('布料', 'FABRIC', 'FABRIC', { color: '灰色' })
    Object.assign(material.material_selection_snapshot, { color_card: '黄秀', color_code: '19' })
    expect(purchaseMaterialColor(material, '旧色')).toBe('黄秀 / 19 / 灰色')
  })

  it('旧包材的尺寸和通用规格均可读，同一尺寸只显示一次', () => {
    const row = { part_name_snapshot: '纸箱', section_type_snapshot: 'PACKAGING', specification_snapshot: '20×30',
      material_attributes_snapshot: { fields: [{ key: 'size', label: '尺寸', value: '20×30' }] } }
    expect(purchaseMaterialSpecification(row)).toBe('20×30')
    expect(purchaseMaterialSpecification({ ...row, specification_snapshot: 'A型' })).toBe('20×30 / A型')
  })
})

import { describe, expect, it } from 'vitest'
import { issuePipePlan, issueQuantityError, issueSelectedQuantityError, issueSetQuantity, sewingSetQuantity } from './materialIssueQuantities'
import type { MaterialRequirement } from '@/types/materialIssue'

const pipe = { line_type: 'RAW', unit: '支', max_issue_quantity: '99999999999999',
  conversion_snapshot: { kind: 'PIPE', pieces_per_bar: 6, raw_bar_length_m: '3.05' } } as MaterialRequirement
describe('生产领料计量', () => {
  it('分色单耗先换算再相加，缺张数或用量时不把部分结果当成合计', () => {
    const row = { ...pipe, unit: '米', product_color_options: [
      { id: 'a', label: '深灰', quantity_per_set: '0.11115' },
      { id: 'b', label: '藏青', quantity_per_set: '0.21005' },
      { id: 'c', label: '宝蓝', quantity_per_set: null },
    ] }
    expect(sewingSetQuantity(row, { a: '1', b: '1' })).toBe('0.3213')
    expect(sewingSetQuantity(row, { a: '1', b: '' })).toBeNull()
    expect(sewingSetQuantity(row, { b: '2', c: '10' })).toBeNull()
    expect(sewingSetQuantity(row, { a: '10' })).toBe('1.1115')
  })
  it('包材按实际单位领用，整件规格不允许小数，计长规格可部分领取', () => {
    const item = { ...pipe, section_code: 'PACKAGING', unit: '个', conversion_snapshot: { kind: 'PACKAGING', integer_required: true } }
    expect(issueQuantityError('1.5', item)).toContain('整数')
    expect(issueQuantityError('2', item)).toBe('')
    expect(issueQuantityError('1.5', { ...item, unit: '米', conversion_snapshot: { kind: 'PACKAGING', integer_required: false } })).toBe('')
  })
  it('按单套净用量精确计算，包装按各自装量向上取整，缺少用量留给人工填写', () => {
    expect(issueSetQuantity({ quantity_per_set: '1.2345' }, 400)).toBe('493.8')
    expect(issueSetQuantity({ quantity_per_set: '0.123456' }, 400)).toBe('49.3824')
    expect(issueSetQuantity({ quantity_per_set: '0', packaging_sets_per_unit: ['12', '12'] }, 400)).toBe('68')
    expect(issueSetQuantity({ quantity_per_set: '0.25', packaging_sets_per_unit: ['2.5'] }, 6)).toBe('4.5')
    expect(issueSetQuantity({ quantity_per_set: null }, 400)).toBeNull()
    expect(issueSetQuantity({ quantity_per_set: '1' }, null)).toBeNull()
  })
  it('车间裁片直交独立校验产出额度，不能借用库存或把直交加入库存合计', () => {
    const stock = { requirement_id: 'stock', stock_item_id: 'piece', line_type: 'SEMI', component_kind: 'CUT_PIECE',
      unit: '片', stock_mode: 'PUBLIC_V2', source_kind: 'STOCK', max_issue_quantity: '5', direct_available_quantity: '20' } as MaterialRequirement
    const direct = { ...stock, requirement_id: 'direct', source_kind: 'CUTTING_DIRECT' as const }
    expect(issueSelectedQuantityError('5', stock, [stock, direct], { stock: '5', direct: '20' })).toBe('')
    expect(issueSelectedQuantityError('20', direct, [stock, direct], { stock: '5', direct: '20' })).toBe('')
    expect(issueQuantityError('21', direct)).toContain('可领上限')
    expect(issueQuantityError('6', stock)).toContain('可领上限')
    expect(issueQuantityError('1.5', direct)).toContain('正整数')
  })
  it('公共原料同档案不同库存身份分别校验，不能合并不同规格铆钉', () => {
    const row = { requirement_id: 'one', stock_item_id: 'rivet-catalog', line_type: 'RAW', unit: '个',
      stock_mode: 'PUBLIC_V2', max_issue_quantity: '48',
      conversion_snapshot: { kind: 'CATALOG', public_identity: { identity_key: 'rivet-4x35' } } } as MaterialRequirement
    const other = { ...row, requirement_id: 'two', max_issue_quantity: '192',
      conversion_snapshot: { kind: 'CATALOG', public_identity: { identity_key: 'rivet-4x25' } } } as MaterialRequirement
    expect(issueSelectedQuantityError('48', row, [row, other], { one: '48', two: '192' })).toBe('')
    expect(issueSelectedQuantityError('192', other, [row, other], { one: '48', two: '192' })).toBe('')
  })
  it('公共原料同库存身份仍合计，不能借不同部位超领', () => {
    const row = { requirement_id: 'one', stock_item_id: 'catalog-one', line_type: 'RAW', unit: '个',
      stock_mode: 'PUBLIC_V2', max_issue_quantity: '48',
      conversion_snapshot: { kind: 'CATALOG', public_identity: { identity_key: 'same-stock' } } } as MaterialRequirement
    const other = { ...row, requirement_id: 'two' }
    expect(issueSelectedQuantityError('30', row, [row, other], { one: '30', two: '19' })).toContain('合计申请数量')
    expect(issueSelectedQuantityError('30', row, [row, other], { one: '30', two: '18' })).toBe('')
  })
  it('超过BOM剩余但未超过可用库存时允许普通材料和半成品领用', () => {
    for (const line_type of ['RAW', 'SEMI'] as const) {
      const row = { requirement_id: 'one', stock_item_id: 'stock', line_type, unit: '支',
        stock_mode: 'PUBLIC_V2', max_issue_quantity: '30', order_remaining: '0',
        component_order_remaining: '0', conversion_snapshot: { kind: 'PUBLIC_SEMI', component_identity: 'part' } } as MaterialRequirement
      expect(issueSelectedQuantityError('25', row, [row], { one: '25' })).toBe('')
      expect(issueSelectedQuantityError('31', row, [row], { one: '31' })).toContain('可领上限')
    }
  })
  it('同部位不同加工状态按各自库存，合计不受BOM建议量限制', () => {
    const row = { requirement_id: 'one', stock_item_id: 'uncoated', line_type: 'SEMI', unit: '支',
      stock_mode: 'PUBLIC_V2', max_issue_quantity: '30', order_remaining: '10',
      component_order_remaining: '10', conversion_snapshot: { kind: 'PUBLIC_SEMI', component_identity: 'part' } } as MaterialRequirement
    const other = { ...row, requirement_id: 'two', stock_item_id: 'coated' }
    expect(issueSelectedQuantityError('25', row, [row, other], { one: '25', two: '25' })).toBe('')
  })
  it('不同部位共用同一实物库存时合计不超过扣占用后的可用量', () => {
    const row = { requirement_id: 'one', stock_item_id: 'shared', line_type: 'SEMI', unit: '支',
      stock_mode: 'PUBLIC_V2', max_issue_quantity: '30', conversion_snapshot: { kind: 'PUBLIC_SEMI' } } as MaterialRequirement
    const other = { ...row, requirement_id: 'two' }
    expect(issueSelectedQuantityError('20', row, [row, other], { one: '10', two: '15' })).toContain('合计申请数量')
    expect(issueSelectedQuantityError('15', row, [row, other], { one: '20', two: '15' })).toBe('')
  })
  it('不同切割支数按相同根长库存合计，其他根长独立', () => {
    const row = { ...pipe, requirement_id: 'one', stock_item_id: 'pipe', max_issue_quantity: '60' }
    const other = { ...row, requirement_id: 'two', max_issue_quantity: '40',
      conversion_snapshot: { ...row.conversion_snapshot!, pieces_per_bar: 4 } }
    expect(issueSelectedQuantityError('36', row, [row, other], { one: '36', two: '20' })).toContain('合计申请数量')
    expect(issueSelectedQuantityError('30', row, [row, other], { one: '30', two: '20' })).toBe('')
    other.conversion_snapshot.raw_bar_length_m = '4.05'
    expect(issueSelectedQuantityError('60', row, [row, other], { one: '60', two: '40' })).toBe('')
  })
  it('逐批次支转根米并保留两位精度', () => {
    expect(issuePipePlan('600', pipe)).toEqual({ error: '', bars: '100', meters: '305.00' })
    expect(issuePipePlan('12', pipe).meters).toBe('6.10')
  })
  it('非整根和小数支不能自动取整', () => {
    for (const value of ['7', '6.5', '0', '-6', 'Infinity', '1e3']) expect(issuePipePlan(value, pipe).error).not.toBe('')
  })
  it('原材料管材必须在提交前按整根倍数校验', () => {
    expect(issueQuantityError('5', pipe)).toBe('申请支数必须为 6 的正整数倍（每根可切 6 支）。')
    expect(issueQuantityError('6', pipe)).toBe('')
  })
  it('大数量不通过浮点数计算', () => {
    expect(issuePipePlan('99999999999996', pipe).meters).toBe('50833333333331.30')
  })
  it('裁片半成品仍按正整数套领取', () => {
    const fabric = { ...pipe, line_type: 'SEMI', unit: '套', conversion_snapshot: { kind: 'SEMI' } } as MaterialRequirement
    expect(issueQuantityError('5', fabric)).toBe('')
    expect(issueQuantityError('1.5', fabric)).not.toBe('')
  })
  it('管材半成品库存十二支可领取五支，不受旧整根快照限制', () => {
    const semiPipe = { ...pipe, line_type: 'SEMI', unit: '支', max_issue_quantity: '12', conversion_snapshot: { kind: 'SEMI_PIPE', pieces_per_bar: 6, raw_bar_length_m: '3.05' } } as MaterialRequirement
    expect(issueQuantityError('5', semiPipe)).toBe('')
    expect(issueQuantityError('6', semiPipe)).toBe('')
    expect(issueQuantityError('12', semiPipe)).toBe('')
    for (const value of ['0', '-1', '5.5', '13', 'Infinity', '1e1']) {
      expect(issueQuantityError(value, semiPipe)).not.toBe('')
    }
  })
  it('管材半成品领取不依赖当前 BOM 每根切割支数或原材料长度', () => {
    const semiPipe = { ...pipe, line_type: 'SEMI', unit: '支', max_issue_quantity: '12', conversion_snapshot: { kind: 'SEMI_PIPE' } } as MaterialRequirement
    expect(issueQuantityError('5', semiPipe)).toBe('')
    expect(issueQuantityError('5', { ...semiPipe, conversion_snapshot: undefined })).toBe('')
  })
  it('已知管材半成品身份即使历史单位不是支仍只允许正整数', () => {
    for (const kind of ['SEMI_PIPE', 'SEMI_PIPE_PIECES']) {
      const semiPipe = { ...pipe, line_type: 'SEMI', unit: 'PCS', max_issue_quantity: '12', conversion_snapshot: { kind } } as MaterialRequirement
      expect(issueQuantityError('5', semiPipe)).toBe('')
      expect(issueQuantityError('5.5', semiPipe)).not.toBe('')
    }
  })
  it('普通材料保留四位小数，限制当前可领量', () => {
    const raw = { ...pipe, unit: '米', max_issue_quantity: '1.1000', conversion_snapshot: { kind: 'FABRIC' } } as MaterialRequirement
    expect(issueQuantityError('1.0001', raw)).toBe('')
    expect(issueQuantityError('1.1001', raw)).not.toBe('')
    expect(issueQuantityError('1.00001', raw)).not.toBe('')
  })
})

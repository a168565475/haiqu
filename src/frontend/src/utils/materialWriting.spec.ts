import { describe, expect, it } from 'vitest'
import { displayWriting, sameWriting } from './materialWriting'

// 与后端 apps/material_catalog/tests/test_writing.py 用同一组例子，两边规则不能走样
describe('物料写法统一', () => {
  it.each([
    ['Φ25', '∅25'], ['Ф 25×1.2', '∅25*1.2'], ['ø19 x 1.0', '∅19*1.0'], ['⌀5X32', '∅5*32'], ['１９ｍｍ', '19mm'],
    ['  600D   牛津布 ', '600D 牛津布'], ['30*40（含接头）\n按图加工', '30*40(含接头)\n按图加工'],
    ['XL', 'XL'], ['PU x 2', 'PU x 2'], ['10cm', '10cm'],
  ])('%j 存成 %j', (typed, stored) => {
    expect(displayWriting(typed)).toBe(stored)
    expect(displayWriting(stored)).toBe(stored)
  })

  it('形状里单独一个直径符号就是圆管', () => {
    expect(displayWriting('Φ', 'shape')).toBe('圆管')
    expect(displayWriting('方管', 'shape')).toBe('方管')
  })

  it.each([['19mm', '19'], ['19 MM', '19'], ['19毫米', '19'], ['1.20', '1.2'], ['1.0', '1'], ['Φ25×1.20mm', '∅25*1.2'],
    ['pvc', 'PVC'], ['20mm*30mm', '20x30']])('%s 和 %s 是同一个', (left, right) => {
    expect(sameWriting(left, right)).toBe(true)
  })

  it.each([['19cm', '19'], ['100', '10'], ['1.02', '1.2'], ['19', '190'], ['M6', '6']])('%s 和 %s 不是同一个', (left, right) => {
    expect(sameWriting(left, right)).toBe(false)
  })
})

import { mount } from '@vue/test-utils'
import { describe, expect, it } from 'vitest'
import TaskColorSummary from './TaskColorSummary.vue'

const first = { name: '扶手椅', color: '藏青', specification: '大号', material: '网布', quantity: '1800.0000', unit: '片' }
const global = { stubs: {
  ElTooltip: { template: '<div><slot /><slot name="content" /></div>' },
  ElTag: { template: '<span><slot /></span>' },
} }

describe('整单分色明细', () => {
  it('首色和角标保持一行，按分款列出凭证和实际数量', () => {
    const products = [{ ...first, voucher: 'F1' }, { ...first, color: '深灰', quantity: '0.0000', voucher: 'F2' }]
    const wrapper = mount(TaskColorSummary, { props: { products, quantityLabel: '发出数量', showMaterial: true }, global })
    expect(wrapper.get('.product-list-summary__label').text()).toBe('藏青 / 网布')
    expect(wrapper.get('.product-list-summary__count').text()).toBe('+1')
    expect(wrapper.findAll('th').map(cell => cell.text())).toEqual(['颜色', '材质', '发出数量', '分款凭证号'])
    expect(wrapper.findAll('td').map(cell => cell.text())).toEqual(['藏青', '网布', '1800 片', 'F1', '深灰', '网布', '0 片', 'F2'])
  })

  it('不同产品或规格展示产品信息，缺少数量保留未知', async () => {
    const wrapper = mount(TaskColorSummary, { props: { products: [first] }, global })
    expect(wrapper.find('.product-list-summary__count').exists()).toBe(false)
    await wrapper.setProps({ products: [first, { ...first, specification: '小号', quantity: '' }] })
    expect(wrapper.findAll('th').map(cell => cell.text())).toEqual(['产品', '规格', '颜色', '材质', '数量'])
    expect(wrapper.findAll('tbody .numeric').map(cell => cell.text())).toEqual(['1800 片', '—'])
  })
})

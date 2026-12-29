import { shownCells } from './shownCells.testSupport'
import { flushPromises, mount } from '@vue/test-utils'
import ElementPlus, { ElSelect } from 'element-plus'
import { expect, it } from 'vitest'
import type { SewingGroupRecord, SewingMaterialOption } from '@/types/sewingPlanOperations'
import SewingGroupMaterials from './SewingGroupMaterials.vue'

it('共用辅料按整单物料累计各次发出，回货和同名其他规格分开', async () => {
  const webbing: SewingMaterialOption = { material_key: '20mm', material_number: '', name: '织带', specification: '20mm',
    material: '涤纶', color: '黑', unit: '米', zones: [], blockers: [], available_stock: '10' }
  function record(id: string, quantity: string, kind: SewingGroupRecord['record_kind'] = 'DISPATCH'): SewingGroupRecord {
    return { id, record_number: id, record_kind: kind, business_date: '2026-12-04', client_request_id: id,
      can_correct: true, remark: '', products: [], materials: [{ id, material_key: '20mm', name: '织带', unit: '米',
        quantity, zone_id: 'z', zone_name: '辅料区', factory_id: id, factory_name: id }] }
  }
  const first = record('甲厂', '7.1023'), second = record('乙厂', '1.2001')
  const wrapper = mount(SewingGroupMaterials, { props: { options: [webbing, { ...webbing, material_key: '30mm', specification: '30mm' }],
    records: [first, second, record('回货', '80', 'RECEIPT')], factories: [], disabled: false },
    global: { stubs: { ReceiptQuantityInput: true, ElInput: true, ElSelect: true, ElOption: true, ElButton: true } } })
  const headers = wrapper.findAll('th').map(header => header.text())
  expect(headers).toContain('已外发')
  expect(headers).not.toContain('单位')
  expect(wrapper.get('tbody tr').findAll('td')[headers.indexOf('可用库存')]!.text()).toBe('10 米')
  const amounts = () => shownCells(wrapper.get('table')).map(cells => cells[headers.indexOf('已外发')]!)
  expect(amounts()).toEqual(['8.3024 米', '0 米'])
  await wrapper.setProps({ records: [second] })
  expect(amounts()).toEqual(['1.2001 米', '0 米'])
  wrapper.unmount()
})

it('实发气泡分别核对库区结存和扣除占用后的整单可用量，分行合计保留四位小数', async () => {
  const material: SewingMaterialOption = {
    material_key: 'binding', material_number: '', name: '包边带', specification: '2.3cm', material: '丙纶',
    color: '黑', unit: '米', blockers: [], available_stock: '0',
    zones: [{ zone_id: 'a', zone_name: '三楼', warehouse_id: 'fabric', warehouse_name: '辅料仓', available_quantity: '9000' }],
  }
  const wrapper = mount(SewingGroupMaterials, { props: {
    options: [material], factories: [{ id: 'f', name: '车缝厂', remark: '' }], records: [], disabled: false,
  }, global: { plugins: [ElementPlus] } })
  try {
    const quantities = () => wrapper.findAll('input[aria-label="包边带辅料实发数量"]')
    await quantities()[0]!.setValue('1')
    expect(quantities()[0]!.attributes('aria-description')).toContain('扣除占用后可发 0 米')
    expect(wrapper.vm.collect()).toBeNull()
    await wrapper.setProps({ options: [{ ...material, available_stock: '0.3',
      zones: [{ ...material.zones[0]!, available_quantity: '0.1' }, { ...material.zones[0]!, zone_id: 'b', zone_name: '四楼' }] }] })
    await wrapper.get('button.el-button').trigger('click')
    const zones = wrapper.findAllComponents(ElSelect).filter(item => item.find('input[aria-label="包边带辅料库区"]').exists())
    expect(zones).toHaveLength(2)
    zones[0]!.vm.$emit('update:modelValue', 'a')
    zones[1]!.vm.$emit('update:modelValue', 'b')
    await flushPromises()
    await quantities()[0]!.setValue('0.1001')
    expect(quantities()[0]!.attributes('aria-description')).toContain('当前库区可发 0.1 米')
    await quantities()[0]!.setValue('0.1')
    await quantities()[1]!.setValue('0.2001')
    expect(wrapper.vm.collect()).toBeNull()
    expect(quantities()[1]!.attributes('aria-description')).toContain('扣除占用后可发 0.3 米')
    await quantities()[1]!.setValue('0.2')
    expect(wrapper.vm.collect()?.map(row => row.quantity)).toEqual(['0.1', '0.2'])
  } finally { wrapper.unmount() }
})

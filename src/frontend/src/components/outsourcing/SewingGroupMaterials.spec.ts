import { mount } from '@vue/test-utils'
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
    global: { stubs: { ElInput: true, ElSelect: true, ElOption: true, ElButton: true } } })
  const headers = wrapper.findAll('th').map(header => header.text())
  expect(headers).toContain('已外发')
  const amounts = () => wrapper.findAll('tbody tr').map(row => row.findAll('td')[headers.indexOf('已外发')]!.text())
  expect(amounts()).toEqual(['8.3024', '0'])
  await wrapper.setProps({ records: [second] })
  expect(amounts()).toEqual(['1.2001', '0'])
  wrapper.unmount()
})

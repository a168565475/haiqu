import { flushPromises, shallowMount } from '@vue/test-utils'
import { AxiosError } from 'axios'
import ElementPlus, { ElCheckbox, ElInput, ElMessage, ElSelect } from 'element-plus'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import * as api from '@/api/inventory'
import type { DirectReceivingLine } from '@/types/inventory'
import DirectReceivingPicker from './DirectReceivingPicker.vue'
import MaterialPurchaseInboundView from './MaterialPurchaseInboundView.vue'

const route = vi.hoisted(() => ({ name: 'material-purchase-direct-inbound', params: { taskId: 'task' }, query: { material_section: 'HARDWARE' } }))
const push = vi.hoisted(() => vi.fn())
vi.mock('vue-router', () => ({ useRoute: () => route, useRouter: () => ({ push }) }))
vi.mock('@/stores/auth', () => ({ useAuthStore: () => ({
  user: { id: 7 }, initialized: true, identityReady: true, identityGeneration: 0, identityRequestGeneration: 0,
  hasPermission: (permission: string) => permission === 'inventory.receive_material',
}) }))
vi.mock('@/api/inventory', () => ({
  fetchDirectReceivingTasks: vi.fn(), fetchDirectReceivingLines: vi.fn(), createDirectMaterialReceiving: vi.fn(),
  fetchMaterialReceivingOptions: vi.fn(), fetchEligibleMaterialPurchaseOrders: vi.fn(), fetchEligibleMaterialLinesWithVersion: vi.fn(),
  createMaterialReceiving: vi.fn(), createSampleMaterialReceiving: vi.fn(),
}))

const material: DirectReceivingLine = {
  id: 'merged', part_name: '螺丝', category: '五金件', unit: '个', demand_quantity: '200', purchased_quantity: '',
  received_quantity: '4', suggested_supplier_category: 'HARDWARE', supplier_id: null, suggested_warehouse_id: 'wh',
  line_number: 1, section_title: '', section_type: '', material: '', raw_material: '', supplier_name: '',
  specification: '', pinyin_search: '', supplier_totals: [],
}
function details(lines: DirectReceivingLine[] = [material], etag = '"v1"', warnings: string[] = []) {
  vi.mocked(api.fetchDirectReceivingLines).mockResolvedValue({ etag, data: {
    task_number: 'SC-001', order_number: 'XS-001', material_section_display: '五金', inbounds: [], lines, warnings,
    suppliers: [
      { id: 'supplier', supplier_name: '五金厂', supplier_categories: ['HARDWARE', 'TUBE'] },
      { id: 'other', supplier_name: '布厂', supplier_categories: ['FABRIC'] },
    ],
  } })
}
type View = {
  rows: { supplierId: string; receivedQuantity: string; zoneId: string }[]
  selectedRows: View['rows']
  readyToSubmit: boolean; receiptCreated: boolean
  bulk: { warehouseId: string; zoneId: string }; applyBulkZone: () => void
  supplierOptions: (line: DirectReceivingLine) => { id: string }[]
  loadBase: () => Promise<void>; saveDraft: () => void; submitReceiving: () => Promise<void>
}
async function openForm() {
  const wrapper = shallowMount(MaterialPurchaseInboundView, { global: { plugins: [ElementPlus] } })
  await flushPromises()
  const vm = wrapper.vm as unknown as View
  const enter = (value: string) => wrapper.get('tbody tr').findComponent(ElInput).vm.$emit('update:modelValue', value)
  const supplier = (id: string) => wrapper.get('.supplier-cell').findComponent(ElSelect).vm.$emit('update:modelValue', id)
  return { wrapper, vm, enter, supplier }
}
describe('按任务直接入库', () => {
  beforeEach(() => {
    vi.resetAllMocks()
    localStorage.clear()
    route.params.taskId = 'task'
    route.query.material_section = 'HARDWARE'
    vi.spyOn(ElMessage, 'success').mockImplementation(() => ({ close: vi.fn() }))
    vi.mocked(api.fetchMaterialReceivingOptions).mockResolvedValue({
      warehouses: [{ id: 'wh', warehouse_number: 'WH', warehouse_name: '材料仓' }],
      zones: [{ id: 'zone', warehouse: 'wh', zone_name: '库区' }],
    })
    details()
  })
  afterEach(() => { vi.restoreAllMocks() })

  it('全部缺少单重时展开 BOM 行号与原因，不能提交空单', async () => {
    const reason = 'BOM-01 第2行 铆钉 缺少单重，无法按公斤换算件数'
    details([], '"v1"', [reason])
    const { wrapper, vm } = await openForm()
    expect(wrapper.get('details[open]').text()).toContain(reason)
    expect(vm.readyToSubmit).toBe(false)
    wrapper.unmount()
  })

  it('按任务号搜索后沿用接口可入库分区进入独立页签', async () => {
    vi.mocked(api.fetchDirectReceivingTasks).mockResolvedValue([{
      id: 'task', task_number: 'SC-001', order_number: 'XS-001', receiving_sections: [{ id: 'PACKAGING', name: '包材' }],
    }])
    const picker = shallowMount(DirectReceivingPicker, { props: { modelValue: true }, global: { plugins: [ElementPlus] } })
    const vm = picker.vm as unknown as { search: (key: string) => Promise<void>; chooseTask: (id: string) => void; open: (section: string) => void }
    await vm.search(' SC-001 ')
    expect(api.fetchDirectReceivingTasks).toHaveBeenLastCalledWith('SC-001')
    vm.chooseTask('task')
    vm.open('PACKAGING')
    expect(push).toHaveBeenCalledWith({ name: route.name, params: { taskId: 'task' }, query: { material_section: 'PACKAGING' } })
    picker.unmount()
  })

  it('无需采购单，按合并行显示真实累计和空采购量，在表内选供应商后可超需求入库，重试沿用同一请求', async () => {
    const { wrapper, vm, enter, supplier } = await openForm()
    expect(api.fetchDirectReceivingLines).toHaveBeenCalledWith('task', 'HARDWARE')
    expect(api.fetchEligibleMaterialPurchaseOrders).not.toHaveBeenCalled()
    expect(api.fetchEligibleMaterialLinesWithVersion).not.toHaveBeenCalled()
    expect(wrapper.get('.table-order-meta').text()).toContain('SC-001')
    const headers = wrapper.findAll('thead th').map(th => th.text())
    expect(headers).not.toContain('待收数量')
    expect(headers.slice(-8, -4)).toEqual(['需求数量', '采购数量', '累计已收', '本次到货数量'])
    expect(wrapper.findAll('tbody tr')).toHaveLength(1)
    expect(wrapper.findAll('tbody td').map(td => td.text()).slice(-8, -5)).toEqual(['200 个', '—', '4 个'])
    expect(vm.rows[0]).toMatchObject({ receivedQuantity: '', supplierId: '', zoneId: 'zone' })
    expect(vm.selectedRows).toHaveLength(0)
    expect(vm.supplierOptions(material).map(item => item.id)).toEqual(['supplier'])
    enter('250')
    expect(vm.selectedRows).toEqual([vm.rows[0]])
    expect(vm.readyToSubmit).toBe(false)
    supplier('supplier')
    expect(vm.readyToSubmit).toBe(true)
    expect(wrapper.find('.over-receipt-hint').exists()).toBe(false)
    vi.mocked(api.createDirectMaterialReceiving).mockRejectedValueOnce(new AxiosError('timeout', 'ECONNABORTED'))
    await Promise.all([vm.submitReceiving(), vm.submitReceiving()])
    expect(api.createDirectMaterialReceiving).toHaveBeenCalledTimes(2)
    const calls = vi.mocked(api.createDirectMaterialReceiving).mock.calls
    expect(calls[0]).toEqual(calls[1])
    expect(calls[0]).toEqual([{
      production_task_id: 'task', material_section: 'HARDWARE', inbound_date: expect.any(String), remark: '', client_request_id: expect.any(String),
      items: [{ line_key: 'merged', supplier_id: 'supplier', zone_id: 'zone', received_quantity: '250', remark: '' }],
    }, '"v1"'])
    expect(api.createMaterialReceiving).not.toHaveBeenCalled()
    expect(vm.receiptCreated).toBe(true)
    expect(push).toHaveBeenCalledWith({ name: 'purchase-inbounds' })
    wrapper.unmount()
  })

  it('各组都不显示勾选框，只提交填写了到货数量的物料，清空即排除', async () => {
    details([{ ...material, supplier_id: 'supplier' }, { ...material, id: 'fabric', category: '面料', supplier_id: 'supplier' }])
    const { wrapper, vm, enter } = await openForm()
    const tables = wrapper.findAll('table.receiving-table')
    expect(tables).toHaveLength(2)
    expect(wrapper.findComponent(ElCheckbox).exists()).toBe(false)
    expect(wrapper.text()).not.toContain('勾选')
    for (const table of tables) {
      expect(table.get('th').text()).toBe('序号')
      expect(table.findAll('col')).toHaveLength(table.findAll('th').length)
      expect(table.findAll('td')).toHaveLength(table.findAll('th').length)
    }
    const second = tables[1]!.get('tbody tr').findComponent(ElInput)
    enter('6')
    second.vm.$emit('update:modelValue', '0')
    expect(vm.readyToSubmit).toBe(false)
    second.vm.$emit('update:modelValue', '8')
    await flushPromises()
    expect(wrapper.get('footer').text()).toContain('已填 2 项')
    expect(vm.readyToSubmit).toBe(true)
    enter('')
    await flushPromises()
    expect(wrapper.get('footer').text()).toContain('已填 1 项')
    expect(tables[0]!.get('tbody tr').text()).toContain('未填写')
    await vm.submitReceiving()
    expect(vi.mocked(api.createDirectMaterialReceiving).mock.calls[0]?.[0].items).toEqual([
      { line_key: 'fabric', supplier_id: 'supplier', zone_id: 'zone', received_quantity: '8', remark: '' },
    ])
    wrapper.unmount()
  })

  it('旧草稿中取消勾选的数量不自动入库，重新填写后可以提交', async () => {
    localStorage.setItem('direct-material-receiving-draft:v1:task:HARDWARE:user:7', JSON.stringify({
      taskId: 'task', materialSection: 'HARDWARE',
      rows: { merged: { receivedQuantity: '9', quantityInputUnit: '个', included: false, supplierId: 'supplier' } },
    }))
    const { wrapper, vm, enter } = await openForm()
    expect(vm.rows[0]).toMatchObject({ receivedQuantity: '', supplierId: 'supplier' })
    expect(vm.readyToSubmit).toBe(false)
    enter('3')
    expect(vm.readyToSubmit).toBe(true)
    wrapper.unmount()
  })

  it('草稿按任务和分区隔离，刷新保留手填，后补采购更新采购量并用新版本提交', async () => {
    const original = await openForm()
    original.enter('10')
    original.supplier('supplier')
    original.vm.saveDraft()
    original.wrapper.unmount()
    for (const [task, section] of [['task', 'PLASTIC'], ['task2', 'HARDWARE']]) {
      route.params.taskId = task
      route.query.material_section = section
      const other = await openForm()
      expect(other.vm.rows[0]).toMatchObject({ receivedQuantity: '', supplierId: '' })
      other.wrapper.unmount()
    }
    route.params.taskId = 'task'
    route.query.material_section = 'HARDWARE'
    const restored = await openForm()
    expect(restored.vm.rows[0]).toMatchObject({ receivedQuantity: '10', supplierId: 'supplier' })
    expect(restored.vm.selectedRows).toEqual([restored.vm.rows[0]])
    restored.enter('11')
    details([{ ...material, purchased_quantity: '2' }], '"v2"')
    await restored.vm.loadBase()
    expect(restored.vm.rows[0]?.receivedQuantity).toBe('11')
    expect(restored.wrapper.get('tbody tr').text()).toContain('2 个')
    await restored.vm.submitReceiving()
    expect(api.createDirectMaterialReceiving).toHaveBeenCalledWith(expect.anything(), '"v2"')
    expect(localStorage.length).toBe(0)
    restored.wrapper.unmount()
  })

  it('单一已购供应商自动带出，按根管材拒绝小数，允许超过采购数量', async () => {
    route.query.material_section = 'TUBE'
    details([{ ...material, category: '管材', raw_bar_length_m: '3.35', weight_unit: true, unit: 'KG',
      receipt_quantity_mode: 'ROOTS', supplier_id: 'supplier', suggested_supplier_category: 'TUBE', purchased_quantity: '2' }])
    const { wrapper, vm, enter } = await openForm()
    expect(vm.rows[0]?.supplierId).toBe('supplier')
    expect(wrapper.findAll('tbody td').map(td => td.text()).slice(-8, -5)).toEqual(['200 根', '2 根', '4 根'])
    enter('1.5')
    expect(vm.readyToSubmit).toBe(false)
    enter('7')
    expect(vm.readyToSubmit).toBe(true)
    await vm.submitReceiving()
    expect(vi.mocked(api.createDirectMaterialReceiving).mock.calls[0]?.[0].items).toEqual([{
      line_key: 'merged', supplier_id: 'supplier', zone_id: 'zone', received_bar_count: '7', raw_bar_length_m: '3.35', remark: '',
    }])
    wrapper.unmount()
  })

  it('同料多供应商仍只有一行，计重五金按公斤提交，批量库区只应用到已填行', async () => {
    const item = { ...material, purchased_quantity: '6', measurement_kind: 'HARDWARE_WEIGHT', quantity_unit: '片',
      demand_quantity: '8', unit_weight_kg: '0.001', unit: 'KG', suggested_warehouse_id: null, supplier_totals: [
        { supplier_id: 'a', supplier_name: '甲', purchased_quantity: '1', received_quantity: '1' },
        { supplier_id: 'b', supplier_name: '乙', purchased_quantity: '5', received_quantity: '3' },
      ] }
    vi.mocked(api.fetchDirectReceivingLines).mockResolvedValue({ etag: '"v3"', data: {
      task_number: 'SC-001', order_number: 'XS-001', material_section_display: '五金', inbounds: [],
      lines: [item, { ...material, id: 'not-selected', part_name: '其他', suggested_warehouse_id: null }],
      suppliers: item.supplier_totals.map(row => ({ ...row, id: row.supplier_id, supplier_categories: ['HARDWARE'] })),
    } })
    const { wrapper, vm, enter, supplier } = await openForm()
    expect(vm.rows).toHaveLength(2)
    expect(vm.rows[0]?.supplierId).toBe('')
    expect(wrapper.get('tbody tr').findAll('td').map(td => td.text()).slice(-8, -5)).toEqual(['8 kg', '6 kg', '4 kg'])
    supplier('b')
    enter('5.25')
    Object.assign(vm.bulk, { warehouseId: 'wh', zoneId: 'zone' })
    vm.applyBulkZone()
    expect(vm.rows[1]?.zoneId).toBe('')
    expect(vm.readyToSubmit).toBe(true)
    await vm.submitReceiving()
    expect(vi.mocked(api.createDirectMaterialReceiving).mock.calls[0]?.[0].items).toEqual([{
      line_key: 'merged', supplier_id: 'b', zone_id: 'zone', received_weight_kg: '5.25', remark: '',
    }])
    wrapper.unmount()
  })
})

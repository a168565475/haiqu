import { DOMWrapper, flushPromises, mount, shallowMount } from '@vue/test-utils'
import ElementPlus, { ElMessage, ElOption, ElSelect } from 'element-plus'
import { AxiosError, CanceledError } from 'axios'
import { useAuthStore } from '@/stores/auth'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import * as api from '@/api/tubeOutsourcing'
import * as receipts from '@/api/tubeReceipts'
import type { TubeMaterialRow, TubeOrderDetail, TubePlanPendingAction, TubePlanRecordCorrectionDraft, TubePlanRecordCorrectionInput, TubeSourceContext } from '@/types/tubeOutsourcing'
import TubeOutsourcingPlanDetail from './TubeOutsourcingPlanDetail.vue'
import SewingGroupPlanDetail from './SewingGroupPlanDetail.vue'
import * as groupApi from '@/api/sewingPlanOperations'
import type { SewingGroupRecord } from '@/types/sewingPlanOperations'
import ProcessingMaterialDetails from '@/components/inventory/ProcessingMaterialDetails.vue'
import type { MaterialSelectionSnapshot } from '@/types/materialCatalog'

vi.mock('@/stores/auth', async () => {
  const { reactive } = await import('vue')
  const state = reactive({ user: { id: 7 }, initialized: true, identityReady: true, identityGeneration: 1, identityRequestGeneration: 1 })
  return { useAuthStore: () => state }
})
const auth = useAuthStore()
function resetIdentity() { Object.assign(auth, { user: { id: 7 }, initialized: true, identityReady: true, identityGeneration: 1, identityRequestGeneration: 1 }) }
vi.mock('@/api/tubeOutsourcing', () => ({ fetchTubeOrder: vi.fn(), fetchTubeSource: vi.fn(), dispatchTubePlan: vi.fn(), receiveTubePlan: vi.fn(), correctTubePlanRecord: vi.fn(), findTubePlanRecordCorrection: vi.fn(), updateTubePlanQuantity: vi.fn() }))
vi.mock('@/api/sewingPlanOperations', () => ({ fetchSewingGroupMaterials: vi.fn(), postSewingOperation: vi.fn() }))
vi.mock('@/api/tubeReceipts', () => ({ fetchTubeReceiptPreview: vi.fn() }))
vi.mock('element-plus', async original => ({ ...await original<typeof import('element-plus')>(), ElMessage: { success: vi.fn() } }))

const line = { id: 'line-1', component_identity: 'part-1', part_name: '横管', factory_id: 'factory-1', factory_name: '加工厂', quantity: '900', price_unit: 'PIECE' as const, unit_area_sqm: null, line_area_sqm: null, unit_price: '0.25', planned_amount: '225', stock_quantity: null, meters: null, material: '钢', specification: 'Φ22', thickness: '1', cutting_length_mm: '400', raw_color: '本色', spray_color: '黑', pieces_per_bar: '10', raw_bar_length_m: '6', current_reported_minimum: null, operations: [], basis_blockers: [], bom_quantity: '1000', dispatched_quantity: '1200', received_quantity: '800', receivable_quantity: '400' }
const order: TubeOrderDetail = {
  id: 'plan-1', is_plan: true, order_number: 'WF-test', status: 'PROCESSING', version: 1, etag: 'v1', created: false, client_request_id: 'create-1', source_kind: 'PUBLIC_SEMI', source_label: '未喷塑半成品', schedule_product_id: 'schedule-1', product_line_id: 'product-1',
  planned_dispatch_date: '2026-10-29', expected_return_date: '2026-11-05', total_quantity: '900', total_stock_quantity: null, total_meters: null, total_area_sqm: null, planned_amount: '225', task_order_number: 'DD-test', task_number: 'SC-test', schedule_number: 'PC-test', product_number: 'CP-test', item_number: '', product_name: '测试产品', quantity: '500', unit: '把', color: '黑', zone_id: 'zone-1', zone_name: '未喷塑区', warehouse_name: '半成品仓', craft_name: '喷塑', remark: '', created_at: '', created_by_name: '', actual_dispatch_date: null, dispatched_at: null, dispatched_by_name: '', cancelled_at: null, cancelled_by_name: '', cancel_remark: '',
  permissions: { can_dispatch: true, can_receive: true, can_cancel: false }, lines: [line, { ...line, id: 'line-2', component_identity: 'part-2', part_name: '竖管', quantity: '100', bom_quantity: '100', dispatched_quantity: '0', received_quantity: '0', receivable_quantity: '0' }],
  plan_summary: { bom_quantity: '1100', planned_quantity: '1000', dispatched_quantity: '1200', received_quantity: '800', dispatch_progress: 109.1, receipt_progress: 72.7 }, dispatch_records: [], receipt_records: [],
  plan_options: { source_kinds: [{ value: 'PUBLIC_SEMI', label: '未喷塑半成品' }, { value: 'METAL', label: '金工直发' }], factories: [{ id: 'factory-1', name: '加工厂' }], zones: [{ id: 'zone-1', name: '未喷塑区', warehouse_id: 'warehouse-1', warehouse_name: '半成品仓', warehouse_type: 'SEMI_FINISHED' }] },
}
const auxiliarySnapshot: MaterialSelectionSnapshot = {
  schema_version: 1, catalog_id: 'aux-catalog', catalog_version: 'saved-version', name: '保存织带',
  category_key: 'AUXILIARY', template_key: 'AUXILIARY', scope: 'BASE', processing_state: 'RAW', processing_stage: 'RAW',
  unit_id: 'meter', unit_name: '米', attributes: { material: '涤纶', color: '黑色' }, display_name: '保存织带',
}
const key = 'tube-outsourcing-plan-action:v1:7:plan-1'
const sourceContext: TubeSourceContext = {
  ...order, inputs: [], source_revision: 'source-v1', task_id: 'task-1', specification: '测试规格', specification_display: '测试规格', material: '钢', image_file_id: null, image_url: '',
  ready: true, blockers: [], tasks: [], zones: order.plan_options!.zones, factories: order.plan_options!.factories,
  rows: order.lines.map(row => ({ ...row, bom_line_id: `bom-${row.id}`, order_required: row.bom_quantity!, stock_unit: '支', max_quantity: '2400', blockers: [] })),
}
function receivedResult(requestId: string): TubeOrderDetail {
  return { ...structuredClone(order), etag: 'v2', receipt_records: [{ id: 'receipt-1', client_request_id: requestId, receipt_number: 'RK-test', receipt_date: '2026-10-29', created_at: '', actor_name: '经办人', warehouse_id: 'warehouse-1', warehouse_name: '半成品仓', total_received_quantity: '200', lines: [{ order_line_id: 'line-1', component_identity: 'part-1', received_quantity: '200', zone_id: 'received-zone', zone_name: '喷塑区' }] }] }
}
function typedColumnOrder(): TubeOrderDetail {
  const value = structuredClone(order)
  Object.assign(value, { part_flow: true, sewing_inputs: true, source_kind: 'CUTTING', zone_id: null })
  value.permissions.can_edit_quantity = true
  value.lines = [{ ...value.lines[0]!, part_name: '床面', specification: '成形60*40cm', unit: '个', quantity: '100',
    component_source_materials: [
      { source_bom_line_id: 'fabric', name: '蓝面布', material: '涤纶', color: '蓝', color_code: 'B1', fabric_spec: '600D', width: '150', unit: '米' },
      { source_bom_line_id: 'lining', name: '红里布', material: '尼龙', color: '红', color_code: 'R1', fabric_spec: '210D', width: '140', unit: '米' },
    ] }]
  value.inputs = [{ component_identity: 'piece-1', bom_line_id: 'bom-piece-1', parent_component_identity: 'part-1',
    parent_name: '床面', part_name: '面片', specification: '裁片70*50cm', unit: '片', pieces_per_part: 2,
    target_quantity: '200', dispatched_quantity: '0', factory_id: 'factory-1', factory_name: '加工厂',
    component_source_materials: [value.lines[0]!.component_source_materials![0]!] }]
  value.planned_materials = [{ bom_line_id: 'bom-material-1', name: '计划织带', specification: '30mm',
    material: '涤纶', color: '黑', quantity: '3', unit: '卷', factory_id: 'factory-1', factory_name: '加工厂',
    material_selection_snapshot: { ...auxiliarySnapshot, attributes: { ...auxiliarySnapshot.attributes, size: '旧尺寸10mm' } } },
  { bom_line_id: 'old-material', name: '旧辅料', quantity: '2', unit: '个', factory_id: 'factory-1', factory_name: '加工厂' }]
  value.plan_options!.source_kinds = [{ value: 'CUTTING', label: '车间裁片直发' }]
  return value
}
interface ViewModel {
  hasDispatchQuantity: boolean
  warehouseId: string
  entries: Array<{ quantity: string; zone: string; factory: string }>
  materialEntries: Array<{ id: string; quantity: string; zone: string; factory: string }>
  mode: string; pending: TubePlanPendingAction | null; message: string; canReceive: boolean
  open: (kind: 'DISPATCH' | 'RECEIPT') => Promise<void>; submit: () => Promise<void>; postPending: () => Promise<void>
  close: () => void; reloadAction: () => Promise<void>
  loadSource: () => Promise<void>
  correctionActive: boolean; correctionRefreshRequired: boolean
  preparedCorrection: (order: TubeOrderDetail) => void
  submitCorrection: (input: TubePlanRecordCorrectionDraft, etag: string) => Promise<void>
  checkCorrection: () => Promise<void>
  quantityEditing: boolean; quantityValues: Record<string, string>; priceValues: Record<string, string>; quantityError: string; quantityRefreshRequired: boolean
  openQuantityEditor: () => Promise<void>; loadQuantityEditor: () => Promise<void>; closeQuantityEditor: () => void; saveQuantity: () => Promise<void>
}
const wrappers: ReturnType<typeof shallowMount>[] = []
async function mountPage(value = structuredClone(order), warehouse = true, props: { actionOnly?: boolean; entryAction?: string; blocked?: boolean } = {}, renderTables = false, renderStubDefaultSlot = false) {
  const wrapper = shallowMount(TubeOutsourcingPlanDetail, { props: { order: value, warehouse, ...props }, global: { plugins: [ElementPlus], renderStubDefaultSlot, stubs: {
    ProcessingMaterialDetails: { props: ['materials'], template: '<span><slot/></span>' },
    ComponentSourceMaterials: false,
    TubeOutsourcingDetailTable: !renderTables,
    TubeOutsourcingPlanRecords: { name: 'TubeOutsourcingPlanRecords', props: ['order', 'warehouse', 'blocked', 'busy', 'pending', 'writeBlocked', 'message', 'refreshRequired', 'requestConflict'], template: '<section><slot name="dispatch-action"/><slot name="receipt-action"/></section>' },
    ElButton: { props: ['disabled', 'loading'], template: '<button :disabled="disabled || loading"><slot/></button>' },
    ElDropdown: { name: 'ElDropdown', template: '<div><slot/></div>' },
    ElAlert: { name: 'ElAlert', props: ['title'], template: '<div role="alert">{{ title }}</div>' },
    AppWindowDialog: { props: ['modelValue', 'title', 'width', 'fullscreen'], template: '<section v-if="modelValue" :aria-label="title" :data-width="width" :data-fullscreen="fullscreen"><slot/><slot name="footer"/></section>' },
  } } })
  wrappers.push(wrapper); await flushPromises()
  return { wrapper, vm: wrapper.vm as unknown as ViewModel }
}
async function selectTubeStockSource(wrapper: ReturnType<typeof shallowMount>) {
  wrapper.getComponent({ name: 'ElDropdown' }).vm.$emit('command', 'PUBLIC_SEMI')
  await flushPromises()
  const zone = wrapper.getComponent(ElSelect)
  zone.vm.$emit('update:modelValue', 'zone-1')
  zone.vm.$emit('change', 'zone-1')
  await flushPromises()
}
function sewingDispatchAmounts(table: Pick<DOMWrapper<Element>, 'findAll' | 'get'>) {
  const headers = table.findAll('thead th').map(cell => cell.text())
  const cells = table.get('tbody tr').findAll('td')
  return ['需要外发', '已外发', '剩余待发'].map(label => {
    expect(headers).toContain(label)
    return cells[headers.indexOf(label)]!.text()
  })
}
beforeEach(() => {
  vi.resetAllMocks(); localStorage.clear(); resetIdentity()
  vi.mocked(api.fetchTubeSource).mockResolvedValue(structuredClone(sourceContext))
  vi.mocked(api.fetchTubeOrder).mockResolvedValue(structuredClone(order))
  vi.mocked(receipts.fetchTubeReceiptPreview).mockResolvedValue({ order: structuredClone(order), etag: 'v1', can_receive: true, blockers: [], actor_name: '经办人', today: '2026-10-29', warehouses: [{ id: 'warehouse-1', name: '半成品仓' }], zones: [{ id: 'received-zone', warehouse_id: 'warehouse-1', warehouse: '半成品仓', name: '喷塑区' }], receipt: null })
  vi.mocked(api.receiveTubePlan).mockImplementation(async (_, payload) => receivedResult(payload.client_request_id))
  vi.mocked(api.dispatchTubePlan).mockImplementation(async (_, payload) => {
    const batch = payload.batches ? payload.batches[0]! : payload
    return { ...structuredClone(order), etag: 'v2', dispatch_records: [{ id: 'dispatch-1', client_request_id: payload.client_request_id,
      order_number: 'WF-batch', actual_dispatch_date: payload.actual_dispatch_date, created_at: '', actor_name: '经办人',
      source_kind: batch.source_kind, zone_name: '未喷塑区', total_quantity: batch.lines[0]?.quantity || batch.inputs?.[0]?.quantity || '0',
      lines: batch.lines.map(item => ({ ...item, factory_name: '加工厂' })) }] }
  })
})
afterEach(() => { wrappers.splice(0).forEach(wrapper => wrapper.unmount()); vi.restoreAllMocks() })

describe('车间编辑委外总单计划数量', () => {
  it('部位只改单价也提交，保留行单位并阻止负价，不改管材原编辑契约', async () => {
    const value = structuredClone(order)
    value.part_flow = true; value.sewing_inputs = true; value.permissions.can_edit_quantity = true
    value.lines = [{ ...value.lines[0]!, part_name: '床面', unit: '个', quantity: '1400' },
      { ...value.lines[1]!, part_name: '外袋', unit: '件', unit_price: null }]
    vi.mocked(api.fetchTubeOrder).mockResolvedValue(value)
    vi.mocked(api.updateTubePlanQuantity).mockResolvedValue({ ...value, etag: 'priced-v2' })
    const { wrapper, vm } = await mountPage(value, false, {}, true)
    await vm.openQuantityEditor()
    expect(wrapper.text()).toContain('修改单价仅用于后续回货')
    vm.priceValues['line-1'] = '-1'; await vm.saveQuantity()
    expect(vm.quantityError).toContain('非负加工单价')
    expect(api.updateTubePlanQuantity).not.toHaveBeenCalled()
    vm.priceValues['line-1'] = '2.50'; vm.priceValues['line-2'] = '1.20'
    await vm.saveQuantity()
    expect(api.updateTubePlanQuantity).toHaveBeenCalledWith(value.id, { lines: [
      { order_line_id: 'line-1', quantity: '1400', unit_price: '2.50' },
      { order_line_id: 'line-2', quantity: '100', unit_price: '1.20' },
    ] }, 'v1')
  })
  function editableOrder() {
    const value = structuredClone(order); value.permissions.can_edit_quantity = true; value.etag = 'quantity-v2'
    value.lines[0]!.quantity = '1400'
    value.lines[0]!.purchase_reference = { quantity: '2000', unit: '支', purchased_quantity: '200', purchase_unit: '根', conversion_note: '按采购实际入库数量换算' }
    return value
  }
  it('仅车间有权限时显示编辑，打开取最新版本，未改数量不提交', async () => {
    const value = editableOrder(); vi.mocked(api.fetchTubeOrder).mockResolvedValue(value)
    const warehouse = await mountPage(value, true)
    expect(warehouse.wrapper.text()).not.toContain('编辑计划数量'); await warehouse.vm.openQuantityEditor()
    const forbidden = await mountPage(structuredClone(order), false)
    expect(forbidden.wrapper.text()).not.toContain('编辑计划数量'); await forbidden.vm.openQuantityEditor()
    expect(api.fetchTubeOrder).not.toHaveBeenCalled()
    const { wrapper, vm } = await mountPage(value, false, {}, true); await vm.openQuantityEditor()
    expect(api.fetchTubeOrder).toHaveBeenCalledWith(order.id, false)
    expect(wrapper.getComponent({ name: 'TubeOutsourcingPlanRecords' }).props('blocked')).toBe(true)
    const table = wrapper.findAllComponents({ name: 'TubeOutsourcingDetailTable' }).find(item => item.classes().includes('plan-quantity-table'))!
    const columns = table.props('columns') as Array<{ key: string; label: string; num?: boolean }>
    expect(columns.filter(item => ['purchase_reference', 'dispatched_quantity', 'quantity'].includes(item.key)).every(item => item.num)).toBe(true)
    expect(columns.find(item => item.key === 'purchase_reference')!.label).toBe('采购入库参考（支）')
    const detail = wrapper.getComponent({ name: 'TubeOutsourcingDetailTable' })
    expect(detail.text()).toContain('采购入库参考（支）'); expect(detail.text()).toContain('2,000')
    expect(table.text()).toContain('2,000'); expect(table.find('[title="按采购实际入库数量换算"]').exists()).toBe(true)
    expect(columns.some(item => /根|单价|金额/.test(item.label))).toBe(false)
    await vm.saveQuantity(); expect(vm.quantityEditing).toBe(false); expect(api.updateTubePlanQuantity).not.toHaveBeenCalled()
  })
  it.each(['2000', '0', null])('采购参考%s不禁用数量编辑或限制计划，只检查正整数及累计已发下限', async purchaseQuantity => {
    const value = editableOrder(); value.lines[1]!.quantity = '100'; value.lines[1]!.dispatched_quantity = '150'
    value.lines[0]!.purchase_reference!.quantity = purchaseQuantity
    vi.mocked(api.fetchTubeOrder).mockResolvedValue(value)
    const result = structuredClone(value); result.etag = 'quantity-v3'; result.lines[0]!.quantity = '2501'; result.lines[1]!.quantity = '160'
    vi.mocked(api.updateTubePlanQuantity).mockResolvedValue(result)
    const { wrapper, vm } = await mountPage(value, false, {}, true); await vm.openQuantityEditor(); await flushPromises()
    const inputs = wrapper.findAllComponents({ name: 'ElInput' })
    expect(inputs.find(item => item.attributes('aria-label') === '横管计划数量')!.props('disabled')).toBe(false)
    expect(inputs.find(item => item.attributes('aria-label') === '竖管计划数量')!.props('disabled')).toBe(false)
    for (const quantity of ['0', '1.5']) { vm.quantityValues['line-1'] = quantity; await vm.saveQuantity(); expect(vm.quantityError).toContain('正整数') }
    vm.quantityValues['line-1'] = '1199'; await vm.saveQuantity(); expect(vm.quantityError).toContain('不能小于累计已发')
    expect(api.updateTubePlanQuantity).not.toHaveBeenCalled()
    vm.quantityValues['line-1'] = '2501'; vm.quantityValues['line-2'] = '160'; await vm.saveQuantity()
    expect(api.updateTubePlanQuantity).toHaveBeenCalledWith(order.id, { lines: [{ order_line_id: 'line-1', quantity: '2501' }, { order_line_id: 'line-2', quantity: '160' }] }, 'quantity-v2')
    expect(wrapper.emitted('updated')!.at(-1)).toEqual([result]); expect(vm.quantityEditing).toBe(false)
  })
  it.each([412, undefined])('保存%s冲突或网络未知时保留填写，重新加载后才允许保存', async status => {
    const value = editableOrder(); vi.mocked(api.fetchTubeOrder).mockResolvedValue(value)
    const failure = status ? Object.assign(new AxiosError('版本变化'), { response: { status, data: { detail: '版本变化' } } }) : new Error('网络中断')
    vi.mocked(api.updateTubePlanQuantity).mockRejectedValueOnce(failure).mockResolvedValue({ ...value, etag: 'quantity-v4' })
    const { vm } = await mountPage(value, false); await vm.openQuantityEditor(); vm.quantityValues['line-1'] = '1500'
    await vm.saveQuantity(); expect(vm.quantityRefreshRequired).toBe(true); expect(vm.quantityValues['line-1']).toBe('1500')
    await vm.saveQuantity(); expect(api.updateTubePlanQuantity).toHaveBeenCalledTimes(1)
    vi.mocked(api.fetchTubeOrder).mockResolvedValue({ ...value, etag: 'quantity-v3' })
    await vm.loadQuantityEditor(); expect(vm.quantityValues['line-1']).toBe('1500'); await vm.saveQuantity()
    expect(api.updateTubePlanQuantity).toHaveBeenLastCalledWith(order.id, expect.anything(), 'quantity-v3')
  })
  it('关闭编辑后忽略迟到读取，不重新打开弹窗或更新总单', async () => {
    const value = editableOrder(); let resolve!: (result: TubeOrderDetail) => void
    vi.mocked(api.fetchTubeOrder).mockImplementationOnce(() => new Promise(done => { resolve = done }))
    const { wrapper, vm } = await mountPage(value, false); const opening = vm.openQuantityEditor(); vm.closeQuantityEditor()
    resolve(value); await opening
    expect(vm.quantityEditing).toBe(false); expect(wrapper.emitted('updated')).toBeUndefined()
  })
})

describe('委外总单分次收发', () => {
  it('车间详情将本厂部位紧排在委外部位上方，两表共用列且本厂没有外协结算金额', async () => {
    const value = typedColumnOrder()
    value.internal_sewing_parts = [{
      component_identity: 'internal-part', part_name: '外袋', specification: '190*63*42', unit: '套',
      factory_name: '本厂', quantity: 1200, bom_quantity: '1200', unit_price: '1.50', planned_amount: '1800.00', expected_return_date: '2026-12-09',
      component_source_materials: value.lines[0]!.component_source_materials,
    }]
    const { wrapper } = await mountPage(value, false, {}, true)
    const panels = wrapper.findAll('.plan-detail > section.panel')
    const index = panels.findIndex(panel => panel.find('h2').text() === '本厂车缝部位')
    expect(index).toBeGreaterThan(0)
    const internal = panels[index]!
    const external = panels[index + 1]!
    expect(external.get('h2').text()).toBe('委外部位')
    const headers = internal.findAll('thead th').map(cell => cell.text())
    expect(headers).toEqual(external.get('.plan-parts-table').findAll('thead th').map(cell => cell.text()))
    const cells = internal.findAll('tbody td').map(cell => cell.text())
    expect(Object.fromEntries(headers.map((name, i) => [name, cells[i]]))).toMatchObject({
      部位: '外袋', 规格: '190*63*42', 单位: '套', 计划加工厂: '本厂', 预计回货日期: '2026-12-09', BOM需求: '1200',
      目标数量: '1200', 部位单价: '1.5 元/套', 累计入库: '—', '计划金额（元）': '1,800', '回货金额（元）': '—',
    })
    expect(internal.text()).toContain('蓝面布')
    expect(external.get('tbody tr').findAll('td')[headers.indexOf('预计回货日期')]!.text()).toBe(value.expected_return_date)
    expect((await mountPage(value, true, {}, true)).wrapper.text()).not.toContain('本厂车缝部位')
  })
  it('车缝只有委外时隐藏本厂区，只有本厂时保留单据备注并显示单款裁片用量', async () => {
    const value = typedColumnOrder()
    const external = (await mountPage(value, false, {}, true)).wrapper
    expect(external.findAll('h2').map(h => h.text())).not.toContain('本厂车缝部位')
    const piece = value.inputs![0]!
    value.internal_sewing_parts = [{ ...value.lines[0]!, unit: '个', quantity: 20, bom_quantity: '20', unit_price: '1',
      factory_name: '本厂', pieces: [{ ...piece, target_quantity: '40', dispatched_quantity: null }] }]
    value.lines = []; value.inputs = []; value.remark = '床面加固'; value.planned_materials = []
    const internal = (await mountPage(value, false, {}, true)).wrapper
    expect(internal.findAll('h2').map(h => h.text())).not.toContain('委外部位')
    expect(internal.text()).toContain('床面加固')
    expect(internal.get('.plan-input-table tbody tr').findAll('td').slice(-2).map(cell => cell.text())).toEqual(['40', '—'])
  })
  it('仓库从车缝直发页能看到已丝印数量，并按回货库区发出', async () => {
    const value = typedColumnOrder()
    value.plan_options!.source_kinds.push({ value: 'PUBLIC_PIECE', label: '裁片库存' })
    value.plan_options!.zones.push({ id: 'print-zone', warehouse_id: 'fabric', warehouse_name: '布面仓', name: '四楼', warehouse_type: 'SEMI_FINISHED' })
    vi.mocked(api.fetchTubeSource).mockImplementation(async params => ({ ...sourceContext, part_flow: true, sewing_inputs: true,
      source_kind: params.source_kind!, inputs: [{ ...value.inputs![0]!, order_required: '200', stock_quantity: null, blockers: [],
        max_quantity: params.zone_id === 'print-zone' ? '60' : '0', screen_print_required: true, printed_available_quantity: '60',
        stock_zones: [{ zone_id: 'print-zone', available_quantity: '60' }] }] }))
    const { wrapper, vm } = await mountPage(value, true, { actionOnly: true, entryAction: 'dispatch' })
    expect(wrapper.get('.printed-stock').text()).toContain('已丝印可用 60 片')
    await wrapper.get('.printed-stock button').trigger('click')
    await flushPromises()
    expect(api.fetchTubeSource).toHaveBeenLastCalledWith(expect.objectContaining({ source_kind: 'PUBLIC_PIECE', zone_id: 'print-zone' }))
    vm.entries[0]!.quantity = '61'
    await vm.submit()
    expect(vm.message).toContain('当前库区已丝印可发 60 片')
    expect(api.dispatchTubePlan).not.toHaveBeenCalled()
  })
  it('管材逐行选车间和库区，留空或填零的行不需要来源', async () => {
    const value = structuredClone(order)
    value.plan_options!.per_line_sources = true
    value.plan_options!.source_kinds.push({ value: 'RAW_PIPE', label: '原材料' })
    const rawWarehouse = { ...value.plan_options!.zones[0]!, warehouse_name: '原料管材仓', warehouse_type: 'MATERIAL' as const, name: '一楼' }
    value.plan_options!.zones = [rawWarehouse, { ...rawWarehouse, id: 'zone-2', name: '二楼' },
      { ...rawWarehouse, id: 'unrelated', warehouse_name: '管材喷塑仓', warehouse_type: 'SEMI_FINISHED' }]
    value.lines = ['横管', '竖管', '弯管', '斜管', '脚管'].map((name, index) => ({
      ...line, id: `line-${index}`, component_identity: `pipe-${index}`, part_name: name, dispatched_quantity: index === 3 ? line.quantity : '0',
    }))
    vi.mocked(api.fetchTubeSource).mockImplementation(async query => ({
      ...sourceContext, source_kind: query.source_kind!, zone_id: query.zone_id || null,
      rows: value.lines.map(row => ({ ...sourceContext.rows[0]!, part_name: row.part_name,
        component_identity: row.component_identity, max_quantity: query.zone_id === 'zone-1' ? '21' : query.zone_id ? '34' : '99999999999999' })),
    }))
    const { wrapper, vm } = await mountPage(value, true, { actionOnly: true, entryAction: 'dispatch' })
    expect(wrapper.text()).not.toContain('更换来源')
    const table = wrapper.get('.plan-entry-table')
    const rows = table.findAll('tbody tr')
    const sources = rows.map(row => row.getComponent(ElSelect))
    expect(sources[0]!.props('modelValue')).toBe('METAL')
    expect(sources[0]!.props('options')).toEqual([
      expect.objectContaining({ key: 'PUBLIC_SEMI:zone-1', label: '原料管材仓 / 一楼' }),
      expect.objectContaining({ key: 'PUBLIC_SEMI:zone-2', label: '原料管材仓 / 二楼' }),
      expect.objectContaining({ key: 'METAL', label: '金工车间直发' }),
    ])
    expect(wrapper.text()).not.toContain('数量留空或填 0 的行不发出。')
    expect(table.text()).not.toContain('99,999,999,999,999')
    const remaining = table.findAll('th').findIndex(cell => cell.text() === '本单剩余可发（支）')
    expect(rows[3]!.findAll('td')[remaining]!.text()).toBe('0')
    vm.entries[3]!.quantity = '1'
    await vm.submit()
    expect(vm.message).toContain('斜管：本次最多可发 0 支')
    expect(api.dispatchTubePlan).not.toHaveBeenCalled()
    vm.entries[3]!.quantity = ''
    const choose = async (index: number, key: string) => {
      sources[index]!.vm.$emit('change', key)
      await flushPromises()
    }
    await choose(1, '')
    await choose(3, '')
    await choose(4, '')
    vm.entries[0]!.quantity = '7'
    vm.entries[1]!.quantity = '12'
    vm.entries[2]!.quantity = '19'
    vm.entries[4]!.quantity = '0'
    await vm.submit()
    expect(vm.message).toContain('竖管：请选本行的发料来源')
    expect(api.dispatchTubePlan).not.toHaveBeenCalled()
    await choose(1, 'PUBLIC_SEMI:zone-1')
    await choose(2, 'PUBLIC_SEMI:zone-2')
    expect(sources.map(field => field.props('modelValue'))).toEqual(['METAL', 'PUBLIC_SEMI:zone-1', 'PUBLIC_SEMI:zone-2', '', ''])
    const available = table.findAll('th').findIndex(cell => cell.text() === '库区可用（支）')
    expect(rows.map(row => row.findAll('td')[available]!.text())).toEqual(['—', '21', '34', '—', '—'])
    vi.mocked(api.dispatchTubePlan).mockRejectedValueOnce(new AxiosError('超时'))
    await vm.submit()
    expect(api.dispatchTubePlan).toHaveBeenCalledExactlyOnceWith(value.id, expect.objectContaining({ batches: [
      { source_kind: 'METAL', zone_id: null, lines: [{ component_identity: 'pipe-0', quantity: '7', factory_id: 'factory-1' }] },
      { source_kind: 'PUBLIC_SEMI', zone_id: 'zone-1', lines: [{ component_identity: 'pipe-1', quantity: '12', factory_id: 'factory-1' }] },
      { source_kind: 'PUBLIC_SEMI', zone_id: 'zone-2', lines: [{ component_identity: 'pipe-2', quantity: '19', factory_id: 'factory-1' }] },
    ] }), value.etag)
    expect(vm.pending?.kind).toBe('DISPATCH')
    wrapper.unmount()
    const reopened = await mountPage(value, true, { actionOnly: true, entryAction: 'dispatch' })
    expect(reopened.vm.pending).toEqual(vm.pending)
    await reopened.vm.postPending()
    expect(vi.mocked(api.dispatchTubePlan).mock.calls[1]).toEqual(vi.mocked(api.dispatchTubePlan).mock.calls[0])
    expect(localStorage.getItem(key)).toBeNull()
  })
  it('普通裁片在裁剪车间和裁剪布面仓之间选择，丝印裁片按实际回仓位置与加工点发出', async () => {
    const value = typedColumnOrder()
    const piece = value.inputs![0]!
    Object.assign(piece, { target_quantity: '105', dispatched_quantity: '15' })
    value.inputs!.push({ ...piece, component_identity: 'ordinary', part_name: '普通背片', target_quantity: '200' })
    value.inputs!.push({ ...piece, component_identity: 'piece-2', part_name: '印花袋片' })
    value.plan_options!.per_line_sources = true
    value.plan_options!.source_kinds.push({ value: 'PUBLIC_PIECE', label: '裁片库存' }, { value: 'PROCESSOR', label: '加工点发出' })
    value.plan_options!.zones.push({ id: 'print-zone', warehouse_id: 'fabric', warehouse_name: '成品布面仓', name: '四楼', warehouse_type: 'SEMI_FINISHED' })
    value.plan_options!.zones.push({ ...value.plan_options!.zones.at(-1)!, id: 'print-zone-2', name: '三楼' })
    value.plan_options!.zones.push({ id: 'cut-zone', warehouse_id: 'cutting', warehouse_name: '裁剪布面仓', name: '三楼', warehouse_type: 'SEMI_FINISHED' })
    const sourceRow = { order_required: '200', stock_quantity: null, blockers: [] }
    vi.mocked(api.fetchTubeSource).mockResolvedValue({ ...sourceContext, part_flow: true, sewing_inputs: true, sewing_print_sources: true,
      inputs: [
        { ...piece, ...sourceRow, max_quantity: '0', screen_print_required: true, printed_available_quantity: '30',
          stock_zones: [{ zone_id: 'print-zone', available_quantity: '30' }, { zone_id: 'print-zone-2', available_quantity: '8' }],
          processor_source: { factory_id: 'printer', factory_name: '丝印一厂', order_id: 'print-order',
            order_number: 'WF-PRINT', order_line_id: 'print-line', available_quantity: '70' } },
        { ...value.inputs![1]!, ...sourceRow, max_quantity: '200' },
        { ...value.inputs![2]!, ...sourceRow, max_quantity: '0', screen_print_required: true, printed_available_quantity: '15',
          stock_zones: [{ zone_id: 'print-zone-2', available_quantity: '15' }] },
      ],
    })
    const { wrapper, vm } = await mountPage(value, true, { actionOnly: true, entryAction: 'dispatch' })
    const ordinary = wrapper.get('.plan-entry-table--parts:not(.sewing-print-table)')
    expect(ordinary.text()).toContain('普通背片')
    expect(ordinary.text()).not.toContain('面片')
    const ordinarySource = ordinary.getComponent(ElSelect)
    expect(ordinarySource.props('modelValue')).toBe('CUTTING')
    expect(ordinarySource.props('options')).toEqual([
      expect.objectContaining({ key: 'CUTTING', label: '车间裁片直发' }),
      expect.objectContaining({ key: 'PUBLIC_PIECE:cut-zone', label: '裁剪布面仓 / 三楼' }),
    ])
    const printed = wrapper.get('.sewing-print-table')
    expect(sewingDispatchAmounts(ordinary)).toEqual(['200 片', '15 片', '185 片'])
    expect(sewingDispatchAmounts(printed)).toEqual(['105 片', '15 片', '90 片'])
    expect(printed.get('th').text()).toBe('裁片')
    expect(printed.findAll('th').map(cell => cell.text())).not.toContain('单位')
    expect(printed.findAll('thead th').map(cell => cell.text())).toEqual(expect.arrayContaining(['来源', '可发数量', '本次数量']))
    const warehouseRows = printed.findAll('tr[data-print-source="warehouse"]')
    const warehouseRow = warehouseRows[0]!
    const processorRow = printed.findAll('tr[data-print-source="processor"]')[0]!
    expect(printed.findAll('tbody tr')).toHaveLength(5)
    expect(printed.findAllComponents(ElSelect)).toHaveLength(0)
    expect(warehouseRows.map(row => row.get('.sewing-print-zone').text())).toEqual([
      '成品布面仓 / 四楼', '成品布面仓 / 三楼', '成品布面仓 / 三楼',
    ])
    expect(warehouseRow.get('td').attributes('rowspan')).toBe('3')
    expect(warehouseRow.text()).not.toContain('已回')
    expect(warehouseRow.text()).toContain('30 片')
    expect(processorRow.get('td').text()).toBe('加工点：丝印一厂')
    expect(processorRow.text()).toContain('70 片')
    expect(printed.text()).not.toContain('普通背片')
    const inputs = [warehouseRow.getComponent({ name: 'ReceiptQuantityInput' }), processorRow.getComponent({ name: 'ReceiptQuantityInput' })]
    expect(vm.hasDispatchQuantity).toBe(false)
    const otherZone = warehouseRows[1]!.getComponent({ name: 'ReceiptQuantityInput' })
    otherZone.vm.$emit('update:modelValue', '3')
    expect(vm.hasDispatchQuantity).toBe(true)
    otherZone.vm.$emit('update:modelValue', '0')
    expect(vm.hasDispatchQuantity).toBe(false)
    inputs[1]!.vm.$emit('update:modelValue', '12')
    expect(vm.hasDispatchQuantity).toBe(true)
    inputs[1]!.vm.$emit('update:modelValue', '')
    expect(vm.hasDispatchQuantity).toBe(false)
    inputs[0]!.vm.$emit('update:modelValue', '30')
    inputs[1]!.vm.$emit('update:modelValue', '70')
    await vm.submit()
    expect(vm.message).toContain('合计最多 90 片')
    expect(api.dispatchTubePlan).not.toHaveBeenCalled()

    inputs[0]!.vm.$emit('update:modelValue', '18')
    inputs[1]!.vm.$emit('update:modelValue', '50')
    warehouseRows[1]!.getComponent({ name: 'ReceiptQuantityInput' }).vm.$emit('update:modelValue', '5')
    warehouseRows[2]!.getComponent({ name: 'ReceiptQuantityInput' }).vm.$emit('update:modelValue', '7')
    vm.entries[1]!.quantity = '3'
    await vm.submit()
    expect(api.dispatchTubePlan).toHaveBeenCalledExactlyOnceWith(value.id, expect.objectContaining({ batches: [
      { source_kind: 'CUTTING', zone_id: null, lines: [], inputs: [{ component_identity: 'ordinary', quantity: '3' }] },
      { source_kind: 'PUBLIC_PIECE', zone_id: 'print-zone', lines: [], inputs: [{ component_identity: 'piece-1', quantity: '18' }] },
      { source_kind: 'PUBLIC_PIECE', zone_id: 'print-zone-2', lines: [], inputs: [
        { component_identity: 'piece-1', quantity: '5' }, { component_identity: 'piece-2', quantity: '7' },
      ] },
      { source_kind: 'PROCESSOR', zone_id: null, lines: [], inputs: [{ component_identity: 'piece-1', quantity: '50', print_order_line_id: 'print-line' }] },
    ] }), value.etag)
  })
  it('加工点发出只列来源厂待交的裁片，目的厂按车缝总单，提交带原丝印行', async () => {
    const value = typedColumnOrder()
    value.plan_options!.source_kinds.push({ value: 'PROCESSOR', label: '加工点发出' })
    value.inputs!.push({ ...value.inputs![0]!, component_identity: 'plain', part_name: '不用丝印裁片' })
    vi.mocked(api.fetchTubeSource).mockImplementation(async params => ({ ...sourceContext, part_flow: true, sewing_inputs: true,
      source_kind: params.source_kind!, inputs: [{ ...value.inputs![0]!, order_required: '200', stock_quantity: null, blockers: [],
        max_quantity: '45', screen_print_required: true, processor_source: { factory_id: 'printer', factory_name: '丝印一厂',
          order_id: 'print-order', order_number: 'WF-PRINT', order_line_id: 'print-line', available_quantity: '45' } }] }))
    const { wrapper, vm } = await mountPage(value, true, { actionOnly: true, entryAction: 'dispatch' })
    wrapper.findAllComponents(ElSelect).find(item => item.attributes('aria-label') === '实际材料来源')!.vm.$emit('change', 'PROCESSOR')
    await flushPromises()
    const table = wrapper.get('.plan-entry-table--parts')
    expect(table.text()).toContain('目的车缝厂')
    expect(table.text()).toContain('WF-PRINT')
    expect(table.text()).not.toContain('不用丝印裁片')
    expect(wrapper.find('[aria-label="实际来源库区"]').exists()).toBe(false)
    vm.entries[0]!.quantity = '46'
    await vm.submit()
    expect(vm.message).toContain('丝印厂待交 45 片')
    expect(api.dispatchTubePlan).not.toHaveBeenCalled()
    vm.entries[0]!.quantity = '40'
    await vm.submit()
    expect(api.dispatchTubePlan).toHaveBeenCalledWith(value.id, expect.objectContaining({ source_kind: 'PROCESSOR', zone_id: null,
      inputs: [{ component_identity: 'piece-1', quantity: '40', print_order_line_id: 'print-line' }], lines: [] }), value.etag)
  })
  it('无排产的裁片丝印单按原单和产品行查询实际发料来源', async () => {
    const value = typedColumnOrder()
    Object.assign(value, { screen_print_pieces: true, sewing_inputs: false, schedule_product_id: null })
    await mountPage(value, true, { actionOnly: true, entryAction: 'dispatch' })
    expect(api.fetchTubeSource).toHaveBeenCalledWith(expect.objectContaining({ plan_id: value.id, product_line_id: value.product_line_id }))
    expect(vi.mocked(api.fetchTubeSource).mock.calls[0]![0]).not.toHaveProperty('schedule_product_id')
  })
  it('单色丝印分批发料分别列出需要外发、已外发、剩余待发和当前来源可发量', async () => {
    const value = typedColumnOrder()
    Object.assign(value, { screen_print_pieces: true, sewing_inputs: false })
    Object.assign(value.lines[0]!, { quantity: '120', dispatched_quantity: '45', unit: '片' })
    value.plan_options!.per_line_sources = true
    vi.mocked(api.fetchTubeSource).mockResolvedValue({ ...sourceContext, source_kind: 'CUTTING',
      rows: [{ ...sourceContext.rows[0]!, max_quantity: '20' }] })
    const { wrapper } = await mountPage(value, true, { actionOnly: true, entryAction: 'dispatch' })
    const table = wrapper.get('.plan-entry-table--parts')
    const headers = table.findAll('thead th').map(header => header.text())
    const cells = table.findAll('tbody tr:first-child td')
    for (const [header, amount] of Object.entries({ 需要外发: '120', 已外发: '45', 剩余待发: '75', 可外发多少: '20' })) {
      expect(headers).toContain(header)
      expect(cells[headers.indexOf(header)]!.text()).toBe(amount)
    }
  })
  it.each(['dispatch', 'return'] as const)('单色丝印 %s 单列原单所属部位和裁片，旧单缺部位时留占位', async entryAction => {
    const value = typedColumnOrder()
    Object.assign(value, { screen_print_pieces: true, sewing_inputs: false })
    Object.assign(value.lines[0]!, { parent_name: '椅面', part_name: '布面', unit: '片' })
    value.lines.push({ ...value.lines[0]!, id: 'line-2', component_identity: 'part-2', parent_name: undefined, part_name: '里布' })
    const { wrapper } = await mountPage(value, true, { actionOnly: true, entryAction })
    const table = wrapper.get('.plan-entry-table--parts')
    expect(table.findAll('thead th').slice(0, 2).map(cell => cell.text())).toEqual(['所属部位', '裁片'])
    expect(table.findAll('tbody tr').map(row => row.findAll('td').slice(0, 2).map(cell => cell.text())))
      .toEqual([['椅面', '布面'], ['—', '里布']])
  })
  it('丝印直发为零自动选择裁剪布面仓三楼，手改来源后不覆盖，发完的可发量只显示零', async () => {
    const value = typedColumnOrder()
    Object.assign(value, { screen_print_pieces: true, sewing_inputs: false, source_kind: 'PUBLIC_PIECE', zone_id: 'other-floor' })
    Object.assign(value.lines[0]!, { unit: '片', quantity: '1200', dispatched_quantity: '0' })
    value.plan_options!.per_line_sources = true
    value.plan_options!.source_kinds.push({ value: 'PUBLIC_PIECE', label: '裁片库存' })
    const cuttingZone = { id: 'fabric-zone', warehouse_id: 'fabric', warehouse_name: '裁剪布面仓', name: '三楼', warehouse_type: 'SEMI_FINISHED' as const }
    value.plan_options!.zones.push(cuttingZone,
      { ...cuttingZone, id: 'other-floor', name: '四楼' },
      { ...cuttingZone, id: 'finished-fabric', warehouse_name: '成品布面仓' })
    vi.mocked(api.fetchTubeSource).mockImplementation(async params => ({ ...sourceContext, part_flow: true,
      source_kind: params.source_kind!, rows: [{ ...sourceContext.rows[0]!, unit: '片', parent_component_identity: 'bed',
        max_quantity: params.zone_id === 'fabric-zone' ? '1200' : '0',
        stock_zones: params.source_kind === 'CUTTING' ? [{ zone_id: 'fabric-zone', available_quantity: '1200' }] : [] }] }))
    const { wrapper, vm } = await mountPage(value, true, { actionOnly: true, entryAction: 'dispatch' })
    const table = wrapper.get('.plan-entry-table--parts')
    const heads = table.findAll('thead th')
    const column = heads.findIndex(cell => cell.text() === '可外发多少')
    expect(heads[column]!.classes()).toContain('num')
    expect(heads.find(cell => cell.text() === '已外发')!.classes()).toContain('num')
    const amount = table.findAll('tbody tr:first-child td')[column]!
    expect(amount.text()).toBe('1,200')
    const sourceField = table.getComponent(ElSelect)
    expect(sourceField.props('modelValue')).toBe('PUBLIC_PIECE:fabric-zone')
    expect(sourceField.props('options')).toEqual([
      expect.objectContaining({ key: 'CUTTING', label: '车间裁片直发' }),
      expect.objectContaining({ key: 'PUBLIC_PIECE:fabric-zone', label: '裁剪布面仓 / 三楼' }),
    ])
    sourceField.vm.$emit('change', 'CUTTING')
    await vm.loadSource()
    vm.entries[0]!.quantity = '1200'
    await flushPromises()
    expect(sourceField.props('modelValue')).toBe('CUTTING')
    expect(amount.text()).toBe('0')
    await vm.submit()
    expect(vm.message).toContain('车间可直发 0 片')
    vi.mocked(api.fetchTubeSource).mockRejectedValueOnce(new AxiosError('Network Error'))
    sourceField.vm.$emit('change', 'PUBLIC_PIECE:fabric-zone')
    await flushPromises()
    expect(vm.message).toContain('发料来源加载失败')
    expect(sourceField.props('modelValue')).toBe('')
    expect(vm.entries[0]!.quantity).toBe('1200')
    sourceField.vm.$emit('change', 'PUBLIC_PIECE:fabric-zone')
    await flushPromises()
    expect(api.fetchTubeSource).toHaveBeenLastCalledWith(expect.objectContaining({ source_kind: 'PUBLIC_PIECE', zone_id: 'fabric-zone' }))
    expect(amount.text()).toBe('1,200')
    expect(vm.entries[0]!.quantity).toBe('1200')
    expect(api.dispatchTubePlan).not.toHaveBeenCalled()

    const completed = structuredClone(value)
    completed.lines[0]!.dispatched_quantity = '1200'
    const { wrapper: completedForm } = await mountPage(completed, true, { actionOnly: true, entryAction: 'dispatch' })
    expect(completedForm.get('.plan-entry-table--parts').findAll('tbody tr:first-child td')[column]!.text()).toBe('0')
    expect(completedForm.text()).not.toContain('该裁片已发完')
    expect(completedForm.find('.print-stock-options').exists()).toBe(false)
  })
  it('车缝按本次裁片数量优先直发，多个库区能发时手选，只有一处能发时自动选中并按该库区提交', async () => {
    const value = typedColumnOrder()
    value.plan_options!.per_line_sources = true
    value.plan_options!.source_kinds.push({ value: 'PUBLIC_PIECE', label: '裁片库存' })
    const zones = [{ id: 'z3', name: '三楼', available: '80' }, { id: 'z4', name: '四楼', available: '50' }]
    value.plan_options!.zones.push(...zones.map(zone => ({ ...zone, warehouse_id: 'cut', warehouse_name: '裁剪布面仓', warehouse_type: 'SEMI_FINISHED' as const })))
    vi.mocked(api.fetchTubeSource).mockImplementation(async params => ({ ...sourceContext, source_kind: params.source_kind!,
      inputs: [{ ...value.inputs![0]!, stock_quantity: null, order_required: '200', blockers: [],
        max_quantity: zones.find(zone => zone.id === params.zone_id)?.available || '20',
        stock_zones: [...zones.map(zone => ({ zone_id: zone.id, available_quantity: zone.available })),
          { zone_id: 'zone-1', available_quantity: '200' }] }] }))
    const { wrapper, vm } = await mountPage(value, true, { actionOnly: true, entryAction: 'dispatch' })
    const table = wrapper.get('.plan-entry-table--parts')
    expect(table.get('th').text()).toBe('裁片')
    const source = table.getComponent(ElSelect)
    for (const [qty, key] of [['20', 'CUTTING'], ['30', ''], ['60', 'PUBLIC_PIECE:z3'], ['5', 'CUTTING'], ['75', 'PUBLIC_PIECE:z3']] as const) {
      vm.entries[0]!.quantity = qty
      await flushPromises()
      expect(source.props('modelValue')).toBe(key)
    }
    expect(api.fetchTubeSource).toHaveBeenCalledTimes(3)
    await vm.submit()
    expect(api.dispatchTubePlan).toHaveBeenCalledWith(value.id, expect.objectContaining({ source_kind: 'PUBLIC_PIECE', zone_id: 'z3',
      inputs: [{ component_identity: 'piece-1', quantity: '75' }] }), value.etag)
  })
  it('只有裁片库存权限时按库区可用量带出，不请求车间直发', async () => {
    const value = typedColumnOrder()
    value.plan_options!.per_line_sources = true
    value.plan_options!.source_kinds = [{ value: 'PUBLIC_PIECE', label: '裁片库存' }]
    value.plan_options!.zones.push({ id: 'cut', warehouse_id: 'wh', warehouse_name: '裁剪布面仓', name: '三楼', warehouse_type: 'SEMI_FINISHED' })
    vi.mocked(api.fetchTubeSource).mockResolvedValue({ ...sourceContext, source_kind: 'PUBLIC_PIECE',
      inputs: [{ ...value.inputs![0]!, stock_quantity: '60', order_required: '200', blockers: [], max_quantity: '60' }] })
    const { wrapper } = await mountPage(value, true, { actionOnly: true, entryAction: 'dispatch' })
    expect(wrapper.get('.plan-entry-table--parts').getComponent(ElSelect).props('modelValue')).toBe('PUBLIC_PIECE:cut')
    expect(api.fetchTubeSource).toHaveBeenCalledTimes(1)
    expect(api.fetchTubeSource).toHaveBeenCalledWith(expect.objectContaining({ source_kind: 'PUBLIC_PIECE', zone_id: 'cut' }))
  })
  it('丝印厂没有待交裁片时不打开入库预览', async () => {
    const value = typedColumnOrder()
    Object.assign(value, { screen_print_pieces: true, sewing_inputs: false })
    value.lines.forEach(line => { line.receivable_quantity = '0' })
    const { wrapper, vm } = await mountPage(value, true, { actionOnly: true, entryAction: 'return' })
    expect(vm.canReceive).toBe(false)
    expect(receipts.fetchTubeReceiptPreview).not.toHaveBeenCalled()
    expect(wrapper.text()).toContain('丝印厂当前没有待交裁片')
  })
  it('丝印预览读到待交已归零时更新原单并收起入库表单', async () => {
    const value = typedColumnOrder()
    Object.assign(value, { screen_print_pieces: true, sewing_inputs: false })
    value.lines[0]!.receivable_quantity = '10'
    const latest = structuredClone(value)
    latest.etag = 'fresh-etag'
    latest.lines.forEach(line => { line.receivable_quantity = '0' })
    vi.mocked(receipts.fetchTubeReceiptPreview).mockResolvedValue({ order: latest, etag: latest.etag,
      can_receive: true, blockers: [], actor_name: '仓管', today: '2026-11-26', warehouses: [], zones: [], receipt: null })
    const { wrapper, vm } = await mountPage(value, true, { actionOnly: true, entryAction: 'return' })
    expect(wrapper.emitted('updated')?.[0]).toEqual([latest])
    expect(vm.mode).toBe('')
    expect(wrapper.find('[aria-label="入库日期"]').exists()).toBe(false)
    expect(wrapper.text()).toContain('丝印厂当前没有待交裁片')
  })
  it('丝印裁片回仓不能超过厂内待交，先扣除已直送数量', async () => {
    const value = typedColumnOrder()
    Object.assign(value, { screen_print_pieces: true, sewing_inputs: false })
    Object.assign(value.lines[0]!, { part_name: '面片', unit: '片', quantity: '200', dispatched_quantity: '80', received_quantity: '20',
      transferred_quantity: '15', receivable_quantity: '45' })
    vi.mocked(receipts.fetchTubeReceiptPreview).mockResolvedValue({ order: value, etag: value.etag, can_receive: true, blockers: [],
      actor_name: '仓管', today: '2026-11-26', warehouses: [{ id: 'warehouse-1', name: '裁剪布面仓' }],
      zones: [{ id: 'received-zone', warehouse_id: 'warehouse-1', warehouse: '裁剪布面仓', name: '三楼' }], receipt: null })
    const { wrapper, vm } = await mountPage(value, true, { actionOnly: true, entryAction: 'return' })
    expect(wrapper.get('.plan-entry-table--parts').text()).toContain('丝印厂待交')
    expect(wrapper.text()).toContain('本次收回的裁片将标记为「已丝印」')
    vm.entries[0]!.quantity = '46'
    await vm.submit()
    expect(vm.message).toContain('不能超过丝印厂待交数量 45 片')
    expect(api.receiveTubePlan).not.toHaveBeenCalled()
  })
  it('部位、裁片投入及目标单价弹窗独立展示规格和四列冻结来源，计划辅料逐项展示', async () => {
    const value = typedColumnOrder()
    vi.mocked(api.fetchTubeOrder).mockResolvedValue(value)
    const { wrapper, vm } = await mountPage(value, false, {}, true)
    const identity = wrapper.findAll('.plan-context > span')
    expect(identity[0]!.get('strong').text()).toBe(value.task_number)
    expect(identity[1]!.text()).toContain(value.order_number)
    const parts = wrapper.get('.plan-parts-table')
    const headers = parts.findAll('thead th').map(cell => cell.text())
    const cells = parts.findAll('tbody tr')[0]!.findAll('td')
    expect(cells[headers.indexOf('规格')]!.text()).toBe('成形60*40cm')
    expect(cells[headers.indexOf('部位')]!.text()).toBe('床面')
    for (const [label, expected] of [
      ['来源布料', ['蓝面布', '红里布']], ['材质', ['涤纶', '尼龙']], ['颜色', ['蓝', '红']], ['面料规格', ['600D', '210D']],
    ] as const) expect(cells[headers.indexOf(label)]!.findAll('.component-source-value').map(item => item.text())).toEqual(expected)
    const inputs = wrapper.get('.plan-input-table')
    const inputHeaders = inputs.findAll('thead th').map(cell => cell.text())
    const inputCells = inputs.findAll('tbody tr')[0]!.findAll('td')
    expect(inputCells[inputHeaders.indexOf('裁片')]!.text()).toBe('面片')
    expect(inputCells[inputHeaders.indexOf('规格')]!.text()).toBe('裁片70*50cm')
    expect(inputCells[inputHeaders.indexOf('面料规格')]!.text()).toBe('600D')
    const materials = wrapper.get('.planned-material-table')
    expect(materials.findAll('thead th').map(cell => cell.text())).toEqual(['辅料', '规格', '材质', '颜色', '数量', '单位', '加工厂'])
    expect(materials.findAll('tbody tr')[0]!.findAll('td').map(cell => cell.text())).toEqual(['计划织带', '30mm', '涤纶', '黑', '3', '卷', '加工厂'])
    expect(materials.findAll('tbody tr')[1]!.findAll('td')[1]!.text()).toBe('—')
    await vm.openQuantityEditor()
    const quantity = wrapper.get('.plan-quantity-table')
    const quantityHeaders = quantity.findAll('thead th').map(cell => cell.text())
    const quantityCells = quantity.findAll('tbody tr')[0]!.findAll('td')
    expect(quantityHeaders).toEqual(expect.arrayContaining(['规格', '来源布料', '材质', '颜色', '面料规格', '目标数量', '部位单价']))
    expect(quantityCells[quantityHeaders.indexOf('规格')]!.text()).toBe('成形60*40cm')
    expect(quantityCells[quantityHeaders.indexOf('颜色')]!.findAll('.component-source-value').map(item => item.text())).toEqual(['蓝', '红'])
    expect(api.updateTubePlanQuantity).not.toHaveBeenCalled()
  })
  it('发出和回货弹窗保持独立规格与来源列，附带辅料显示本次来源的规格材质颜色单位', async () => {
    const value = typedColumnOrder()
    value.lines[0]!.bom_quantity = '1200'
    vi.mocked(api.fetchTubeSource).mockResolvedValue({ ...structuredClone(sourceContext), source_kind: 'CUTTING', part_flow: true,
      sewing_inputs: true, inputs: value.inputs!.map(piece => ({ ...piece, order_required: '200', max_quantity: '200', stock_quantity: null, blockers: [] })),
      material_rows: [{ bom_line_id: 'bom-material-1', material_number: 'FL-1', name: '包边带', specification: '俊峰#33号灰色 / 橡胶 / 11*64/60CM', material: '橡胶', color: '俊峰#33号灰色', unit: '米',
        required_quantity: '10', outsourcing_issued_quantity: '2', order_remaining: '8', available_stock: '8', max_quantity: '8', blockers: [], zones: [], material_selection_snapshot: { ...auxiliarySnapshot, attributes: { material: '橡胶', width: '11*64/60CM', color: '俊峰#33号灰色' } } }] })
    vi.mocked(receipts.fetchTubeReceiptPreview).mockResolvedValue({ order: value, etag: value.etag, can_receive: true, blockers: [], actor_name: '员工', today: '2026-11-15',
      warehouses: [{ id: 'warehouse-1', name: '半成品仓' }], zones: [], receipt: null })
    const { wrapper, vm } = await mountPage(value)
    await vm.open('DISPATCH')
    const dispatch = wrapper.get('.plan-entry-table--parts')
    const headers = dispatch.findAll('thead th').map(cell => cell.text())
    const cells = dispatch.findAll('tbody tr')[0]!.findAll('td')
    expect(headers).toEqual(expect.arrayContaining(['规格', '来源布料', '材质', '颜色', '面料规格', '可外发多少', '已外发']))
    expect(headers[0]).toBe('裁片')
    expect(headers).not.toContain('单位')
    expect(cells[0]!.text()).toBe('面片')
    expect(['规格', '来源布料', '材质', '颜色', '面料规格', '可外发多少', '已外发'].map(label => cells[headers.indexOf(label)]!.text())).toEqual(['裁片70*50cm', '蓝面布', '涤纶', '蓝', '600D', '200 片', '0 片'])
    const materialTable = wrapper.get('.plan-material-table')
    const materialHeaders = materialTable.findAll('thead th').map(cell => cell.text())
    expect(materialHeaders).toEqual(['辅料', '规格', '材质', '颜色', '可外发多少', '已外发', '本次数量', '加工厂', '来源库区'])
    const materialCells = materialTable.findAll('tbody tr')[0]!.findAll('td')
    expect(materialCells.slice(0, 4).map(cell => cell.text())).toEqual(['包边带', '11*64/60CM', '橡胶', '俊峰#33号灰色'])
    expect(materialCells[materialHeaders.indexOf('可外发多少')]!.text()).toBe('8 米')
    expect(materialCells[materialHeaders.indexOf('已外发')]!.text()).toBe('2 米')
    vm.close()
    await vm.open('RECEIPT')
    const receipt = wrapper.get('.plan-entry-table--parts')
    const receiptHeaders = receipt.findAll('thead th').map(cell => cell.text())
    const receiptCells = receipt.findAll('tbody tr')[0]!.findAll('td')
    expect(receiptHeaders.slice(receiptHeaders.indexOf('单位') + 1, receiptHeaders.indexOf('本次数量') + 1))
      .toEqual(['订单需求量', '累计入库', '本次数量'])
    expect(receiptCells[receiptHeaders.indexOf('订单需求量')]!.text()).toBe('1,200')
    expect(receiptCells[receiptHeaders.indexOf('规格')]!.text()).toBe('成形60*40cm')
    expect(receiptCells[receiptHeaders.indexOf('来源布料')]!.findAll('.component-source-value').map(item => item.text())).toEqual(['蓝面布', '红里布'])
    expect(receiptCells[receiptHeaders.indexOf('面料规格')]!.findAll('.component-source-value').map(item => item.text())).toEqual(['600D', '210D'])
    expect(api.dispatchTubePlan).not.toHaveBeenCalled()
    expect(api.receiveTubePlan).not.toHaveBeenCalled()
  })
  it.each([
    { stock: '200', sent: '0', message: '面片：车间可直发 0 片。请在本单改选「裁片库存」，来源库区选「布面仓 / 四楼」（可发 200 片）。' },
    { stock: '119', sent: '0', message: '面片：车间可直发 0 片。本次填写 120 片，请核对数量。' },
    { stock: '200', sent: '200', message: '面片：本单已发 200 片，剩余可发 0 片。' },
  ])('直发不足时按该裁片可用库存 $stock 和本单已发量 $sent 提示', async ({ stock, sent, message }) => {
    const value = typedColumnOrder()
    value.inputs![0]!.dispatched_quantity = sent
    value.plan_options!.source_kinds.push({ value: 'PUBLIC_PIECE', label: '裁片库存' })
    value.plan_options!.zones.push({ id: 'fabric-zone', warehouse_id: 'fabric', warehouse_name: '布面仓', name: '四楼', warehouse_type: 'SEMI_FINISHED' })
    vi.mocked(api.fetchTubeSource).mockResolvedValue({ ...sourceContext, source_kind: 'CUTTING', inputs: [{
      ...value.inputs![0]!, order_required: '200', max_quantity: '0', stock_quantity: null, blockers: [],
      stock_zones: [{ zone_id: 'zone-1', available_quantity: '1' }, { zone_id: 'fabric-zone', available_quantity: stock }],
    }] })
    const { vm } = await mountPage(value, true, { actionOnly: true, entryAction: 'dispatch' })
    vm.entries[0]!.quantity = '120'
    await vm.submit()
    expect(vm.message).toBe(message)
    expect(api.dispatchTubePlan).not.toHaveBeenCalled()
  })
  it('混合单位裁片分组汇总并按行发出，部位回货保持单位和历史费用暂缓', async () => {
    const value = structuredClone(order)
    Object.assign(value, { part_flow: true, sewing_inputs: true, fees_deferred: true, source_kind: 'CUTTING', zone_id: null, planned_amount: null })
    value.lines = [{ ...value.lines[0]!, part_name: '床面', unit: '个', quantity: '100', dispatched_quantity: '0', received_quantity: '0', unit_price: null, planned_amount: null }]
    value.inputs = ['面片', '棉片'].map((name, index) => ({ component_identity: `piece-${index}`, bom_line_id: `bom-piece-${index}`, parent_component_identity: 'part-1', parent_name: '床面', part_name: name, specification: '50*40', unit: index ? '件' : '片', pieces_per_part: 2, target_quantity: '200', dispatched_quantity: '0', factory_id: 'factory-1', factory_name: '加工厂' }))
    value.lines[0]!.component_source_materials = [
      { source_bom_line_id: 'fabric', name: '面布', material: '涤纶', color: '蓝', color_code: 'B1', fabric_spec: '600D', width: '150', unit: '米' },
      { source_bom_line_id: 'cotton', name: '棉料', material: '无胶棉', color: '白', color_code: '', fabric_spec: '200g', width: '', unit: '米' },
    ]
    value.inputs.forEach((piece, index) => { piece.component_source_materials = [value.lines[0]!.component_source_materials![index]!] })
    value.plan_summary!.quantity_totals = [{ unit: '个', bom_quantity: '100', planned_quantity: '100', dispatched_quantity: '0', received_quantity: '0' }]
    value.plan_summary!.dispatched_quantity = null
    value.plan_summary!.input_totals = [{ unit: '片', dispatched_quantity: '20' }, { unit: '件', dispatched_quantity: '0' }]
    value.plan_options!.source_kinds = [{ value: 'CUTTING', label: '车间裁片直发' }, { value: 'PUBLIC_PIECE', label: '裁片库存' }]
    vi.mocked(api.fetchTubeSource).mockResolvedValue({ ...structuredClone(sourceContext), part_flow: true, sewing_inputs: true, source_kind: 'CUTTING', inputs: value.inputs.map(piece => ({ ...piece, order_required: '200', max_quantity: '200', stock_quantity: null, blockers: [] })) })
    vi.mocked(api.dispatchTubePlan).mockImplementation(async (_, payload) => ({ ...value, etag: 'v2', dispatch_records: [{ id: 'typed-batch', client_request_id: payload.client_request_id, order_number: 'WF-typed', actual_dispatch_date: payload.actual_dispatch_date, created_at: '', actor_name: '员工', source_kind: 'CUTTING', zone_name: '', total_quantity: '20', lines: [] }] }))
    const { wrapper, vm } = await mountPage(value)
    await vm.open('DISPATCH')
    expect(vm.entries).toHaveLength(2)
    const headers = wrapper.get('.plan-entry-table').findAll('thead th').map(cell => cell.text())
    expect(headers).not.toContain('单位')
    expect(wrapper.text()).toContain('20 片 / 0 件')
    expect(wrapper.text()).not.toContain('每部位片数')
    expect(wrapper.get('.plan-entry-table').get('td').text()).toBe('面片')
    expect(wrapper.text()).not.toContain('每套片数')
    expect(wrapper.get('.plan-entry-table').findAll('tbody tr').map(row => {
      const cells = row.findAll('td')
      return ['规格', '来源布料', '材质', '颜色', '面料规格'].map(label => cells[headers.indexOf(label)]!.text())
    })).toEqual([['50*40', '面布', '涤纶', '蓝', '600D'], ['50*40', '棉料', '无胶棉', '白', '200g']])
    expect(wrapper.get('.plan-entry-table').findAll('tbody tr').map(row => {
      const cells = row.findAll('td')
      return ['可外发多少', '已外发'].map(label => cells[headers.indexOf(label)]!.text())
    })).toEqual([['200 片', '0 片'], ['200 件', '0 件']])
    vm.entries[1]!.quantity = '3'
    await vm.submit()
    expect(api.dispatchTubePlan).toHaveBeenCalledWith('plan-1', expect.objectContaining({ lines: [], inputs: [{ component_identity: 'piece-1', quantity: '3' }] }), 'v1')
    const workshop = await mountPage(value, false, {}, true)
    expect(workshop.wrapper.text()).toContain('100 个')
    expect(workshop.wrapper.text()).toContain('费用未知')
    expect(workshop.wrapper.text()).not.toContain('元/套')
    const columns = workshop.wrapper.get('.plan-parts-table').findAll('thead th').map(cell => cell.text())
    expect(columns).toEqual(expect.arrayContaining(['规格', '来源布料', '材质', '颜色', '面料规格']))
    const cells = workshop.wrapper.get('.plan-parts-table').findAll('tbody tr')[0]!.findAll('td')
    expect(cells[columns.indexOf('来源布料')]!.findAll('.component-source-value').map(row => row.text())).toEqual(['面布', '棉料'])
    expect(cells[columns.indexOf('材质')]!.findAll('.component-source-value').map(row => row.text())).toEqual(['涤纶', '无胶棉'])
  })
  it('车间总单显示冻结面积、逐行计价单位和金额，仓库隐藏', async () => {
    const value = structuredClone(order)
    value.total_area_sqm = '112.5000'; value.planned_amount = '281.25'
    Object.assign(value.lines[0]!, { price_unit: 'SQUARE_METER', unit_area_sqm: '0.1250', line_area_sqm: '112.5000', unit_price: '2.50', planned_amount: '281.25' })
    const workshop = await mountPage(value, false, {}, true)
    expect(workshop.wrapper.text()).toContain('喷塑总面积')
    expect(workshop.wrapper.text()).toContain('112.5 ㎡')
    expect(workshop.wrapper.text()).toContain('按㎡')
    expect(workshop.wrapper.text()).toContain('2.5 元/㎡')
    const warehouse = await mountPage(value, true, {}, true)
    expect(warehouse.wrapper.text()).not.toContain('喷塑总面积')
    expect(warehouse.wrapper.text()).not.toContain('计价方式')
    expect(warehouse.wrapper.text()).not.toContain('计划加工金额')
  })
  it('列表直接打开材料发出，沿用总单厂家单价但不提供编辑或金额展示', async () => {
    const value = structuredClone(order)
    value.lines[0]!.quantity = '2700'
    vi.mocked(api.fetchTubeSource).mockResolvedValue({ ...structuredClone(sourceContext), source_kind: 'METAL', rows: sourceContext.rows.map(row => ({ ...row, max_quantity: '99999999999999' })) })
    const { wrapper, vm } = await mountPage(value, true, { actionOnly: true, entryAction: 'dispatch' })
    expect(wrapper.find('.plan-detail').exists()).toBe(false)
    expect(wrapper.get('[aria-label="材料发出"]').attributes('data-width')).toBe('1800')
    expect(wrapper.get('[aria-label="材料发出"]').attributes('data-fullscreen')).toBe('true')
    expect(wrapper.text()).toContain('金工车间直发')
    expect(wrapper.text()).toContain('更换来源')
    expect(wrapper.find('[aria-label="实际来源库区"]').exists()).toBe(false)
    expect(api.fetchTubeSource).toHaveBeenCalledWith({ schedule_product_id: 'schedule-1', source_kind: 'METAL', plan_id: 'plan-1' })
    const headers = wrapper.findAll('.plan-entry-table th').map(item => item.text())
    expect(headers).toEqual(['部位', '材质', '规格', '形状', '厚度 mm', '喷塑颜色', '切割长度 mm', '需要外发（支）', '累计已发', '累计入库', '本单剩余可发（支）', '本次外发（支）', '加工厂'])
    expect(wrapper.findAll('.plan-entry-table tbody tr')[0]!.findAll('td')[headers.indexOf('需要外发（支）')]!.text()).toBe('2,700')
    expect(wrapper.findAll('.plan-entry-table tbody tr')[0]!.findAll('td')[headers.indexOf('本单剩余可发（支）')]!.text()).toBe('1,500')
    expect(wrapper.text()).not.toContain('本次可外发'); expect(wrapper.text()).not.toContain('99,999,999,999,999')
    expect(wrapper.find('[aria-label="横管加工厂"]').exists()).toBe(false)
    expect(wrapper.find('[aria-label="横管加工单价"]').exists()).toBe(false)
    expect(wrapper.text()).not.toContain('单价'); expect(wrapper.text()).not.toContain('元/支')
    expect(wrapper.findAll('.plan-entry-table tbody tr')[0]!.text()).toContain('Φ22')
    expect(wrapper.findAll('.plan-entry-table tbody tr')[0]!.text()).toContain('400')
    vm.entries[0]!.quantity = '1500'; await vm.submit()
    expect(api.dispatchTubePlan).toHaveBeenCalledWith('plan-1', expect.objectContaining({ source_kind: 'METAL', zone_id: null, lines: [{ component_identity: 'part-1', quantity: '1500', factory_id: 'factory-1' }] }), 'v1')
    expect(wrapper.emitted('closed')).toHaveLength(1)
  })
  it.each([
    ['CUTTING', '成品布面仓', false],
    ['METAL', '管材喷塑仓', false],
    ['CUTTING', '裁剪布面仓', true],
  ] as const)('列表外发入库按 %s 默认选中 %s', async (sourceKind, warehouseName, printing) => {
    const value = { ...structuredClone(order), source_kind: sourceKind, screen_print_pieces: printing }
    vi.mocked(receipts.fetchTubeReceiptPreview).mockResolvedValueOnce({
      order: value, etag: value.etag, can_receive: true, blockers: [], actor_name: '经办人', today: '2026-10-29',
      warehouses: [{ id: 'other-warehouse', name: '半成品暂存仓' }, { id: 'default-warehouse', name: warehouseName }],
      zones: [
        { id: 'zone-1', warehouse_id: 'default-warehouse', warehouse: warehouseName, name: printing ? '三楼' : 'A区' },
        { id: 'zone-2', warehouse_id: 'other-warehouse', warehouse: '半成品暂存仓', name: 'B区' },
        { id: 'zone-3', warehouse_id: 'other-warehouse', warehouse: '半成品暂存仓', name: 'C区' },
        ...(printing ? [{ id: 'zone-4', warehouse_id: 'default-warehouse', warehouse: warehouseName, name: '二楼' }] : []),
      ], receipt: null,
    })
    const { wrapper, vm } = await mountPage(value, true, { actionOnly: true, entryAction: 'return' })
    expect(vm.warehouseId).toBe('default-warehouse')
    expect(vm.entries[0]!.zone).toBe('zone-1')

    const warehouseSelect = wrapper.getComponent({ name: 'ElSelect' })
    warehouseSelect.vm.$emit('update:modelValue', 'other-warehouse')
    await flushPromises()
    expect(vm.warehouseId).toBe('other-warehouse')
    expect(vm.entries[0]!.zone).toBe('')

    warehouseSelect.vm.$emit('update:modelValue', 'default-warehouse')
    await flushPromises()
    expect(vm.entries[0]!.zone).toBe('zone-1')
  })
  it('列表外发入库保留实收记录、材料属性和只读计划厂家，不显示可入上限', async () => {
    const { wrapper, vm } = await mountPage(structuredClone(order), true, { actionOnly: true, entryAction: 'return' })
    expect(vm.mode).toBe('RECEIPT')
    expect(wrapper.get('[aria-label="外发入库"]').attributes('data-fullscreen')).toBe('true')
    const headers = wrapper.findAll('.plan-entry-table th').map(item => item.text())
    expect(headers).toContain('材质'); expect(headers).toContain('规格'); expect(headers).toContain('切割长度 mm')
    expect(headers).toContain('计划加工厂'); expect(headers).not.toContain('加工单价')
    const cells = wrapper.findAll('.plan-entry-table tbody tr')[0]!.findAll('td')
    expect(headers).not.toContain('本次最多可入')
    expect(wrapper.findAll('.plan-entry-table col')).toHaveLength(headers.length)
    expect(cells).toHaveLength(headers.length)
    expect(cells[headers.indexOf('计划加工厂')]!.text()).toBe('加工厂')
    expect(wrapper.emitted('closed')).toBeUndefined()
  })
  it.each(['PUBLIC_SEMI', 'PUBLIC_CUTTING'] as const)('列表%s总单入库弹窗先展示实际任务单号', async sourceKind => {
    const value = { ...structuredClone(order), source_kind: sourceKind }
    vi.mocked(receipts.fetchTubeReceiptPreview).mockResolvedValue({ order: value, etag: value.etag, can_receive: true, blockers: [], actor_name: '', today: '2026-10-29', warehouses: [], zones: [], receipt: null })
    const { wrapper, vm } = await mountPage(value, true, { actionOnly: true, entryAction: 'return' })
    expect(vm.mode).toBe('RECEIPT')
    const identity = wrapper.get('[aria-label="外发入库"] > p')
    expect(identity.get('strong').text()).toBe(`生产任务单号 ${value.task_number}`)
    expect(identity.text()).toBe(`生产任务单号 ${value.task_number} · ${value.order_number} · ${value.product_name} · ${value.craft_name}`)
  })
  it('库存来源的需要外发显示总单计划，仓库详情和记录隐藏价款，车间保留', async () => {
    const value = structuredClone(order)
    value.dispatch_records = [{ id: 'batch', client_request_id: 'old', order_number: 'WF-batch', actual_dispatch_date: '2026-11-02', created_at: '', actor_name: '经办人', source_kind: 'PUBLIC_SEMI', zone_name: '未喷塑区', total_quantity: '10', lines: [{ component_identity: 'part-1', factory_id: 'factory-1', factory_name: '加工厂', quantity: '10', unit_price: '0.25' }] }]
    const { wrapper, vm } = await mountPage(value)
    expect(wrapper.getComponent({ name: 'TubeOutsourcingDetailTable' }).props('columns').some((column: { key: string }) => column.key === 'unit_price')).toBe(false)
    expect(wrapper.text()).not.toContain('元/支')
    await vm.open('DISPATCH')
    const headers = wrapper.findAll('.plan-entry-table th').map(item => item.text())
    expect(headers).not.toContain('本次可外发')
    expect(wrapper.findAll('.plan-entry-table tbody tr')[0]!.findAll('td')[headers.indexOf('需要外发（支）')]!.text()).toBe('900')
    const workshop = await mountPage(value, false)
    expect(workshop.wrapper.getComponent({ name: 'TubeOutsourcingDetailTable' }).props('columns').some((column: { key: string }) => column.key === 'unit_price')).toBe(true)
    expect(workshop.wrapper.getComponent({ name: 'TubeOutsourcingPlanRecords' }).props()).toMatchObject({ order: value, warehouse: false })
  })
  it.each([
    ['PUBLIC_CUTTING', 'DISPATCH'], ['SEWING', 'DISPATCH'],
    ['PUBLIC_CUTTING', 'RECEIPT'], ['SEWING', 'RECEIPT'],
  ] as const)('裁片%s的%s保留材料属性和套单位，厂家只读且隐藏价款', async (sourceKind, mode) => {
    const value = structuredClone(order)
    value.source_kind = sourceKind; value.craft_name = '裁剪'
    value.lines = [{ ...value.lines[0]!, part_name: '座面', material: '涤纶', fabric_material: '涤纶', specification: '40×50',
      fabric_color: '保存蓝色', pieces_per_set: '4', thickness: '', cutting_length_mm: '', spray_color: '' }]
    value.plan_options!.source_kinds = [{ value: 'PUBLIC_CUTTING', label: '已入库裁片半成品' }, { value: 'SEWING', label: '车缝完成未入库直发' }]
    vi.mocked(api.fetchTubeSource).mockResolvedValue({ ...structuredClone(sourceContext), source_kind: sourceKind, rows: [{
      ...sourceContext.rows[0]!, ...value.lines[0]!, specification: '45×60', fabric_color: '来源蓝色', pieces_per_set: '6',
      order_required: sourceContext.rows[0]!.order_required, stock_unit: '套', max_quantity: sourceKind === 'SEWING' ? '99999999999999' : '120',
    }] })
    vi.mocked(receipts.fetchTubeReceiptPreview).mockResolvedValue({ order: value, etag: 'v1', can_receive: true, blockers: [], actor_name: '经办人', today: '2026-11-02', warehouses: [{ id: 'warehouse-1', name: '半成品仓' }], zones: [], receipt: null })
    const { wrapper, vm } = await mountPage(value)
    const detailColumns = wrapper.getComponent({ name: 'TubeOutsourcingDetailTable' }).props('columns') as Array<{ key: string; num?: boolean }>
    expect(detailColumns).toEqual(expect.arrayContaining([{ key: 'fabric_color', label: '颜色', width: 90 }, { key: 'pieces_per_set', label: '每套片数', width: 90, num: true }]))
    expect(detailColumns).toContainEqual({ key: 'purchase_reference', label: '采购入库参考（套）', width: 150, num: true })
    await vm.open(mode)
    const headers = wrapper.findAll('.plan-entry-table th').map(item => item.text())
    expect(headers).toContain('每套片数'); expect(headers).toContain('颜色')
    expect(headers).toContain(mode === 'DISPATCH' ? '本次外发（套）' : '本次入库（套）')
    expect(headers).not.toContain('切割长度 mm'); expect(headers).not.toContain('喷塑颜色')
    expect(headers.some(label => /单价|金额/.test(label))).toBe(false)
    const cells = wrapper.findAll('.plan-entry-table tbody tr')[0]!.findAll('td')
    expect(cells[headers.indexOf('材质')]!.text()).toBe('涤纶')
    expect(cells[headers.indexOf('规格')]!.text()).toBe(mode === 'DISPATCH' ? '45×60' : '40×50')
    expect(cells[headers.indexOf('颜色')]!.text()).toBe(mode === 'DISPATCH' ? '来源蓝色' : '保存蓝色')
    expect(cells[headers.indexOf('每套片数')]!.text()).toBe(mode === 'DISPATCH' ? '6' : '4')
    expect(cells[headers.indexOf('每套片数')]!.classes()).toContain('num')
    expect(wrapper.find('[aria-label="座面加工厂"]').exists()).toBe(false)
    if (mode === 'DISPATCH') {
      expect(cells[headers.indexOf('需要外发（套）')]!.text()).toBe('900')
      expect(headers).not.toContain('本次可外发')
    } else {
      expect(headers).not.toContain('需要外发（套）')
      expect(headers).not.toContain('本次最多可入')
      expect(api.fetchTubeSource).not.toHaveBeenCalled()
    }
  })

  it.each(['permission', 'identity', 'blocked'] as const)('列表入口在%s受阻时仍显示可关闭和重新加载的弹窗', async reason => {
    const value = structuredClone(order)
    if (reason === 'permission') value.permissions.can_dispatch = false
    if (reason === 'identity') Object.assign(auth, { identityReady: false })
    const { wrapper, vm } = await mountPage(value, true, { actionOnly: true, entryAction: 'dispatch', blocked: reason === 'blocked' })
    expect(wrapper.find('[aria-label="材料发出"]').exists()).toBe(true)
    expect(wrapper.find('.plan-action-status').text()).not.toBe('')
    expect(wrapper.findAll('button').map(button => button.text())).toEqual(['关闭', '重新加载'])
    expect(api.fetchTubeSource).not.toHaveBeenCalled()
    await vm.reloadAction(); expect(wrapper.emitted('refresh')).toHaveLength(1)
    vm.close(); expect(wrapper.emitted('closed')).toHaveLength(1)
  })
  it('列表待核对请求显示核对入口，关闭不清除请求且按原厂家和原单价重放', async () => {
    const action: TubePlanPendingAction = { kind: 'DISPATCH', order_id: order.id, etag: 'old-etag', payload: { client_request_id: 'pending-old', actual_dispatch_date: '2026-11-01', source_kind: 'METAL', zone_id: null, remark: '', lines: [{ component_identity: 'part-1', quantity: '100', factory_id: 'original-factory', unit_price: '0.19' }] } }
    const raw = JSON.stringify(action); localStorage.setItem(key, raw)
    const { wrapper, vm } = await mountPage(structuredClone(order), true, { actionOnly: true, entryAction: 'return' })
    expect(wrapper.find('[aria-label="材料发出"]').exists()).toBe(true)
    expect(wrapper.findAll('button').map(button => button.text())).toContain('核对本次提交')
    vm.close(); expect(localStorage.getItem(key)).toBe(raw)
    await vm.postPending()
    expect(api.dispatchTubePlan).toHaveBeenCalledWith(order.id, action.payload, 'old-etag')
  })
  it('列表读取发货来源失败后保留可关闭弹窗并可重试，保存中不能关闭', async () => {
    vi.mocked(api.fetchTubeSource).mockRejectedValueOnce(new Error('来源读取失败'))
    const value = structuredClone(order); value.lines[0]!.quantity = '1300'
    const { wrapper, vm } = await mountPage(value, true, { actionOnly: true, entryAction: 'dispatch' })
    expect(wrapper.text()).toContain('来源读取失败'); expect(wrapper.find('[aria-label="材料发出"]').exists()).toBe(true)
    await vm.reloadAction(); expect(api.fetchTubeSource).toHaveBeenCalledTimes(2)
    let resolve!: (value: TubeOrderDetail) => void
    vi.mocked(api.dispatchTubePlan).mockImplementationOnce(() => new Promise(done => { resolve = done }))
    vm.entries[0]!.quantity = '100'; const saving = vm.submit(); vm.close()
    expect(wrapper.emitted('closed')).toBeUndefined()
    const action = JSON.parse(localStorage.getItem(key)!) as Extract<TubePlanPendingAction, { kind: 'DISPATCH' }>
    resolve({ ...structuredClone(order), etag: 'v2', dispatch_records: [{ id: 'batch', client_request_id: action.payload.client_request_id, order_number: 'WF-batch', actual_dispatch_date: '2026-11-02', created_at: '', actor_name: '经办人', source_kind: 'PUBLIC_SEMI', zone_name: '未喷塑区', total_quantity: '100', lines: [] }] })
    await saving; expect(wrapper.emitted('closed')).toHaveLength(1)
  })
  it('发料时外供辅料保留名称且没有输入控件，刷新后的旧数量不会提交', async () => {
    const value = typedColumnOrder()
    const material: TubeMaterialRow = { bom_line_id: 'strap', material_number: '', name: '织带', specification: '', material: '', color: '', unit: '米',
      required_quantity: '8', order_remaining: '8', available_stock: '8', max_quantity: '8', blockers: [],
      zones: [{ zone_id: 'material-zone', zone_name: '辅料区', warehouse_id: 'warehouse-1', warehouse_name: '辅料仓', available_quantity: '8' }] }
    const source = { ...structuredClone(sourceContext), source_kind: 'CUTTING' as const, part_flow: true, sewing_inputs: true,
      inputs: value.inputs!.map(piece => ({ ...piece, order_required: '200', max_quantity: '200', stock_quantity: null, blockers: [] })),
      material_source_revision: 'revision', material_rows: [{ ...material, external_supply: false }, { ...material, bom_line_id: 'zip', name: '拉链' }] }
    vi.mocked(api.fetchTubeSource).mockResolvedValue(source)
    const { wrapper, vm } = await mountPage(value, true, { actionOnly: true, entryAction: 'dispatch' })
    vm.materialEntries[0]!.quantity = '3'
    source.material_rows[0]!.external_supply = true
    await vm.loadSource()
    const rows = wrapper.get('.plan-material-table').findAll('tbody tr')
    expect(rows).toHaveLength(2)
    expect(rows[0]!.text()).toContain('织带（外供）')
    expect(rows[0]!.get('td[colspan]').text()).toBe('—')
    expect(rows[0]!.find('input,select,textarea,el-input-stub,el-select-stub,[role="combobox"]').exists()).toBe(false)
    for (const label of ['拉链本次辅料数量', '拉链辅料加工厂', '拉链辅料库区']) expect(rows[1]!.find(`[aria-label="${label}"]`).exists()).toBe(true)
    expect(vm.materialEntries[0]).toMatchObject({ quantity: '', factory: '', zone: '' })
    expect(vm.materialEntries[1]!.factory).toBe('factory-1')
    Object.assign(vm.materialEntries[1]!, { quantity: '2', zone: 'material-zone' })
    vm.entries[0]!.quantity = '1'
    await vm.submit()
    expect(api.dispatchTubePlan).toHaveBeenCalledWith(value.id, expect.objectContaining({
      materials: [{ bom_line_id: 'zip', quantity: '2', factory_id: 'factory-1', zone_id: 'material-zone' }],
    }), value.etag)
  })

  it('车缝辅料只列总单的外厂，默认第一家并保留人工改选', async () => {
    const value = typedColumnOrder()
    const first = { id: 'factory-1', name: '加工厂' }, second = { id: 'factory-2', name: '另一个外厂' }
    const part = value.lines[0]!
    value.lines.push(
      { ...part, id: 'another-part', component_identity: 'part-2', factory_id: second.id, factory_name: second.name },
      { ...part, id: 'third-part', component_identity: 'part-3' },
    )
    vi.mocked(api.fetchTubeSource).mockResolvedValue({
      ...sourceContext, factories: [second, { id: 'outside', name: '总单外的厂' }, first, { id: 'internal', name: '本厂' }],
      inputs: value.inputs!.map(piece => ({ ...piece, order_required: '200', max_quantity: '200', stock_quantity: null, blockers: [] })),
      material_source_revision: 'revision', material_rows: [{
        bom_line_id: 'strap', material_number: '', name: '织带', specification: '', material: '', color: '', unit: '米',
        required_quantity: '8', order_remaining: '8', available_stock: '8', max_quantity: '8', blockers: [],
        zones: [{ zone_id: 'material-zone', zone_name: '辅料区', warehouse_id: 'warehouse-1', warehouse_name: '辅料仓', available_quantity: '8' }],
      }],
    })
    const { wrapper, vm } = await mountPage(value, true, { actionOnly: true, entryAction: 'dispatch' }, false, true)
    const factorySelect = wrapper.findAllComponents(ElSelect)
      .find(select => select.attributes('aria-label') === '织带辅料加工厂')!
    expect(factorySelect.findAllComponents(ElOption).map(option => ({ id: option.props('value'), name: option.props('label') })))
      .toEqual([first, second])
    expect(factorySelect.props('modelValue')).toBe(first.id)
    factorySelect.vm.$emit('update:modelValue', second.id)
    await vm.loadSource()
    expect(factorySelect.props('modelValue')).toBe(second.id)
    vm.entries[0]!.quantity = '1'
    vm.materialEntries[0]!.quantity = '2'
    await vm.submit()
    expect(api.dispatchTubePlan).toHaveBeenCalledWith(value.id, expect.objectContaining({
      materials: [{ bom_line_id: 'strap', quantity: '2', factory_id: second.id, zone_id: 'material-zone' }],
    }), value.etag)
  })

  it.each(['unique', 'missing', 'multiple'] as const)('辅料厂家%s时只沿用总单唯一厂家，无法确定则禁用且拒绝提交', async mode => {
    const value = structuredClone(order); value.source_kind = 'SEWING'
    value.lines[0]!.quantity = '1300'
    const planned = { bom_line_id: 'bom-material-1', quantity: '3', factory_id: 'factory-1', zone_id: 'material-zone', factory_name: '加工厂', name: auxiliarySnapshot.name, unit: '米' }
    value.planned_materials = mode === 'missing' ? [] : mode === 'multiple' ? [planned, { ...planned, factory_id: 'factory-2', factory_name: '其他厂' }] : [planned]
    vi.mocked(api.fetchTubeSource).mockResolvedValue({ ...structuredClone(sourceContext), source_kind: 'SEWING', material_source_revision: 'revision', material_rows: [{ bom_line_id: 'bom-material-1', material_number: 'FL-1', name: auxiliarySnapshot.name, specification: '30mm', material: '涤纶', color: '黑', unit: '米', required_quantity: '10', order_remaining: '8', available_stock: '8', max_quantity: '8', blockers: [], zones: [{ zone_id: 'material-zone', zone_name: '辅料区', warehouse_id: 'material-warehouse', warehouse_name: '辅料仓', available_quantity: '8' }] }] })
    const { wrapper, vm } = await mountPage(value, true, { actionOnly: true, entryAction: 'dispatch' })
    expect(wrapper.find('[aria-label="保存织带辅料加工厂"]').exists()).toBe(false)
    const input = wrapper.findAllComponents({ name: 'ElInput' }).find(item => item.attributes('aria-label') === '保存织带本次辅料数量')!
    expect(input.props('disabled')).toBe(mode !== 'unique')
    expect(vm.materialEntries[0]!.factory).toBe(mode === 'unique' ? 'factory-1' : '')
    if (mode !== 'unique') expect(wrapper.text()).toContain('总单未指定唯一加工厂')
    vm.entries[0]!.quantity = '100'; vm.materialEntries[0]!.quantity = '2'; await vm.submit()
    if (mode === 'unique') expect(api.dispatchTubePlan).toHaveBeenCalledWith(order.id, expect.objectContaining({ materials: [{ bom_line_id: 'bom-material-1', quantity: '2', factory_id: 'factory-1', zone_id: 'material-zone' }] }), order.etag)
    else { expect(api.dispatchTubePlan).not.toHaveBeenCalled(); expect(vm.message).toContain('总单未指定唯一加工厂') }
  })

  it.each(['uid', 'generation', 'request', 'ready'] as const)('入库在%s边界后迟到成功不emit、不清记录', async boundary => {
    const { wrapper, vm } = await mountPage(); await vm.open('RECEIPT'); vm.entries[0]!.quantity = '200'; vm.entries[0]!.zone = 'received-zone'
    let resolve!: (value: TubeOrderDetail) => void
    vi.mocked(api.receiveTubePlan).mockImplementationOnce(() => new Promise(done => { resolve = done }))
    const submitting = vm.submit(); const raw = localStorage.getItem(key)!
    if (boundary === 'uid') auth.user!.id = 8
    else if (boundary === 'generation') auth.identityGeneration += 1
    else if (boundary === 'request') auth.identityRequestGeneration += 1
    else Object.assign(auth, { identityReady: false })
    resolve(receivedResult((JSON.parse(raw) as TubePlanPendingAction).payload.client_request_id)); await submitting
    expect(localStorage.getItem(key)).toBe(raw); expect(vm.pending).not.toBeNull(); expect(wrapper.emitted('updated')).toBeUndefined(); expect(ElMessage.success).not.toHaveBeenCalled()
  })
  it.each([new AxiosError('超时'), Object.assign(new AxiosError('拒绝'), { response: { status: 412 } }), new CanceledError('取消')])('旧入库拒绝或取消不启动刷新GET或清记录', async cause => {
    const { wrapper, vm } = await mountPage(); await vm.open('RECEIPT'); vm.entries[0]!.quantity = '200'; vm.entries[0]!.zone = 'received-zone'
    let reject!: (cause: unknown) => void
    vi.mocked(api.receiveTubePlan).mockImplementationOnce(() => new Promise((_, fail) => { reject = fail }))
    const submitting = vm.submit(); const raw = localStorage.getItem(key)!
    if (cause.code !== 'ERR_CANCELED') auth.identityRequestGeneration += 1
    reject(cause); await submitting
    expect(localStorage.getItem(key)).toBe(raw); expect(api.fetchTubeOrder).not.toHaveBeenCalled(); expect(wrapper.emitted('updated')).toBeUndefined(); expect(vm.message).toBe('')
  })
  it('卸载后迟到入库不emit、不清记录或提示', async () => {
    const { wrapper, vm } = await mountPage(); await vm.open('RECEIPT'); vm.entries[0]!.quantity = '200'; vm.entries[0]!.zone = 'received-zone'
    let resolve!: (value: TubeOrderDetail) => void
    vi.mocked(api.receiveTubePlan).mockImplementationOnce(() => new Promise(done => { resolve = done }))
    const submitting = vm.submit(); const raw = localStorage.getItem(key)!
    wrapper.unmount(); resolve(receivedResult((JSON.parse(raw) as TubePlanPendingAction).payload.client_request_id)); await submitting
    expect(localStorage.getItem(key)).toBe(raw); expect(wrapper.emitted('updated')).toBeUndefined(); expect(ElMessage.success).not.toHaveBeenCalled()
  })
  it('订单props切换后不能清旧单pending或emit旧单结果', async () => {
    const { wrapper, vm } = await mountPage(); await vm.open('RECEIPT'); vm.entries[0]!.quantity = '200'; vm.entries[0]!.zone = 'received-zone'
    let resolve!: (value: TubeOrderDetail) => void
    vi.mocked(api.receiveTubePlan).mockImplementationOnce(() => new Promise(done => { resolve = done }))
    const submitting = vm.submit(); const raw = localStorage.getItem(key)!
    await wrapper.setProps({ order: { ...structuredClone(order), id: 'another-plan' } })
    resolve(receivedResult((JSON.parse(raw) as TubePlanPendingAction).payload.client_request_id)); await submitting
    expect(localStorage.getItem(key)).toBe(raw); expect(wrapper.emitted('updated')).toBeUndefined(); expect(ElMessage.success).not.toHaveBeenCalled()
  })
  it.each(['', '{broken', '{"payload":{"client_request_id":"unknown"}}'])('unknown历史总单动作原样隔离：%s', async raw => {
    const unknownKey = 'tube-outsourcing-plan-action:v1:unknown:plan-1'; localStorage.setItem(unknownKey, raw)
    const { wrapper, vm } = await mountPage(); await vm.open('RECEIPT'); await vm.submit(); await vm.postPending()
    expect(localStorage.getItem(unknownKey)).toBe(raw); expect(localStorage.getItem(key)).toBeNull()
    expect(receipts.fetchTubeReceiptPreview).not.toHaveBeenCalled(); expect(api.fetchTubeOrder).not.toHaveBeenCalled(); expect(api.receiveTubePlan).not.toHaveBeenCalled()
    expect(wrapper.findAllComponents({ name: 'ElAlert' }).some(alert => String(alert.props('title')).includes('身份不明'))).toBe(true)
  })
  it('未核验身份不访问存储或API且显示原因', async () => {
    Object.assign(auth, { identityReady: false })
    const storage = vi.spyOn(Storage.prototype, 'getItem')
    const { wrapper, vm } = await mountPage(); await vm.open('RECEIPT'); await vm.submit()
    expect(storage).not.toHaveBeenCalled(); expect(receipts.fetchTubeReceiptPreview).not.toHaveBeenCalled(); expect(api.receiveTubePlan).not.toHaveBeenCalled()
    expect(wrapper.findAllComponents({ name: 'ElAlert' }).some(alert => String(alert.props('title')).includes('身份尚未核验'))).toBe(true)
    storage.mockRestore()
  })
  it('存储不可用时显示原因且不加载或提交', async () => {
    const storage = vi.spyOn(Storage.prototype, 'getItem').mockImplementation(() => { throw new Error('存储禁用') })
    const { wrapper, vm } = await mountPage(); await vm.open('RECEIPT'); await vm.submit()
    expect(api.fetchTubeOrder).not.toHaveBeenCalled(); expect(api.receiveTubePlan).not.toHaveBeenCalled()
    expect(wrapper.findAllComponents({ name: 'ElAlert' }).some(alert => String(alert.props('title')).includes('存储不可用'))).toBe(true)
    storage.mockRestore()
  })
  it('保存请求编号失败时显示阻断且不入库', async () => {
    const { vm } = await mountPage(); await vm.open('RECEIPT'); vm.entries[0]!.quantity = '200'; vm.entries[0]!.zone = 'received-zone'
    vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => { throw new Error('存储禁用') }); await vm.submit()
    expect(vm.message).toContain('无法保存请求编号'); expect(vm.pending).toBeNull(); expect(api.receiveTubePlan).not.toHaveBeenCalled()
  })
  it('清理存储失败保留原请求，不emit或成功提示', async () => {
    const { wrapper, vm } = await mountPage(); await vm.open('RECEIPT'); vm.entries[0]!.quantity = '200'; vm.entries[0]!.zone = 'received-zone'
    vi.spyOn(Storage.prototype, 'removeItem').mockImplementation(() => { throw new Error('存储禁用') }); await vm.submit()
    expect(localStorage.getItem(key)).not.toBeNull(); expect(vm.pending).not.toBeNull(); expect(wrapper.emitted('updated')).toBeUndefined(); expect(ElMessage.success).not.toHaveBeenCalled()
  })
  it.each(['', '{broken'])('当前账号损坏或空raw保留且不加载API：%s', async raw => {
    localStorage.setItem(key, raw); const { wrapper, vm } = await mountPage(); await vm.open('RECEIPT'); await vm.submit()
    expect(localStorage.getItem(key)).toBe(raw); expect(api.fetchTubeOrder).not.toHaveBeenCalled(); expect(receipts.fetchTubeReceiptPreview).not.toHaveBeenCalled(); expect(api.receiveTubePlan).not.toHaveBeenCalled()
    expect(wrapper.findAllComponents({ name: 'ElAlert' }).length).toBeGreaterThan(0)
  })
  it('拒绝后刷新GET迟到时不emit新身份页面', async () => {
    const { wrapper, vm } = await mountPage(); await vm.open('RECEIPT'); vm.entries[0]!.quantity = '200'; vm.entries[0]!.zone = 'received-zone'
    vi.mocked(api.receiveTubePlan).mockRejectedValueOnce(Object.assign(new AxiosError('版本变化'), { response: { status: 412 } }))
    let resolve!: (value: TubeOrderDetail) => void
    vi.mocked(api.fetchTubeOrder).mockImplementationOnce(() => new Promise(done => { resolve = done }))
    const submitting = vm.submit(); await flushPromises(); expect(api.fetchTubeOrder).toHaveBeenCalledTimes(1)
    auth.identityRequestGeneration += 1; resolve(structuredClone(order)); await submitting
    expect(wrapper.emitted('updated')).toBeUndefined(); expect(ElMessage.success).not.toHaveBeenCalled()
  })
  it('清理只删除本页原raw，保留另一页面替换记录', async () => {
    const { wrapper, vm } = await mountPage(); await vm.open('RECEIPT'); vm.entries[0]!.quantity = '200'; vm.entries[0]!.zone = 'received-zone'
    let resolve!: (value: TubeOrderDetail) => void
    vi.mocked(api.receiveTubePlan).mockImplementationOnce(() => new Promise(done => { resolve = done }))
    const submitting = vm.submit(); const original = localStorage.getItem(key)!
    const newer = '{"payload":{"client_request_id":"new-page"}}'; localStorage.setItem(key, newer)
    resolve(receivedResult((JSON.parse(original) as TubePlanPendingAction).payload.client_request_id)); await submitting
    expect(localStorage.getItem(key)).toBe(newer); expect(vm.pending).not.toBeNull(); expect(wrapper.emitted('updated')).toBeUndefined(); expect(ElMessage.success).not.toHaveBeenCalled()
  })
  it('普通同身份核验不改变代次，原总单操作正常完成', async () => {
    const { wrapper, vm } = await mountPage(); await vm.open('RECEIPT'); vm.entries[0]!.quantity = '200'; vm.entries[0]!.zone = 'received-zone'
    let resolve!: (value: TubeOrderDetail) => void
    vi.mocked(api.receiveTubePlan).mockImplementationOnce(() => new Promise(done => { resolve = done }))
    const submitting = vm.submit(); const raw = localStorage.getItem(key)!
    auth.user = { ...auth.user! }; resolve(receivedResult((JSON.parse(raw) as TubePlanPendingAction).payload.client_request_id)); await submitting
    expect(localStorage.getItem(key)).toBeNull(); expect(wrapper.emitted('updated')).toHaveLength(1); expect(ElMessage.success).toHaveBeenCalledTimes(1)
  })
  it('实际外发记录保留裁片辅料实际数量、加工厂和来源库区', async () => {
    const value = structuredClone(order)
    value.source_kind = 'SEWING'
    value.dispatch_records = [{ id: 'dispatch-1', client_request_id: 'dispatch-request', order_number: 'WF-batch', actual_dispatch_date: '2026-10-29', created_at: '', actor_name: '经办人', source_kind: 'SEWING', zone_name: '', total_quantity: '100', lines: [], materials: [{
      id: 'material-1', bom_line_id: 'bom-material-1', material_number: 'FL-1', name: '织唛', specification: '30mm', material: '涤纶', color: '黑', unit: '个', quantity: '12.5',
      component_identity: null, order_line_id: null, part_name: '', factory_id: 'factory-1', factory_name: '加工厂', zone_id: 'material-zone', zone_name: '辅料区', warehouse_id: 'material-warehouse', warehouse_name: '辅料仓',
    }] }]
    const { wrapper } = await mountPage(value)
    expect(wrapper.getComponent({ name: 'TubeOutsourcingPlanRecords' }).props('order').dispatch_records[0].materials).toEqual(value.dispatch_records[0]!.materials)
  })
  it('计划辅料和实发记录保留各自快照，登记外发只读取本次来源材料', async () => {
    const value = structuredClone(order)
    value.source_kind = 'SEWING'
    const planned = { ...auxiliarySnapshot, name: '计划保存织带', unit_name: '卷' }
    const dispatched = { ...auxiliarySnapshot, name: '实发保存织带', unit_name: '盒' }
    value.planned_materials = [{ bom_line_id: 'bom-material-1', quantity: '3', factory_id: 'factory-1', zone_id: 'material-zone', factory_name: '加工厂',
      name: planned.name, unit: planned.unit_name, material_catalog_id: planned.catalog_id, material_selection_snapshot: planned }]
    value.dispatch_records = [{ id: 'dispatch-1', client_request_id: 'dispatch-request', order_number: 'WF-batch', actual_dispatch_date: '2026-10-29', created_at: '', actor_name: '经办人', source_kind: 'SEWING', zone_name: '', total_quantity: '100', lines: [], materials: [{
      id: 'material-1', bom_line_id: 'bom-material-1', material_number: 'FL-1', name: dispatched.name, specification: '30mm', material: '涤纶', color: '黑', unit: dispatched.unit_name, quantity: '2',
      component_identity: null, order_line_id: null, part_name: '', factory_id: 'factory-1', factory_name: '加工厂', zone_id: 'material-zone', zone_name: '辅料区', warehouse_id: 'material-warehouse', warehouse_name: '辅料仓',
      material_catalog_id: dispatched.catalog_id, material_selection_snapshot: dispatched,
    }] }]
    vi.mocked(api.fetchTubeSource).mockResolvedValue({ ...structuredClone(sourceContext), source_kind: 'SEWING', material_rows: [{
      bom_line_id: 'bom-material-1', material_number: 'FL-1', name: auxiliarySnapshot.name, specification: '30mm', material: '涤纶', color: '黑', unit: auxiliarySnapshot.unit_name,
      required_quantity: '10', order_remaining: '8', available_stock: '8', max_quantity: '8', blockers: [], zones: [],
      material_catalog_id: auxiliarySnapshot.catalog_id, material_selection_snapshot: auxiliarySnapshot,
    }] })
    const { wrapper, vm } = await mountPage(value)
    expect(wrapper.text()).toContain('计划保存织带 3 卷')
    expect(wrapper.getComponent({ name: 'TubeOutsourcingPlanRecords' }).props('order').dispatch_records[0].materials[0].material_selection_snapshot).toEqual(dispatched)
    expect(wrapper.findAllComponents(ProcessingMaterialDetails).map(item => item.props('materials'))).toEqual([
      { input_material_selection_snapshot: planned },
    ])
    await vm.open('DISPATCH'); await flushPromises()
    expect(wrapper.findAllComponents(ProcessingMaterialDetails).map(item => item.props('materials'))).toEqual([
      { input_material_selection_snapshot: planned }, ...sourceContext.rows, { input_material_selection_snapshot: auxiliarySnapshot },
    ])
  })
  it('计划可超过BOM，累计实发在总单数量内时仍可分批外发', async () => {
    const value = structuredClone(order); value.lines[0]!.quantity = '2700'
    const { vm } = await mountPage(value)
    await vm.open('DISPATCH'); vm.entries[0]!.quantity = '1500'; await vm.submit()
    expect(api.fetchTubeSource).toHaveBeenCalledWith(expect.objectContaining({ plan_id: 'plan-1', source_kind: 'METAL' }))
    expect(api.dispatchTubePlan).toHaveBeenCalledWith('plan-1', expect.objectContaining({ lines: [{ component_identity: 'part-1', quantity: '1500', factory_id: 'factory-1' }] }), 'v1')
    expect(localStorage.getItem(key)).toBeNull()
  })
  it.each(['METAL', 'SEWING', 'PUBLIC_SEMI', 'PUBLIC_CUTTING'] as const)('%s按总单数量减累计已发限制本次外发', async sourceKind => {
    const value = structuredClone(order); value.source_kind = sourceKind; value.lines[0]!.quantity = '1500'
    vi.mocked(api.fetchTubeSource).mockResolvedValue({ ...structuredClone(sourceContext), source_kind: sourceKind })
    const { wrapper, vm } = await mountPage(value)
    await vm.open('DISPATCH')
    if (sourceKind === 'PUBLIC_SEMI') await selectTubeStockSource(wrapper)
    vm.entries[0]!.quantity = '301'; await vm.submit()
    expect(api.dispatchTubePlan).not.toHaveBeenCalled()
    expect(vm.message).toContain(`最多可发 300 ${sourceKind === 'SEWING' || sourceKind === 'PUBLIC_CUTTING' ? '套' : '支'}`)
    vm.entries[0]!.quantity = '300'; await vm.submit()
    expect(api.dispatchTubePlan).toHaveBeenCalledWith('plan-1', expect.objectContaining({ lines: [expect.objectContaining({ quantity: '300' })] }), 'v1')
  })
  it('历史累计已发超过总单时不能继续增加外发', async () => {
    const { vm } = await mountPage()
    await vm.open('DISPATCH'); vm.entries[0]!.quantity = '1'; await vm.submit()
    expect(api.dispatchTubePlan).not.toHaveBeenCalled(); expect(vm.message).toContain('最多可发 0 支')
  })
  it('发货仍受当前实际库存约束，不把计划额度当库存', async () => {
    const value = structuredClone(order); value.lines[0]!.quantity = '4000'
    const { wrapper, vm } = await mountPage(value)
    await vm.open('DISPATCH')
    vm.entries[0]!.quantity = '2401'
    wrapper.getComponent({ name: 'ElDropdown' }).vm.$emit('command', 'PUBLIC_SEMI')
    await flushPromises()
    const zone = wrapper.getComponent(ElSelect)
    expect(zone.props('modelValue')).toBe('')
    expect(api.fetchTubeSource).toHaveBeenCalledTimes(1)
    zone.vm.$emit('update:modelValue', 'zone-1')
    zone.vm.$emit('change', 'zone-1')
    await flushPromises()
    expect(api.fetchTubeSource).toHaveBeenLastCalledWith(expect.objectContaining({ source_kind: 'PUBLIC_SEMI', zone_id: 'zone-1' }))
    expect(wrapper.text()).toContain('当前库区可用（支）')
    expect(vm.entries[0]!.quantity).toBe('2401')
    await vm.submit()
    expect(api.dispatchTubePlan).not.toHaveBeenCalled()
    expect(wrapper.get('.plan-entry-table tbody tr [role="alert"]').text()).toContain('当前库区可用 2,400 支')
    vm.entries[0]!.quantity = '2400'; await vm.submit()
    expect(api.dispatchTubePlan).toHaveBeenCalledWith('plan-1', expect.objectContaining({ source_kind: 'PUBLIC_SEMI', zone_id: 'zone-1' }), 'v1')
  })
  it.each([true, false])('金工直发在计划余量之外显示实际可发量和阻断原因，逐行选来源 %s', async perLine => {
    const value = structuredClone(order)
    value.lines[0]!.quantity = '1500'
    value.plan_options!.per_line_sources = perLine
    const current = structuredClone(sourceContext)
    current.source_kind = 'METAL'
    current.rows[0]!.max_quantity = '12'
    current.rows[1]!.blockers = ['缺少有效的金工报工依据']
    vi.mocked(api.fetchTubeSource).mockResolvedValue(current)
    const { wrapper, vm } = await mountPage(value)
    await vm.open('DISPATCH')
    const rows = wrapper.findAll('.plan-entry-table tbody tr')
    expect(rows[0]!.text()).toContain('金工可直发 12 支')
    expect(rows[1]!.text()).toContain('缺少有效的金工报工依据')
    expect(rows[1]!.text()).not.toContain('2,400')
  })
  it('金工直发的空数和超量在本次外发的部件行提示', async () => {
    const value = structuredClone(order); value.lines[0]!.quantity = '1500'
    const { wrapper, vm } = await mountPage(value)
    await vm.open('DISPATCH'); await vm.submit()
    expect(wrapper.get('.plan-entry-table tbody tr [role="alert"]').text()).toContain('请在「本次外发」填写实际发出的支数')
    vm.entries[0]!.quantity = '301'; await vm.submit()
    expect(wrapper.get('.plan-entry-table tbody tr [role="alert"]').text()).toContain('横管：本次最多可发 300 支')
    expect(api.dispatchTubePlan).not.toHaveBeenCalled()
  })
  it('按总单独立入库，支持部分部件且数量可超过累计实发和目标', async () => {
    const { vm } = await mountPage()
    await vm.open('RECEIPT'); vm.entries[0]!.quantity = '10001'; vm.entries[0]!.zone = 'received-zone'; await vm.submit()
    const payload = vi.mocked(api.receiveTubePlan).mock.calls[0]![1]
    expect(payload.lines).toEqual([{ order_line_id: 'line-1', received_quantity: '10001', zone_id: 'received-zone' }])
    expect(payload).not.toHaveProperty('dispatch_id'); expect(payload).not.toHaveProperty('batch_id')
  })
  it('已超收且剩余外发为零仍可继续入库', async () => {
    const value = structuredClone(order)
    value.status = 'COMPLETED'; value.plan_summary!.receipt_progress = 100
    value.lines[0]!.received_quantity = '10001'; value.lines[0]!.receivable_quantity = '0'
    vi.mocked(receipts.fetchTubeReceiptPreview).mockResolvedValue({ order: value, etag: 'v1', can_receive: true, blockers: [], actor_name: '经办人', today: '2026-11-13', warehouses: [{ id: 'warehouse-1', name: '半成品仓' }], zones: [{ id: 'received-zone', warehouse_id: 'warehouse-1', warehouse: '半成品仓', name: '喷塑区' }], receipt: null })
    const { vm } = await mountPage(value)
    expect(vm.canReceive).toBe(true)
    await vm.open('RECEIPT'); vm.entries[0]!.quantity = '200'; vm.entries[0]!.zone = 'received-zone'; await vm.submit()
    expect(api.receiveTubePlan).toHaveBeenCalledOnce()
  })
  it('超时保留原请求，重试相同编号及ETag后才清理', async () => {
    vi.mocked(api.receiveTubePlan).mockRejectedValueOnce(new AxiosError('超时'))
    const { vm } = await mountPage()
    await vm.open('RECEIPT'); vm.entries[0]!.quantity = '200'; vm.entries[0]!.zone = 'received-zone'; await vm.submit()
    const original = JSON.parse(localStorage.getItem(key)!) as TubePlanPendingAction
    expect(vm.pending).not.toBeNull(); await vm.postPending()
    expect(api.receiveTubePlan).toHaveBeenLastCalledWith('plan-1', original.payload, original.etag)
    expect(api.receiveTubePlan).toHaveBeenCalledTimes(2); expect(vm.pending).toBeNull(); expect(localStorage.getItem(key)).toBeNull()
  })
  it('刷新查到原请求已成功时不再次POST', async () => {
    localStorage.setItem(key, JSON.stringify({ order_id: 'plan-1', etag: 'v1', kind: 'RECEIPT', payload: { client_request_id: 'previous', receipt_date: '2026-10-29', warehouse_id: 'warehouse-1', remark: '', lines: [{ order_line_id: 'line-1', received_quantity: '200', zone_id: 'received-zone' }] } }))
    vi.mocked(api.fetchTubeOrder).mockResolvedValue(receivedResult('previous'))
    const { vm } = await mountPage()
    expect(vm.pending).toBeNull(); expect(api.receiveTubePlan).not.toHaveBeenCalled(); expect(localStorage.getItem(key)).toBeNull()
  })
  it('挂载恢复查询未完成时禁止手动重放，GET确认成功只清理一次', async () => {
    const action: TubePlanPendingAction = { order_id: 'plan-1', etag: 'v1', kind: 'RECEIPT', payload: { client_request_id: 'recovering', receipt_date: '2026-11-02', warehouse_id: 'warehouse-1', remark: '', lines: [{ order_line_id: 'line-1', received_quantity: '200', zone_id: 'received-zone' }] } }
    const raw = JSON.stringify(action); localStorage.setItem(key, raw)
    let resolve!: (value: TubeOrderDetail) => void
    vi.mocked(api.fetchTubeOrder).mockImplementationOnce(() => new Promise(done => { resolve = done }))
    const remove = vi.spyOn(Storage.prototype, 'removeItem')
    const { wrapper, vm } = await mountPage(structuredClone(order), true, { actionOnly: true, entryAction: 'return' })
    try {
      const verify = wrapper.findAll('button').find(button => button.text() === '核对本次提交')!
      expect(verify.attributes('disabled')).toBeDefined()
      await vm.postPending()
      expect(api.receiveTubePlan).not.toHaveBeenCalled(); expect(localStorage.getItem(key)).toBe(raw)
    } finally { resolve(receivedResult('recovering')); await flushPromises() }
    expect(vm.pending).toBeNull(); expect(localStorage.getItem(key)).toBeNull()
    expect(remove.mock.calls.filter(([storageKey]) => storageKey === key)).toHaveLength(1)
    expect(vm.message).not.toContain('本地待核对记录已被其他页面更新')
    await vm.postPending(); expect(api.receiveTubePlan).not.toHaveBeenCalled()
  })
  it('挂载恢复GET失败后释放查询锁，原请求仍可核对', async () => {
    const action: TubePlanPendingAction = { order_id: 'plan-1', etag: 'v1', kind: 'RECEIPT', payload: { client_request_id: 'recover-failed', receipt_date: '2026-11-02', warehouse_id: 'warehouse-1', remark: '', lines: [{ order_line_id: 'line-1', received_quantity: '200', zone_id: 'received-zone' }] } }
    const raw = JSON.stringify(action); localStorage.setItem(key, raw)
    let reject!: (cause: unknown) => void
    vi.mocked(api.fetchTubeOrder).mockImplementationOnce(() => new Promise((_, fail) => { reject = fail }))
    const { wrapper, vm } = await mountPage(structuredClone(order), true, { actionOnly: true, entryAction: 'return' })
    try {
      await vm.postPending(); expect(api.receiveTubePlan).not.toHaveBeenCalled()
    } finally { reject(new AxiosError('恢复查询失败')); await flushPromises() }
    expect(localStorage.getItem(key)).toBe(raw); expect(vm.pending).toEqual(action)
    expect(vm.message).toContain('待核对记录读取失败')
    const verify = wrapper.findAll('button').find(button => button.text() === '核对本次提交')!
    expect(verify.attributes('disabled')).toBeUndefined()
    await vm.postPending()
    expect(api.receiveTubePlan).toHaveBeenCalledWith(order.id, action.payload, 'v1')
    expect(localStorage.getItem(key)).toBeNull()
  })
  it.each([403, 404])('未知提交再次核对遭%s拒绝时不遗忘原请求', async status => {
    vi.mocked(api.receiveTubePlan).mockRejectedValueOnce(new AxiosError('超时')).mockRejectedValueOnce(Object.assign(new AxiosError('权限变化'), { response: { status, data: { error: { message: '无权限' } } } }))
    const { vm } = await mountPage()
    await vm.open('RECEIPT'); vm.entries[0]!.quantity = '200'; vm.entries[0]!.zone = 'received-zone'; await vm.submit()
    const saved = localStorage.getItem(key)
    await vm.postPending()
    expect(localStorage.getItem(key)).toBe(saved); expect(vm.pending).not.toBeNull(); expect(vm.message).toContain('保留请求编号')
  })
  it('无实际收发权限或非仓库页面不打开写入流程', async () => {
    const { vm } = await mountPage(structuredClone(order), false)
    await vm.open('DISPATCH'); await vm.open('RECEIPT'); await vm.submit()
    expect(vm.mode).toBe(''); expect(api.dispatchTubePlan).not.toHaveBeenCalled(); expect(api.receiveTubePlan).not.toHaveBeenCalled()
  })
})

function correctionOrder(): TubeOrderDetail {
  const result = receivedResult('original-create')
  return { ...result, etag: 'fresh-v3', permissions: { ...result.permissions, can_correct_dispatch: true, can_correct_receive: true }, receipt_records: result.receipt_records!.map(record => ({ ...record, remark: '已保存入库备注' })) }
}
const correctionDraft: TubePlanRecordCorrectionDraft = { record_kind: 'RECEIPT', record_id: 'receipt-1', operation: 'UPDATE', business_date: '2026-11-02', lines: [{ component_identity: 'part-1', quantity: '180' }] }
function correctionResult(input: TubePlanRecordCorrectionInput): TubeOrderDetail {
  return { ...correctionOrder(), etag: 'corrected-v4', record_correction: {
    id: 'correction-id', client_request_id: input.client_request_id, record_kind: input.record_kind, record_id: input.record_id, operation: input.operation, created_at: '2026-11-02T10:00:00+08:00',
  } }
}
function correctionError(status: number, code = 'VALIDATION_ERROR') {
  return Object.assign(new AxiosError('更正拒绝'), { response: { status, data: { error: { code, message: '库存或版本需核对' } } } })
}
async function readyCorrection() {
  const mounted = await mountPage(correctionOrder())
  mounted.vm.correctionActive = true
  mounted.vm.preparedCorrection(correctionOrder())
  return mounted
}
describe('总单记录更正的持久请求协调', () => {
  it('真实父子组件联动：保留编辑窗提交，回执成功后关闭并更新实际入库记录', async () => {
    vi.mocked(api.fetchTubeOrder).mockResolvedValue(correctionOrder())
    let resolve!: (result: TubeOrderDetail) => void
    vi.mocked(api.correctTubePlanRecord).mockImplementationOnce(() => new Promise(done => { resolve = done }))
    const wrapper = mount(TubeOutsourcingPlanDetail, { props: { order: correctionOrder(), warehouse: true, onUpdated: value => { void wrapper.setProps({ order: value }) } }, global: { plugins: [ElementPlus], stubs: {
      AppWindowDialog: { props: ['modelValue', 'title', 'width'], template: '<section v-if="modelValue" role="dialog" :aria-label="title"><slot/><slot name="footer"/></section>' },
    } } })
    wrappers.push(wrapper); await flushPromises()
    await wrapper.get('button[aria-label="查看入库明细 RK-test"]').trigger('click'); await flushPromises()
    const click = async (label: string) => { await wrapper.get('[role="dialog"]').findAll('button').find(button => button.text() === label)!.trigger('click'); await flushPromises() }
    await click('调整记录'); await wrapper.get('input[aria-label="横管调整数量"]').setValue('180'); await click('保存调整')
    expect(wrapper.find('[aria-label="入库记录明细"]').exists()).toBe(true)
    expect(wrapper.get('input[aria-label="横管调整数量"]').attributes('disabled')).toBeDefined()
    expect(wrapper.get('.plan-receipt-records').findAll('button').find(button => button.text() === '外发入库')!.attributes('disabled')).toBeDefined()
    const input = vi.mocked(api.correctTubePlanRecord).mock.calls[0]![1]
    const result = correctionResult(input)
    result.receipt_records![0]!.total_received_quantity = '180'; result.receipt_records![0]!.lines[0]!.received_quantity = '180'
    resolve(result); await flushPromises()
    expect(wrapper.find('[role="dialog"]').exists()).toBe(false)
    expect(wrapper.get('.plan-receipt-records').text()).toContain('180'); expect(localStorage.getItem(key)).toBeNull()
  })
  it('用刚核对的父版本保存完整原部件，成功只认对应更正回执', async () => {
    vi.mocked(api.correctTubePlanRecord).mockImplementation(async (_, input) => {
      expect(JSON.parse(localStorage.getItem(key)!).payload).toEqual(input)
      return correctionResult(input)
    })
    const { vm, wrapper } = await readyCorrection()
    await vm.submitCorrection(structuredClone(correctionDraft), 'fresh-v3')
    expect(api.correctTubePlanRecord).toHaveBeenCalledWith('plan-1', { ...correctionDraft, client_request_id: expect.any(String) }, 'fresh-v3')
    expect(localStorage.getItem(key)).toBeNull(); expect(vm.pending).toBeNull(); expect(vm.correctionActive).toBe(false)
    expect(wrapper.emitted('updated')!.at(-1)![0]).toMatchObject({ etag: 'corrected-v4' })
  })
  it('整次删除请求不夹带明细或原因，不用记录消失判成功', async () => {
    vi.mocked(api.correctTubePlanRecord).mockResolvedValue({ ...correctionOrder(), receipt_records: [], record_correction: undefined })
    const { vm } = await readyCorrection()
    const input: TubePlanRecordCorrectionDraft = { record_kind: 'RECEIPT', record_id: 'receipt-1', operation: 'DELETE' }
    await vm.submitCorrection(input, 'fresh-v3')
    expect(api.correctTubePlanRecord).toHaveBeenCalledWith('plan-1', { ...input, client_request_id: expect.any(String) }, 'fresh-v3')
    expect(vm.pending).not.toBeNull(); expect(localStorage.getItem(key)).not.toBeNull(); expect(ElMessage.success).not.toHaveBeenCalled()
  })
  it.each(['client_request_id', 'record_kind', 'record_id', 'operation', 'id', 'created_at'] as const)('回执%s不符或缺失不清请求、不提示成功', async field => {
    vi.mocked(api.correctTubePlanRecord).mockImplementation(async (_, input) => {
      const result = correctionResult(input)
      Object.assign(result.record_correction!, { [field]: field === 'id' || field === 'created_at' ? '' : 'wrong' })
      return result
    })
    const { vm } = await readyCorrection(); await vm.submitCorrection(structuredClone(correctionDraft), 'fresh-v3')
    expect(vm.pending).not.toBeNull(); expect(localStorage.getItem(key)).not.toBeNull(); expect(ElMessage.success).not.toHaveBeenCalled()
  })
  it('超时后GET404保留原参数，随后同编号同ETag重放成功', async () => {
    vi.mocked(api.correctTubePlanRecord).mockRejectedValueOnce(new AxiosError('超时')).mockImplementationOnce(async (_, input) => correctionResult(input))
    vi.mocked(api.findTubePlanRecordCorrection).mockRejectedValueOnce(correctionError(404))
    const { vm } = await readyCorrection(); await vm.submitCorrection(structuredClone(correctionDraft), 'fresh-v3')
    const raw = localStorage.getItem(key)!, original = JSON.parse(raw) as Extract<TubePlanPendingAction, { kind: 'CORRECTION' }>
    await vm.checkCorrection()
    expect(localStorage.getItem(key)).toBe(raw); expect(vm.message).toContain('尚未查到')
    await vm.postPending()
    expect(api.correctTubePlanRecord).toHaveBeenLastCalledWith('plan-1', original.payload, original.etag)
    expect(localStorage.getItem(key)).toBeNull()
  })
  it.each([400, 409, 412, 428])('明确回滚%s保留编辑会话并要求重新核对，禁止沿旧版本再提交', async status => {
    vi.mocked(api.correctTubePlanRecord).mockRejectedValue(correctionError(status))
    const { vm } = await readyCorrection(); await vm.submitCorrection(structuredClone(correctionDraft), 'fresh-v3')
    expect(vm.pending).toBeNull(); expect(localStorage.getItem(key)).toBeNull(); expect(vm.correctionActive).toBe(true)
    expect(vm.correctionRefreshRequired).toBe(true); expect(vm.message).toContain('保留填写内容')
    await vm.submitCorrection(structuredClone(correctionDraft), 'fresh-v3')
    expect(api.correctTubePlanRecord).toHaveBeenCalledTimes(1)
  })
  it('UUID内容冲突409保留请求并GET核对，不当普通业务回滚清除', async () => {
    vi.mocked(api.correctTubePlanRecord).mockRejectedValue(correctionError(409, 'IDEMPOTENCY_CONFLICT'))
    vi.mocked(api.findTubePlanRecordCorrection).mockRejectedValue(correctionError(404))
    const { vm } = await readyCorrection(); await vm.submitCorrection(structuredClone(correctionDraft), 'fresh-v3')
    expect(api.findTubePlanRecordCorrection).toHaveBeenCalledOnce(); expect(vm.pending).not.toBeNull(); expect(localStorage.getItem(key)).not.toBeNull()
  })
  it('冲突回执即使共有字段相同也不认成功，刷新保留冲突标志且禁止POST重放', async () => {
    vi.mocked(api.correctTubePlanRecord).mockRejectedValue(correctionError(409, 'IDEMPOTENCY_CONFLICT'))
    vi.mocked(api.findTubePlanRecordCorrection).mockImplementation(async () => correctionResult((JSON.parse(localStorage.getItem(key)!) as Extract<TubePlanPendingAction, { kind: 'CORRECTION' }>).payload))
    const first = await readyCorrection(); await first.vm.submitCorrection(structuredClone(correctionDraft), 'fresh-v3')
    const raw = localStorage.getItem(key)!, stored = JSON.parse(raw) as Extract<TubePlanPendingAction, { kind: 'CORRECTION' }>
    expect(stored.request_conflict).toBe(true); expect(stored.payload).toMatchObject(correctionDraft)
    expect(ElMessage.success).not.toHaveBeenCalled(); expect(first.vm.message).toContain('不能据此确认')
    first.wrapper.unmount()
    const restored = await mountPage(correctionOrder(), true, { actionOnly: true, entryAction: 'dispatch' })
    expect(localStorage.getItem(key)).toBe(raw); expect(restored.vm.message).toContain('不会自动重放')
    expect(restored.wrapper.text()).not.toContain('按原请求重试')
    await restored.vm.postPending(); expect(api.correctTubePlanRecord).toHaveBeenCalledTimes(1)
    expect(localStorage.getItem(key)).toBe(raw); expect(ElMessage.success).not.toHaveBeenCalled()
  })
  it('冲突标记无法保存时停止自动核对，不清原请求或发起新的写入', async () => {
    vi.mocked(api.correctTubePlanRecord).mockImplementation(async () => {
      vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => { throw new Error('存储失效') })
      throw correctionError(409, 'IDEMPOTENCY_CONFLICT')
    })
    const { vm, wrapper } = await readyCorrection(); await vm.submitCorrection(structuredClone(correctionDraft), 'fresh-v3')
    expect(localStorage.getItem(key)).not.toBeNull(); expect(wrapper.text()).toContain('冲突标记未能写入')
    await vm.checkCorrection(); await vm.postPending()
    expect(api.findTubePlanRecordCorrection).not.toHaveBeenCalled(); expect(api.correctTubePlanRecord).toHaveBeenCalledTimes(1)
  })
  it.each([403, 404, 500])('更正%s或未知结果不清待核对请求', async status => {
    vi.mocked(api.correctTubePlanRecord).mockRejectedValue(correctionError(status))
    const { vm } = await readyCorrection(); await vm.submitCorrection(structuredClone(correctionDraft), 'fresh-v3')
    expect(localStorage.getItem(key)).not.toBeNull(); expect(vm.pending?.kind).toBe('CORRECTION')
  })
  it('保存中更正记录组件保持打开，仅busy和pending锁定；普通收发互斥', async () => {
    let resolve!: (result: TubeOrderDetail) => void
    vi.mocked(api.correctTubePlanRecord).mockImplementationOnce(() => new Promise(done => { resolve = done }))
    const { vm, wrapper } = await readyCorrection()
    const saving = vm.submitCorrection(structuredClone(correctionDraft), 'fresh-v3'); await flushPromises()
    const record = wrapper.findComponent({ name: 'TubeOutsourcingPlanRecords' })
    expect(record.props('blocked')).toBe(false); expect(record.props('busy')).toBe(true); expect(record.props('pending')).toBe(true)
    await vm.open('DISPATCH'); await vm.open('RECEIPT'); await vm.submitCorrection(structuredClone(correctionDraft), 'fresh-v3')
    expect(vm.mode).toBe(''); expect(api.correctTubePlanRecord).toHaveBeenCalledOnce(); expect(api.fetchTubeSource).not.toHaveBeenCalled()
    const action = vm.pending as Extract<TubePlanPendingAction, { kind: 'CORRECTION' }>
    resolve(correctionResult(action.payload)); await saving
  })
  it.each(['zero', 'missing', 'extra', 'duplicate'] as const)('拒绝%s部件集合或数量，不把0当删除明细', async reason => {
    const { vm } = await readyCorrection()
    const input = structuredClone(correctionDraft)
    if (input.operation !== 'UPDATE') throw new Error('fixture')
    if (reason === 'zero') input.lines[0]!.quantity = '0'
    else if (reason === 'missing') input.lines = []
    else input.lines.push({ component_identity: reason === 'extra' ? 'other' : 'part-1', quantity: '1' })
    await vm.submitCorrection(input, 'fresh-v3')
    expect(api.correctTubePlanRecord).not.toHaveBeenCalled(); expect(localStorage.getItem(key)).toBeNull()
  })
  it('存储失败不发送更正，另一页面已有待核对记录也不覆盖', async () => {
    const { vm } = await readyCorrection()
    localStorage.setItem(key, 'other-window')
    await vm.submitCorrection(structuredClone(correctionDraft), 'fresh-v3')
    expect(localStorage.getItem(key)).toBe('other-window'); expect(api.correctTubePlanRecord).not.toHaveBeenCalled()
    localStorage.removeItem(key)
    vi.spyOn(Storage.prototype, 'setItem').mockImplementationOnce(() => { throw new Error('存储不可用') })
    await vm.submitCorrection(structuredClone(correctionDraft), 'fresh-v3')
    expect(api.correctTubePlanRecord).not.toHaveBeenCalled(); expect(vm.message).toContain('尚未提交')
  })
  it.each(['identity', 'order', 'warehouse', 'blocked', 'unmount'] as const)('%s变化后更正迟到成功不清所属请求或覆盖页面', async boundary => {
    let resolve!: (result: TubeOrderDetail) => void
    vi.mocked(api.correctTubePlanRecord).mockImplementationOnce(() => new Promise(done => { resolve = done }))
    const { vm, wrapper } = await readyCorrection(); const saving = vm.submitCorrection(structuredClone(correctionDraft), 'fresh-v3')
    const raw = localStorage.getItem(key)!, action = JSON.parse(raw) as Extract<TubePlanPendingAction, { kind: 'CORRECTION' }>
    const count = wrapper.emitted('updated')?.length
    if (boundary === 'identity') auth.identityGeneration += 1
    else if (boundary === 'order') await wrapper.setProps({ order: { ...correctionOrder(), id: 'other-plan' } })
    else if (boundary === 'warehouse') await wrapper.setProps({ warehouse: false })
    else if (boundary === 'blocked') await wrapper.setProps({ blocked: true })
    else wrapper.unmount()
    resolve(correctionResult(action.payload)); await saving
    expect(localStorage.getItem(key)).toBe(raw)
    if (boundary === 'unmount') expect(wrapper.emitted('updated')).toBeUndefined()
    else expect(wrapper.emitted('updated')?.length).toBe(count)
    expect(ElMessage.success).not.toHaveBeenCalled()
  })
  it('刷新恢复更正先GET查询，actionOnly宿主能核对且不再打开新的收发', async () => {
    const action: TubePlanPendingAction = { kind: 'CORRECTION', order_id: 'plan-1', etag: 'fresh-v3', payload: { record_kind: 'RECEIPT', record_id: 'receipt-1', operation: 'DELETE', client_request_id: 'previous-correction' } }
    const raw = JSON.stringify(action); localStorage.setItem(key, raw)
    vi.mocked(api.findTubePlanRecordCorrection).mockRejectedValueOnce(correctionError(404)).mockResolvedValueOnce(correctionResult(action.payload))
    const { vm, wrapper } = await mountPage(correctionOrder(), true, { actionOnly: true, entryAction: 'dispatch' })
    expect(wrapper.find('[aria-label="收发记录更正核对"]').exists()).toBe(true)
    expect(api.fetchTubeSource).not.toHaveBeenCalled(); expect(api.correctTubePlanRecord).not.toHaveBeenCalled(); expect(localStorage.getItem(key)).toBe(raw)
    await vm.checkCorrection()
    expect(localStorage.getItem(key)).toBeNull(); expect(wrapper.emitted('closed')).toHaveLength(1)
  })
  it('恢复核对GET在途时禁止POST，确认回执后只清一次', async () => {
    const action: TubePlanPendingAction = { kind: 'CORRECTION', order_id: 'plan-1', etag: 'fresh-v3', payload: { ...structuredClone(correctionDraft), client_request_id: 'previous-correction' } }
    localStorage.setItem(key, JSON.stringify(action))
    let resolve!: (result: TubeOrderDetail) => void
    vi.mocked(api.findTubePlanRecordCorrection).mockImplementationOnce(() => new Promise(done => { resolve = done }))
    const { vm } = await mountPage(correctionOrder())
    await vm.postPending(); await vm.checkCorrection()
    expect(api.correctTubePlanRecord).not.toHaveBeenCalled(); expect(api.findTubePlanRecordCorrection).toHaveBeenCalledOnce()
    resolve(correctionResult(action.payload)); await flushPromises(); expect(localStorage.getItem(key)).toBeNull()
  })
})

describe('同一车缝总单按产品办理', () => {
  const colors = ['湖蓝（7716C）', '卡其（7535C）'] as const
  async function groupPage(entryAction?: 'dispatch' | 'return', existingRecord?: SewingGroupRecord, onlySecond = false, hostCanReceive = true, configure?: (order: TubeOrderDetail, i: number) => void, warehouse = true, multipleZones = false) {
    const variants = colors.map((label, index) => {
      const data = typedColumnOrder()
      Object.assign(data, { id: 'child-' + index, product_line_id: 'product-' + index, schedule_product_id: 'schedule-' + index,
        sewing_group_id: 'child-0', craft_name: '车缝', product_name: '空心椅', order_number: 'WF-公开', product_color_display: label,
        group_records: existingRecord ? [existingRecord] : [] })
      data.lines[0]!.id = 'line-' + index
      data.inputs![0]!.component_identity = 'piece-' + index
      data.plan_options!.per_line_sources = true
      configure?.(data, index)
      return data
    })
    if (existingRecord) {
      variants.forEach((member, index) => {
        member.permissions.can_correct_receive = true
        const receipt = receivedResult('child-request-' + index).receipt_records![0]!
        receipt.id = 'receipt-' + index
        receipt.lines[0] = { ...receipt.lines[0]!, order_line_id:member.lines[0]!.id,component_identity:'part-'+index,part_name:'床面',unit:'套',received_quantity:String(index+5) }
        member.receipt_records = [receipt]
      })
    }
    for (const value of variants) value.sewing_products = variants.map((v,i) => ({ id:v.id, product_line_id:v.product_line_id,
      schedule_product_id:v.schedule_product_id!, product_name:v.product_name, product_color_display:colors[i]!,
      line_number:i+1, etag:v.etag, status:v.status,order_number:v.order_number })).filter(p => !onlySecond || p.id === 'child-1')
    const current = variants[1]!
    current.permissions.can_receive = hostCanReceive
    const get = (id: string) => variants.find(item => item.id === id)!
    vi.mocked(api.fetchTubeOrder).mockImplementation(async id => get(id))
    vi.mocked(api.fetchTubeSource).mockImplementation(async params => {
      const member = variants.find(v => v.schedule_product_id === params.schedule_product_id)!
      if (member.screen_print_pieces) return { ...sourceContext, source_kind:params.source_kind ?? 'CUTTING', schedule_product_id:member.schedule_product_id,
        part_flow:true, screen_print_pieces:true, rows:member.lines.map(line => ({...sourceContext.rows[0]!, ...line, order_required:'200', max_quantity:'200'})) }
      if (member.source_kind === 'METAL') return { ...sourceContext, source_kind: 'METAL', schedule_product_id: member.schedule_product_id,
        rows: member.lines.map(line => ({ ...sourceContext.rows[0]!, component_identity: line.component_identity,
          part_name: line.part_name, spray_color: line.spray_color })) }
      return { ...sourceContext, source_kind:'CUTTING', schedule_product_id:member.schedule_product_id, part_flow:true, sewing_inputs:true,
        inputs:member.inputs!.map(p => ({ ...p, max_quantity:'200', order_required:'200', stock_quantity:null, blockers:[] })) }
    })
    vi.mocked(receipts.fetchTubeReceiptPreview).mockImplementation(async id => {
      const member = get(id), warehouse = member.screen_print_pieces ? '裁剪布面仓' : '半成品仓'
      return {order:member,etag:'v1',can_receive:true,blockers:[],actor_name:'经办人',today:'2026-12-04',
        warehouses:[{id:'wh',name:warehouse}],zones:[{id:'z',name:member.screen_print_pieces ? '三楼' : '车缝区',warehouse,warehouse_id:'wh'},
          ...(multipleZones ? [{id:'zone2',name:'二区',warehouse,warehouse_id:'wh'}] : [])],receipt:null}
    })
    vi.mocked(groupApi.fetchSewingGroupMaterials).mockResolvedValue({factories:[{id:'factory-1',name:'甲厂'}],material_rows:[
      {material_key:'webbing',name:'织带',material_number:'FL1',specification:'20mm',unit:'米',color:'黑',material:'涤纶',blockers:[],available_stock:'8',
        zones:[{zone_id:'z',zone_name:'辅料区',warehouse_id:'wh',warehouse_name:'辅料仓',available_quantity:'8'}]}]})
    vi.mocked(groupApi.postSewingOperation).mockImplementation(async (id, action) => ({
      ...get(id),etag:'v2',group_records:action.kind === 'CORRECTION' ? [] : [{
        id:'group-voucher',record_number:'业务凭证',record_kind:action.kind,client_request_id:action.payload.client_request_id,
        can_correct:true,business_date:'2026-12-04',remark:'',products:[],materials:[] }],
      ...(action.kind === 'CORRECTION' ? {record_correction:{...action.payload, created_at:'',id:'correction'}} : {}),
    }))
    const wrap = mount(SewingGroupPlanDetail,{attachTo: document.body, props:{order:current,warehouse,actionOnly:!!entryAction,entryAction},global:{plugins:[ElementPlus],stubs:{
      AppWindowDialog:{name:'AppWindowDialog',props:['modelValue','title'],template:'<section v-if="modelValue" :aria-label="title"><slot/><slot name="footer"/></section>'},
      ElInput:{props:['modelValue','disabled'],emits:['update:modelValue'],template:'<input :value="modelValue" :disabled="disabled" @input="$emit(\'update:modelValue\',$event.target.value)" />'},
      ElDatePicker:true, ElProgress:true, TubeOutsourcingDetailTable:true, ComponentSourceMaterials:true,
      ProcessingMaterialDetails:{props:['materials'],template:'<span><slot/></span>'},
    }}})
    wrappers.push(wrap); await flushPromises()
    function colorPicker(label: string) {
      return wrap.get<HTMLElement>(`[role="combobox"][aria-label="${label}"]`).element.closest<HTMLElement>('.el-select')!
    }
    async function colorOptions(label: string) {
      const field = colorPicker(label)
      if (field.querySelector('[role="combobox"]')!.getAttribute('aria-expanded') !== 'true') {
        field.querySelector<HTMLElement>('.el-select__wrapper')!.click()
      }
      await flushPromises()
      const id = field.querySelector('[role="combobox"]')!.getAttribute('aria-controls')!
      return [...document.getElementById(id)!.querySelectorAll<HTMLElement>('[role="option"]')]
    }
    const labels = colors.map(item => '空心椅 · ' + item)
    async function chooseEntry(label: string, indices: number[], states?: string[]) {
      const field = colorPicker(label)
      const select = wrap.findAllComponents(ElSelect).find(item => item.props('ariaLabel') === label)!
      expect(select.props('multiple')).toBe(true)
      const options = await colorOptions(label)
      const text = options.map(option => option.textContent!.trim())
      expect(text.map(value => value.replace(/\s*(已填写|未填写)$/, ''))).toEqual(labels)
      if (states) expect(text.map(value => value.match(/(已填写|未填写)$/)?.[0])).toEqual(states)
      const selected = select.props('modelValue') as string[]
      const previous = variants.flatMap((member, i) => selected.includes(member.id) ? [i] : [])
      for (const i of [...previous.filter(i => !indices.includes(i)), ...indices.filter(i => !previous.includes(i))]) {
        options[i]!.click()
        await flushPromises()
      }
      const input = field.querySelector<HTMLInputElement>('[role="combobox"]')!
      if (indices.length < options.length) {
        expect(input.getAttribute('aria-expanded')).toBe('true')
        await new DOMWrapper(input).trigger('keydown', { key: 'Escape', code: 'Escape' })
        await flushPromises()
      }
      expect(input.getAttribute('aria-expanded')).toBe('false')
      const ids = select.props('modelValue') as string[]
      expect([...ids].sort()).toEqual(indices.map(i => variants[i]!.id).sort())
      const summary = field.querySelector('.el-select__selection')!.textContent!
      if (ids.length) expect(summary).toContain(labels[variants.findIndex(member => member.id === ids[0])]!)
      if (ids.length > 1) expect(summary).toMatch(/\+\s*1/)
    }
    async function chooseColor(label: string, color: string, states?: string[]) {
      if (current.source_kind !== 'METAL' && ['材料发出产品颜色', '入库产品颜色'].includes(label)) {
        return chooseEntry(label, [colors.findIndex(item => item === color)], states)
      }
      const options = await colorOptions(label)
      const text = options.map(option => option.innerText?.trim() || option.textContent?.trim())
      if (label === '材料发出产品颜色') expect(text.map(value => value?.replace(/\s*(已填写|未填写)$/, ''))).toEqual(labels)
      else expect(text).toEqual(labels)
      options.find(option => option.textContent?.includes(color))!.click()
      await flushPromises()
      const selectedText = colorPicker(label).querySelector('.el-select__selection')?.textContent?.trim()
      if (label === '材料发出产品颜色') {
        expect(selectedText?.replace(/\s*(已填写|未填写)$/, '')).toBe('空心椅 · ' + color)
      } else expect(selectedText).toBe('空心椅 · ' + color)
    }
    function memberInput(index: number) {
      const container = current.screen_print_pieces ? 'tbody' : 'fieldset'
      return wrap.get<HTMLInputElement>(`${container}[aria-label="${labels[index]}"] input[aria-label$="本次数量"]`)
    }
    function visibleInput(label: string) {
      const visible = wrap.findAll<HTMLInputElement>(`input[aria-label="${label}"]`).filter(input =>
        input.element.closest<HTMLElement>('fieldset.group-entry')?.style.display !== 'none')
      expect(visible).toHaveLength(1)
      return visible[0]!
    }
    return {wrap,variants,current,chooseColor,chooseEntry,colorPicker,visibleInput,memberInput, click:async (label:string) => {
      await wrap.findAll('button').find(b => b.text() === label)!.trigger('click'); await flushPromises()
    }}
  }
  it('丝印一个颜色回齐后，只加载另一色并直接定位到待收的裁片', async () => {
    const { wrap } = await groupPage('return', undefined, false, true, (order, index) => {
      order.screen_print_pieces = true
      order.sewing_inputs = false
      const first = order.lines[0]!
      first.receivable_quantity = '0'
      if (index === 1) order.lines.push({...first, id:'waiting', component_identity:'waiting-piece', part_name:'外袋大片', receivable_quantity:'6'})
    })
    const products = wrap.findAll('.print-entry-table tbody')
    expect(products).toHaveLength(1)
    expect(products[0]!.attributes('aria-label')).toContain(colors[1])
    wrap.getComponent({name:'AppWindowDialog'}).vm.$emit('opened')
    await flushPromises()
    expect(wrap.find('[role="combobox"][aria-label="入库产品颜色"]').exists()).toBe(false)
    expect(document.activeElement).toBe(products[0]!.get('input[aria-label$="外袋大片本次数量"]').element)
    expect(receipts.fetchTubeReceiptPreview).toHaveBeenCalledWith('child-1', true)
    expect(receipts.fetchTubeReceiptPreview).not.toHaveBeenCalledWith('child-0', true)
  })

  it.each(['丝印', '喷塑'])('%s 合单发料直接填写各颜色，无须读取车缝辅料', async craft => {
    const { wrap, chooseEntry } = await groupPage('dispatch', undefined, false, true, order => {
      order.screen_print_pieces = craft === '丝印'
      order.source_kind = craft === '丝印' ? 'CUTTING' : 'METAL'
      order.sewing_inputs = false
    })
    expect(groupApi.fetchSewingGroupMaterials).not.toHaveBeenCalled()
    expect(wrap.findAll(craft === '丝印' ? '.print-entry-table tbody' : 'fieldset.group-entry')).toHaveLength(2)
    if (craft === '丝印') {
      expect(wrap.findAll('button').find(button => button.text() === '确认材料发出')!.attributes('disabled')).toBeDefined()
      await chooseEntry('材料发出产品颜色', [0, 1])
    }
    expect(wrap.findAll('button').find(button => button.text() === '确认材料发出')!.attributes('disabled')).toBeUndefined()
  })

  function configurePrint(member: TubeOrderDetail, index: number) {
    Object.assign(member,{craft_name:'丝印',screen_print_pieces:true,sewing_inputs:false,planned_materials:[]})
    Object.assign(member.lines[0]!,{component_identity:'print-piece-'+index, part_name:'椅面',unit:'片',
      dispatched_quantity:'20',received_quantity:'0',receivable_quantity:'20'})
  }
  function withoutUsage(member: TubeOrderDetail) {
    delete member.lines[0]!.bom_quantity
    delete member.lines[0]!.order_required
  }
  it('丝印完成进度按各色需求加权，服务端进度已含直送', async () => {
    const { wrap } = await groupPage(undefined, undefined, false, true, (member, index) => {
      configurePrint(member, index)
      const total = {unit:'片', bom_quantity: index ? '300' : '100', planned_quantity: index ? '300' : '100',
        dispatched_quantity:'100', received_quantity:'0', transferred_quantity: index ? '0' : '100'}
      Object.assign(member.plan_summary!, total, {quantity_totals:[total], receipt_progress:index ? 0 : 100})
      if (!index) member.status = 'COMPLETED'
    })
    expect(wrap.get('.plan-context').text()).toContain('丝印进度 25%')
    expect(wrap.get('[aria-label="丝印合单明细"] table').text()).toContain('交付达标')
  })
  it('喷塑合单切换成品颜色仍显示原管材发料字段和每色实际数量', async () => {
    const { wrap, chooseColor, click } = await groupPage('dispatch', undefined, false, true, (member, i) => {
      Object.assign(member, { part_flow: false, sewing_inputs: false, source_kind: 'METAL', craft_name: '喷塑',
        plan_options: { ...structuredClone(order.plan_options), per_line_sources: true } })
      Object.assign(member.lines[0]!, { component_identity: 'leg-' + i, part_name: '椅腿管', material: '钢', unit: '支',
        spray_color: i ? '砂灰' : '哑黑', quantity: i ? '70' : '120', dispatched_quantity: i ? '30' : '25', received_quantity: i ? '14' : '10' })
    })
    await click('查看或调整各款分配')
    for (const [index, color] of colors.entries()) {
      await chooseColor('材料发出产品颜色', color)
      const table = wrap.get(`fieldset[aria-label="空心椅 · ${color}"] .plan-entry-table--tube`)
      expect(table.isVisible()).toBe(true)
      const headers = table.findAll('thead th').map(cell => cell.text())
      const cells = table.findAll('tbody tr:first-child td')
      expect(headers).toContain('本次外发（支）')
      expect(headers).toContain('来源 / 库区')
      const fields = ['喷塑颜色', '需要外发（支）', '累计已发', '累计入库', '本单剩余可发（支）']
      expect(fields.map(label => cells[headers.indexOf(label)]!.text()))
        .toEqual(index ? ['砂灰', '70', '30', '14', '40'] : ['哑黑', '120', '25', '10', '95'])
    }
  })
  async function powderDispatchPage() {
    return groupPage(undefined, undefined, false, true, (member, i) => {
      Object.assign(member, { part_flow: false, sewing_inputs: false, source_kind: 'METAL', craft_name: '喷塑',
        plan_options: { ...structuredClone(order.plan_options), per_line_sources: true, zones: [
          { id: 'raw', name: '一楼', warehouse_id: 'wh', warehouse_name: '原料管材仓', warehouse_type: 'MATERIAL' }] } })
      Object.assign(member.lines[0]!, { component_identity: 'pipe-' + i, powder_stock_key: 'same-pipe', part_name: '椅腿管',
        quantity: '60', dispatched_quantity: '0', received_quantity: '0' })
    })
  }
  it('喷塑发出把厂名和日期分列，回车和向下键跳过已发完的数量框', async () => {
    const { wrap } = await groupPage('dispatch', undefined, false, true, member => {
      Object.assign(member, { part_flow: false, sewing_inputs: false, source_kind: 'METAL', craft_name: '喷塑',
        plan_options: { ...structuredClone(order.plan_options), per_line_sources: true } })
      member.lines = ['靠背管', '交叉管', '扶手管', '短管'].map((part_name, i) => ({
        ...member.lines[0]!, id: member.id + i, component_identity: member.id + i, powder_stock_key: part_name,
        part_name, quantity: '100', dispatched_quantity: i === 1 ? '100' : '0', factory_name: '喷塑一厂', expected_return_date: '2026-12-31',
      }))
    })
    const table = wrap.get('.powder-dispatch')
    const headers = table.findAll('th').map(el => el.text())
    const first = table.get('tbody tr').findAll('td')
    expect(first[headers.indexOf('加工厂')]!.text()).toBe('喷塑一厂')
    expect(first[headers.indexOf('预计回货')]!.text()).toBe('2026-12-31')
    const fields = table.findAll<HTMLInputElement>('.powder-total')
    expect(fields).toHaveLength(4)
    expect(fields[1]!.element.disabled).toBe(true)
    expect(fields[1]!.element.placeholder).toBe('本单已发完')
    expect(table.text()).not.toContain('本单已发完')
    fields[0]!.element.focus()
    await fields[0]!.trigger('keydown', { key: 'Enter' })
    expect(document.activeElement).toBe(fields[2]!.element)
    await fields[2]!.trigger('keydown', { key: 'ArrowDown' })
    expect(document.activeElement).toBe(fields[3]!.element)
    expect(groupApi.postSewingOperation).not.toHaveBeenCalled()
  })
  it('金工直发合计忽略原库存标识，只分配给来源就绪且本行可发的款', async () => {
    const { wrap, click } = await powderDispatchPage()
    const original = vi.mocked(api.fetchTubeSource).getMockImplementation()!
    vi.mocked(api.fetchTubeSource).mockImplementation(async params => {
      const data = await original(params)
      const first = params.schedule_product_id === 'schedule-0'
      Object.assign(data.rows[0]!, { input_stock_key: first ? null : 'metal', max_quantity: first ? '60' : '17',
        pool_available: '0', blockers: first ? ['未领料'] : [] })
      return data
    })
    await click('材料发出')
    expect(wrap.findAll('.powder-total')).toHaveLength(1)
    const input = wrap.get<HTMLInputElement>('input.powder-total')
    input.element.value = '18'
    await input.trigger('change')
    expect(wrap.text()).toContain('本次最多可发 17 支')
    input.element.value = '17'
    await input.trigger('change')
    await click('确认材料发出')
    expect(groupApi.postSewingOperation).toHaveBeenCalledWith(expect.anything(), expect.objectContaining({
      payload: expect.objectContaining({ products: [{ plan_id: 'child-1', batches: [
        expect.objectContaining({ source_kind: 'METAL', lines: [expect.objectContaining({ quantity: '17' })] })] }] }) }))
  })
  it('整单金工来源不可用时说明原因，改从仓库发仍只算一次共用库存', async () => {
    const { wrap, click } = await powderDispatchPage()
    const original = vi.mocked(api.fetchTubeSource).getMockImplementation()!
    vi.mocked(api.fetchTubeSource).mockImplementation(async params => {
      const data = await original(params)
      if (params.source_kind === 'PUBLIC_SEMI') {
        Object.assign(data.rows[0]!, { input_stock_key: 'same-stock', max_quantity: '35', pool_available: '35' })
        return { ...data, source_kind: 'PUBLIC_SEMI' }
      }
      return { ...data, ready: false, blockers: ['金工排产不可用'] }
    })
    await click('材料发出')
    const table = wrap.findAll('table').find(t => t.find('.powder-total').exists())!
    expect(table.get('input.powder-total').attributes('placeholder')).toBe('金工排产不可用')
    expect(table.text()).not.toContain('金工排产不可用')
    expect(table.get<HTMLInputElement>('input.powder-total').element.disabled).toBe(true)
    const select = table.getComponent(ElSelect)
    expect(select.props('disabled')).toBe(false)
    select.vm.$emit('change', 'PUBLIC_SEMI:raw')
    await flushPromises()
    expect(table.get('input.powder-total').attributes('placeholder')).toBe('')
    expect(table.get<HTMLInputElement>('input.powder-total').element.disabled).toBe(false)
    expect(table.get('tbody tr').findAll('td')[table.findAll('th').findIndex(cell => cell.text() === '可发')]!.text()).toBe('35')
  })
  it('合并入库等待所有款的库区读取完成后才开放合计输入', async () => {
    const { wrap, click } = await groupPage(undefined, undefined, false, true, member => {
      Object.assign(member, { source_kind: 'METAL', sewing_inputs: false, part_flow: false })
      member.lines[0]!.powder_stock_key = 'same-pipe'
    })
    const original = vi.mocked(receipts.fetchTubeReceiptPreview).getMockImplementation()!
    let ready!: () => void
    const pending = new Promise<void>(resolve => { ready = resolve })
    vi.mocked(receipts.fetchTubeReceiptPreview).mockImplementation(async (...args) => {
      if (args[0] === 'child-1') await pending
      return original(...args)
    })
    await click('外发入库')
    const inputs = () => wrap.findAll<HTMLInputElement>('input.powder-total')
    expect(inputs().length).toBeGreaterThan(0)
    expect(inputs().every(i => i.element.disabled)).toBe(true)
    ready()
    await flushPromises()
    expect(inputs()).toHaveLength(1)
    expect(inputs()[0]!.element.disabled).toBe(false)
  })
  it.each(['dispatch', 'return'] as const)('相同喷塑管件 %s 合计填一次，仍提交两个原始 BOM 行', async action => {
    const { wrap, click } = await groupPage(action, undefined, false, true, (member, i) => {
      Object.assign(member, { part_flow: false, sewing_inputs: false, source_kind: 'METAL', craft_name: '喷塑',
        plan_options: { ...structuredClone(order.plan_options), per_line_sources: true } })
      Object.assign(member.lines[0]!, { component_identity: 'pipe-' + i, powder_stock_key: 'same-pipe', part_name: '椅腿管',
        quantity: i ? '40' : '60', dispatched_quantity: '0', received_quantity: '0' })
    })
    const input = wrap.get('input.powder-total')
    await input.setValue('5')
    await input.trigger('change')
    await click(action === 'dispatch' ? '确认材料发出' : '确认入库')
    const products = ['3','2'].map((q,i) => action === 'dispatch'
      ? {plan_id: 'child-' + i, batches: [expect.objectContaining({lines: [expect.objectContaining({component_identity:'pipe-' + i, quantity:q})]})]}
      : {plan_id:'child-' + i, lines:[expect.objectContaining({order_line_id:'line-' + i, received_quantity:q})]})
    expect(groupApi.postSewingOperation).toHaveBeenCalledWith(expect.anything(),expect.objectContaining({
      payload: expect.objectContaining({ products }) }))
  })
  it('车间查看合计后，编辑仍只读取所选颜色的原单行', async () => {
    const { wrap, click, chooseColor } = await groupPage(undefined, undefined, false, true, member => {
      member.permissions.can_edit_quantity = true
    }, false)
    expect(wrap.find('[aria-label="详情产品颜色"]').exists()).toBe(false)
    await click('编辑计划数量与单价')
    await chooseColor('编辑产品颜色', colors[1])
    expect(api.fetchTubeOrder).toHaveBeenLastCalledWith('child-1', false)
    const table = wrap.findAllComponents({ name: 'TubeOutsourcingDetailTable' }).find(t => t.classes().includes('plan-quantity-table'))!
    expect(table.props('rows').map((row: {id: string}) => row.id)).toEqual(['line-1'])
    await click('关闭')
    expect(api.updateTubePlanQuantity).not.toHaveBeenCalled()
  })
  it.each([['0.20', 1], ['0.30', 2]] as const)('车间丝印按裁片合计，第二款单价 %s 时显示 %s 行', async (price, expected) => {
    const { wrap } = await groupPage(undefined, undefined, false, true, (member, index) => {
      configurePrint(member, index)
      Object.assign(member.lines[0]!, { fabric_plan_part_key: 'seat', quantity: '10', unit_price: index ? price : '0.20' })
    }, false)
    const table = wrap.findComponent({ name: 'TubeOutsourcingDetailTable' })
    expect(table.props('rows')).toHaveLength(expected)
    expect(table.props('rows')[0].quantity).toBe(expected === 1 ? '20' : '10')
    expect(wrap.get('[aria-label="丝印合单明细"] table').findAll('tbody tr')).toHaveLength(1)
    expect(wrap.find('[aria-label="详情产品颜色"]').exists()).toBe(false)
  })
  it('丝印详情同表列出各色裁片和数量', async () => {
    const {wrap} = await groupPage(undefined,undefined,false,true,configurePrint)
    expect(wrap.find('[aria-label="详情产品颜色"]').exists()).toBe(false)
    const summary = wrap.get('[aria-label="丝印合单明细"] table')
    expect(summary.findAll('tbody tr').map(row => row.find('td').text())).toEqual(colors.map(color => '空心椅 · ' + color))
    const table = wrap.findComponent({name:'TubeOutsourcingDetailTable'})
    expect(table.props('rows')).toMatchObject(colors.map((color,i) => ({id:'line-'+i,part_name:'椅面',productLabel:'空心椅 · ' + color})))
  })
  it('合单丝印材料发出按颜色显示原单需要外发和剩余待发', async () => {
    const { wrap, chooseEntry } = await groupPage('dispatch', undefined, false, true, (member, index) => {
      configurePrint(member, index)
      Object.assign(member.lines[0]!, index === 0
        ? { quantity: '300', dispatched_quantity: '40' }
        : { quantity: '120', dispatched_quantity: '15' })
    })
    await chooseEntry('材料发出产品颜色', [0, 1])
    const table = wrap.get('table.print-entry-table')
    const headers = table.findAll('thead th').map(cell => cell.text())
    const quantities = ['需要外发', '累计实发', '剩余待发', '可外发数量']
    expect(headers).toEqual(expect.arrayContaining(quantities))
    const rows = table.findAll('tbody tr').map(row => {
      const cells = row.findAll('td')
      return [cells[0]!.text(), ...quantities.map(label => cells[headers.indexOf(label)]!.text())]
    })
    expect(rows).toEqual([
      ['空心椅 · ' + colors[0], '300 片', '40 片', '260 片', '200 片'],
      ['空心椅 · ' + colors[1], '120 片', '15 片', '105 片', '105 片'],
    ])
  })
  it.each(['dispatch','return'] as const)('丝印 %s 默认展开选色，聚焦当前色并保留各色填写和归属', async action => {
    const {wrap,click,chooseColor,chooseEntry,colorPicker} = await groupPage(action,undefined,false,true,(member, index) => {
      configurePrint(member, index)
      member.lines[0]!.parent_name = '椅套'
      withoutUsage(member)
    })
    const table = wrap.get('table.print-entry-table')
    expect(table.findAll('thead')).toHaveLength(1)
    expect(table.findAll('thead th').slice(0, 3).map(cell => cell.text())).toEqual(['产品及颜色', '所属部位', '裁片'])
    expect(table.findAll('tbody tr').map(row => row.findAll('td').slice(1, 3).map(cell => cell.text())))
      .toEqual([['椅套', '椅面'], ['椅套', '椅面']])
    const label = action === 'dispatch' ? '材料发出产品颜色' : '入库产品颜色'
    wrap.getComponent({name: 'AppWindowDialog'}).vm.$emit('opened')
    await flushPromises()
    expect(colorPicker(label).querySelector('[role="combobox"]')?.getAttribute('aria-expanded')).toBe('true')
    expect(table.findAll('tbody tr').map(row => row.find('td').text())).toEqual(colors.map(color => '空心椅 · ' + color))
    const quantities = table.findAll<HTMLInputElement>('input[aria-label$="本次数量"]')
    expect(quantities.map(input => input.isVisible())).toEqual([false, false])
    await chooseColor(label, colors[0])
    expect(document.activeElement).toBe(quantities[0]!.element)
    expect(quantities[1]!.isVisible()).toBe(false)
    await quantities[0]!.setValue('5')
    await quantities[0]!.trigger('keydown', {key:'Enter'})
    expect(document.activeElement).toBe(quantities[0]!.element)
    await chooseColor(label, colors[1])
    expect(document.activeElement).toBe(quantities[1]!.element)
    expect(quantities[0]!.isVisible()).toBe(false)
    await quantities[1]!.setValue('7')
    await chooseEntry(label, [0, 1], ['已填写', '已填写'])
    expect(quantities.map(input => input.isVisible())).toEqual([true, true])
    expect(quantities[0]!.element.value).toBe('5')
    await click(action === 'dispatch' ? '确认材料发出' : '确认入库')
    const products = ['5','7'].map((quantity,index) => action === 'dispatch'
      ? {plan_id:'child-'+index,batches:[{source_kind:'CUTTING',zone_id:null,lines:[{component_identity:'print-piece-'+index,factory_id:'factory-1',quantity}]}]}
      : {plan_id:'child-'+index,lines:[{order_line_id:'line-'+index,received_quantity:quantity,zone_id:'z'}]})
    expect(groupApi.postSewingOperation).toHaveBeenCalledWith('child-1', expect.objectContaining({payload:expect.objectContaining({products})}))
  })

  it.each([
    ['丝印', 'dispatch', '4', '12'], ['丝印', 'return', '4', '12'],
    ['车缝', 'dispatch', '8', '24'], ['车缝', 'return', '4', '12'],
  ] as const)('%s %s 选色后按各色套数和单耗带出实数，取消再选保留手填值', async (craft, action, first, second) => {
    const { wrap, chooseEntry, memberInput, click } = await groupPage(action, undefined, false, true, (member, index) => {
      if (craft === '丝印') configurePrint(member, index)
      member.quantity = '100'
      Object.assign(member.lines[0]!, { bom_quantity: index ? '200' : '100', received_quantity: '0' })
    })
    const label = action === 'dispatch' ? '材料发出产品颜色' : '入库产品颜色'
    const count = (i: number) => new DOMWrapper(document.body).get<HTMLInputElement>(`input[aria-label="${colors[i]}订单套数"]`)
    wrap.getComponent({name: 'AppWindowDialog'}).vm.$emit('opened')
    await flushPromises()
    await chooseEntry(label, [0], ['未填写', '未填写'])
    const single = wrap.get<HTMLInputElement>('input[aria-label="订单套数"]')
    expect(document.activeElement).toBe(single.element)
    await single.setValue('4')
    expect(memberInput(0).element.value).toBe(first)
    await memberInput(0).setValue('3')
    await chooseEntry(label, [0, 1], ['已填写', '未填写'])
    expect(memberInput(0).isVisible()).toBe(true)
    expect(memberInput(1).isVisible()).toBe(true)
    expect(count(0).element.value).toBe('4')
    expect(document.activeElement).toBe(count(1).element)
    await count(1).setValue('6')
    expect(memberInput(1).element.value).toBe(second)
    expect(memberInput(0).element.value).toBe('3')
    await chooseEntry(label, [1], ['已填写', '已填写'])
    expect(memberInput(0).isVisible()).toBe(false)
    expect(wrap.get<HTMLInputElement>('input[aria-label="订单套数"]').element.value).toBe('6')
    await chooseEntry(label, [0, 1])
    expect(count(0).element.value).toBe('4')
    expect(memberInput(0).element.value).toBe('3')
    expect(memberInput(1).element.value).toBe(second)
    memberInput(0).element.focus()
    await memberInput(0).trigger('keydown', {key: 'Enter'})
    expect(document.activeElement).toBe(memberInput(1).element)
    await click(action === 'dispatch' ? '确认材料发出' : '确认入库')
    const products = ['3', second].map((quantity, i) => {
      const plan_id = 'child-' + i
      if (action === 'return') return { plan_id, lines: [{ order_line_id: 'line-' + i, received_quantity: quantity, zone_id: 'z' }] }
      const content = craft === '丝印'
        ? { lines: [{ component_identity: 'print-piece-' + i, factory_id: 'factory-1', quantity }] }
        : { lines: [], inputs: [{ component_identity: 'piece-' + i, quantity }] }
      return { plan_id, batches: [{ source_kind: 'CUTTING', zone_id: null, ...content }] }
    })
    expect(groupApi.postSewingOperation).toHaveBeenCalledExactlyOnceWith('child-1', expect.objectContaining({
      kind: action === 'dispatch' ? 'DISPATCH' : 'RECEIPT', payload: expect.objectContaining({ products }),
    }))
  })

  it.each(['dispatch', 'return'] as const)('车缝 %s 取消勾选的颜色即使数量无效也不参与校验和提交', async action => {
    const { chooseEntry, memberInput, click } = await groupPage(action)
    const label = action === 'dispatch' ? '材料发出产品颜色' : '入库产品颜色'
    await chooseEntry(label, [0, 1])
    await memberInput(0).setValue('0.5')
    await memberInput(1).setValue('7')
    await chooseEntry(label, [1])
    expect(memberInput(0).isVisible()).toBe(false)
    await click(action === 'dispatch' ? '确认材料发出' : '确认入库')
    const product = action === 'dispatch'
      ? { plan_id: 'child-1', batches: [{ source_kind: 'CUTTING', zone_id: null, lines: [], inputs: [{ component_identity: 'piece-1', quantity: '7' }] }] }
      : { plan_id: 'child-1', lines: [{ order_line_id: 'line-1', received_quantity: '7', zone_id: 'z' }] }
    expect(groupApi.postSewingOperation).toHaveBeenCalledExactlyOnceWith('child-1', expect.objectContaining({
      payload: expect.objectContaining({ products: [product] }),
    }))
  })

  it('车缝入库自动展开颜色，从待收部位开始，换色后回车只在当前色向下', async () => {
    const {wrap,colorPicker,chooseColor,visibleInput} = await groupPage('return',undefined,false,true,(member,i) => {
      withoutUsage(member)
      const first = member.lines[0]!
      first.received_quantity = i === 0 ? first.quantity : '0'
      member.lines.push({...first, id:'other-'+i, part_name:'扶手', received_quantity:'0'})
    })
    const label = '入库产品颜色'
    wrap.getComponent({name:'AppWindowDialog'}).vm.$emit('opened')
    await flushPromises()
    expect(colorPicker(label).querySelector('[role="combobox"]')?.getAttribute('aria-expanded')).toBe('true')
    await chooseColor(label, colors[0])
    expect(document.activeElement).toBe(visibleInput('扶手本次数量').element)
    await chooseColor(label, colors[1])
    const input = visibleInput('床面本次数量')
    expect(document.activeElement).toBe(input.element)
    await input.trigger('keydown', {key:'Enter'})
    expect(document.activeElement).toBe(visibleInput('扶手本次数量').element)
  })

  it('车缝发出自动展开颜色，选当前颜色和换色都定位数量，回车到辅料，校验只在出错行提示', async () => {
    const { wrap, colorPicker, chooseColor, chooseEntry, visibleInput, memberInput, click } = await groupPage('dispatch', undefined, false, true, withoutUsage)
    const label = '材料发出产品颜色'
    const quantity = '床面 / 面片本次数量'
    wrap.getComponent({name: 'AppWindowDialog'}).vm.$emit('opened')
    await flushPromises()
    expect(colorPicker(label).querySelector('[role="combobox"]')?.getAttribute('aria-expanded')).toBe('true')
    await chooseColor(label, colors[0])
    expect(document.activeElement).toBe(visibleInput(quantity).element)
    await visibleInput(quantity).setValue('250')
    expect(visibleInput(quantity).attributes('aria-invalid')).toBe('true')
    await visibleInput(quantity).trigger('keydown', { key: 'Enter' })
    expect(document.activeElement).toBe(visibleInput('织带辅料实发数量').element)
    await chooseColor(label, colors[1])
    expect(document.activeElement).toBe(visibleInput(quantity).element)
    await chooseEntry(label, [0, 1])
    await click('确认材料发出')
    expect(groupApi.postSewingOperation).not.toHaveBeenCalled()
    expect(memberInput(0).element.value).toBe('250')
    expect(document.activeElement).toBe(memberInput(0).element)
    expect(memberInput(0).attributes('aria-description')).toContain('200 片')
    expect(wrap.find('.el-alert').exists()).toBe(false)
    await memberInput(0).setValue('25')
    expect(memberInput(0).attributes('aria-invalid')).toBe('false')
  })
  it('车缝合单换色后按各自裁片显示需要外发、已外发和剩余待发', async () => {
    const { wrap, chooseColor } = await groupPage('dispatch', undefined, false, true, (member, index) => {
      Object.assign(member.inputs![0]!, index === 0
        ? { target_quantity: '300', dispatched_quantity: '20' }
        : { target_quantity: '120', dispatched_quantity: '35' })
    })
    for (const [index, color] of colors.entries()) {
      await chooseColor('材料发出产品颜色', color)
      const active = wrap.get(`fieldset[aria-label="空心椅 · ${color}"]`)
      expect(active.isVisible()).toBe(true)
      expect(sewingDispatchAmounts(active.get('.plan-entry-table--parts')))
        .toEqual(index === 0 ? ['300 片', '20 片', '280 片'] : ['120 片', '35 片', '85 片'])
    }
  })
  it('用有权的非首代表提交两色裁片，整单辅料仅提交一次，不扣到产品', async () => {
    const {wrap,click,chooseColor,chooseEntry,colorPicker,visibleInput,memberInput} = await groupPage('dispatch')
    const quantity = '床面 / 面片本次数量'
    const shared = '织带辅料实发数量'
    await chooseColor('材料发出产品颜色', colors[0])
    await visibleInput(quantity).setValue('60')
    await visibleInput(shared).setValue('6.5')
    await chooseColor('材料发出产品颜色', colors[1])
    expect(visibleInput(quantity).element.value).toBe('')
    await visibleInput(quantity).setValue('40')
    expect(visibleInput(shared).element.value).toBe('6.5')
    await chooseColor('材料发出产品颜色', colors[0])
    expect(visibleInput(quantity).element.value).toBe('60')
    expect(wrap.findAll(`input[aria-label="${shared}"]`)).toHaveLength(1)
    await visibleInput(quantity).setValue('0.5')
    await chooseEntry('材料发出产品颜色', [0, 1])
    await click('确认材料发出')
    expect(groupApi.postSewingOperation).not.toHaveBeenCalled()
    expect(colorPicker('材料发出产品颜色').querySelector('.el-select__selection')?.textContent).toContain(colors[0])
    await memberInput(0).setValue('60')
    await click('确认材料发出')
    expect(groupApi.postSewingOperation).toHaveBeenCalledTimes(1)
    expect(groupApi.postSewingOperation).toHaveBeenCalledWith('child-1',expect.objectContaining({kind:'DISPATCH',etag:'v1',payload:expect.objectContaining({
      products:[{plan_id:'child-0', batches:[{source_kind:'CUTTING',zone_id:null,lines:[],inputs:[{component_identity:'piece-0',quantity:'60'}]}]},
        {plan_id:'child-1', batches:[{source_kind:'CUTTING',zone_id:null,lines:[],inputs:[{component_identity:'piece-1',quantity:'40'}]}]}],
      materials:[{material_key:'webbing',quantity:'6.5',factory_id:'factory-1',zone_id:'z'}],
    })}))
    expect(wrap.emitted('updated')).toHaveLength(1)
  })
  it('材料发出按各色本次数量显示填写状态，清空或重新打开后恢复未填写', async () => {
    const {click,chooseColor,visibleInput} = await groupPage()
    const label = '材料发出产品颜色'
    const quantity = '床面 / 面片本次数量'
    await click('材料发出')
    await visibleInput('织带辅料实发数量').setValue('5')
    await chooseColor(label, colors[0], ['未填写','未填写'])
    await visibleInput(quantity).setValue('60')
    await chooseColor(label, colors[1], ['已填写','未填写'])
    await visibleInput(quantity).setValue('10')
    await chooseColor(label, colors[0], ['已填写','已填写'])
    await visibleInput(quantity).setValue('0')
    await chooseColor(label, colors[1], ['未填写','已填写'])
    await visibleInput(quantity).setValue('')
    await chooseColor(label, colors[0], ['未填写','未填写'])
    await visibleInput(quantity).setValue('5')
    await click('关闭'); await click('材料发出')
    await chooseColor(label, colors[0], ['未填写','未填写'])
    expect(groupApi.postSewingOperation).not.toHaveBeenCalled()
  })
  it('仅有一个可办理颜色时，材料发出静态显示当前色的填写状态', async () => {
    const {wrap,visibleInput} = await groupPage('dispatch',undefined,true)
    expect(wrap.find('[role="combobox"][aria-label="材料发出产品颜色"]').exists()).toBe(false)
    expect(wrap.text()).not.toContain(colors[0])
    expect(wrap.text()).toContain('未填写')
    await visibleInput('床面 / 面片本次数量').setValue('3')
    expect(wrap.text()).toContain('已填写')
    expect(wrap.text()).not.toContain('未填写')
  })
  it('车缝多色共用一次选仓和库区，所有实收行带同一库区', async () => {
    const {wrap,chooseEntry,memberInput,click} = await groupPage('return',undefined,false,true,undefined,true,true)
    await chooseEntry('入库产品颜色', [0,1])
    expect(wrap.findAll('input[aria-label="入库仓库"]')).toHaveLength(1)
    expect(wrap.findAll('input[aria-label$="入库库区"]')).toHaveLength(1)
    expect(wrap.find('table input[aria-label$="入库库区"]').exists()).toBe(false)
    await memberInput(0).setValue('5')
    await memberInput(1).setValue('9')
    await click('确认入库')
    expect(groupApi.postSewingOperation).not.toHaveBeenCalled()
    const zone = wrap.findAllComponents(ElSelect).find(item => item.props('ariaLabel') === '入库库区')!
    zone.vm.$emit('update:modelValue', 'zone2')
    await flushPromises()
    await click('确认入库')
    expect(groupApi.postSewingOperation).toHaveBeenCalledExactlyOnceWith('child-1', expect.objectContaining({
      payload:expect.objectContaining({warehouse_id:'wh',products:['5','9'].map((quantity,index) => ({
        plan_id:'child-'+index,lines:[{order_line_id:'line-'+index, received_quantity:quantity,zone_id:'zone2'}],
      }))}),
    }))
  })
  it('只回一种颜色，允许超过计划，另一产品和辅料不进收货凭证', async () => {
    const {wrap,click,chooseColor,chooseEntry,visibleInput,memberInput} = await groupPage('return')
    await chooseColor('入库产品颜色', colors[1])
    await visibleInput('床面本次数量').setValue('104')
    await chooseEntry('入库产品颜色', [0, 1], ['未填写', '已填写'])
    expect(memberInput(0).element.value).toBe('')
    expect(wrap.find('input[aria-label="织带辅料实发数量"]').exists()).toBe(false)
    await click('确认入库')
    expect(groupApi.postSewingOperation).toHaveBeenCalledWith('child-1',expect.objectContaining({kind:'RECEIPT',payload:expect.objectContaining({
      warehouse_id:'wh',products:[{plan_id:'child-1',lines:[{order_line_id:'line-1',received_quantity:'104',zone_id:'z'}]}],
    })}))
  })
  it.each([['材料发出', '材料发出产品颜色'], ['外发入库', '入库产品颜色']])('详情切到卡其再打开%s，沿用正在看的颜色', async (action, label) => {
    const {click,chooseColor,colorPicker} = await groupPage()
    await chooseColor('详情产品颜色', colors[1])
    await click(action)
    expect(colorPicker(label).querySelector('.el-select__selection')?.textContent).toContain(colors[1])
  })
  it('单发辅料不填裁片，错厂/库区库存没有自动分摊', async () => {
    const {wrap,click} = await groupPage('dispatch')
    await wrap.get('input[aria-label="织带辅料实发数量"]').setValue('10')
    await click('确认材料发出')
    expect(groupApi.postSewingOperation).not.toHaveBeenCalled()
    expect(wrap.get('input[aria-label="织带辅料实发数量"]').attributes('aria-description')).toContain('请核对实发数量')
    expect(wrap.find('.el-alert').exists()).toBe(false)
    await wrap.get('input[aria-label="织带辅料实发数量"]').setValue('4')
    await click('确认材料发出')
    expect(groupApi.postSewingOperation).toHaveBeenCalledWith('child-1',expect.objectContaining({payload:expect.objectContaining({products:[],materials:[expect.objectContaining({quantity:'4'})]})}))
  })
  it('首单也看不到时只加载本岗位可见的第二款，查询和提交均使用它的版本', async () => {
    const {wrap,click} = await groupPage('return',undefined,true)
    expect(wrap.find('[role="combobox"][aria-label="入库产品颜色"]').exists()).toBe(false)
    expect(wrap.text()).toContain('卡其')
    expect(wrap.text()).not.toContain('湖蓝')
    expect(api.fetchTubeOrder).not.toHaveBeenCalledWith('child-0',true)
    expect(receipts.fetchTubeReceiptPreview).toHaveBeenCalledTimes(1)
    await wrap.get('input[aria-label="床面本次数量"]').setValue('15')
    await click('确认入库')
    expect(groupApi.postSewingOperation).toHaveBeenCalledWith('child-1',expect.objectContaining({kind:'RECEIPT',planId:'child-1',etag:'v1'}))
  })
  it('网络超时后保留原凭证编号、产品行及 ETag，按原请求重试只回读原结果', async () => {
    const {wrap,click,visibleInput,chooseColor} = await groupPage('return')
    vi.mocked(groupApi.postSewingOperation).mockRejectedValueOnce(new Error('网络超时'))
    await chooseColor('入库产品颜色', colors[0])
    await visibleInput('床面本次数量').setValue('7')
    await click('确认入库')
    expect(localStorage.getItem('sewing-group-operation:v1:7:child-0')).toContain('"received_quantity":"7"')
    await click('按原请求重试')
    const calls = vi.mocked(groupApi.postSewingOperation).mock.calls
    expect(calls).toHaveLength(2)
    expect(calls[1]).toEqual(calls[0])
    expect(localStorage.getItem('sewing-group-operation:v1:7:child-0')).toBeNull()
    expect(wrap.emitted('updated')).toHaveLength(1)
  })
  it('其他成员入库已保存时，页面代表读取失败仍可用原编号核对', async () => {
    const {wrap,click,current} = await groupPage('return',undefined,false,false)
    expect(wrap.find('[role="combobox"][aria-label="入库产品颜色"]').exists()).toBe(false)
    expect(wrap.text()).not.toContain(colors[1])
    await wrap.get('input[aria-label="床面本次数量"]').setValue('7')
    vi.mocked(api.fetchTubeOrder).mockRejectedValueOnce(Object.assign(new AxiosError('读取失败'), {response:{status:400}}))
    await click('确认入库')
    const result:TubeOrderDetail = await vi.mocked(groupApi.postSewingOperation).mock.results[0]!.value
    expect(result.id).toBe('child-0')
    expect(localStorage.getItem('sewing-group-operation:v1:7:child-0')).toContain(result.group_records![0]!.client_request_id)
    vi.mocked(api.fetchTubeOrder).mockImplementation(async id => id === result.id ? result : current)
    await click('核对本次提交')
    expect(groupApi.postSewingOperation).toHaveBeenCalledTimes(1)
    expect(wrap.emitted('updated')?.[0]?.[0]).toEqual(current)
    expect(localStorage.getItem('sewing-group-operation:v1:7:child-0')).toBeNull()
  })
  it('超时后权限收回，保留原始收货数量和请求编号', async () => {
    const {click,visibleInput,chooseColor} = await groupPage('return')
    vi.mocked(groupApi.postSewingOperation).mockRejectedValueOnce(new AxiosError('超时'))
      .mockRejectedValueOnce(Object.assign(new AxiosError('权限变化'),{response:{status:403}}))
    await chooseColor('入库产品颜色', colors[0])
    await visibleInput('床面本次数量').setValue('7')
    await click('确认入库')
    const request = localStorage.getItem('sewing-group-operation:v1:7:child-0')
    expect(request).toContain('"received_quantity":"7"')
    await click('按原请求重试')
    expect(localStorage.getItem('sewing-group-operation:v1:7:child-0')).toBe(request)
  })
  it('丝印收回凭证在一张表列出两个颜色，更正仍按原入库行提交', async () => {
    const record: SewingGroupRecord = { id: 'print-return', record_kind: 'RECEIPT', record_number: 'R01', business_date: '2026-12-04',
      client_request_id: 'return-request', can_correct: true, remark: '', materials: [],
      products: [{plan_id: 'child-0', record_id: 'receipt-0'}, {plan_id: 'child-1', record_id: 'receipt-1'}] }
    const { wrap, click } = await groupPage(undefined, record, false, true, order => {
      order.screen_print_pieces = true
      order.sewing_inputs = false
    })
    await click('查看明细')
    const voucher = wrap.get('[aria-label="外发入库凭证"]')
    expect(voucher.find('[aria-label="凭证产品颜色"]').exists()).toBe(false)
    expect(voucher.findAll('table')).toHaveLength(1)
    expect(voucher.findAll('tbody tr').map(row => row.find('td').text())).toEqual(colors.map(color => '空心椅 · ' + color))
    await click('更正数量或日期')
    await voucher.get('input[aria-label*="卡其"][aria-label$="更正数量"]').setValue('8')
    await click('保存更正')
    expect(groupApi.postSewingOperation).toHaveBeenCalledWith('child-1', expect.objectContaining({payload: expect.objectContaining({
      products: [{record_id: 'receipt-0', lines: [{component_identity: 'part-0', quantity: '5'}]},
        {record_id: 'receipt-1', lines: [{component_identity: 'part-1', quantity: '8'}]}],
    })}))
  })
  it('更正按原分色入库行还原，只改湖蓝数并保持同凭证卡其的原数', async () => {
    const record:SewingGroupRecord = { id:'action-1',record_kind:'RECEIPT',record_number:'入库组01',business_date:'2026-12-03',
      client_request_id:'request-1',can_correct:true,remark:'',materials:[],
      products:[{plan_id:'child-0',record_id:'receipt-0'},{plan_id:'child-1',record_id:'receipt-1'}] }
    const {wrap,click,chooseColor} = await groupPage(undefined,record)
    await chooseColor('详情产品颜色', colors[1])
    expect(wrap.get('.group-member').attributes('aria-label')).toContain(colors[1])
    await click('查看明细')
    const receipt = wrap.get('[aria-label="部位入库凭证"]')
    await chooseColor('凭证产品颜色', colors[0])
    await click('更正数量或日期')
    await receipt.get('input[aria-label*="湖蓝"][aria-label$="更正数量"]').setValue('9')
    await chooseColor('凭证产品颜色', colors[1])
    expect(receipt.get<HTMLInputElement>('input[aria-label*="卡其"][aria-label$="更正数量"]').element.value).toBe('6')
    await click('保存更正')
    expect(groupApi.postSewingOperation).toHaveBeenCalledWith('child-1',expect.objectContaining({kind:'CORRECTION',payload:expect.objectContaining({
      record_id:'action-1',operation:'UPDATE',business_date:'2026-12-03',
      products:[{record_id:'receipt-0',lines:[{component_identity:'part-0',quantity:'9'}]},
        {record_id:'receipt-1',lines:[{component_identity:'part-1',quantity:'6'}]}],
    })}))
    expect(wrap.emitted('updated')).toHaveLength(1)
  })
  it.each([['DISPATCH', true], ['DISPATCH', false], ['RECEIPT', true], ['RECEIPT', false]] as const)('喷塑合单 %s（仓库视图 %s）凭证按颜色读取原管件规格和各批数量', async (kind, warehouseView) => {
    const record: SewingGroupRecord = { id: 'powder-record', record_kind: kind, record_number: '合单凭证', business_date: '2026-12-04',
      client_request_id: 'powder-record', can_correct: false, remark: '', materials: [],
      products: colors.map((_, i) => ({plan_id: 'child-' + i, record_id: 'receipt-' + i})) }
    const { wrap, variants, click, chooseColor } = await groupPage(undefined, record, false, true, (member, i) => {
      Object.assign(member, { craft_name: '喷塑', source_kind: 'METAL', category: 'tube', part_flow: false, sewing_inputs: false })
      Object.assign(member.lines[0]!, { component_identity: 'pipe', specification: '原单规格', material: '钢', thickness: '0.8',
        spray_color: i ? '砂灰' : '哑黑', cutting_length_mm: i ? '320' : '450', unit: '支',
        price_unit: i ? 'PIECE' : 'SQUARE_METER', unit_area_sqm: '0.3', line_area_sqm: '3.3',
        unit_price: '2.50', planned_amount: i ? '27.50' : '8.250' })
      if (i) member.lines[0]!.output_material_selection_snapshot = {
        schema_version: 1, catalog_id: 'old-tube', catalog_version: 'v1', name: '横管', category_key: 'TUBE', template_key: 'TUBE',
        scope: 'SPRAY', processing_state: 'PROCESSED', processing_stage: 'POWDER_COATING', unit_id: 'piece', unit_name: '支',
        display_name: '砂灰横管', attributes: { shape: '圆管', color: '砂灰' },
      }
    }, warehouseView)
    const batches = variants.map((member, i) => {
      const id = 'receipt-' + i
      const line = member.lines[0]!
      const name = '凭证规格' + i
      Object.assign(member.receipt_records![0]!.lines[0]!, { specification: name, unit: '支' })
      member.dispatch_records = [{ id, client_request_id: id, order_number: id, actual_dispatch_date: record.business_date,
        created_at: '', actor_name: '仓管', source_kind: 'METAL', zone_name: '', total_quantity: '11',
        lines: [{component_identity: 'pipe', part_name: '横管', quantity: '11', factory_id: 'f', factory_name: '甲厂'}] }]
      return { ...member, id, plan_id: member.id, is_plan: false, lines: [{ ...line, specification: name }] }
    })
    vi.mocked(api.fetchTubeOrder).mockClear().mockImplementation(async id => batches.find(batch => batch.id === id)!)
    await click('查看明细')
    for (const [i, color] of colors.entries()) {
      if (i && kind === 'DISPATCH') vi.mocked(api.fetchTubeOrder).mockRejectedValueOnce(new Error('断开连接'))
      await chooseColor('凭证产品颜色', color)
      const table = wrap.get(`section[aria-label="空心椅 · ${color}"] table`)
      if (i && kind === 'DISPATCH') {
        expect(wrap.text()).toContain('管件明细读取失败')
        expect(table.text()).not.toContain('凭证规格0')
        await click('重新读取')
      }
      const headers = table.findAll('th').map(h => h.text())
      const cells = table.findAll('tbody tr:first-child td')
      const fields = ['材质', '规格', '形状', '厚度 mm', '喷塑颜色', '切割长度 mm']
      expect(headers).toEqual(expect.arrayContaining(fields))
      expect(fields.map(label => cells[headers.indexOf(label)]!.text()))
        .toEqual(['钢', '凭证规格' + i, i ? '圆管' : '—', '0.8', i ? '砂灰' : '哑黑', i ? '320' : '450'])
      expect(cells[headers.indexOf('数量')]!.text()).toBe((kind === 'DISPATCH' ? '11' : String(5 + i)) + ' 支')
      if (kind === 'DISPATCH') expect(api.fetchTubeOrder).toHaveBeenCalledWith('receipt-' + i, warehouseView)
      expect(table.text()).not.toContain('原单规格')
      const prices = ['单支喷塑面积（㎡）', '本批喷塑面积（㎡）', '计价方式', '单价', '金额']
      if (kind === 'DISPATCH' && !warehouseView) {
        expect(headers).toEqual(expect.arrayContaining(prices))
        expect(prices.map(label => cells[headers.indexOf(label)]!.text()))
          .toEqual(['0.3', '3.3', i ? '按支' : '按㎡', i ? '2.5 元/支' : '2.5 元/㎡', i ? '27.5' : '8.25'])
      } else expect(headers.filter(label => prices.includes(label))).toEqual([])
    }
    if (kind === 'RECEIPT') expect(api.fetchTubeOrder).not.toHaveBeenCalled()
  })
  it('按颜色查看发出凭证，同色两批可一起查，整单辅料始终只有一份', async () => {
    const record: SewingGroupRecord = { id:'dispatch-record',record_kind:'DISPATCH',record_number:'发料组01',business_date:'2026-12-03',
      client_request_id:'dispatch-request',can_correct:false,remark:'',
      products:[{plan_id:'child-0',record_id:'batch-1'},{plan_id:'child-0',record_id:'batch-2'},{plan_id:'child-1',record_id:'batch-3'}],
      materials:[{id:'m',material_key:'m1',factory_id:'factory-1',zone_id:'zone-1',factory_name:'甲厂',zone_name:'辅料区',name:'织带',unit:'米',quantity:'3'}] }
    const {wrap,click,variants,chooseColor} = await groupPage(undefined,record)
    for (const member of variants) {
      member.dispatch_records = record.products.filter(link => link.plan_id === member.id).map(link => ({
        id:link.record_id,client_request_id:link.record_id,order_number:link.record_id,actual_dispatch_date:record.business_date,
        created_at:'',actor_name:'经办人',source_kind:'CUTTING',zone_name:'裁片区',total_quantity:'10',
        lines:[{component_identity:'piece',quantity:'10',factory_id:'factory-1',factory_name:'甲厂',part_name:'面片',unit:'片'}],
      }))
    }
    await click('查看明细')
    const dispatch = wrap.get('[aria-label="材料发出凭证"]')
    const headings = () => dispatch.findAll('h3').filter(heading => heading.isVisible()).map(heading => heading.text())
    await chooseColor('凭证产品颜色', colors[0])
    expect(headings()).toEqual([expect.stringContaining('batch-1'), expect.stringContaining('batch-2'), '整单共用辅料'])
    await chooseColor('凭证产品颜色', colors[1])
    expect(headings()).toEqual([expect.stringContaining('batch-3'), '整单共用辅料'])
  })
  it('部分可见凭证只读，不能整次作废；完整可见的纯共料凭证可以整次作废', async () => {
    const record:SewingGroupRecord = { id:'action-1',record_kind:'RECEIPT',record_number:'入库组01',business_date:'2026-12-03',
      client_request_id:'request-1',can_correct:false,remark:'',materials:[],products:[{plan_id:'child-1',record_id:'receipt-1'}] }
    const partial = await groupPage(undefined,record,true)
    await partial.click('查看明细')
    const receipt = partial.wrap.get('[aria-label="部位入库凭证"]')
    expect(receipt.find('[role="combobox"][aria-label="凭证产品颜色"]').exists()).toBe(false)
    expect(receipt.text()).toContain(colors[1])
    expect(receipt.text()).not.toContain(colors[0])
    expect(partial.wrap.text()).not.toContain('作废整次凭证')
    const whole = await groupPage(undefined,{...record,record_kind:'DISPATCH',record_number:'发料组02',products:[],can_correct:true,
      materials:[{id:'m',material_key:'m1',factory_id:'factory-1',zone_id:'zone-1',factory_name:'甲厂',zone_name:'辅料区',name:'织带',unit:'米',quantity:'3'}]})
    whole.variants.forEach(m => m.permissions.can_correct_dispatch = true)
    await whole.click('查看明细')
    expect(whole.wrap.get('[aria-label="材料发出凭证"]').find('[role="combobox"][aria-label="凭证产品颜色"]').exists()).toBe(false)
    expect(whole.wrap.text()).toContain('整单共用辅料')
    await whole.click('作废整次凭证'); await whole.click('确认作废整次凭证')
    expect(groupApi.postSewingOperation).toHaveBeenCalledWith('child-1',expect.objectContaining({kind:'CORRECTION',payload:expect.objectContaining({record_id:'action-1',operation:'DELETE'})}))
  })
})

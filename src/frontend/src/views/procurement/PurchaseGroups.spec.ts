import { reactive } from 'vue'
import { DOMWrapper, flushPromises, mount, shallowMount, type VueWrapper } from '@vue/test-utils'
import ElementPlus, { ElMessage, ElMessageBox } from 'element-plus'
import { AxiosError } from 'axios'
import { afterAll, afterEach, beforeAll, beforeEach, describe, expect, it, vi } from 'vitest'
import * as groupsApi from '@/api/purchaseGroups'
import * as ordersApi from '@/api/purchaseOrders'
import * as suppliersApi from '@/api/suppliers'
import SupplierCreateDrawer from '@/components/procurement/SupplierCreateDrawer.vue'
import { fetchPurchaseOrderReadDetail } from '@/api/purchaseOrderReadDetail'
import type { PackagingPurchaseSource, PurchaseGroup } from '@/types/purchaseGroup'
import type { PurchaseOrderSource } from '@/types/purchaseOrder'
import { createPageTab } from '@/utils/pageTabs'
import PurchaseGroupList from '@/components/procurement/PurchaseGroupList.vue'
import PurchaseGroupDetailView from './PurchaseGroupDetailView.vue'
import PurchaseOrderFormView from './PurchaseOrderFormView.vue'
import PurchaseQuantitySources from './PurchaseQuantitySources.vue'
import PurchaseOrderListView from './PurchaseOrderListView.vue'
import PurchaseOrderDetailView from './PurchaseOrderDetailView.vue'
import PurchaseOrderConfirmView from './PurchaseOrderConfirmView.vue'

const state = vi.hoisted(() => ({ route: {} as Record<string, any>, push: vi.fn(), replace: vi.fn(), permissions: [] as string[], draftUserId: 0 }))
vi.mock('vue-router', () => ({
  useRoute: () => state.route,
  onBeforeRouteLeave: vi.fn(),
  onBeforeRouteUpdate: vi.fn(),
  useRouter: () => ({
    push: state.push, replace: state.replace,
    resolve: (target: { query: { purchase_order_id: string } }) => ({ href: `/supplier-purchase-sheets?purchase_order_id=${target.query.purchase_order_id}` }),
  }),
}))
vi.mock('@/stores/auth', () => ({ useAuthStore: () => ({ initialized: true, identityReady: true, get user() { return { id: state.draftUserId || 'u', is_superuser: false } }, hasPermission: (permission: string) => state.permissions.includes(permission), moduleCan: (permission: string) => state.permissions.includes(permission) }) }))
vi.mock('@/stores/pageTabs', () => ({ usePageTabsStore: () => ({ accountId: 'u', setTabTitle: vi.fn() }) }))
vi.mock('@/api/purchaseGroups', () => ({ fetchPurchaseGroups: vi.fn(), fetchPurchaseGroupFilterOptions: vi.fn(), fetchVersionedPurchaseGroup: vi.fn(), createPurchaseGroup: vi.fn(), createPurchaseBatch: vi.fn(), submitPurchaseSupplierBatch: vi.fn(), confirmPurchaseBatchPage: vi.fn(), completePurchaseGroup: vi.fn(), deletePurchaseGroup: vi.fn(),
  fetchPackagingPurchaseSources: vi.fn(), preparePackagingPurchase: vi.fn() }))
vi.mock('@/api/purchaseOrderReadDetail', () => ({ fetchPurchaseOrderReadDetail: vi.fn() }))
vi.mock('@/api/purchaseOrders', () => ({ fetchPurchaseOrderOptions: vi.fn(), fetchPurchaseOrderSource: vi.fn(), fetchSamplePurchaseOrderSource: vi.fn(), createPurchaseOrder: vi.fn(), fetchPurchaseOrders: vi.fn(), fetchPurchaseOrderFilterOptions: vi.fn(), fetchVersionedPurchaseOrder: vi.fn(), deletePurchaseOrder: vi.fn(), completePurchaseOrder: vi.fn(), fetchPurchaseOrderSupplierOptions: vi.fn(), updatePurchaseOrder: vi.fn(), confirmVersionedPurchaseOrder: vi.fn() }))

const groupFixture = (): PurchaseGroup => ({
  id: 'group-1', group_number: 'CGZD-1', production_task_id: 'task-1', product_line_id_snapshot: 'product-1', source_bom_id_snapshot: 'bom-1',
  production_task_number_snapshot: 'SC-1', sales_order_number_snapshot: 'XS-1', customer_name_snapshot: '测试客户', source_revision: 'source-v1', compatibility_issues: [], created_at: '', updated_at: '', batches: [],
  product: { product_line_id: 'product-1', product_name: '订单产品', specification: '180×80', material: '铝合金', color_card: '色卡A', color_name: '深蓝', color_code: 'B12', order_quantity: '240.0000', order_unit: '套' }, order_delivery_date: '2026-11-20',
  progress: { status: 'PURCHASING', satisfied_line_count: 0, line_count: 2, lines: [1, 2].map(number => ({
    id: `group-line-${number}`, line_number: number, source_bom_line_id_snapshot: `line-${number}`, product_line_id_snapshot: 'product-1', required_quantity: '100.0000', source_unit_text: '个', purchased_quantity: '150.0000', accepted_quantity: '99.9999', in_progress_quantity: '50.0001', in_progress_bar_count: null, progress_percent: '100.0000', is_satisfied: false, compatibility_issues: [],
    source_snapshot: { bom_id: 'bom-1', bom_line_id: `line-${number}`, source_bom_line_id_snapshot: `line-${number}`, product_line_id_snapshot: 'product-1', bom_number_snapshot: 'BOM-1', product_number_snapshot: 'P-1', product_code_snapshot: 'P-1', product_name_snapshot: '产品', product_specification_snapshot: '', section_type_snapshot: 'ACCESSORY', section_title_snapshot: '辅料', category_snapshot: '辅料', material_snapshot: '辅料', part_name_snapshot: `材料${number}`, specification_snapshot: '规格', raw_material_snapshot: `YL-${number}`, material_attributes_snapshot: {}, required_quantity: '100', source_quantity_field: 'quantity', source_quantity_text: '100', source_unit_text: '个', quantity_parse_status: 'READY', calculation_snapshot: {} },
  })) },
})
const options = () => ({ production_tasks: [], suppliers: [{ id: 'supplier-1', supplier_number: 'S1', supplier_name: '供应商', supplier_categories: ['AUXILIARY'] }], currencies: [{ id: 'cny', code: 'CNY', name: '人民币', symbol: '¥' }], default_currency_id: 'cny' })
const purchase = () => ({ id: 'batch-1', order_number: 'CGDD-1', status: 'DRAFT', purchase_group_id: 'group-1', batch_number: 1, batch_type: 'NORMAL', currency_code: 'CNY', lines: [], product_summary: [], supplier_summary: [], inbounds: [], returns: [], completion: {}, created_at: '' })
let wrapper: VueWrapper | undefined
beforeAll(() => vi.stubGlobal('ResizeObserver', class { observe() {} unobserve() {} disconnect() {} }))
afterAll(() => vi.unstubAllGlobals())
const mountPage = async (component: any) => { wrapper = shallowMount(component, { props: component === PurchaseGroupList ? { canAdd: false } : {}, global: { plugins: [ElementPlus], stubs: { ElDatePicker: true, ...(component === PurchaseGroupList && { ElTooltip: { template: '<slot />' }, ProductListSummary: false }) } } }); await flushPromises(); return wrapper.vm as any }
const mountDetailWithAttributes = async () => {
  wrapper = shallowMount(PurchaseGroupDetailView, { global: { plugins: [ElementPlus], stubs: {
    ElTooltip: { name: 'ElTooltip', props: ['visible'], template: '<div><slot /><slot name="content" /></div>' },
  } } })
  await flushPromises()
}
beforeEach(() => {
  vi.clearAllMocks()
  vi.mocked(groupsApi.completePurchaseGroup).mockReset()
  vi.mocked(groupsApi.deletePurchaseGroup).mockReset()
  vi.mocked(groupsApi.submitPurchaseSupplierBatch).mockReset()
  vi.mocked(groupsApi.confirmPurchaseBatchPage).mockReset()
  state.permissions = ['procurement.view_purchaseorder', 'procurement.add_purchaseorder', 'procurement.change_purchaseorder', 'procurement.delete_purchaseorder', 'procurement.submit_purchaseorder']
  state.route = reactive({ name: 'purchase-batch-create', fullPath: '/purchase-groups/group-1/batches/new', params: { groupId: 'group-1', id: 'group-1' }, query: {} })
  vi.mocked(groupsApi.fetchVersionedPurchaseGroup).mockResolvedValue({ data: groupFixture(), etag: 'parent-v1' })
  vi.mocked(groupsApi.fetchPurchaseGroups).mockResolvedValue({ data: [groupFixture()], meta: { total: 1 } } as never)
  vi.mocked(groupsApi.fetchPurchaseGroupFilterOptions).mockResolvedValue({ production_tasks: [] })
  vi.mocked(groupsApi.createPurchaseGroup).mockResolvedValue({ data: groupFixture(), etag: 'parent-v1' })
  vi.mocked(groupsApi.createPurchaseBatch).mockResolvedValue({ data: purchase(), etag: 'child-v1' } as never)
  vi.mocked(ordersApi.fetchPurchaseOrderOptions).mockResolvedValue(options() as never)
  vi.mocked(ordersApi.fetchPurchaseOrders).mockResolvedValue({ data: [], meta: { total: 0, total_pages: 0 } } as never)
  vi.mocked(ordersApi.fetchPurchaseOrderFilterOptions).mockResolvedValue({ production_tasks: [], suppliers: [], statuses: [] })
  vi.mocked(ordersApi.fetchVersionedPurchaseOrder).mockResolvedValue({ data: purchase(), etag: 'child-v1' } as never)
  vi.mocked(ordersApi.fetchPurchaseOrderSupplierOptions).mockResolvedValue({ suppliers: [] })
  vi.mocked(ordersApi.updatePurchaseOrder).mockResolvedValue({ data: purchase(), etag: 'child-v2' } as never)
  vi.mocked(fetchPurchaseOrderReadDetail).mockResolvedValue(purchase() as never)
})
afterEach(() => { wrapper?.unmount(); wrapper = undefined; vi.restoreAllMocks() })

const completableGroup = (): PurchaseGroup => {
  const group = groupFixture()
  group.completion = { can_complete: true, blocked_reason: '' }
  group.display_status = 'PURCHASING'
  for (const line of group.progress.lines) Object.assign(line, { accepted_quantity: '50', progress_percent: '50' })
  group.batches = [{ id: 'batch-1', order_number: 'CGDD-1', batch_number: 1, batch_type: 'NORMAL', status: 'PURCHASING', display_status: 'COMPLETED', currency_code_snapshot: 'CNY', total_amount: '100' }]
  return group
}
const manuallyCompletedGroup = (): PurchaseGroup => ({ ...completableGroup(), display_status: 'COMPLETED', manual_completed_at: '2026-11-02T02:30:00Z', manual_completed_by_name: '采购员', manual_completion_remark: '按实际需求结束', completion: { can_complete: false, blocked_reason: '采购需求已手动完成。' } })

describe('普通采购批次离页续填', () => {
  const sessionId = '7302e9cf-b54a-4dbf-a947-5078253ef045'
  const inputs = { supplier_id: 'supplier-1', delivery_date: '2099-09-10', actual_purchase_quantity: '15', unit_price: '2.30' }
  async function openDetail() {
    wrapper = mount(PurchaseGroupDetailView, { global: { plugins: [ElementPlus] } })
    await flushPromises()
  }
  beforeEach(() => {
    state.draftUserId = 7
    state.route.query = { batch_session_id: sessionId }
  })
  afterEach(() => {
    wrapper?.unmount(); wrapper = undefined
    state.draftUserId = 0
    localStorage.clear()
  })
  function splitSections() {
    const group = groupFixture()
    group.progress.lines.forEach(line => { line.remaining_purchase_quantity = '10' })
    Object.assign(group.progress.lines[0]!.source_snapshot, { section_title_snapshot: '五金件', category_snapshot: '五金件' })
    Object.assign(group.progress.lines[1]!.source_snapshot, { section_title_snapshot: '管材类', category_snapshot: '管材类' })
    vi.mocked(groupsApi.fetchVersionedPurchaseGroup).mockResolvedValue({ data: group, etag: 'parent-v1' })
    return group
  }
  it('新批次自动弹出但不预选分区，取消仍为空，确认才载入所选明细', async () => {
    splitSections()
    wrapper = mount(PurchaseOrderFormView, { global: { plugins: [ElementPlus], stubs: { ElDatePicker: true } } })
    await flushPromises()
    const vm = wrapper.vm as any
    const picker = () => wrapper!.get('[role="dialog"][aria-label="选择采购分区"]')
    const click = (label: string) => picker().findAll('button').find(button => button.text().startsWith(label))!.trigger('click')
    const reopen = () => wrapper!.get('[data-testid="purchase-pick-sections"]').trigger('click')
    expect(wrapper.get('.detail-header-actions .pick-sections + button').attributes('data-testid')).toBe('purchase-detail-fullscreen')
    expect(picker().text()).toContain('已选 0 项材料')
    expect(picker().findAll('[aria-pressed="false"]')).toHaveLength(3)
    expect(picker().get('footer .el-button--primary').attributes('disabled')).toBeDefined()
    expect(vm.lines).toHaveLength(0)
    await click('全部分区')
    expect(picker().findAll('[aria-pressed="true"]')).toHaveLength(3)
    await click('取消')
    expect(vm.lines).toHaveLength(0)
    expect(wrapper.get('[data-testid="purchase-next"]').attributes('disabled')).toBeDefined()
    await reopen()
    expect(picker().text()).toContain('管材类 · 1 项')
    await click('管材类')
    expect(picker().findAll('[aria-pressed="true"]')).toHaveLength(1)
    expect(vm.lines).toHaveLength(0)
    await click('确定')
    expect(vm.lines.map((line: any) => line.purchase_group_line_id)).toEqual(['group-line-2'])
    expect(wrapper.get('.summary-counts').text()).toContain('采购明细 1 项')
    Object.assign(vm.lines[0], inputs)
    await reopen()
    await click('五金件')
    expect(picker().text()).toContain('已选 2 项材料')
    await click('取消')
    expect(vm.lines).toHaveLength(1)
    await reopen()
    await click('全部分区')
    await click('确定')
    expect(vm.lines).toHaveLength(2)
    expect(vm.lines[1]).toMatchObject(inputs)
    expect(groupsApi.createPurchaseBatch).not.toHaveBeenCalled()
  })
  it('只对所选分区填供应商、交期、回车及计价，续填和保存均不带入隐藏行', async () => {
    const group = splitSections()
    const pipe = group.progress.lines[1]!
    group.progress.lines.push({ ...pipe, id: 'group-line-3', line_number: 3 })
    const vm = await mountPage(PurchaseOrderFormView)
    vm.applySections(null)
    Object.assign(vm.lines[0], { unit_price: '7', actual_purchase_quantity: '格式错误' })
    vm.applySections(['管材类'])
    vm.bulkSupplierCategory = '__all__'
    vm.applyBulkSupplier('supplier-1')
    vm.applyBulkDeliveryDate(inputs.delivery_date)
    vm.lines[0].delivery_date = '2099-10-10'
    vm.fillNextGridRow(0, 1)
    vm.lines[0].unit_price = '2'
    vm.lines[1].unit_price = '3'
    expect(vm.totalAmount).toBe('50.00')
    expect(vm.supplierBatchOptions[0].count).toBe(2)
    expect(vm.lines[1].delivery_date).toBe('2099-10-10')
    expect(vm.allLines[0]).toMatchObject({ supplier_id: null, delivery_date: '', unit_price: '7' })
    wrapper!.unmount()
    const restored = await mountPage(PurchaseOrderFormView)
    expect(restored.sectionPickerOpen).toBe(false)
    expect(restored.lines).toHaveLength(2)
    expect(restored.validateConfirmation()).toBe('')
    expect(restored.allLines[0].actual_purchase_quantity).toBe('格式错误')
    await restored.createOrder('list')
    expect(vi.mocked(groupsApi.createPurchaseBatch).mock.calls[0]![1].lines.map(row => row.purchase_group_line_id))
      .toEqual(['group-line-2', 'group-line-3'])
  })
  it('同供应商其他区已填价格也不混入本批，按供应商保存后不自动展开未选分区', async () => {
    const group = splitSections()
    state.permissions.push('access_control.generate_purchasesheets')
    wrapper = mount(PurchaseOrderFormView, { global: { plugins: [ElementPlus], stubs: { ElDatePicker: true } } })
    await flushPromises()
    const vm = wrapper.vm as any
    vm.applySections(null)
    vm.lines.forEach((line: object) => Object.assign(line, inputs))
    vm.applySections(['管材类'])
    vm.openSupplierBatchReview('supplier-1')
    expect(vm.supplierBatchReview.lines).toHaveLength(1)
    const updated = structuredClone(group)
    updated.progress.lines[1]!.remaining_purchase_quantity = '0'
    updated.batch_page = { current_batch_number: 1, next_batch_number: 2, submitted_line_ids: ['group-line-2'],
      draft_orders: [{ id: 'saved', order_number: 'CG-1', suppliers: ['甲'], line_count: 1, total_amount: '34.50' }] }
    vi.mocked(groupsApi.submitPurchaseSupplierBatch).mockResolvedValue({
      data: { order_id: 'saved', batch_number: 1, group: updated }, etag: 'parent-v2',
    })
    await vm.confirmSupplierBatch()
    expect(vi.mocked(groupsApi.submitPurchaseSupplierBatch).mock.calls[0]![1].lines.map(row => row.purchase_group_line_id))
      .toEqual(['group-line-2'])
    expect(vm.lines).toHaveLength(0)
    expect(wrapper.get('.detail-card footer').text()).toContain('已载入 0 项')
    expect(vm.allLines[0]).toMatchObject(inputs)
    expect(vm.savedSupplierOrders.map((order: { id: string }) => order.id)).toEqual(['saved'])
    vm.confirmPurchase()
    expect(vm.finalBatchReview.payload.additional).toBeUndefined()
    expect(wrapper!.find('[data-testid="purchase-pick-sections"]').exists()).toBe(true)
  })
  it('已有套餐不能只选一部分，未选中的有效行不进入下一步确认', async () => {
    splitSections()
    const vm = await mountPage(PurchaseOrderFormView)
    vm.applySections(null)
    vm.lines.forEach((line: object) => Object.assign(line, inputs, {
      set_pricing: { anchor_id: 'group-line-1', quantity: 1, unit_price: '10' },
    }))
    vm.sectionPickerOpen = true
    vm.applySections(['管材类'])
    expect(vm.sectionPickerOpen).toBe(true)
    expect(vm.lines).toHaveLength(2)
    vm.lines.forEach((line: any) => { line.set_pricing = null })
    vm.applySections(['管材类'])
    await vm.createOrder('confirm')
    expect(vi.mocked(groupsApi.createPurchaseBatch).mock.calls[0]![1].lines.map(row => row.purchase_group_line_id))
      .toEqual(['group-line-2'])
  })
  describe('本机填写记录保留五小时', () => {
    const hour = 60 * 60 * 1000
    const draftKey = 'purchase-batch-drafts:v1:7:group-1'
    function closePage() {
      wrapper?.unmount()
      wrapper = undefined
    }
    async function fillFirstPrice(value: string) {
      wrapper = mount(PurchaseOrderFormView, { global: { plugins: [ElementPlus], stubs: { ElDatePicker: true } } })
      await flushPromises()
      await wrapper.get('[data-testid="purchase-line-unit-price"] input').setValue(value)
    }
    beforeEach(() => {
      vi.useFakeTimers({ toFake: ['Date', 'setTimeout', 'clearTimeout', 'setInterval', 'clearInterval'] })
      vi.setSystemTime(new Date('2026-12-02T08:00:00+08:00'))
    })
    afterEach(() => { closePage(); vi.useRealTimers() })

    it('从实际填写起算，查看和离开不续期，到期后再退出也不会恢复旧输入', async () => {
      await fillFirstPrice(inputs.unit_price)
      await vi.advanceTimersByTimeAsync(4 * hour)
      closePage()
      await vi.advanceTimersByTimeAsync(hour - 1)
      const reopened = await mountPage(PurchaseOrderFormView)
      expect(reopened.lines[0].unit_price).toBe(inputs.unit_price)
      await vi.advanceTimersByTimeAsync(1)
      closePage()
      expect((await mountPage(PurchaseOrderFormView)).lines[0].unit_price).toBe('')
      expect(localStorage.getItem(draftKey)).toBeNull()
    })

    it('再次修改会续满五小时，已打开的需求详情在新期限到达时切回新增批次', async () => {
      await fillFirstPrice(inputs.unit_price)
      closePage()
      await vi.advanceTimersByTimeAsync(4 * hour)
      await fillFirstPrice('3.80')
      closePage()
      await vi.advanceTimersByTimeAsync(5 * hour - 1)
      expect((await mountPage(PurchaseOrderFormView)).lines[0].unit_price).toBe('3.80')
      closePage()
      await openDetail()
      const action = () => wrapper!.get('[data-testid="purchase-group-add-batch"]').text()
      expect(action()).toBe('继续填写采购批次')
      await vi.advanceTimersByTimeAsync(1)
      await wrapper!.vm.$nextTick()
      expect(action()).toBe('新增采购批次')
    })

    it('无时间戳的旧草稿从首次读取起保留五小时，重复打开不延后', async () => {
      localStorage.setItem(draftKey, JSON.stringify([{ sessionId, batchType: 'SUPPLEMENT', supplierCategory: null, rows: [] }]))
      await vi.advanceTimersByTimeAsync(8 * hour)
      await openDetail()
      expect(wrapper!.get('[data-testid="purchase-group-add-batch"]').text()).toBe('继续填写采购批次')
      closePage()
      await vi.advanceTimersByTimeAsync(5 * hour - 1)
      expect((await mountPage(PurchaseOrderFormView)).batchType).toBe('SUPPLEMENT')
      closePage()
      await vi.advanceTimersByTimeAsync(1)
      expect((await mountPage(PurchaseOrderFormView)).batchType).toBe('NORMAL')
      expect(localStorage.getItem(draftKey)).toBeNull()
    })
  })
  it('离开后从需求继续同批，恢复逐行填写和补料类型，成功保存后可新增空白批次', async () => {
    const vm = await mountPage(PurchaseOrderFormView)
    Object.assign(vm.lines[0], inputs)
    vm.batchType = 'SUPPLEMENT'
    wrapper!.unmount()
    await openDetail()
    const resume = wrapper!.get('[data-testid="purchase-group-add-batch"]')
    expect(resume.text()).toContain('继续填写')
    await resume.trigger('click')
    expect(state.push).toHaveBeenLastCalledWith({ name: 'purchase-batch-create', params: { groupId: 'group-1' }, query: { batch_session_id: sessionId } })
    wrapper!.unmount()
    const reopened = await mountPage(PurchaseOrderFormView)
    expect(reopened.lines[0]).toMatchObject(inputs)
    expect(reopened.batchType).toBe('SUPPLEMENT')
    await reopened.createOrder('list')
    expect(groupsApi.createPurchaseBatch).toHaveBeenCalledOnce()
    wrapper!.unmount()
    await openDetail()
    expect(wrapper!.get('[data-testid="purchase-group-add-batch"]').text()).toBe('新增采购批次')
  })
  it('浏览器刷新后恢复同账号同需求；其他账号和需求不读取草稿', async () => {
    const vm = await mountPage(PurchaseOrderFormView)
    Object.assign(vm.lines[1], inputs)
    window.dispatchEvent(new Event('pagehide'))
    expect(localStorage.length).toBe(1)
    wrapper!.unmount()
    state.draftUserId = 8
    expect((await mountPage(PurchaseOrderFormView)).lines[1].unit_price).toBe('')
    wrapper!.unmount()
    state.draftUserId = 7
    const other = { ...groupFixture(), id: 'group-2' }
    state.route.params.groupId = other.id
    vi.mocked(groupsApi.fetchVersionedPurchaseGroup).mockResolvedValue({ data: other, etag: 'other' })
    expect((await mountPage(PurchaseOrderFormView)).lines[1].unit_price).toBe('')
  })
  it('恢复分供应商草稿会话，已买足或余量变动的行按服务器重新读取', async () => {
    const group = groupFixture()
    group.batch_page = { current_batch_number: 1, next_batch_number: 2, submitted_line_ids: ['group-line-1'],
      draft_orders: [{ id: 'saved', order_number: 'CG-1', suppliers: ['甲'], line_count: 1, total_amount: '20' }] }
    group.progress.lines.forEach(line => { line.remaining_purchase_quantity = '70' })
    vi.mocked(groupsApi.fetchVersionedPurchaseGroup).mockResolvedValue({ data: group, etag: 'before' })
    const vm = await mountPage(PurchaseOrderFormView)
    vm.lines.forEach((line: object) => Object.assign(line, inputs))
    wrapper!.unmount()
    group.progress.lines[0]!.remaining_purchase_quantity = '0'
    group.progress.lines[1]!.remaining_purchase_quantity = '50'
    const reopened = await mountPage(PurchaseOrderFormView)
    expect(groupsApi.fetchVersionedPurchaseGroup).toHaveBeenLastCalledWith('group-1', sessionId)
    expect(reopened.savedSupplierOrders[0].id).toBe('saved')
    expect(reopened.lines).toHaveLength(1)
    expect(reopened.lines[0]).toMatchObject({ purchase_group_line_id: 'group-line-2', actual_purchase_quantity: '50', unit_price: '' })
  })
  it('恢复时套餐成员余量变化，保留交期和供应商，清空整套的旧单价', async () => {
    const group = groupFixture()
    group.progress.lines.forEach(line => { line.remaining_purchase_quantity = '70' })
    vi.mocked(groupsApi.fetchVersionedPurchaseGroup).mockResolvedValue({ data: group, etag: 'before' })
    const vm = await mountPage(PurchaseOrderFormView)
    const set_pricing = { anchor_id: 'group-line-1', quantity: 5, unit_price: '199' }
    vm.lines.forEach((line: object) => Object.assign(line, inputs, { unit_price: '199', set_pricing }))
    wrapper!.unmount()
    group.progress.lines[1]!.remaining_purchase_quantity = '50'
    const reopened = await mountPage(PurchaseOrderFormView)
    for (const line of reopened.lines) {
      expect(line.set_pricing).toBeFalsy()
      expect(line).toMatchObject({ unit_price: '', delivery_date: inputs.delivery_date, supplier_id: inputs.supplier_id })
    }
  })
  it('损坏的本地填写记录不影响采购需求的服务端读取和后续填写', async () => {
    localStorage.setItem('purchase-batch-drafts:v1:7:group-1', JSON.stringify([
      { sessionId, batchType: 'NORMAL', supplierCategory: null, rows: [{ id: 'group-line-1', remaining: null, inputs: null }] },
    ]))
    const reopened = await mountPage(PurchaseOrderFormView)
    expect(reopened.batchConflict).toBe('')
    expect(reopened.lines).toHaveLength(2)
    expect(reopened.canWriteLines).toBe(true)
  })
})
const mountCompletionPage = async (group = completableGroup(), permitted = true) => {
  if (permitted) state.permissions.push('access_control.complete_purchaseorder')
  vi.mocked(groupsApi.fetchVersionedPurchaseGroup).mockResolvedValue({ data: group, etag: 'parent-v1' })
  wrapper = shallowMount(PurchaseGroupDetailView, { global: { plugins: [ElementPlus], stubs: {
    ElTooltip: { name: 'ElTooltip', template: '<div><slot /></div>' },
    AppWindowDialog: { props: ['modelValue'], template: '<div v-if="modelValue" data-testid="completion-dialog"><slot /><slot name="footer" /></div>' },
  } } })
  await flushPromises()
  return wrapper.vm as any
}

it('局域网 HTTP 创建包材需求后仍能进入填写页', async () => {
  vi.spyOn(globalThis.crypto, 'randomUUID')
  Object.defineProperty(globalThis.crypto, 'randomUUID', { value: undefined, configurable: true })
  state.route.name = 'packaging-purchase-create'
  state.permissions.push('procurement.manage_packagingpurchase')
  const sources: PackagingPurchaseSource[] = ['one', 'two'].map(number => ({
    production_task_id: `task-${number}`, task_number: `SC-${number}`, bom_id: `bom-${number}`,
    bom_number: `BOM-${number}`, product_name: '椅子', product_color: '', source_revision: 'rev',
  }))
  vi.mocked(groupsApi.fetchPackagingPurchaseSources).mockResolvedValue(sources)
  vi.mocked(groupsApi.preparePackagingPurchase).mockResolvedValue([groupFixture(), { ...groupFixture(), id: 'group-2' }])
  const vm = await mountPage(PurchaseOrderFormView)
  vm.selectedBomIds = sources.map(item => item.bom_id)
  await vm.goToDetails()
  expect(groupsApi.preparePackagingPurchase).toHaveBeenCalledWith(sources)
  expect(state.push).toHaveBeenCalledWith({ name: 'packaging-purchase-batch', query: {
    group_ids: ['group-1', 'group-2'],
    batch_session_id: expect.stringMatching(/^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i),
  } })
})

describe('同一生产任务合并采购', () => {
  it('来源里可选择零批次的原需求并直达填写', async () => {
    state.route.name = 'purchase-order-create'
    vi.mocked(ordersApi.fetchPurchaseOrderOptions).mockResolvedValue({ ...options(), production_tasks: [{
      id: 'task-1', task_number: 'SC-1', can_create: false, remaining_product_count: 0,
      unstarted_purchase_groups: [{ id: 'group-1', group_number: 'CGZD-1' }],
    }] } as never)
    vi.mocked(ordersApi.fetchPurchaseOrderSource).mockResolvedValue({
      can_create: false, production_task: { id: 'task-1', products: [] }, bom_options: [], blockers: [], preview_lines: [],
    } as never)
    wrapper = mount(PurchaseOrderFormView, { global: { plugins: [ElementPlus] } })
    await flushPromises()
    const vm = wrapper.vm as any
    expect(vm.visibleSourceOptions.map((task: { id: string }) => task.id)).toEqual(['task-1'])
    await vm.handleTaskSelection('task-1')
    await flushPromises()
    const action = wrapper!.get('[data-testid="purchase-source-fill-existing"]')
    expect(action.text()).toContain('CGZD-1')
    await action.trigger('click')
    expect(state.push).toHaveBeenCalledExactlyOnceWith({ name: 'purchase-batch-create', params: { groupId: 'group-1' } })
    expect(groupsApi.createPurchaseGroup).not.toHaveBeenCalled()
    expect(groupsApi.createPurchaseBatch).not.toHaveBeenCalled()
  })

  async function openProducts() {
    state.route.name = 'purchase-order-create'
    vi.mocked(ordersApi.fetchPurchaseOrderOptions).mockResolvedValue({ ...options(), production_tasks: [
      { id: 'task-1', task_number: 'SC-1', can_create: true },
    ] } as never)
    const products = ['红色', '蓝色', '白色', '灰色', '紫色', '黑色'].map((color, index) => ({
      id: `p${index}`, line_number: index + 1, product_name: '样椅', color_name: color, color_card: '', color_code: '',
      product_number: 'CHAIR', product_code: 'CHAIR', item_number: '', specification: '', order_quantity: '100', unit_name: '把', unit_code: 'EA',
    }))
    const bom_options = products.map((p, i) => ({ product_line_id: p.id, product_color: p.color_name, bom_id: `b${i}`,
      can_create: i <= 2, can_combine: i === 2, existing_purchase_group_id: i === 2 ? 'old-group' : i === 4 ? 'combined-group' : null,
      source_revision: ['fresh', 'fresh-2', 'old'][i] || '', combine_source_revision: i === 2 ? 'frozen' : '',
      blockers: i === 5 ? [{ code: 'PURCHASE_ORDER_EXISTS', existing_purchase_order_id: 'old-order' }] : [] }))
    vi.mocked(ordersApi.fetchPurchaseOrderSource).mockResolvedValue({
      can_create: false, requires_bom_selection: true, production_task: { id: 'task-1', products },
      selected_bom_id: null, bom_options, source_revision: 'task-version', blockers: [], lines: [], preview_lines: [],
    } as never)
    const vm = await mountPage(PurchaseOrderFormView)
    await vm.handleTaskSelection('task-1')
    await flushPromises()
    return vm
  }
  it('新建只展示尚未建立需求的产品，不提交已有独立需求、合并需求或采购单的产品', async () => {
    const vm = await openProducts()
    expect(vm.sourceQuantityText({ remaining_product_count: 2, combinable_product_count: 1 })).toBe('2 项待采购产品')
    const choices = wrapper!.findAll('[role="checkbox"]')
    expect(choices.map(row => row.attributes('data-product-line-id'))).toEqual(['p0', 'p1', 'p3'])
    expect(choices.map(row => row.attributes('aria-checked'))).toEqual(['true', 'true', 'false'])
    expect(choices[2]!.attributes('aria-disabled')).toBe('true')
    expect(wrapper!.text()).not.toContain('进入已有采购需求')
    await choices[2]!.trigger('click')
    await wrapper!.get('[data-testid="purchase-source-next"]').trigger('click'); await flushPromises()
    expect(groupsApi.createPurchaseGroup).toHaveBeenCalledWith({ production_task_id: 'task-1',
      sources: [{ bom_id: 'b0', source_revision: 'fresh' }, { bom_id: 'b1', source_revision: 'fresh-2' }] })
    expect(ordersApi.fetchPurchaseOrderSource).toHaveBeenCalledTimes(1)
  })
  it('取消所有新产品后禁用下一步，重选一个只建该产品的需求', async () => {
    const vm = await openProducts()
    const rows = wrapper!.findAll('[role="checkbox"]')
    await rows[0]!.trigger('keydown.space')
    await rows[1]!.trigger('click')
    expect(wrapper!.get('[data-testid="purchase-source-next"]').attributes('disabled')).toBe('true')
    await rows[0]!.trigger('click')
    await vm.goToDetails()
    expect(groupsApi.createPurchaseGroup).toHaveBeenCalledWith({ production_task_id: 'task-1', bom_id: 'b0', source_revision: 'fresh' })
  })
  it('建单等待期间不重复提交，收到较慢的成功回执仍跳到采购明细', async () => {
    const vm = await openProducts()
    let complete!: (result: Awaited<ReturnType<typeof groupsApi.createPurchaseGroup>>) => void
    vi.mocked(groupsApi.createPurchaseGroup).mockImplementationOnce(() => new Promise(resolve => { complete = resolve }))
    const pending = vm.goToDetails()
    expect(vm.saving).toBe(true)
    await vm.goToDetails()
    complete({ data: groupFixture(), etag: 'v1' })
    await pending
    expect(groupsApi.createPurchaseGroup).toHaveBeenCalledTimes(1)
    expect(groupsApi.fetchPurchaseGroups).not.toHaveBeenCalled()
    expect(state.push).toHaveBeenCalledWith({ name: 'purchase-batch-create', params: { groupId: 'group-1' } })
  })
  it.each([['ECONNABORTED', false], ['ERR_NETWORK', false], ['ERR_NETWORK', true]] as const)(
    '%s 后按选中 BOM 找回原需求，已有批次 %s 决定去填写还是查看', async (code, hasBatch) => {
    const vm = await openProducts()
    const group = groupFixture()
    group.source_bom_id_snapshot = null
    if (hasBatch) group.batches = completableGroup().batches
    group.progress.lines[0]!.source_snapshot.source_contributions = ['b0', 'b1'].map(bom_id =>
      ({ bom_id, bom_line_id: bom_id, product_line_id: bom_id, product_name: '', product_color: '', required_quantity: '1', source_unit_text: '个' }))
    vi.mocked(groupsApi.fetchPurchaseGroups).mockResolvedValueOnce({ data: [group], meta: { total_pages: 1 } } as never)
    vi.mocked(groupsApi.createPurchaseGroup).mockRejectedValueOnce(new AxiosError('连接中断', code))
    const info = vi.spyOn(ElMessage, 'success')
    await vm.goToDetails()
    expect(groupsApi.fetchPurchaseGroups).toHaveBeenCalledWith(expect.objectContaining({ production_task_id: 'task-1' }))
    expect(state.push).toHaveBeenCalledWith(hasBatch
      ? { name: 'purchase-group-detail', params: { id: group.id } }
      : { name: 'purchase-batch-create', params: { groupId: group.id } })
    expect(info).toHaveBeenCalledWith(expect.stringContaining(group.group_number))
    expect(groupsApi.createPurchaseGroup).toHaveBeenCalledTimes(1)
  })
  function appendedGroup(id: string): PurchaseGroup {
    const group = groupFixture()
    group.id = id
    group.product_line_id_snapshot = null
    group.source_bom_id_snapshot = null
    group.progress.lines.forEach((line, index) => {
      line.source_snapshot.source_contributions = ['b2', `b${index}`].map(bom_id => ({
        bom_id, bom_line_id: line.id, product_line_id: bom_id.replace('b', 'p'), product_name: '样椅',
        product_color: '', required_quantity: '1', source_unit_text: '个',
      }))
    })
    return group
  }
  it('追加到已有批次的采购需求成功后直接打开该需求填写页', async () => {
    const vm = await openProducts()
    const group = appendedGroup('existing-group')
    group.products = ['p0', 'p1', 'p2'].map(product_line_id => ({ ...group.product!, product_line_id }))
    group.batches = completableGroup().batches
    vi.mocked(groupsApi.createPurchaseGroup).mockResolvedValueOnce({ data: group, etag: 'v2' })
    const info = vi.spyOn(ElMessage, 'success')
    await vm.goToDetails()
    expect(info).toHaveBeenCalledWith(`已并入采购需求 ${group.group_number}，共 3 个产品。`)
    expect(groupsApi.fetchPurchaseGroups).not.toHaveBeenCalled()
    expect(state.push).toHaveBeenCalledExactlyOnceWith({ name: 'purchase-batch-create', params: { groupId: group.id } })
  })
  it.each([false, true])('追加产品后响应中断，按本次 BOM 找回唯一需求，已有批次 %s', async hasBatch => {
    const vm = await openProducts()
    const group = appendedGroup('existing-group')
    if (hasBatch) group.batches = completableGroup().batches
    vi.mocked(groupsApi.fetchPurchaseGroups).mockResolvedValueOnce({ data: [
      { ...appendedGroup('other-task'), production_task_id: 'other' },
      { ...appendedGroup('merged'), combined_into_group_id: group.id },
      group,
    ], meta: { total_pages: 1 } } as never)
    vi.mocked(groupsApi.createPurchaseGroup).mockRejectedValueOnce(new AxiosError('超时', 'ECONNABORTED'))
    await vm.goToDetails()
    expect(state.push).toHaveBeenCalledExactlyOnceWith(hasBatch
      ? { name: 'purchase-group-detail', params: { id: group.id } }
      : { name: 'purchase-batch-create', params: { groupId: group.id } })
    expect(groupsApi.createPurchaseGroup).toHaveBeenCalledTimes(1)
  })
  it('跨页存在两张覆盖所选 BOM 的需求时不猜测归属', async () => {
    const vm = await openProducts()
    vi.mocked(groupsApi.fetchPurchaseGroups)
      .mockResolvedValueOnce({ data: [appendedGroup('first')], meta: { total_pages: 2 } } as never)
      .mockResolvedValueOnce({ data: [appendedGroup('second')], meta: { total_pages: 2 } } as never)
    vi.mocked(groupsApi.createPurchaseGroup).mockRejectedValueOnce(new AxiosError('连接中断', 'ERR_NETWORK'))
    await vm.goToDetails()
    expect(groupsApi.fetchPurchaseGroups).toHaveBeenLastCalledWith({ production_task_id: 'task-1', page: 2 })
    expect(state.push).not.toHaveBeenCalled()
    expect(vm.sourceError).toContain('SC-1')
    expect(vm.selectedBomIds).toEqual(['b0', 'b1'])
  })
  it('单产品建单响应中断时不能匹配同 BOM 的旧来源版本', async () => {
    const vm = await openProducts()
    await wrapper!.findAll('[role="checkbox"]')[1]!.trigger('click')
    const group = { ...groupFixture(), source_bom_id_snapshot: 'b0', source_revision: 'old' }
    vi.mocked(groupsApi.fetchPurchaseGroups).mockResolvedValueOnce({ data: [group], meta: { total_pages: 1 } } as never)
    vi.mocked(groupsApi.createPurchaseGroup).mockRejectedValueOnce(new AxiosError('连接中断', 'ERR_NETWORK'))
    await vm.goToDetails()
    expect(state.push).not.toHaveBeenCalled()
    expect(vm.sourceError).toContain('SC-1')
    expect(vm.selectedBomIds).toEqual(['b0'])
  })
  it.each(['查不到', '另一任务', '不同需求', '读回失败'])('建单响应中断且%s，保留选择并提示按任务号核对', async reason => {
    const vm = await openProducts()
    const group = groupFixture()
    const groups = reason === '查不到' ? [] : ['b0', 'b1'].map(bom_id =>
      ({ ...group, id: bom_id, production_task_id: reason === '另一任务' ? 'other-task' : 'task-1', source_bom_id_snapshot: bom_id }))
    if (reason === '读回失败') vi.mocked(groupsApi.fetchPurchaseGroups).mockRejectedValueOnce(new AxiosError('断开', 'ERR_NETWORK'))
    else vi.mocked(groupsApi.fetchPurchaseGroups).mockResolvedValueOnce({ data: groups, meta: { total_pages: 1 } } as never)
    vi.mocked(groupsApi.createPurchaseGroup).mockRejectedValueOnce(new AxiosError('超时', 'ECONNABORTED'))
    await vm.goToDetails()
    expect(state.push).not.toHaveBeenCalled()
    expect(vm.sourceError).toContain('SC-1')
    expect(vm.selectedBomIds).toEqual(['b0', 'b1'])
    expect(groupsApi.createPurchaseGroup).toHaveBeenCalledTimes(1)
  })
  it('仅空白 500 回读采购需求，后端明确返回的 500 和 409 提示照常显示', async () => {
    const vm = await openProducts()
    const error = vi.spyOn(ElMessage, 'error')
    vi.mocked(groupsApi.fetchPurchaseGroups).mockResolvedValueOnce({ data: [], meta: { total_pages: 0 } } as never)
    vi.mocked(groupsApi.createPurchaseGroup).mockRejectedValueOnce({ isAxiosError: true, response: { status: 500, data: '' } })
    await vm.goToDetails()
    expect(groupsApi.fetchPurchaseGroups).toHaveBeenCalledTimes(1)
    for (const status of [500, 409]) {
      vi.mocked(groupsApi.createPurchaseGroup).mockRejectedValueOnce({ isAxiosError: true, response: {
        status, data: { error: { message: '采购来源无法使用' } },
      } })
      await vm.goToDetails()
      expect(error).toHaveBeenCalledWith('采购来源无法使用')
    }
    expect(groupsApi.fetchPurchaseGroups).toHaveBeenCalledTimes(1)
  })
  it('保留服务端校验提示；建好后的页面跳转失败单独提示', async () => {
    const vm = await openProducts()
    const error = vi.spyOn(ElMessage, 'error')
    vi.mocked(groupsApi.createPurchaseGroup).mockRejectedValueOnce({ response: { status: 400, data: { error: { field_errors: { bom_id: ['所选 BOM 不可采购'] } } } } })
    await vm.goToDetails()
    expect(error).toHaveBeenCalledWith('所选 BOM 不可采购')
    expect(groupsApi.fetchPurchaseGroups).not.toHaveBeenCalled()
    vi.mocked(groupsApi.createPurchaseGroup).mockRejectedValueOnce({ isAxiosError: true, response: { status: 403 } })
    await vm.goToDetails()
    expect(error).toHaveBeenCalledWith('当前账号没有新建采购订单的权限。')
    expect(groupsApi.fetchPurchaseGroups).not.toHaveBeenCalled()
    const navigationError = new Error('页面加载失败')
    const log = vi.spyOn(console, 'error').mockImplementation(() => {})
    state.push.mockRejectedValueOnce(navigationError)
    await vm.goToDetails()
    expect(vm.sourceError).toContain('CGZD-1')
    expect(vm.sourceError).toContain('页面')
    expect(log).toHaveBeenCalledWith('打开采购需求页面失败', navigationError)
    expect(groupsApi.fetchPurchaseGroups).not.toHaveBeenCalled()
  })
  it('用包含旧单、草稿的服务器剩余量带入新批次，同色名布料显示独立色号', async () => {
    const group = groupFixture()
    const [one, two] = group.progress.lines
    Object.assign(one!, { required_quantity: '2000', purchased_quantity: '950', planned_purchase_quantity: '1500', remaining_purchase_quantity: '500.0000' })
    Object.assign(two!, { remaining_purchase_quantity: null })
    for (const [index, line] of group.progress.lines.entries()) {
      Object.assign(line.source_snapshot, { section_type_snapshot: 'FABRIC', material_attributes_snapshot: { fields: [
        { key: 'fabric_color_name', label: '颜色', value: '红色' },
        { key: 'fabric_color_code', label: '色号', value: `R0${index}` },
      ] } })
    }
    vi.mocked(groupsApi.fetchVersionedPurchaseGroup).mockResolvedValue({ data: group, etag: 'v1' })
    const vm = await mountPage(PurchaseOrderFormView)
    expect(vm.lines.map((line: any) => [line.material_color, line.actual_purchase_quantity])).toEqual([['红色 / R00', '500'], ['红色 / R01', '']])
    expect(vm.batchRemainingQuantities.get(one!.id).primary).toBe('500')
    expect(vm.batchRemainingQuantities.get(two!.id).primary).toBe('待核对')
    vm.lines[0].actual_purchase_quantity = '480'
    await vm.createOrder('list')
    expect(vi.mocked(groupsApi.createPurchaseBatch).mock.calls[0]?.[1].lines).toMatchObject([{ actual_purchase_quantity: '480' }])
  })
  it('点击数量展示两款产品各自的颜色、原始需求和单位', async () => {
    const contributions = ['红色', '蓝色'].map((color, index) => ({
      bom_id: `bom${index}`, bom_line_id: `line${index}`, product_line_id: `p${index}`,
      product_name: '椅子', product_color: color, required_quantity: index ? '400.0000' : '1000.0000', source_unit_text: '个',
    }))
    contributions.push({ ...contributions[0]!, bom_line_id: 'second-part', required_quantity: '600' })
    wrapper = mount(PurchaseQuantitySources, { props: { contributions }, slots: { default: '500' }, global: { plugins: [ElementPlus] } })
    await wrapper.get('button').trigger('click')
    await vi.waitFor(() => expect(document.querySelectorAll('.quantity-source-row')).toHaveLength(2))
    const rows = Array.from(document.querySelectorAll('.quantity-source-row'), row => row.textContent)
    expect(rows).toEqual(['椅子 · 红色1600 个', '椅子 · 蓝色400 个'])
  })
  it('合并需求列出两款产品；旧需求能回看并跳转，不能在旧需求另开批次', async () => {
    const group = groupFixture()
    group.products = [group.product!, { ...group.product!, product_line_id: 'p2', color_name: '浅绿', order_quantity: '120' }]
    vi.mocked(groupsApi.fetchVersionedPurchaseGroup).mockResolvedValue({ data: group, etag: 'v1' })
    await mountPage(PurchaseGroupDetailView)
    expect(wrapper!.get('.group-summary').text()).toContain('浅绿')
    expect(wrapper!.get('.group-summary').text()).toContain('120 套')
    group.combined_into_group_id = 'combined-id'
    await (wrapper!.vm as any).load(); await flushPromises()
    expect(wrapper!.find('[data-testid="purchase-group-add-batch"]').exists()).toBe(false)
    await wrapper!.get('[data-testid="open-combined-group"]').trigger('click')
    expect(state.push).toHaveBeenLastCalledWith({ name: 'purchase-group-detail', params: { id: 'combined-id' } })
  })
})

describe('采购跟踪来源预选', () => {
  const source = (bomId = 'bom-1') => ({ can_create: true, selected_bom_id: bomId, source_revision: 'source-1',
    production_task: { id: 'task-1', products: [] }, bom_options: [{ bom_id: bomId, product_line_id: 'product-1' }],
    lines: [{ bom_line_id: 'line-1', required_quantity: '10' }], preview_lines: [], blockers: [], requires_bom_selection: false,
  })
  function setupTrackingLink() {
    state.route.name = 'purchase-order-create'
    state.route.fullPath = '/purchase-orders/new?production_task_id=task-1&bom_id=bom-1'
    state.route.query = { production_task_id: 'task-1', bom_id: 'bom-1' }
    vi.mocked(ordersApi.fetchPurchaseOrderOptions).mockResolvedValue({ ...options(), production_tasks: [{ id: 'task-1', task_number: 'SC-1', can_create: true }] } as never)
    vi.mocked(ordersApi.fetchPurchaseOrderSource).mockResolvedValue(source() as never)
  }
  it('预选真实任务及指定BOM，只读加载，仍通过原下一步建立总单', async () => {
    setupTrackingLink()
    const vm = await mountPage(PurchaseOrderFormView)
    expect(ordersApi.fetchPurchaseOrderSource).toHaveBeenCalledWith('task-1', 'bom-1')
    expect(vm.selectedTaskId).toBe('task-1')
    expect(vm.selectedBomId).toBe('bom-1')
    expect(groupsApi.createPurchaseGroup).not.toHaveBeenCalled()
    await wrapper!.get('[data-testid="purchase-source-next"]').trigger('click'); await flushPromises()
    expect(groupsApi.createPurchaseGroup).toHaveBeenCalledWith({ production_task_id: 'task-1', bom_id: 'bom-1', source_revision: 'source-1' })
  })
  it.each([false, true])('旧通知定向读取全部已建需求的任务，保留原需求入口但不加入新建下拉，指定 BOM %s', async withBom => {
    setupTrackingLink()
    if (!withBom) delete state.route.query.bom_id
    vi.mocked(ordersApi.fetchPurchaseOrderOptions).mockResolvedValue({ ...options(), production_tasks: [] } as never)
    vi.mocked(ordersApi.fetchPurchaseOrderSource).mockResolvedValue({ ...source(), can_create: false, selected_bom_id: withBom ? 'bom-1' : null,
      production_task: { id: 'task-1', task_number: 'SC-1', customer_name: '客户甲' },
      bom_options: [
        { bom_id: 'bom-1', product_line_id: 'p1', product_name: '椅子', existing_purchase_group_id: 'group-1' },
        { bom_id: 'bom-2', product_line_id: 'p2', product_name: '桌子', existing_purchase_group_id: 'group-2' },
      ] } as never)
    wrapper = mount(PurchaseOrderFormView, { global: { plugins: [ElementPlus], stubs: { ElDatePicker: true } } })
    await flushPromises()
    const vm = wrapper.vm as any
    expect(ordersApi.fetchPurchaseOrderSource).toHaveBeenCalledWith('task-1', withBom ? 'bom-1' : undefined)
    expect(vm.selectedTask?.task_number).toBe('SC-1')
    expect(vm.visibleSourceOptions).toHaveLength(0)
    expect(wrapper!.get('[data-testid="selected-production-task-summary"]').text()).toContain('客户甲')
    expect(wrapper!.get('[data-testid="purchase-source-next"]').attributes('disabled')).toBeDefined()
    const links = wrapper!.findAll('button').filter(button => button.text().includes('进入已有采购需求'))
    expect(links.map(button => button.text())).toEqual(withBom ? ['进入已有采购需求 · 椅子'] : ['进入已有采购需求 · 椅子', '进入已有采购需求 · 桌子'])
    expect(state.push).not.toHaveBeenCalled()
    await links[0]!.trigger('click')
    expect(state.push).toHaveBeenCalledWith({ name: 'purchase-group-detail', params: { id: 'group-1' } })
    expect(groupsApi.createPurchaseGroup).not.toHaveBeenCalled()
  })
  it('定向来源被拒绝时不默认改选其他任务', async () => {
    setupTrackingLink()
    vi.mocked(ordersApi.fetchPurchaseOrderOptions).mockResolvedValue({ ...options(), production_tasks: [{ id: 'other', task_number: 'SC-2', can_create: true }] } as never)
    vi.mocked(ordersApi.fetchPurchaseOrderSource).mockRejectedValueOnce({ response: { status: 404, data: { error: { message: '生产订单不在账号范围内' } } } })
    const vm = await mountPage(PurchaseOrderFormView)
    expect(ordersApi.fetchPurchaseOrderSource).toHaveBeenCalledWith('task-1', 'bom-1')
    expect(vm.selectedTaskId).toBe('')
    expect(vm.preselectionError).toContain('不在账号范围')
    expect(vm.existingGroupLinks).toEqual([])
    expect(wrapper!.get('[data-testid="purchase-source-next"]').attributes('disabled')).toBe('true')
  })
  it('指定BOM不可用时不接受接口默认的另一产品', async () => {
    setupTrackingLink()
    vi.mocked(ordersApi.fetchPurchaseOrderSource).mockResolvedValue(source('other-bom') as never)
    const vm = await mountPage(PurchaseOrderFormView)
    expect(vm.selectedBomId).toBe('')
    expect(vm.preselectionError).toContain('指定产品 BOM')
    expect(groupsApi.createPurchaseGroup).not.toHaveBeenCalled()
    expect(vm.canContinueToDetails).toBe(false)
  })
  it('来源读取失败可重试，成功后清除提示且不自动写入', async () => {
    setupTrackingLink()
    vi.mocked(ordersApi.fetchPurchaseOrderSource).mockRejectedValueOnce(new Error('offline'))
    const vm = await mountPage(PurchaseOrderFormView)
    expect(vm.preselectionError).toContain('读取失败')
    await vm.initializePage()
    expect(vm.selectedBomId).toBe('bom-1')
    expect(vm.preselectionError).toBe('')
    expect(groupsApi.createPurchaseGroup).not.toHaveBeenCalled()
  })
})

describe('删除采购总单与未确认草稿', () => {
  const deletableGroup = (): PurchaseGroup => ({ ...groupFixture(), deletion: { can_delete: true, blocked_reason: '' },
    batches: [{ id: 'draft-1', order_number: 'CGDD-DRAFT', batch_number: 1, batch_type: 'NORMAL', status: 'DRAFT', currency_code_snapshot: 'CNY', total_amount: '0' }] })
  const mountDeletionPage = async (group = deletableGroup()) => {
    vi.mocked(groupsApi.fetchVersionedPurchaseGroup).mockResolvedValue({ data: group, etag: 'parent-v1' })
    wrapper = shallowMount(PurchaseGroupDetailView, { global: { plugins: [ElementPlus], stubs: {
      ElTooltip: { name: 'ElTooltip', template: '<div><slot /></div>' },
    } } })
    await flushPromises()
    return wrapper.vm as any
  }

  it('有权限且后端允许时显示入口，缺删除条件或被拦截时不放行', async () => {
    const vm = await mountDeletionPage(groupFixture())
    expect(wrapper!.get('[data-testid="purchase-group-delete"]').attributes('disabled')).toBe('true')
    await vm.removeGroup()
    expect(groupsApi.fetchVersionedPurchaseGroup).toHaveBeenCalledTimes(1)
    expect(groupsApi.deletePurchaseGroup).not.toHaveBeenCalled()
    vm.group.deletion = { can_delete: false, blocked_reason: '已有已确认批次，不能删除。' }
    await flushPromises(); await vm.removeGroup()
    expect(vm.deletionBlockedReason).toContain('已确认批次')
    expect(groupsApi.deletePurchaseGroup).not.toHaveBeenCalled()
  })

  it('无删除权限不显示按钮也不能通过方法发送请求', async () => {
    state.permissions = ['procurement.view_purchaseorder']
    const vm = await mountDeletionPage()
    expect(wrapper!.find('[data-testid="purchase-group-delete"]').exists()).toBe(false)
    await vm.removeGroup()
    expect(groupsApi.fetchVersionedPurchaseGroup).toHaveBeenCalledTimes(1)
    expect(groupsApi.deletePurchaseGroup).not.toHaveBeenCalled()
  })

  it('确认前重读总单，取消只保留页面，不发送删除', async () => {
    const confirm = vi.spyOn(ElMessageBox, 'confirm').mockRejectedValue('cancel')
    const vm = await mountDeletionPage()
    await vm.removeGroup()
    expect(groupsApi.fetchVersionedPurchaseGroup).toHaveBeenCalledTimes(2)
    expect(confirm).toHaveBeenCalledWith(expect.stringContaining('及其未确认草稿批次'), '删除采购需求', expect.objectContaining({ confirmButtonText: '确认删除', cancelButtonText: '取消' }))
    expect(groupsApi.deletePurchaseGroup).not.toHaveBeenCalled()
    expect(vm.group.id).toBe('group-1'); expect(vm.deletionError).toBe(''); expect(state.push).not.toHaveBeenCalled()
  })

  it('使用重读版本删除一次，成功返回总单列表', async () => {
    vi.spyOn(ElMessageBox, 'confirm').mockResolvedValue('confirm' as never)
    const vm = await mountDeletionPage()
    vi.mocked(groupsApi.fetchVersionedPurchaseGroup).mockResolvedValueOnce({ data: deletableGroup(), etag: 'parent-v2' })
    let resolve!: () => void
    vi.mocked(groupsApi.deletePurchaseGroup).mockReturnValueOnce(new Promise<void>(done => { resolve = done }))
    const pending = vm.removeGroup(); await flushPromises()
    await vm.removeGroup(); await vm.load()
    expect(groupsApi.deletePurchaseGroup).toHaveBeenCalledTimes(1)
    expect(groupsApi.deletePurchaseGroup).toHaveBeenCalledWith('group-1', 'parent-v2')
    resolve(); await pending
    expect(state.push).toHaveBeenCalledWith({ name: 'purchase-orders', query: { view: 'groups' } })
    expect(vm.group).toBeNull(); expect(vm.deleting).toBe(false)
  })

  it.each([409, 412])('删除冲突%s重读条件而不自动重试，再点击必须再次确认', async status => {
    const confirm = vi.spyOn(ElMessageBox, 'confirm').mockResolvedValue('confirm' as never)
    const vm = await mountDeletionPage()
    vi.mocked(groupsApi.deletePurchaseGroup).mockRejectedValueOnce({ response: { status, data: { error: { message: '采购需求已有变化。' } } } })
    vi.mocked(groupsApi.fetchVersionedPurchaseGroup).mockResolvedValue({ data: deletableGroup(), etag: 'parent-v2' })
    await vm.removeGroup()
    expect(groupsApi.deletePurchaseGroup).toHaveBeenCalledTimes(1)
    expect(vm.group.id).toBe('group-1'); expect(vm.groupEtag).toBe('parent-v2'); expect(vm.deletionError).toContain('重新点击')
    expect(state.push).not.toHaveBeenCalled(); expect(confirm).toHaveBeenCalledTimes(1)
    vi.mocked(groupsApi.deletePurchaseGroup).mockResolvedValueOnce(undefined)
    await vm.removeGroup()
    expect(confirm).toHaveBeenCalledTimes(2)
    expect(groupsApi.deletePurchaseGroup).toHaveBeenCalledTimes(2)
  })

  it('冲突后出现已确认批次则保留原因并禁止再次删除', async () => {
    vi.spyOn(ElMessageBox, 'confirm').mockResolvedValue('confirm' as never)
    const vm = await mountDeletionPage()
    vi.mocked(groupsApi.deletePurchaseGroup).mockRejectedValueOnce({ response: { status: 409 } })
    vi.mocked(groupsApi.fetchVersionedPurchaseGroup).mockResolvedValueOnce({ data: deletableGroup(), etag: 'parent-v2' })
      .mockResolvedValueOnce({ data: { ...deletableGroup(), deletion: { can_delete: false, blocked_reason: '已有已确认批次，不能删除。' } }, etag: 'parent-v3' })
    await vm.removeGroup(); await vm.removeGroup()
    expect(vm.deletionError).toBe('已有已确认批次，不能删除。')
    expect(groupsApi.deletePurchaseGroup).toHaveBeenCalledTimes(1)
    expect(state.push).not.toHaveBeenCalled()
  })

  it.each(['read', 'version', 'delete', 'refresh'])('%s失败保留页面及错误，不假成功或自动删除', async phase => {
    const confirm = vi.spyOn(ElMessageBox, 'confirm').mockResolvedValue('confirm' as never)
    const vm = await mountDeletionPage()
    if (phase === 'read') vi.mocked(groupsApi.fetchVersionedPurchaseGroup).mockRejectedValueOnce(new Error('读取失败'))
    if (phase === 'version') vi.mocked(groupsApi.fetchVersionedPurchaseGroup).mockResolvedValueOnce({ data: deletableGroup(), etag: '' })
    if (phase === 'delete') vi.mocked(groupsApi.deletePurchaseGroup).mockRejectedValueOnce(new Error('删除请求失败'))
    if (phase === 'refresh') {
      vi.mocked(groupsApi.deletePurchaseGroup).mockRejectedValueOnce({ response: { status: 412 } })
      vi.mocked(groupsApi.fetchVersionedPurchaseGroup).mockResolvedValueOnce({ data: deletableGroup(), etag: 'parent-v2' }).mockRejectedValueOnce(new Error('offline'))
    }
    await vm.removeGroup()
    expect(vm.group.id).toBe('group-1'); expect(vm.deletionError).not.toBe(''); expect(vm.groupEtag).toBe('')
    expect(state.push).not.toHaveBeenCalled(); expect(vm.deleting).toBe(false)
    expect(confirm).toHaveBeenCalledTimes(['read', 'version'].includes(phase) ? 0 : 1)
    expect(groupsApi.deletePurchaseGroup).toHaveBeenCalledTimes(['read', 'version'].includes(phase) ? 0 : 1)
  })

  it('切换详情后迟到删除响应不能清空新总单或跳转', async () => {
    vi.spyOn(ElMessageBox, 'confirm').mockResolvedValue('confirm' as never)
    const vm = await mountDeletionPage()
    let resolve!: () => void
    vi.mocked(groupsApi.deletePurchaseGroup).mockReturnValueOnce(new Promise<void>(done => { resolve = done }))
    const pending = vm.removeGroup(); await flushPromises()
    vi.mocked(groupsApi.fetchVersionedPurchaseGroup).mockResolvedValue({ data: { ...deletableGroup(), id: 'group-2' }, etag: 'other-v1' })
    state.route.params.id = 'group-2'; await flushPromises()
    resolve(); await pending
    expect(vm.group.id).toBe('group-2'); expect(vm.groupEtag).toBe('other-v1'); expect(state.push).not.toHaveBeenCalled()
  })
})

describe('采购需求列表操作按钮', () => {
  const draft: PurchaseGroup['batches'][number] = { id: 'draft-1', order_number: 'CGDD-1', batch_number: 1, batch_type: 'NORMAL', status: 'DRAFT', currency_code_snapshot: 'CNY', total_amount: '0' }
  const confirmed = { ...draft, id: 'confirmed-2', order_number: 'CGDD-2', batch_number: 2, status: 'PURCHASING' as const }
  const openList = async (batches: PurchaseGroup['batches'], canDelete = true, blockedReason = '') => {
    const row = { ...groupFixture(), batches, deletion: { can_delete: !blockedReason, blocked_reason: blockedReason } }
    vi.mocked(groupsApi.fetchPurchaseGroups).mockResolvedValue({ data: [row], meta: { total: 1 } } as never)
    vi.mocked(groupsApi.fetchVersionedPurchaseGroup).mockResolvedValue({ data: row, etag: 'group-v2' })
    wrapper = mount(PurchaseGroupList, { attachTo: document.body, props: { canAdd: false, canDelete }, global: { plugins: [ElementPlus] } })
    await flushPromises()
    return wrapper
  }
  const openMore = async (list: VueWrapper) => {
    await list.get('[data-testid="group-more"]').trigger('click')
    const body = new DOMWrapper(document.body)
    await vi.waitFor(() => expect(body.find('[data-testid="group-view"]').exists()).toBe(true))
    return body
  }
  it.each([false, true])('有采购权限时可从选择菜单填写原需求，包材 %s', async packaging => {
    const list = await openList([])
    expect(list.find('[data-testid="purchase-group-fill"]').exists()).toBe(false)
    await list.setProps({ canAdd: true, packaging })
    expect(list.get('.group-actions').findAll('button').map(button => button.text())).toEqual(['选择'])
    const body = await openMore(list)
    await body.get('[data-testid="purchase-group-fill"]').trigger('click')
    expect(state.push).toHaveBeenCalledExactlyOnceWith(packaging
      ? { name: 'packaging-purchase-batch', query: { group_ids: ['group-1'] } }
      : { name: 'purchase-batch-create', params: { groupId: 'group-1' } })
    expect(groupsApi.createPurchaseGroup).not.toHaveBeenCalled()
    expect(groupsApi.createPurchaseBatch).not.toHaveBeenCalled()
  })
  it('每行只显示更多，展开可查看采购需求或直达采购表格', async () => {
    const list = await openList([draft, confirmed])
    await list.setProps({ canAdd: true })
    expect(list.get('.group-actions').findAll('button').map(button => button.text())).toEqual(['选择'])
    const body = await openMore(list)
    expect(body.findAll('[role="menuitem"]').map(item => item.text())).toEqual(['查看', '采购表格', '删除'])
    await body.get('[data-testid="group-view"]').trigger('click')
    expect(state.push).toHaveBeenLastCalledWith({ name: 'purchase-group-detail', params: { id: 'group-1' } })
    await openMore(list)
    await body.get('[data-testid="group-sheets"]').trigger('click')
    expect(state.push).toHaveBeenLastCalledWith({ name: 'supplier-purchase-sheets', query: { purchase_group_id: 'group-1' } })
  })
  it('同批两张采购单只算一批，多个批次的采购表直接打开同一列表', async () => {
    const list = await openList([draft, confirmed, { ...confirmed, id: 'other-supplier', order_number: 'CGDD-3' }])
    expect(list.get('tbody tr').findAll('td')[10]?.text()).toBe('2')
    const body = await openMore(list)
    await body.get('[data-testid="group-sheets"]').trigger('click')
    expect(body.find('[role="dialog"]').exists()).toBe(false)
    expect(state.push).toHaveBeenLastCalledWith({ name: 'supplier-purchase-sheets', query: { purchase_group_id: 'group-1' } })
  })
  it('草稿没有采购表，不能删除被并入的原需求；无删除权限时隐藏删除', async () => {
    const list = await openList([draft], true, '本需求已并入合并采购，需保留原单据供追溯。')
    const body = await openMore(list)
    expect(body.get('[data-testid="group-sheets"]').attributes('aria-disabled')).toBe('true')
    expect(body.get('[data-testid="group-remove"]').attributes('aria-disabled')).toBe('true')
    await list.setProps({ canDelete: false })
    expect(body.find('[data-testid="group-remove"]').exists()).toBe(false)
  })
  it('取消不删除；确认用最新版本发起硬删除并刷新当前列表', async () => {
    const list = await openList([draft])
    const confirm = vi.spyOn(ElMessageBox, 'confirm').mockRejectedValueOnce('cancel').mockResolvedValueOnce('confirm' as never)
    const body = await openMore(list)
    await body.get('[data-testid="group-remove"]').trigger('click')
    await flushPromises()
    expect(groupsApi.deletePurchaseGroup).not.toHaveBeenCalled()
    await openMore(list)
    await body.get('[data-testid="group-remove"]').trigger('click')
    await flushPromises()
    expect(confirm).toHaveBeenCalledTimes(2)
    expect(groupsApi.deletePurchaseGroup).toHaveBeenCalledExactlyOnceWith('group-1', 'group-v2')
    expect(groupsApi.fetchPurchaseGroups).toHaveBeenCalledTimes(2)
  })
})

describe('采购总单手动完成', () => {
  it.each(['no-permission', 'old-response'])('%s不提供完成入口或写入', async mode => {
    const group = mode === 'old-response' ? groupFixture() : completableGroup()
    const vm = await mountCompletionPage(group, mode !== 'no-permission')
    expect(wrapper!.find('[data-testid="purchase-group-complete"]').exists()).toBe(false)
    await vm.openCompletion(); await vm.submitCompletion()
    expect(groupsApi.fetchVersionedPurchaseGroup).toHaveBeenCalledTimes(1)
    expect(groupsApi.completePurchaseGroup).not.toHaveBeenCalled()
  })
  it.each(['暂无已确认到货。', '仍有质检未完成。', '仍有退货未处理完。', '来源待核对。'])('按服务端原因禁用：%s', async reason => {
    const group = completableGroup(); group.completion = { can_complete: false, blocked_reason: reason }
    const vm = await mountCompletionPage(group)
    expect(wrapper!.get('[data-testid="purchase-group-complete"]').attributes('disabled')).toBe('true')
    expect(wrapper!.findComponent({ name: 'ElTooltip' }).attributes('content')).toBe(reason)
    await vm.openCompletion()
    expect(vm.completionVisible).toBe(false); expect(groupsApi.completePurchaseGroup).not.toHaveBeenCalled()
  })
  it('打开前重读条件与版本，取消不会提交', async () => {
    const vm = await mountCompletionPage()
    vi.mocked(groupsApi.fetchVersionedPurchaseGroup).mockResolvedValueOnce({ data: completableGroup(), etag: 'parent-v2' })
    await wrapper!.get('[data-testid="purchase-group-complete"]').trigger('click'); await flushPromises()
    expect(groupsApi.fetchVersionedPurchaseGroup).toHaveBeenCalledTimes(2)
    expect(vm.groupEtag).toBe('parent-v2')
    expect(wrapper!.get('[data-testid="completion-dialog"]').text()).toContain('材料进度保留实际入库情况，完成后仍可新增采购批次')
    vm.closeCompletion(); await flushPromises()
    expect(wrapper!.find('[data-testid="completion-dialog"]').exists()).toBe(false)
    expect(groupsApi.completePurchaseGroup).not.toHaveBeenCalled()
  })
  it('已自动完成仍可打开人工完成弹窗，保留真实进度并按版本提交记录', async () => {
    const group = completableGroup()
    group.display_status = 'COMPLETED'
    group.progress.status = 'COMPLETED'
    group.progress.satisfied_line_count = group.progress.line_count
    for (const line of group.progress.lines) Object.assign(line, { accepted_quantity: '150', progress_percent: '150', is_satisfied: true })
    const vm = await mountCompletionPage(group)
    expect(wrapper!.get('[data-testid="purchase-group-complete"]').attributes('disabled')).toBe('false')
    await vm.openCompletion()
    expect(vm.completionVisible).toBe(true)
    expect(wrapper!.text()).toContain('全部入库自动完成后，也可在此记录完成人、时间和备注')
    const completed = { ...group, manual_completed_at: '2026-11-03T02:30:00Z', manual_completed_by_name: '采购员', manual_completion_remark: '全部到齐', completion: { can_complete: false, blocked_reason: '采购需求已手动完成。' } }
    vi.mocked(groupsApi.completePurchaseGroup).mockResolvedValue({ data: completed, etag: 'parent-v2' })
    vm.completionRemark = '全部到齐'
    await vm.submitCompletion()
    expect(groupsApi.completePurchaseGroup).toHaveBeenCalledWith('group-1', '全部到齐', 'parent-v1')
    expect(vm.group.progress).toEqual(group.progress)
    expect(vm.group.manual_completion_remark).toBe('全部到齐')
    expect(vm.completionVisible).toBe(false)
  })
  it.each(['blocked', 'missing-etag'])('最新条件%s时不开确认弹窗', async mode => {
    const vm = await mountCompletionPage()
    const latest = completableGroup()
    if (mode === 'blocked') latest.completion = { can_complete: false, blocked_reason: '新增质检待处理。' }
    vi.mocked(groupsApi.fetchVersionedPurchaseGroup).mockResolvedValueOnce({ data: latest, etag: mode === 'missing-etag' ? '' : 'parent-v2' })
    await vm.openCompletion()
    expect(vm.completionVisible).toBe(false)
    expect(vm.completionError).toContain(mode === 'blocked' ? '新增质检待处理' : '未取得最新版本')
    expect(groupsApi.completePurchaseGroup).not.toHaveBeenCalled()
  })
  it('打开前读取失败可重试，不提交', async () => {
    const vm = await mountCompletionPage()
    vi.mocked(groupsApi.fetchVersionedPurchaseGroup).mockRejectedValueOnce(new Error('offline'))
    await vm.openCompletion()
    expect(vm.completionError).toContain('读取失败'); expect(vm.completionVisible).toBe(false)
    await vm.openCompletion()
    expect(vm.completionVisible).toBe(true); expect(groupsApi.completePurchaseGroup).not.toHaveBeenCalled()
  })
  it('低于建议量完成只更新展示状态与记录，仍可新增且原进度和批次不变', async () => {
    const vm = await mountCompletionPage()
    vi.mocked(groupsApi.fetchVersionedPurchaseGroup).mockResolvedValueOnce({ data: completableGroup(), etag: 'parent-v2' })
    vi.mocked(groupsApi.completePurchaseGroup).mockResolvedValueOnce({ data: manuallyCompletedGroup(), etag: 'parent-v3' })
    await vm.openCompletion()
    const progressBefore = JSON.stringify(vm.group.progress)
    const batchesBefore = JSON.stringify(vm.group.batches)
    vm.completionRemark = '  按实际需求结束  '
    await wrapper!.get('[data-testid="purchase-group-completion-submit"]').trigger('click'); await flushPromises()
    expect(groupsApi.completePurchaseGroup).toHaveBeenCalledWith('group-1', '按实际需求结束', 'parent-v2')
    expect(vm.groupEtag).toBe('parent-v3'); expect(vm.completionVisible).toBe(false)
    expect(JSON.stringify(vm.group.progress)).toBe(progressBefore); expect(JSON.stringify(vm.group.batches)).toBe(batchesBefore)
    expect(wrapper!.get('.group-summary').text()).toContain('0/2 项 · 采购完成')
    expect(wrapper!.get('.group-completion-record').text()).toContain('采购员 · 2026-11-02 10:30 · 按实际需求结束')
    expect(wrapper!.get('[data-line-id="group-line-1"]').findAll('td').slice(7).map(cell => cell.text())).toEqual(['50.0001 个', '—', '50 个', '50%'])
    expect(wrapper!.get('[data-testid="purchase-group-add-batch"]').attributes('disabled')).toBe('false')
    expect(wrapper!.get('[data-testid="purchase-group-complete"]').attributes('disabled')).toBe('true')
    await vm.openCompletion(); await vm.submitCompletion()
    expect(groupsApi.completePurchaseGroup).toHaveBeenCalledTimes(1)
  })
  it('空备注可提交，2000字以内保留，超过上限不可提交', async () => {
    const vm = await mountCompletionPage(); await vm.openCompletion()
    vm.completionRemark = '文'.repeat(2001); await vm.submitCompletion()
    expect(groupsApi.completePurchaseGroup).not.toHaveBeenCalled(); expect(vm.completionRemarkTooLong).toBe(true)
    vm.completionRemark = '文'.repeat(2000); expect(vm.completionRemarkTooLong).toBe(false)
    vm.completionRemark = '   '
    vi.mocked(groupsApi.completePurchaseGroup).mockResolvedValueOnce({ data: manuallyCompletedGroup(), etag: 'v2' })
    await vm.submitCompletion()
    expect(groupsApi.completePurchaseGroup).toHaveBeenCalledWith('group-1', '', 'parent-v1')
  })
  it('提交中阻止重复点击、关闭和刷新，不自动重发', async () => {
    const vm = await mountCompletionPage(); await vm.openCompletion()
    let resolve!: (value: any) => void
    vi.mocked(groupsApi.completePurchaseGroup).mockReturnValueOnce(new Promise(done => { resolve = done }))
    const pending = vm.submitCompletion(); await flushPromises()
    await vm.submitCompletion(); vm.closeCompletion(); await vm.load()
    expect(groupsApi.completePurchaseGroup).toHaveBeenCalledTimes(1); expect(vm.completionVisible).toBe(true)
    expect(groupsApi.fetchVersionedPurchaseGroup).toHaveBeenCalledTimes(2)
    resolve({ data: manuallyCompletedGroup(), etag: 'v2' }); await pending
    expect(vm.completionSubmitting).toBe(false)
  })
  it('412刷新新ETag并保留备注，只在用户再次确认时提交', async () => {
    const vm = await mountCompletionPage(); await vm.openCompletion(); vm.completionRemark = '人工说明'
    vi.mocked(groupsApi.completePurchaseGroup).mockRejectedValueOnce({ response: { status: 412 } })
    const latest = completableGroup(); latest.progress.lines[0]!.accepted_quantity = '60'; latest.progress.lines[0]!.progress_percent = '60'
    vi.mocked(groupsApi.fetchVersionedPurchaseGroup).mockResolvedValueOnce({ data: latest, etag: 'parent-v2' })
    await vm.submitCompletion()
    expect(groupsApi.completePurchaseGroup).toHaveBeenCalledTimes(1)
    expect(vm.completionVisible).toBe(true); expect(vm.completionRemark).toBe('人工说明'); expect(vm.completionError).toContain('再次确认')
    expect(vm.group.progress.lines[0].accepted_quantity).toBe('60'); expect(vm.groupEtag).toBe('parent-v2')
    vi.mocked(groupsApi.completePurchaseGroup).mockResolvedValueOnce({ data: manuallyCompletedGroup(), etag: 'parent-v3' })
    await vm.submitCompletion()
    expect(groupsApi.completePurchaseGroup).toHaveBeenLastCalledWith('group-1', '人工说明', 'parent-v2')
  })
  it('冲突刷新后不可完成则保留原因和备注，阻止重试', async () => {
    const vm = await mountCompletionPage(); await vm.openCompletion(); vm.completionRemark = '保留说明'
    vi.mocked(groupsApi.completePurchaseGroup).mockRejectedValueOnce({ response: { status: 409 } })
    vi.mocked(groupsApi.fetchVersionedPurchaseGroup).mockResolvedValueOnce({ data: manuallyCompletedGroup(), etag: 'parent-v2' })
    await vm.submitCompletion(); await vm.submitCompletion()
    expect(vm.completionError).toBe('采购需求已手动完成。'); expect(vm.completionRemark).toBe('保留说明')
    expect(groupsApi.completePurchaseGroup).toHaveBeenCalledTimes(1)
  })
  it.each([403, 404, 503, undefined])('写入错误%s不假成功、不自动重试，备注保留', async status => {
    const vm = await mountCompletionPage(); await vm.openCompletion(); vm.completionRemark = '保留说明'
    vi.mocked(groupsApi.completePurchaseGroup).mockRejectedValueOnce({ response: { status, data: { error: { message: '请求未完成。' } } } })
    await vm.submitCompletion(); await vm.submitCompletion()
    expect(vm.completionSuccess).toBe(''); expect(vm.completionRemark).toBe('保留说明'); expect(vm.groupEtag).toBe('')
    expect(vm.completionError).toContain('请求未完成'); expect(vm.group.display_status).toBe('PURCHASING')
    expect(groupsApi.completePurchaseGroup).toHaveBeenCalledTimes(1)
  })
  it('412后刷新失败保留备注并禁止旧版本重试', async () => {
    const vm = await mountCompletionPage(); await vm.openCompletion(); vm.completionRemark = '保留说明'
    vi.mocked(groupsApi.completePurchaseGroup).mockRejectedValueOnce({ response: { status: 412 } })
    vi.mocked(groupsApi.fetchVersionedPurchaseGroup).mockRejectedValueOnce(new Error('offline'))
    await vm.submitCompletion(); await vm.submitCompletion()
    expect(vm.groupEtag).toBe(''); expect(vm.completionError).toContain('最新信息读取失败'); expect(vm.completionRemark).toBe('保留说明')
    expect(groupsApi.completePurchaseGroup).toHaveBeenCalledTimes(1)
  })
  it.each(['open', 'submit'])('%s迟到响应不覆盖切换后的总单', async phase => {
    const vm = await mountCompletionPage()
    let resolve!: (value: any) => void
    let pending: Promise<void>
    if (phase === 'submit') {
      await vm.openCompletion()
      vi.mocked(groupsApi.completePurchaseGroup).mockReturnValueOnce(new Promise(done => { resolve = done }))
      pending = vm.submitCompletion()
    } else {
      vi.mocked(groupsApi.fetchVersionedPurchaseGroup).mockReturnValueOnce(new Promise(done => { resolve = done }))
      pending = vm.openCompletion()
    }
    const other = { ...completableGroup(), id: 'group-2', group_number: 'CGZD-2' }
    vi.mocked(groupsApi.fetchVersionedPurchaseGroup).mockResolvedValue({ data: other, etag: 'other-v1' })
    state.route.params.id = 'group-2'; await flushPromises()
    resolve({ data: manuallyCompletedGroup(), etag: 'stale-v2' }); await pending
    expect(vm.group.id).toBe('group-2'); expect(vm.groupEtag).toBe('other-v1')
    expect(vm.completionVisible).toBe(false); expect(vm.completionSuccess).toBe('')
  })
  it('手动完成列表仍显示真实50%与未达标数，不伪造满进度', async () => {
    vi.mocked(groupsApi.fetchPurchaseGroups).mockResolvedValueOnce({ data: [manuallyCompletedGroup()], meta: { total: 1 } } as never)
    await mountPage(PurchaseGroupList)
    expect(wrapper!.get('[data-testid="purchase-group-total-progress"]').text()).toBe('50%')
    expect(wrapper!.getComponent({ name: 'ElProgress' }).props('status')).toBe('')
    const cells = wrapper!.findAll('.group-table tbody tr:first-child td')
    expect(cells[9]!.text()).toBe('0 / 2 项达标'); expect(cells[11]!.text()).toBe('采购完成')
    expect(cells[11]!.get('.erp-list-tag').classes()).toContain('erp-list-tag--success')
  })
  it('手动完成后来源UNKNOWN仍警告且禁新增，列表进度仍待核对', async () => {
    const group = manuallyCompletedGroup(); group.progress.status = 'UNKNOWN'; group.progress.lines[0]!.progress_percent = null
    await mountCompletionPage(group)
    expect(wrapper!.get('[data-testid="purchase-group-add-batch"]').attributes('disabled')).toBe('true')
    expect(wrapper!.findAllComponents({ name: 'ElAlert' }).some(alert => String(alert.props('title')).includes('暂不能追加批次'))).toBe(true)
    wrapper!.unmount()
    vi.mocked(groupsApi.fetchPurchaseGroups).mockResolvedValueOnce({ data: [group], meta: { total: 1 } } as never)
    await mountPage(PurchaseGroupList)
    expect(wrapper!.get('[data-testid="purchase-group-total-progress"]').text()).toBe('待核对')
    expect(wrapper!.findAll('.group-table tbody td')[11]!.text()).toBe('采购完成')
  })
})

describe('总单与批次页面契约', () => {
  it.each(['无供应商权限', 'procurement.view_supplier', 'procurement.add_supplier'])('批次内建档须同时有查看和新增供应商权限（%s）', async permission => {
    if (permission !== '无供应商权限') state.permissions.push(permission)
    await mountPage(PurchaseOrderFormView)
    expect(wrapper!.find('[data-testid="purchase-create-supplier"]').exists()).toBe(false)
  })

  it('在批次内创建供应商后，立即按类别搜索选择，保留已经填写的采购行', async () => {
    state.permissions.push('procurement.view_supplier', 'procurement.add_supplier')
    vi.spyOn(suppliersApi, 'fetchSupplierOptions').mockResolvedValue({
      supplier_types: [{ value: 'MATERIAL', label: '原料供应商' }],
      supplier_categories: [{ value: 'AUXILIARY', label: '辅料' }],
      payment_cycles: [], next_supplier_number: 'GYS01000',
    })
    const create = vi.spyOn(suppliersApi, 'createSupplier').mockImplementation(async payload => ({
      data: { ...payload, id: 'new-supplier', supplier_number: 'GYS01000' }, etag: 'supplier-v1',
    }) as Awaited<ReturnType<typeof suppliersApi.createSupplier>>)
    wrapper = mount(PurchaseOrderFormView, { attachTo: document.body, global: { plugins: [ElementPlus], stubs: { ElDatePicker: { template: '<div />' } } } })
    await flushPromises()
    const vm = wrapper.vm as any
    vm.lines[1].supplier_id = 'supplier-1'
    vm.lines[1].unit_price = '12.3'
    await wrapper.get('[data-testid="purchase-create-supplier"]').trigger('click')
    await flushPromises()
    const drawer = wrapper.getComponent(SupplierCreateDrawer)
    const dialog = new DOMWrapper(document.body.querySelector('.supplier-create-drawer')!)
    await dialog.get('input[placeholder="请输入供应商名称"]').setValue('新辅料厂')
    drawer.findAllComponents({ name: 'ElSelect' }).find(select => select.props('ariaLabel') === '供应商类别')!
      .vm.$emit('update:modelValue', ['AUXILIARY'])
    await dialog.findAll('button').find(button => button.text() === '创建供应商')!.trigger('click')
    await flushPromises()
    expect(create).toHaveBeenCalledWith(expect.objectContaining({ supplier_name: '新辅料厂', supplier_categories: ['AUXILIARY'] }))
    expect(wrapper.findComponent(SupplierCreateDrawer).exists()).toBe(false)
    const field = wrapper.get('[data-testid="purchase-line-supplier"]')
    await field.get('.el-select__wrapper').trigger('click')
    await field.get('input').setValue('新辅料')
    const match = await vi.waitFor(() => {
      const option = new DOMWrapper(document.body).findAll('[role="option"]').find(item => item.isVisible() && item.text() === '新辅料厂')
      expect(option).toBeDefined()
      return option!
    })
    await match.trigger('click')
    expect(vm.lines[0].supplier_id).toBe('new-supplier')
    expect(vm.lines[1]).toMatchObject({ supplier_id: 'supplier-1', unit_price: '12.3' })
    vm.bulkSupplierCategory = '辅料'
    expect(vm.bulkSupplierOptions.map((supplier: { id: string }) => supplier.id)).toContain('new-supplier')
    expect(groupsApi.createPurchaseBatch).not.toHaveBeenCalled()
  })

  it('新增采购批次将正常采购下拉框紧挨分类左侧，不再单列本批材料数', async () => {
    await mountPage(PurchaseOrderFormView)
    const heading = wrapper!.get('.page-heading > div:first-child')
    expect(heading.get('strong').text()).toBe('SC-1')
    expect(heading.text()).toBe('新增采购批次SC-1')
    expect(wrapper!.find('.detail-header-actions .bulk-field--batch-type + .bulk-field--category + .bulk-field--supplier').exists()).toBe(true)
    expect(wrapper!.find('.batch-material-count').exists()).toBe(false)
    expect(wrapper!.find('[data-testid="purchase-pick-sections"]').exists()).toBe(false)
    expect(wrapper!.find('purchase-section-picker-stub').exists()).toBe(false)
  })
  it('多 BOM 的采购批次按固定 BOM 分区排列，同品名同规格保留原行顺序', async () => {
    const group = groupFixture()
    group.products = [group.product!, { ...group.product!, product_line_id: 'product-2' }]
    const base = group.progress.lines[0]!
    const sections = ['五金件', '辅料类', '面料类', '五金件', '塑料件类', '面料类']
    group.progress.lines = sections.map((section, index) => ({
      ...base, id: `group-line-${index + 1}`, line_number: index + 1,
      source_snapshot: { ...base.source_snapshot, section_title_snapshot: section, bom_line_id: `line-${index + 1}` },
    }))
    group.progress.line_count = sections.length
    vi.mocked(groupsApi.fetchVersionedPurchaseGroup).mockResolvedValue({ data: group, etag: 'parent-v1' })
    const vm = await mountPage(PurchaseOrderFormView)
    vm.applySections(null)
    await wrapper!.vm.$nextTick()
    const rows = wrapper!.getComponent({ name: 'ElTable' }).props('data')
    expect(rows.map((line: { purchase_group_line_id: string }) => line.purchase_group_line_id))
      .toEqual(['group-line-1', 'group-line-4', 'group-line-5', 'group-line-2', 'group-line-3', 'group-line-6'])
  })
  it.each(['单款', '多款'])('%s普通采购按分区、品名和规格聚拢，重新读取和保存仍对应各色号原行', async count => {
    const group = groupFixture()
    if (count === '多款') group.products = [group.product!, { ...group.product!, product_line_id: 'product-2' }]
    const base = group.progress.lines[0]!
    const materials = [
      ['fabric', '面料类', '网布', '粗孔', '黑色'],
      ['57', '辅料类', '包边带', '2.3', '57'],
      ['foam', '辅料类', '珍珠棉', '', '白色'],
      ['mesh', '辅料类', '网布', '粗孔', '黑色'],
      ['wide', '辅料类', '包边带', '3', '红色'],
      ['53', '辅料类', '包边带', '2.3', '53'],
      ['75', '辅料类', '包边带', '2.3', '75'],
      ['wide-blue', '辅料类', '包边带', '3', '蓝色'],
      ['771', '辅料类', '包边带', '2.3', '771'],
      ['16', '辅料类', '包边带', '2.3', '16'],
    ] as const
    group.progress.lines = materials.map(([id, section, name, spec, color], index) => ({
      ...base, id, line_number: index + 1, source_bom_line_id_snapshot: id, remaining_purchase_quantity: '100',
      product_line_id_snapshot: count === '多款' && index % 2 ? 'product-2' : 'product-1',
      source_snapshot: {
        ...base.source_snapshot, bom_line_id: id, source_bom_line_id_snapshot: id,
        bom_id: count === '多款' && index % 2 ? 'bom-2' : 'bom-1',
        product_line_id_snapshot: count === '多款' && index % 2 ? 'product-2' : 'product-1',
        section_title_snapshot: section, section_type_snapshot: 'FABRIC',
        part_name_snapshot: name, specification_snapshot: '', material_attributes_snapshot: {},
        material_selection_snapshot: {
          schema_version: 1, catalog_id: id, catalog_version: '1', category_key: section, template_key: name === '包边带' ? 'TAPE' : name === '珍珠棉' ? 'COTTON' : 'FABRIC',
          name, display_name: name, unit_id: 'meter', unit_name: '米', scope: 'BASE', processing_state: 'RAW', processing_stage: 'RAW',
          attributes: { specification: spec, color }, ...(name === '包边带' ? { color_card: '潘通', color_code: color } : {}),
        },
      },
    }))
    group.progress.line_count = materials.length
    vi.mocked(groupsApi.fetchVersionedPurchaseGroup).mockResolvedValue({ data: group, etag: 'parent-v1' })
    const vm = await mountPage(PurchaseOrderFormView)
    vm.applySections(null)
    await wrapper!.vm.$nextTick()
    const orderedIds = () => wrapper!.getComponent({ name: 'ElTable' }).props('data')
      .map((line: { purchase_group_line_id: string }) => line.purchase_group_line_id)
    const expected = ['57', '53', '75', '771', '16', 'wide', 'wide-blue', 'foam', 'mesh']
    const withSections = (auxiliary: string[]) => count === '单款' ? ['fabric', ...auxiliary] : [...auxiliary, 'fabric']
    expect(orderedIds()).toEqual(withSections(expected))

    for (const [id, quantity, price] of [['57', '7', '3.50'], ['16', '9', '4.80']]) {
      const line = vm.lines.find((row: { purchase_group_line_id: string }) => row.purchase_group_line_id === id)
      Object.assign(line, { supplier_id: 'supplier-1', delivery_date: '2099-12-01', actual_purchase_quantity: quantity, unit_price: price })
    }
    const tape = group.progress.lines[1]!
    const newLine = { ...tape, id: 'extra', line_number: 11, source_bom_line_id_snapshot: 'extra',
      source_snapshot: { ...tape.source_snapshot, bom_line_id: 'extra', source_bom_line_id_snapshot: 'extra' } }
    const refreshed = { ...group, progress: { ...group.progress, lines: [...group.progress.lines, newLine], line_count: 11 } }
    vi.mocked(groupsApi.fetchVersionedPurchaseGroup).mockResolvedValue({ data: refreshed, etag: 'parent-v2' })
    await vm.loadGroup(true)
    expect(orderedIds()).toEqual(withSections(['57', '53', '75', '771', '16', 'extra', 'wide', 'wide-blue', 'foam', 'mesh']))
    await vm.createOrder('confirm')
    expect(groupsApi.createPurchaseBatch).toHaveBeenCalledWith('group-1', expect.objectContaining({ lines: [
      expect.objectContaining({ purchase_group_line_id: '57', supplier_id: 'supplier-1', delivery_date: '2099-12-01', actual_purchase_quantity: '7', unit_price: '3.50' }),
      expect.objectContaining({ purchase_group_line_id: '16', supplier_id: 'supplier-1', delivery_date: '2099-12-01', actual_purchase_quantity: '9', unit_price: '4.80' }),
    ] }), 'parent-v2')
  })
  it('多款合并后同品名同规格的面料按首次出现顺序相邻，每种颜色保留自己的需求行', async () => {
    const group = groupFixture()
    group.products = [group.product!, { ...group.product!, product_line_id: 'product-2' }]
    const base = group.progress.lines[0]!
    const products = [
      ['布料', '300*300D', '宝蓝'], ['布料', '210D', '宝蓝'], ['布料', '', '白色'],
      ['网布', '210D', '绿色'], ['布料', '', '灰色'], ['布料', '300*300D', '藏青'], ['布料', '210D', '藏青'],
    ] as const
    group.progress.lines = products.map(([name, spec, color], index) => ({
      ...base, id: `fabric-${index}`, line_number: index + 1, required_quantity: String(10 + index),
      source_snapshot: {
        ...base.source_snapshot, section_title_snapshot: '面料类', section_type_snapshot: 'FABRIC',
        part_name_snapshot: name, specification_snapshot: [spec, '1.5'].filter(Boolean).join(' / '),
        material_selection_snapshot: {
          schema_version: 1, name, catalog_id: name, catalog_version: '1', category_key: 'FABRIC', template_key: 'FABRIC',
          scope: 'BASE', processing_state: 'RAW', processing_stage: 'RAW', unit_id: 'meter', unit_name: '米',
          display_name: name, attributes: { fabric_spec: spec, color, width: '1.5' },
        },
      },
    }))
    const legacy = group.progress.lines[6]!.source_snapshot
    legacy.material_selection_snapshot = {}
    legacy.material_attributes_snapshot = { fields: [
      { key: 'specification', label: '规格', value: '210D' }, { key: 'fabric_color_name', label: '颜色', value: '藏青' },
    ] }
    group.progress.line_count = products.length
    vi.mocked(groupsApi.fetchVersionedPurchaseGroup).mockResolvedValue({ data: group, etag: 'parent-v1' })
    const vm = await mountPage(PurchaseOrderFormView)
    for (const refresh of [false, true]) {
      if (refresh) await vm.loadGroup(true)
      const rows = wrapper!.getComponent({ name: 'ElTable' }).props('data')
      expect(rows.map((row: { purchase_group_line_id: string; material_color: string; required_quantity: string }) =>
        [row.purchase_group_line_id, row.material_color, row.required_quantity])).toEqual([
        ['fabric-0', '宝蓝', '10'], ['fabric-5', '藏青', '15'], ['fabric-1', '宝蓝', '11'], ['fabric-6', '藏青', '16'],
        ['fabric-2', '白色', '12'], ['fabric-4', '灰色', '14'], ['fabric-3', '绿色', '13'],
      ])
    }
  })
  it.each([
    ['铆钉', '个', '0.00396000', '4.7520', '1,010'],
    ['垫片', '片', '0.00101645', '1.2197', '3,935'],
  ])('%s批次保留重量依据并只显示采购单位kg', async (name, unit, unitWeight, requiredWeight, reference) => {
    const group = groupFixture()
    group.progress.lines = [group.progress.lines[0]!]
    group.progress.line_count = 1
    const line = group.progress.lines[0]!
    Object.assign(line, { required_quantity: requiredWeight, source_unit_text: 'KG', purchased_quantity: '0' })
    Object.assign(line.source_snapshot, {
      section_title_snapshot: '五金件', category_snapshot: '五金件', material_snapshot: name,
      part_name_snapshot: name, source_unit_text: 'KG', suggested_purchase_weight_kg: requiredWeight,
      calculation_snapshot: { measurement_kind: 'HARDWARE_WEIGHT', hardware_quantity_unit: unit, hardware_unit_weight_kg: unitWeight },
    })
    vi.mocked(groupsApi.fetchVersionedPurchaseGroup).mockResolvedValue({ data: group, etag: 'parent-v1' })
    wrapper = mount(PurchaseOrderFormView, { global: { plugins: [ElementPlus], stubs: { ElDatePicker: true } } })
    await flushPromises()
    const input = wrapper.get('input[aria-label="实际采购重量（kg）"]')
    expect((input.element as HTMLInputElement).value).toBe(String(Number(requiredWeight)))
    await input.setValue('4')
    const vm = wrapper.vm as any
    vm.lines[0].unit_price = '2'
    await flushPromises()
    expect(wrapper.text()).toContain('元/kg')
    expect(wrapper.text()).not.toContain(`约 ${reference} ${unit}（参考）`)
    expect(wrapper.find('.hardware-quantity-reference').exists()).toBe(false)
    expect(vm.totalAmount).toBe('8.00')
    await vm.createOrder('list')
    expect(vi.mocked(groupsApi.createPurchaseBatch).mock.calls[0]![1].lines[0]).toMatchObject({
      actual_purchase_quantity: '4', actual_purchase_weight_kg: '4', unit_price: '2',
    })
  })
  it('首次总单读取失败后保留输入重试仍初始化材料', async () => {
    vi.mocked(groupsApi.fetchVersionedPurchaseGroup).mockRejectedValueOnce({ response: { status: 503 } })
    const vm = await mountPage(PurchaseOrderFormView)
    expect(vm.lines).toEqual([]); expect(vm.batchConflict).not.toBe('')
    await vm.loadGroup(true)
    expect(vm.lines).toHaveLength(2); expect(vm.canWriteLines).toBe(true)
    vm.lines[0].actual_purchase_quantity = '10'; expect(vm.validateDraft()).toBe('')
  })
  it('初次选项失败通过页面重新加载完成总单初始化', async () => {
    vi.mocked(ordersApi.fetchPurchaseOrderOptions).mockRejectedValueOnce(new Error('options unavailable'))
    const vm = await mountPage(PurchaseOrderFormView)
    expect(vm.loadError).not.toBe(''); expect(groupsApi.fetchVersionedPurchaseGroup).not.toHaveBeenCalled()
    await vm.initializePage()
    expect(vm.loadError).toBe(''); expect(vm.lines).toHaveLength(2)
  })
  it('总单详情每项入库进度只显示单行百分比', async () => {
    const group = groupFixture(); group.progress.lines[1]!.progress_percent = '120.0000'; group.progress.lines[1]!.is_satisfied = true
    vi.mocked(groupsApi.fetchVersionedPurchaseGroup).mockResolvedValue({ data: group, etag: 'v1' })
    await mountPage(PurchaseGroupDetailView)
    expect(wrapper!.get('[data-line-id="group-line-1"] td:last-child').text()).toBe('100%')
    expect(wrapper!.find('[data-line-id="group-line-1"] td:last-child small').exists()).toBe(false)
    expect(wrapper!.get('[data-line-id="group-line-2"] td:last-child').text()).toBe('120%')
  })
  it('总单详情来源未知的入库进度继续显示来源待核对', async () => {
    const group = groupFixture(); group.progress.lines[0]!.progress_percent = null
    vi.mocked(groupsApi.fetchVersionedPurchaseGroup).mockResolvedValue({ data: group, etag: 'v1' })
    await mountPage(PurchaseGroupDetailView)
    expect(wrapper!.get('[data-line-id="group-line-1"] td:last-child').text()).toBe('来源待核对')
  })
  it('总单详情复用冻结目录属性，去说明，行悬停与键盘焦点可查看采购时信息', async () => {
    const group = groupFixture()
    Object.assign(group.progress.lines[0]!.source_snapshot, { section_type_snapshot: 'PROFILE', raw_bar_length_m: '4.2900',
      material_selection_snapshot: { schema_version: 1, name: '冻结方管', template_key: 'TUBE', unit_name: '米',
        attributes: { material: '铁', section_size: '20×20', thickness: '0.8', color: '黑色' }, color_card: '冻结色卡', color_code: 'A01' },
      material_attributes_snapshot: { fields: [{ key: 'material', label: '材质', value: '不应使用的旧材质' }] },
    })
    vi.mocked(groupsApi.fetchVersionedPurchaseGroup).mockResolvedValue({ data: group, etag: 'v1' })
    await mountDetailWithAttributes()
    const row = wrapper!.get('[data-line-id="group-line-1"]')
    const trigger = row.get('.material-detail')
    expect(row.findAll('td')[2]!.get('strong').text()).toBe('材料1 + 铁')
    expect(trigger.text()).toBe('20×20*0.8')
    expect(row.findAll('td')[4]!.text()).toContain('黑色')
    expect(trigger.attributes('aria-label')).toBe('查看材料属性：材料1')
    expect(trigger.attributes('tabindex')).toBe('0')
    const attributes = row.get('.material-attribute-tooltip').text()
    for (const value of ['冻结方管', '材质铁', '规格20×20', '厚度0.8', '颜色黑色', '冻结色卡', 'A01', '采购原长4.29 米/根']) expect(attributes).toContain(value)
    expect(attributes).not.toContain('不应使用的旧材质')
    expect(wrapper!.text()).not.toContain('合格入库进度按采购需求保存的 BOM 建议量计算')
    const tooltip = row.getComponent({ name: 'ElTooltip' })
    expect(tooltip.props('visible')).toBe(false)
    await row.trigger('mouseenter'); expect(tooltip.props('visible')).toBe(true)
    await row.trigger('mouseleave'); expect(tooltip.props('visible')).toBe(false)
    await trigger.trigger('focus'); expect(tooltip.props('visible')).toBe(true)
    await trigger.trigger('keydown', { key: 'Escape' }); expect(tooltip.props('visible')).toBe(false)
    await trigger.trigger('blur'); expect(tooltip.props('visible')).toBe(false)
    expect(ordersApi.fetchPurchaseOrderSource).not.toHaveBeenCalled()
  })
  it.each(['saved-fields', 'legacy-fallback', 'empty'])('总单详情属性%s沿已有保存字段和缺失兜底', async mode => {
    const group = groupFixture()
    const source = group.progress.lines[0]!.source_snapshot
    if (mode === 'saved-fields') source.material_attributes_snapshot = { fields: [{ key: 'specification', label: '面料规格', value: '旧单600D' }] } as never
    if (mode === 'empty') Object.assign(source, { part_name_snapshot: '', material_snapshot: '', specification_snapshot: '', raw_material_snapshot: '' })
    vi.mocked(groupsApi.fetchVersionedPurchaseGroup).mockResolvedValue({ data: group, etag: 'v1' })
    await mountDetailWithAttributes()
    const row = wrapper!.get('[data-line-id="group-line-1"]')
    expect(row.get('.material-detail').text()).toBe(mode === 'saved-fields' ? '旧单600D' : mode === 'empty' ? '—' : '规格')
    expect(row.get('.material-attribute-tooltip').text()).toContain(mode === 'saved-fields' ? '面料规格旧单600D' : mode === 'empty' ? '暂无物料属性' : '材质辅料')
  })
  it('总单管材使用采购米数，原米数不重算', async () => {
    const group = groupFixture()
    const line = group.progress.lines[0]!
    Object.assign(line, { source_unit_text: '米', required_quantity: '1000.0000', purchased_quantity: '1716.0000', accepted_quantity: '686.4000', purchased_bar_count: '400', accepted_bar_count: '160', in_progress_quantity: '1029.6000', in_progress_bar_count: '240' })
    Object.assign(line.source_snapshot, { section_type_snapshot: 'PROFILE', raw_bar_length_m: '4.29', suggested_bar_count: 234, suggested_purchase_meters: '1003.86' })
    vi.mocked(groupsApi.fetchVersionedPurchaseGroup).mockResolvedValue({ data: group, etag: 'v1' })
    await mountPage(PurchaseGroupDetailView)
    expect(wrapper!.get('[data-line-id="group-line-1"]').findAll('td').slice(5, 10).map(cell => cell.text())).toEqual(['1000 米', '1716 米', '1029.6 米', '—', '686.4 米'])
  })
  it.each([undefined, null])('总单管材根数缺失%s不影响采购米数', async missing => {
    const group = groupFixture()
    const line = group.progress.lines[0]!
    Object.assign(line, { source_unit_text: '米', required_quantity: '60', purchased_quantity: '60', accepted_quantity: '30', purchased_bar_count: missing, accepted_bar_count: missing, in_progress_quantity: '30', in_progress_bar_count: missing })
    Object.assign(line.source_snapshot, { section_type_snapshot: 'PROFILE', raw_bar_length_m: '6', suggested_bar_count: missing })
    vi.mocked(groupsApi.fetchVersionedPurchaseGroup).mockResolvedValue({ data: group, etag: 'v1' })
    await mountPage(PurchaseGroupDetailView)
    expect(wrapper!.get('[data-line-id="group-line-1"]').findAll('td').slice(5, 10).map(cell => cell.text())).toEqual(['60 米', '60 米', '30 米', '—', '30 米'])
  })
  it('总单零值维持原采购单位，不显示根数参考', async () => {
    const group = groupFixture()
    const line = group.progress.lines[0]!
    Object.assign(line, { source_unit_text: '米', required_quantity: '0', purchased_quantity: '1', accepted_quantity: '0', purchased_bar_count: '9007199254740993', accepted_bar_count: '0', in_progress_quantity: '1', in_progress_bar_count: '9007199254740993', remaining_purchase_quantity: '0.0000' })
    Object.assign(line.source_snapshot, { section_type_snapshot: 'PROFILE', suggested_bar_count: 0, raw_bar_length_m: null })
    group.progress.lines[1]!.purchased_bar_count = '10'
    vi.mocked(groupsApi.fetchVersionedPurchaseGroup).mockResolvedValue({ data: group, etag: 'v1' })
    await mountDetailWithAttributes()
    expect(wrapper!.get('[data-line-id="group-line-1"]').findAll('td').slice(5, 10).map(cell => cell.text())).toEqual(['0 米', '1 米', '1 米', '0 米', '0 米'])
    expect(wrapper!.get('[data-line-id="group-line-1"] .material-attribute-tooltip').text()).toContain('采购原长待核对')
    expect(wrapper!.get('[data-line-id="group-line-2"]').findAll('td').slice(5, 10).map(cell => cell.text())).toEqual(['100 个', '150 个', '50.0001 个', '—', '99.9999 个'])
  })
  it('还差数量单独成列，采购和入库各列显示后端数量', async () => {
    const group = groupFixture()
    Object.assign(group.progress.lines[0]!, { in_progress_quantity: '12.3000', remaining_purchase_quantity: '8.5000' })
    group.progress.lines[1]!.remaining_purchase_quantity = null
    vi.mocked(groupsApi.fetchVersionedPurchaseGroup).mockResolvedValue({ data: group, etag: 'parent-v1' })
    await mountPage(PurchaseGroupDetailView)
    expect(wrapper!.findAll('.progress-table th').map(cell => cell.text())).toEqual(['序号', '分类', '物料信息', '规格', '颜色', 'BOM 建议量', '累计采购', '正在采购', '还差数量', '合格入库', '入库进度'])
    expect(wrapper!.findAll('.progress-table col')).toHaveLength(11)
    expect(wrapper!.get('[data-line-id="group-line-1"]').findAll('td').slice(5).map(cell => cell.text())).toEqual(['100 个', '150 个', '12.3 个', '8.5 个', '99.9999 个', '100%'])
    expect(wrapper!.get('[data-line-id="group-line-2"]').findAll('td')[8]!.text()).toBe('待核对 个')
    expect(wrapper!.get('.group-summary').text()).toContain('采购中')
    expect(wrapper!.find('[data-line-id="group-line-1"] td:last-child small').exists()).toBe(false)
  })
  it.each([undefined, null])('正在采购字段缺失或null(%s)显示待核对而非零', async missing => {
    const group = groupFixture()
    for (const line of group.progress.lines) Object.assign(line, { in_progress_quantity: missing, in_progress_bar_count: missing })
    Object.assign(group.progress.lines[1]!, { source_unit_text: '米' })
    Object.assign(group.progress.lines[1]!.source_snapshot, { section_type_snapshot: 'PROFILE', raw_bar_length_m: '6' })
    vi.mocked(groupsApi.fetchVersionedPurchaseGroup).mockResolvedValue({ data: group, etag: 'parent-v1' })
    await mountPage(PurchaseGroupDetailView)
    expect(wrapper!.get('[data-line-id="group-line-1"]').findAll('td')[7]!.text()).toBe('待核对 个')
    expect(wrapper!.get('[data-line-id="group-line-2"]').findAll('td')[7]!.text()).toBe('待核对 米')
  })
  it('正在采购零值保留零，采购米数未知不拿根数顶替', async () => {
    const group = groupFixture()
    group.progress.lines[0]!.in_progress_quantity = '0.0000'
    const pipe = group.progress.lines[1]!
    Object.assign(pipe, { source_unit_text: '米', in_progress_quantity: '0.0000', in_progress_bar_count: '0' })
    pipe.source_snapshot.section_type_snapshot = 'PROFILE'
    vi.mocked(groupsApi.fetchVersionedPurchaseGroup).mockResolvedValue({ data: group, etag: 'parent-v1' })
    const vm = await mountPage(PurchaseGroupDetailView)
    expect(wrapper!.get('[data-line-id="group-line-1"]').findAll('td')[7]!.text()).toBe('0 个')
    expect(wrapper!.get('[data-line-id="group-line-2"]').findAll('td')[7]!.text()).toBe('0 米')
    Object.assign(vm.group.progress.lines[1], { in_progress_quantity: null, in_progress_bar_count: '9' }); await flushPromises()
    expect(wrapper!.get('[data-line-id="group-line-2"]').findAll('td')[7]!.text()).toBe('待核对 米')
  })
  it('材料空表覆盖全部十一列', async () => {
    const group = groupFixture(); group.progress.lines = []; group.progress.line_count = 0
    vi.mocked(groupsApi.fetchVersionedPurchaseGroup).mockResolvedValue({ data: group, etag: 'parent-v1' })
    await mountPage(PurchaseGroupDetailView)
    expect(wrapper!.get('.progress-table .empty').attributes('colspan')).toBe('11')
  })
  it('总单详情首卡产品字段与列表同格式，保留其他信息但不显示BOM编号', async () => {
    const group = groupFixture(); group.progress.lines[0]!.source_snapshot.product_name_snapshot = '错误的第一款产品'
    vi.mocked(groupsApi.fetchVersionedPurchaseGroup).mockResolvedValue({ data: group, etag: 'v1' })
    await mountPage(PurchaseGroupDetailView)
    const summary = wrapper!.get('.group-summary')
    expect(wrapper!.get('header strong.production-task-number').text()).toBe('SC-1')
    expect(summary.findAll('dt').map(item => item.text())).toEqual(['采购需求单号', '销售订单 / 客户', '产品', '规格', '颜色', '材质', '订单量', '订单交期', '采购批次', '材料达标'])
    expect(summary.findAll('dd').map(item => item.text())).toEqual(['CGZD-1', 'XS-1 · 测试客户', '订单产品', '180×80', '色卡A / 深蓝 / B12', '铝合金', '240.0000 套', '2026-11-20', '0 批', '0/2 项 · 采购中'])
    expect(summary.text()).not.toContain('BOM'); expect(summary.text()).not.toContain('错误的第一款产品')
  })
  it.each([null, undefined])('总单详情缺失产品%s时不回退首材料行', async product => {
    const group = groupFixture(); group.product = product; group.order_delivery_date = null
    vi.mocked(groupsApi.fetchVersionedPurchaseGroup).mockResolvedValue({ data: group, etag: 'v1' })
    await mountPage(PurchaseGroupDetailView)
    expect(wrapper!.findAll('.group-summary dd').slice(2, 8).map(item => item.text())).toEqual(['来源待核对', '—', '—', '—', '—', '—'])
  })
  it('总单详情历史产品空属性占位，缺数量不单独显示单位', async () => {
    const group = groupFixture()
    Object.assign(group.product!, { product_name: '历史产品', specification: '', material: '', color_card: '', color_name: '', color_code: '', order_quantity: null, order_unit: '套' })
    group.order_delivery_date = null
    vi.mocked(groupsApi.fetchVersionedPurchaseGroup).mockResolvedValue({ data: group, etag: 'v1' })
    await mountPage(PurchaseGroupDetailView)
    expect(wrapper!.findAll('.group-summary dd').slice(2, 8).map(item => item.text())).toEqual(['历史产品', '—', '—', '—', '—', '—'])
  })
  it('总单详情订单量保留大数字十进制原文', async () => {
    const group = groupFixture(); group.product!.order_quantity = '9007199254740993.1234'
    vi.mocked(groupsApi.fetchVersionedPurchaseGroup).mockResolvedValue({ data: group, etag: 'v1' })
    await mountPage(PurchaseGroupDetailView)
    expect(wrapper!.findAll('.group-summary dd')[6]!.text()).toBe('9007199254740993.1234 套')
  })
  it('总单列表的选择菜单仍可进入原总单详情', async () => {
    wrapper = mount(PurchaseGroupList, { attachTo: document.body, props: { canAdd: false }, global: { plugins: [ElementPlus] } })
    await flushPromises()
    const button = wrapper.get('.group-table tbody tr:first-child td:last-child button')
    expect(button.text()).toBe('选择')
    await button.trigger('click')
    const body = new DOMWrapper(document.body)
    await vi.waitFor(() => expect(body.find('[data-testid="group-view"]').exists()).toBe(true))
    await body.get('[data-testid="group-view"]').trigger('click')
    expect(state.push).toHaveBeenLastCalledWith({ name: 'purchase-group-detail', params: { id: 'group-1' } })
  })
  it.each(['COMPLETED', 'UNKNOWN'] as const)('%s使用真实状态控制新增入口', async status => {
    const group = groupFixture(); group.progress.status = status
    vi.mocked(groupsApi.fetchVersionedPurchaseGroup).mockResolvedValue({ data: group, etag: 'v1' })
    await mountPage(PurchaseGroupDetailView)
    const add = wrapper!.findAllComponents({ name: 'ElButton' }).find(item => item.attributes('data-testid') === 'purchase-group-add-batch')!
    expect(add.props('disabled')).toBe(status === 'UNKNOWN')
  })
  it('总单列表只发送任务和分页，加载失败不保留旧结果', async () => {
    const vm = await mountPage(PurchaseGroupList)
    vm.taskId = 'task-2'; vm.search(); await flushPromises()
    expect(groupsApi.fetchPurchaseGroups).toHaveBeenLastCalledWith({ production_task_id: 'task-2', page: 1, page_size: 50 })
    vi.mocked(groupsApi.fetchPurchaseGroups).mockRejectedValueOnce(new Error('网络异常'))
    await vm.load(); expect(vm.rows).toEqual([]); expect(vm.errorMessage).toContain('加载失败')
  })
  it('总单列表按13列展示精确订单产品，不从首条材料行取产品或恢复第二行小字', async () => {
    const group = groupFixture()
    Object.assign(group.progress.lines[0]!.source_snapshot, { product_name_snapshot: '错误的第一款产品', product_specification_snapshot: '材料规格', material_snapshot: '材料材质', material_attributes_snapshot: { color: '材料颜色' } })
    vi.mocked(groupsApi.fetchPurchaseGroups).mockResolvedValue({ data: [group], meta: { total: 1 } } as never)
    await mountPage(PurchaseGroupList)
    expect(wrapper!.findAll('.group-table th').map(cell => cell.text())).toEqual(['生产任务单号', '采购需求单号', '产品', '规格', '颜色', '材质', '订单量', '订单交期', '总采购进度', '材料进度', '批次', '状态', '操作'])
    const cells = wrapper!.findAll('.group-table tbody tr:first-child td')
    expect(cells).toHaveLength(13)
    expect(cells.slice(0, 12).map(cell => cell.text())).toEqual(['SC-1', 'CGZD-1', '订单产品', '180×80', '色卡A / 深蓝 / B12', '铝合金', '240.0000 套', '2026-11-20', '99.9%', '0 / 2 项达标', '0', '采购中'])
    expect(cells[11]!.get('.erp-list-tag').classes()).toContain('erp-list-tag--brand')
    expect(cells[0]!.get('strong').text()).toBe('SC-1')
    expect(cells[1]!.find('strong').exists()).toBe(false)
    expect(wrapper!.find('.group-table small').exists()).toBe(false)
    for (const hidden of ['XS-1', '测试客户', 'BOM-1', '错误的第一款产品', '材料规格', '材料材质', '材料颜色']) expect(wrapper!.get('.group-table').text()).not.toContain(hidden)
  })
  it('包材采购列表沿用采购需求的状态标签', async () => {
    wrapper = mount(PurchaseGroupList, { props: { canAdd: false, packaging: true }, global: { plugins: [ElementPlus] } })
    await flushPromises()
    const tag = wrapper.get('.group-table tbody .erp-list-tag')
    expect(tag.text()).toBe('采购中')
    expect(tag.classes()).toContain('erp-list-tag--brand')
  })
  it('多款产品时只展示第一款和其余款数，悬停可看每款产品及订单量', async () => {
    const group = groupFixture()
    group.products = [group.product!, { ...group.product!, product_line_id: 'product-2', product_name: '沙滩椅',
      specification: '60×70', color_card: '', color_name: '', color_code: '', material: '钢管', order_quantity: '120' }]
    vi.mocked(groupsApi.fetchPurchaseGroups).mockResolvedValue({ data: [group], meta: { total: 1 } } as never)
    wrapper = mount(PurchaseGroupList, { props: { canAdd: false }, attachTo: document.body, global: { plugins: [ElementPlus] } })
    await flushPromises()
    const cells = wrapper!.findAll('.group-table tbody tr:first-child td')
    expect(cells[2]!.get('.product-list-summary__label').text()).toBe('订单产品')
    expect(cells[2]!.get('.product-list-summary__count').text()).toBe('+1')
    expect(cells.slice(3, 7).map(cell => cell.text())).toEqual(['180×80', '色卡A / 深蓝 / B12', '铝合金', '240.0000 套'])
    await cells[2]!.get('.product-list-summary').trigger('mouseenter')
    await vi.waitFor(() => expect(document.querySelector('.purchase-group-product-tooltip')?.textContent).toContain('订单产品'))
    const table = document.querySelector('.purchase-group-product-tooltip table')!
    expect(Array.from(table.querySelectorAll('th'), th => th.textContent)).toEqual(['产品', '规格', '颜色', '材质', '订单量'])
    expect(Array.from(table.querySelectorAll('tbody tr'), row => Array.from(row.querySelectorAll('td'), cell => cell.textContent))).toEqual([
      ['订单产品', '180×80', '色卡A / 深蓝 / B12', '铝合金', '240.0000 套'], ['沙滩椅', '60×70', '—', '钢管', '120 套'],
    ])
  })
  it.each([null, undefined])('总单产品来源缺失%s时占位，不使用材料行猜产品字段', async product => {
    const group = groupFixture(); group.product = product; group.order_delivery_date = null; group.progress.status = 'UNKNOWN'
    vi.mocked(groupsApi.fetchPurchaseGroups).mockResolvedValue({ data: [group], meta: { total: 1 } } as never)
    await mountPage(PurchaseGroupList)
    const cells = wrapper!.findAll('.group-table tbody tr:first-child td')
    expect(cells.slice(2, 8).map(cell => cell.text())).toEqual(['来源待核对', '—', '—', '—', '—', '—'])
    expect(cells[11]!.text()).toBe('来源待核对')
  })
  it('总单保留后端给出的历史产品名称，空属性和缺失数量占位且不单独显示单位', async () => {
    const group = groupFixture()
    Object.assign(group.product!, { product_name: '历史冻结产品', specification: '', material: '', color_card: '', color_name: '', color_code: '', order_quantity: null, order_unit: '套' })
    group.order_delivery_date = null
    vi.mocked(groupsApi.fetchPurchaseGroups).mockResolvedValue({ data: [group], meta: { total: 1 } } as never)
    await mountPage(PurchaseGroupList)
    const cells = wrapper!.findAll('.group-table tbody tr:first-child td')
    expect(cells.slice(2, 8).map(cell => cell.text())).toEqual(['历史冻结产品', '—', '—', '—', '—', '—'])
  })
  it('总单列表空态横跨13列', async () => {
    vi.mocked(groupsApi.fetchPurchaseGroups).mockResolvedValue({ data: [], meta: { total: 0 } } as never)
    await mountPage(PurchaseGroupList)
    expect(wrapper!.get('.group-table .empty').attributes('colspan')).toBe('13')
    expect(wrapper!.get('.group-table .empty').text()).toBe('暂无采购需求')
  })
  it.each([
    { label: '未入库', percentages: ['0', '0'], expected: 0 },
    { label: '部分入库等权平均', percentages: ['20', '80'], expected: 50 },
    { label: '超采先封顶不能抵消未入库材料', percentages: ['150', '0'], expected: 50 },
    { label: '全部实际达标', percentages: ['100', '180'], expected: 100 },
    { label: '当前11项材料', percentages: ['80', '80', '80', '80', '45.4545', '50', '50', '50', '100', '100', '100'], expected: 74.1 },
  ])('总采购进度：$label', async ({ percentages, expected }) => {
    const group = groupFixture()
    group.progress.lines = percentages.map((percent, index) => ({ ...group.progress.lines[0]!, id: `progress-${index}`, progress_percent: percent, is_satisfied: Number(percent) >= 100 }))
    group.progress.line_count = percentages.length
    group.progress.satisfied_line_count = group.progress.lines.filter(line => line.is_satisfied).length
    group.progress.status = group.progress.satisfied_line_count === percentages.length ? 'COMPLETED' : 'PURCHASING'
    vi.mocked(groupsApi.fetchPurchaseGroups).mockResolvedValue({ data: [group], meta: { total: 1 } } as never)
    await mountPage(PurchaseGroupList)
    expect(wrapper!.get('[data-testid="purchase-group-total-progress"]').text()).toBe(`${expected}%`)
    const progress = wrapper!.getComponent({ name: 'ElProgress' })
    expect(progress.props('percentage')).toBe(expected)
    expect(progress.props('status')).toBe(expected === 100 ? 'success' : '')
    expect(wrapper!.findAll('.group-table tbody tr:first-child td')[9]!.text()).toBe(`${group.progress.satisfied_line_count} / ${percentages.length} 项达标`)
  })
  it('总采购进度不把已四舍五入到100的未达标材料显示为完成', async () => {
    vi.mocked(groupsApi.fetchPurchaseGroups).mockResolvedValue({ data: [groupFixture()], meta: { total: 1 } } as never)
    await mountPage(PurchaseGroupList)
    expect(wrapper!.get('[data-testid="purchase-group-total-progress"]').text()).toBe('99.9%')
    expect(wrapper!.getComponent({ name: 'ElProgress' }).props('status')).toBe('')
    expect(wrapper!.findAll('.group-table tbody tr:first-child td')[11]!.text()).toBe('采购中')
  })
  it.each(['UNKNOWN', 'null', 'empty', 'missing-line', 'invalid-number', 'inconsistent-count'])('总采购进度来源异常%s时显示待核对，不绘制假零进度', async issue => {
    const group = groupFixture()
    if (issue === 'UNKNOWN') group.progress.status = 'UNKNOWN'
    if (issue === 'null') group.progress.lines[0]!.progress_percent = null
    if (issue === 'empty') { group.progress.lines = []; group.progress.line_count = 0 }
    if (issue === 'missing-line') group.progress.line_count = 3
    if (issue === 'invalid-number') group.progress.lines[0]!.progress_percent = 'NaN'
    if (issue === 'inconsistent-count') group.progress.satisfied_line_count = 2
    vi.mocked(groupsApi.fetchPurchaseGroups).mockResolvedValue({ data: [group], meta: { total: 1 } } as never)
    await mountPage(PurchaseGroupList)
    expect(wrapper!.get('[data-testid="purchase-group-total-progress"]').text()).toBe('待核对')
    expect(wrapper!.findComponent({ name: 'ElProgress' }).exists()).toBe(false)
  })
  it('只读总单筛选包含未在当前页的空父任务，不调用创建或子单选项', async () => {
    state.permissions = ['procurement.view_purchaseorder']
    const emptyTask = { id: 'empty-task', task_number: 'EMPTY', order_number: 'SAVED' }
    vi.mocked(groupsApi.fetchPurchaseGroupFilterOptions).mockResolvedValue({ production_tasks: [emptyTask] })
    const vm = await mountPage(PurchaseGroupList)
    expect(vm.tasks).toEqual([emptyTask])
    expect(ordersApi.fetchPurchaseOrderFilterOptions).not.toHaveBeenCalled()
    expect(ordersApi.fetchPurchaseOrderOptions).not.toHaveBeenCalled()
    vm.taskId = emptyTask.id; vm.search(); await flushPromises()
    expect(groupsApi.fetchPurchaseGroups).toHaveBeenLastCalledWith({ production_task_id: emptyTask.id, page: 1, page_size: 50 })
    vi.mocked(groupsApi.fetchPurchaseGroupFilterOptions).mockRejectedValueOnce(new Error('options failed'))
    await vm.loadOptions(); expect(vm.optionsError).not.toBe('')
    await vm.loadOptions(); expect(vm.optionsError).toBe(''); expect(vm.tasks).toEqual([emptyTask])
  })
  it.each([
    ['100.0000', '40.0000', '60'], ['100', '0', '100'], ['100', '100', '0'], ['100', '150', '0'],
    ['0', '0', '0'], ['0.3000', '0.2000', '0.1'], ['9007199254740993.0001', '9007199254740993', '0.0001'],
  ])('批次剩余按已采购精确扣减 %s - %s，不用入库量', async (required, purchased, expected) => {
    const group = groupFixture()
    Object.assign(group.progress.lines[0]!, { required_quantity: required, purchased_quantity: purchased, accepted_quantity: '0' })
    vi.mocked(groupsApi.fetchVersionedPurchaseGroup).mockResolvedValue({ data: group, etag: 'parent-v1' })
    const vm = await mountPage(PurchaseOrderFormView)
    expect(vm.batchRemainingQuantities.get('group-line-1')).toEqual({ primary: expected, detail: '个' })
    expect(vm.lines[0].required_quantity).toBe(required)
    expect(vm.lines[0].actual_purchase_quantity).toBe(expected)
  })
  it('批次缺失或非法数量待核对，不能强转为零', async () => {
    const vm = await mountPage(PurchaseOrderFormView)
    const line = vm.group.progress.lines[0]
    for (const value of [null, undefined, '', ' ', '-1', 'abc', '1e2', 20]) {
      Object.assign(line, { required_quantity: '100', purchased_quantity: value })
      expect(vm.batchRemainingQuantities.get(line.id).primary).toBe('待核对')
      Object.assign(line, { required_quantity: value, purchased_quantity: '20' })
      expect(vm.batchRemainingQuantities.get(line.id).primary).toBe('待核对')
    }
  })
  it('首次剩余数量缺失不带入假默认值，用户清空后仍不计入本批', async () => {
    const group = groupFixture()
    group.progress.lines[0]!.purchased_quantity = null
    group.progress.lines[1]!.purchased_quantity = '40'
    vi.mocked(groupsApi.fetchVersionedPurchaseGroup).mockResolvedValue({ data: group, etag: 'parent-v1' })
    const vm = await mountPage(PurchaseOrderFormView)
    expect(vm.lines[0].actual_purchase_quantity).toBe('')
    expect(vm.lines[1].actual_purchase_quantity).toBe('60')
    expect(vm.selectedLines).toHaveLength(1)
    vm.lines[1].actual_purchase_quantity = ''
    expect(vm.effectivePurchaseQuantity(vm.lines[1])).toBe('')
    expect(vm.selectedLines).toEqual([])
  })
  it('批次管材剩余只显示采购米数，根数缺失不影响已知米数', async () => {
    const group = groupFixture(); const line = group.progress.lines[0]!
    Object.assign(line, { required_quantity: '100', purchased_quantity: '18', purchased_bar_count: '3', accepted_quantity: '0', source_unit_text: '米' })
    Object.assign(line.source_snapshot, { section_type_snapshot: 'PROFILE', raw_bar_length_m: null, suggested_bar_count: 17, suggested_purchase_meters: '102' })
    vi.mocked(groupsApi.fetchVersionedPurchaseGroup).mockResolvedValue({ data: group, etag: 'parent-v1' })
    wrapper = mount(PurchaseOrderFormView, { global: { plugins: [ElementPlus], stubs: { ElDatePicker: true } } })
    await flushPromises()
    const vm = wrapper.vm as any
    expect(wrapper.get('.quantity-cell').text()).toBe('84 米')
    expect(vm.lines[0].actual_bar_count).toBe('')
    Object.assign(vm.group.progress.lines[0], { purchased_bar_count: '20', purchased_quantity: '90' })
    await flushPromises()
    expect(wrapper.get('.quantity-cell').text()).toBe('12 米')
    for (const value of [null, undefined, '', '-1', '3.5', 'abc']) {
      vm.group.progress.lines[0].purchased_bar_count = value
      expect(vm.batchRemainingQuantities.get(line.id)).toEqual({ primary: '12 米', detail: '' })
    }
    Object.assign(vm.group.progress.lines[0], { purchased_bar_count: '3', purchased_quantity: null })
    expect(vm.batchRemainingQuantities.get(line.id)).toEqual({ primary: '米数待核对', detail: '' })
    for (const value of [null, undefined, 1.5, Number.MAX_SAFE_INTEGER + 1]) {
      vm.group.progress.lines[0].source_snapshot.suggested_bar_count = value
      expect(vm.batchRemainingQuantities.get(line.id).primary).toBe('米数待核对')
    }
  })
  it('刷新缺少原材料行时剩余显示待核对，不回退旧建议或清理手填', async () => {
    wrapper = mount(PurchaseOrderFormView, { global: { plugins: [ElementPlus], stubs: { ElDatePicker: true } } })
    await flushPromises()
    const vm = wrapper.vm as any
    vm.lines[0].actual_purchase_quantity = '12'
    const refreshed = groupFixture(); refreshed.progress.lines = []; refreshed.progress.line_count = 0; refreshed.progress.status = 'UNKNOWN'
    vi.mocked(groupsApi.fetchVersionedPurchaseGroup).mockResolvedValue({ data: refreshed, etag: 'parent-v2' })
    await vm.loadGroup(true); await flushPromises()
    expect(wrapper.get('.quantity-cell').text()).toBe('待核对')
    expect(vm.lines).toHaveLength(2); expect(vm.lines[0].actual_purchase_quantity).toBe('12')
  })
  it('非批次生产采购仍显示建议采购量及原始数量', async () => {
    state.route.name = 'purchase-order-create-details'
    wrapper = mount(PurchaseOrderFormView, { global: { plugins: [ElementPlus], stubs: { ElDatePicker: true } } })
    await flushPromises()
    const vm = wrapper.vm as any
    vm.applySource({ can_create: true, selected_bom_id: 'bom-1', bom_options: [], blockers: [], preview_lines: [],
      lines: [{ bom_line_id: 'line-1', section_type: 'ACCESSORY', category: '辅料', part_name: '辅料', material: '辅料', raw_material: '辅料',
        required_quantity: '100.0000', source_quantity_text: '100', source_unit_text: '个', quantity_parse_status: 'READY' }],
    } as unknown as PurchaseOrderSource)
    await flushPromises()
    const headers = wrapper.findAll('.el-table__header th').map(cell => cell.text())
    expect(headers).toContain('建议采购量'); expect(headers).not.toContain('剩余采购量')
    expect(wrapper.get('.quantity-cell').text()).toBe('100个')
    expect(vm.effectivePurchaseQuantity(vm.lines[0])).toBe('100')
  })
  it('剩余为零仍显示整行，超量补料自动计入且不读取最新BOM', async () => {
    wrapper = mount(PurchaseOrderFormView, { global: { plugins: [ElementPlus], stubs: { ElDatePicker: true } } })
    await flushPromises()
    const vm = wrapper.vm as any
    expect(vm.lines.every((line: any) => line.actual_purchase_quantity === '0' && line.actual_bar_count === '')).toBe(true)
    expect(vm.selectedLines).toEqual([])
    const headers = wrapper.findAll('.el-table__header th').map(cell => cell.text())
    expect(headers).toContain('实际采购数量'); expect(headers).toContain('剩余采购量'); expect(headers).not.toContain('建议采购量'); expect(headers).not.toContain('选择')
    expect(wrapper.findAll('.quantity-cell').map(cell => cell.text())).toEqual(['0个', '0个'])
    expect(vm.lines[0].required_quantity).toBe('100.0000')
    expect(wrapper.get('[data-testid="purchase-line-quantity"] input').attributes('disabled')).toBeUndefined()
    expect(wrapper.find('input[type="checkbox"]').exists()).toBe(false)
    vm.lines[0].actual_purchase_quantity = '150.1234'
    expect(wrapper.text()).not.toMatch(/本批采购\s*\d+\s*\/\s*\d+\s*项材料/)
    const batchType = wrapper.get('.detail-header-actions .bulk-field--batch-type').getComponent({ name: 'ElSelect' })
    expect(batchType.props('modelValue')).toBe('NORMAL')
    expect(batchType.findAllComponents({ name: 'ElOption' }).map(option => option.props('label'))).toEqual(['正常采购', '补料'])
    batchType.vm.$emit('update:modelValue', 'SUPPLEMENT')
    await vm.createOrder('list')
    expect(groupsApi.createPurchaseBatch).toHaveBeenCalledWith('group-1', expect.objectContaining({ batch_type: 'SUPPLEMENT', lines: [expect.objectContaining({ purchase_group_line_id: 'group-line-1', actual_purchase_quantity: '150.1234' })] }), 'parent-v1')
    expect(ordersApi.fetchPurchaseOrderSource).not.toHaveBeenCalled()
    expect(ordersApi.createPurchaseOrder).not.toHaveBeenCalled()
    expect(state.push).toHaveBeenCalledWith({ name: 'purchase-group-detail', params: { id: 'group-1' } })
  })
  it('根数使用冻结每根长度显示和计价，payload只发送根数', async () => {
    const group = groupFixture(); Object.assign(group.progress.lines[0]!, { purchased_quantity: '18', purchased_bar_count: '3' }); Object.assign(group.progress.lines[0]!.source_snapshot, { section_type_snapshot: 'PROFILE', raw_bar_length_m: '6.00', suggested_bar_count: 17, suggested_purchase_meters: '102.0000' })
    vi.mocked(groupsApi.fetchVersionedPurchaseGroup).mockResolvedValue({ data: group, etag: 'parent-v1' })
    const vm = await mountPage(PurchaseOrderFormView)
    expect(vm.lines[0].actual_bar_count).toBe('14')
    expect(vm.effectivePurchaseQuantity(vm.lines[0])).toBe('84.00')
    vm.lines[0].actual_bar_count = '30'
    expect(vm.isPipePurchaseLine(vm.lines[0])).toBe(false)
    expect(wrapper!.find('[aria-label="采购每根长度（米）"]').exists()).toBe(false)
    expect(vm.effectivePurchaseQuantity(vm.lines[0])).toBe('180.00')
    await vm.createOrder('list')
    const input = vi.mocked(groupsApi.createPurchaseBatch).mock.calls[0]![1].lines[0]!
    expect(input.actual_bar_count).toBe('30'); expect(input).not.toHaveProperty('raw_bar_length_m'); expect(input).not.toHaveProperty('actual_purchase_quantity')
  })
  it('失败后内容改变使用新UUID，409保留输入且不自动重试', async () => {
    const vm = await mountPage(PurchaseOrderFormView)
    vm.lines[0].actual_purchase_quantity = '150'
    vi.mocked(groupsApi.createPurchaseBatch).mockRejectedValueOnce(new Error('timeout'))
    await vm.createOrder('list')
    const firstId = vi.mocked(groupsApi.createPurchaseBatch).mock.calls[0]![1].request_id
    expect(vm.batchConflict).toContain('提交结果尚未确认')
    vm.lines[0].actual_purchase_quantity = '160'
    vi.mocked(groupsApi.createPurchaseBatch).mockRejectedValueOnce({ response: { status: 409, data: { error: { message: '请求冲突' } } } })
    await vm.createOrder('list')
    expect(vi.mocked(groupsApi.createPurchaseBatch).mock.calls[1]![1].request_id).not.toBe(firstId)
    expect(vm.lines[0].actual_purchase_quantity).toBe('160'); expect(vm.batchConflict).toBe('请求冲突')
    expect(groupsApi.createPurchaseBatch).toHaveBeenCalledTimes(2)
  })
  it('提交中冻结批次控件并拒绝重复提交', async () => {
    const vm = await mountPage(PurchaseOrderFormView)
    vm.lines[0].actual_purchase_quantity = '100'
    let resolve: (value: any) => void = () => undefined
    vi.mocked(groupsApi.createPurchaseBatch).mockReturnValue(new Promise(done => { resolve = done }))
    const pending = vm.createOrder('list'); await flushPromises()
    expect(vm.saving).toBe(true); expect(vm.canWriteLines).toBe(false)
    await vm.createOrder('list'); expect(groupsApi.createPurchaseBatch).toHaveBeenCalledTimes(1)
    resolve({ data: purchase(), etag: 'child-v1' }); await pending
  })
  it('空白/零数量不提交；412后输入和UUID保留，刷新同步剩余再重试', async () => {
    const group = groupFixture(); group.progress.lines[0]!.purchased_quantity = '40'
    vi.mocked(groupsApi.fetchVersionedPurchaseGroup).mockResolvedValue({ data: group, etag: 'parent-v1' })
    const vm = await mountPage(PurchaseOrderFormView)
    expect(vm.batchRemainingQuantities.get('group-line-1').primary).toBe('60')
    expect(vm.lines[0].actual_purchase_quantity).toBe('60')
    vm.lines[0].actual_purchase_quantity = ''
    await vm.createOrder('list'); expect(groupsApi.createPurchaseBatch).not.toHaveBeenCalled()
    vm.lines[0].actual_purchase_quantity = '0'
    await vm.createOrder('list'); expect(groupsApi.createPurchaseBatch).not.toHaveBeenCalled()
    Object.assign(vm.lines[0], { actual_purchase_quantity: '150', supplier_id: 'supplier-1', delivery_date: '2026-11-20', unit_price: '2' })
    vm.batchType = 'SUPPLEMENT'
    vi.mocked(groupsApi.createPurchaseBatch).mockRejectedValueOnce({ response: { status: 412 } })
    await vm.createOrder('list')
    const firstId = vi.mocked(groupsApi.createPurchaseBatch).mock.calls[0]![1].request_id
    expect(vm.batchConflict).toContain('输入已保留')
    const refreshed = groupFixture(); refreshed.progress.lines[0]!.purchased_quantity = '80'
    vi.mocked(groupsApi.fetchVersionedPurchaseGroup).mockResolvedValue({ data: refreshed, etag: 'parent-v2' })
    await vm.loadGroup(true)
    expect(vm.lines[0]).toMatchObject({ required_quantity: '100.0000', actual_purchase_quantity: '150', supplier_id: 'supplier-1', delivery_date: '2026-11-20', unit_price: '2' })
    expect(vm.batchRemainingQuantities.get('group-line-1').primary).toBe('20')
    expect(vm.batchType).toBe('SUPPLEMENT'); expect(vm.selectedLines).toHaveLength(1)
    await vm.createOrder('list')
    expect(vi.mocked(groupsApi.createPurchaseBatch).mock.calls[1]![1].request_id).toBe(firstId)
    expect(vi.mocked(groupsApi.createPurchaseBatch).mock.calls[1]![2]).toBe('parent-v2')
    expect(vi.mocked(groupsApi.createPurchaseBatch).mock.calls[1]![1]).toMatchObject({ batch_type: 'SUPPLEMENT', lines: [expect.objectContaining({ actual_purchase_quantity: '150', supplier_id: 'supplier-1', delivery_date: '2026-11-20' })] })
  })
  it('同时按正需求与本次正数量计入，金额和计数只用本批行', async () => {
    const vm = await mountPage(PurchaseOrderFormView)
    expect(vm.effectivePurchaseQuantity(vm.lines[0])).toBe('0')
    Object.assign(vm.lines[0], { actual_purchase_quantity: '12.5', unit_price: '2', supplier_id: 'supplier-1' })
    Object.assign(vm.lines[1], { required_quantity: '0', actual_purchase_quantity: '20', unit_price: '100', supplier_id: 'other' })
    expect(vm.selectedLines).toHaveLength(1); expect(vm.totalAmount).toBe('25.00'); expect(vm.selectedSupplierCount).toBe(1)
    await vm.createOrder('list')
    expect(vi.mocked(groupsApi.createPurchaseBatch).mock.calls[0]![1].lines).toHaveLength(1)
    for (const requirement of ['0', '-1', null]) {
      vm.lines[0].required_quantity = requirement
      expect(vm.selectedLines).toEqual([])
    }
  })
  it('从单价后缀关联部件，默认订单套数可修改，再次编辑保留手填值并只计一次价格', async () => {
    wrapper = mount(PurchaseOrderFormView, { attachTo: document.body, global: { plugins: [ElementPlus], stubs: { ElDatePicker: true } } })
    await flushPromises()
    const vm = wrapper.vm as any
    Object.assign(vm.lines[0], { part_name: '螺钉', actual_purchase_quantity: '3200' })
    Object.assign(vm.lines[1], { part_name: '左铁件', actual_purchase_quantity: '1600', source_unit_text: '片' })
    await wrapper.get('[aria-label="单价计价方式"]').trigger('click')
    const bySet = await vi.waitFor(() => new DOMWrapper(document.body).get('[data-testid="purchase-pricing-by-set"]'))
    await bySet.trigger('click')
    await flushPromises()
    const dialog = new DOMWrapper(document.querySelector('.set-form')!.closest('.el-dialog')!)
    expect(dialog.get<HTMLInputElement>('input[aria-label="采购套数"]').element.value).toBe('240')
    await dialog.get('input[aria-label="搜索本单部件"]').setValue('左铁件')
    await dialog.get('.materials input[type=checkbox]').setValue(true)
    await dialog.get('input[aria-label="采购套数"]').setValue('1600')
    await dialog.get('input[aria-label="每套单价"]').setValue('5')
    await dialog.get('.footer .el-button--primary').trigger('click')
    await flushPromises()
    expect(vm.totalAmount).toBe('8,000.00')
    expect(vm.lineAmount(vm.lines[1])).toBe('—')
    expect(wrapper.text()).toContain('已含套价')
    await wrapper.get('.set-price-link').trigger('click')
    await flushPromises()
    const reopened = new DOMWrapper(document.querySelector('.set-form')!)
    expect(reopened.get<HTMLInputElement>('input[aria-label="采购套数"]').element.value).toBe('1600')
    await vm.createOrder('list')
    const payload = vi.mocked(groupsApi.createPurchaseBatch).mock.calls[0]![1]
    const pricing = { anchor_id: vm.lines[0].purchase_group_line_id, quantity: 1600, unit_price: '5' }
    expect(payload.lines).toMatchObject([
      { actual_purchase_quantity: '3200', unit_price: null, set_pricing: pricing },
      { actual_purchase_quantity: '1600', unit_price: null, set_pricing: pricing },
    ])
  })
  it.each([['120', '360'], [null, ''], ['0.25', ''], ['99999999999999', '']])('合并采购按所选产品的订单数量合计，第二款数量 %s 时默认 %s', async (quantity, expected) => {
    const group = groupFixture()
    group.products = [group.product!, { ...group.product!, product_line_id: 'product-2', order_quantity: quantity }]
    vi.mocked(groupsApi.fetchVersionedPurchaseGroup).mockResolvedValue({ data: group, etag: 'parent-v1' })
    const vm = await mountPage(PurchaseOrderFormView)
    vm.editingSetId = 'group-line-1'
    await flushPromises()
    expect(wrapper!.getComponent({ name: 'PurchaseSetPricingDialog' }).props('defaultQuantity')).toBe(expected)
  })
  it('普通行明确填零价才跳过，空单价仍可保存为草稿', async () => {
    const vm = await mountPage(PurchaseOrderFormView)
    Object.assign(vm.lines[0], { actual_purchase_quantity: '3200', unit_price: '0.0000' })
    Object.assign(vm.lines[1], { actual_purchase_quantity: '1600', unit_price: '' })
    await vm.createOrder('list')
    const payload = vi.mocked(groupsApi.createPurchaseBatch).mock.calls[0]![1]
    expect(payload.lines).toEqual([expect.objectContaining({ purchase_group_line_id: vm.lines[1].purchase_group_line_id, unit_price: null })])
  })
  it('重读需求保留其他输入，原套餐发起行改外供后不自动用另一行套数计价', async () => {
    const vm = await mountPage(PurchaseOrderFormView)
    const pricing = { anchor_id: vm.lines[0].purchase_group_line_id, quantity: 17, unit_price: '5' }
    Object.assign(vm.lines[0], { actual_purchase_quantity: '34', set_pricing: pricing })
    Object.assign(vm.lines[1], { actual_purchase_quantity: '17', set_pricing: pricing, supplier_id: 'supplier-1' })
    const remaining = groupFixture()
    remaining.progress.external_supply_line_ids = [vm.lines[0].purchase_group_line_id]
    remaining.progress.lines.splice(0, 1)
    vi.mocked(groupsApi.fetchVersionedPurchaseGroup).mockResolvedValue({ data: remaining, etag: 'parent-v2' })
    await vm.loadGroup(true)
    expect(vm.lines).toHaveLength(1)
    expect(vm.lines[0]).toMatchObject({
      purchase_group_line_id: remaining.progress.lines[0]!.id, actual_purchase_quantity: '17', supplier_id: 'supplier-1', set_pricing: null, unit_price: '',
    })
  })
  it.each(['-1', 'abc', '1e3', '1.00001'])('其他行填写非法数量%s时不能静默跳过', async quantity => {
    const vm = await mountPage(PurchaseOrderFormView)
    vm.lines[0].actual_purchase_quantity = '10'; vm.lines[1].actual_purchase_quantity = quantity
    expect(vm.validateDraft()).toContain('第 2 行实际采购数量')
    await vm.createOrder('list'); expect(groupsApi.createPurchaseBatch).not.toHaveBeenCalled()
  })
  it('管材非整倍米数拒绝，零米不提交；已完成总单仍可超量补批', async () => {
    const group = groupFixture(); group.progress.status = 'COMPLETED'
    Object.assign(group.progress.lines[0]!.source_snapshot, { section_type_snapshot: 'PROFILE', raw_bar_length_m: '6.00', suggested_bar_count: 17 })
    vi.mocked(groupsApi.fetchVersionedPurchaseGroup).mockResolvedValue({ data: group, etag: 'parent-v1' })
    const vm = await mountPage(PurchaseOrderFormView)
    vm.setPipePurchaseMeters(vm.lines[0], '1.5'); expect(vm.validateDraft()).toContain('每根长度的整数倍')
    vm.setPipePurchaseMeters(vm.lines[0], '0'); expect(vm.selectedLines).toEqual([])
    vm.setPipePurchaseMeters(vm.lines[0], '180'); await vm.createOrder('list')
    expect(vi.mocked(groupsApi.createPurchaseBatch).mock.calls[0]![1].lines[0]!.actual_bar_count).toBe('30')
  })
  it('正数量缺单价可保存草稿，确认采购只计入有正数量和正单价的材料', async () => {
    const vm = await mountPage(PurchaseOrderFormView)
    vm.lines[1].actual_purchase_quantity = '10'
    expect(vm.selectedLines).toHaveLength(1); expect(vm.validateDraft()).toBe('')
    expect(vm.validateConfirmation()).toContain('本批暂无采购材料')
    await vm.createOrder('confirm'); expect(groupsApi.createPurchaseBatch).not.toHaveBeenCalled()
    await vm.createOrder('list'); expect(vi.mocked(groupsApi.createPurchaseBatch).mock.calls[0]![1].lines[0]).toMatchObject({
      purchase_group_line_id: 'group-line-2', actual_purchase_quantity: '10', supplier_id: null, delivery_date: null, unit_price: null,
    })
    Object.assign(vm.lines[0], { actual_purchase_quantity: '12', unit_price: '2' })
    expect(vm.validateConfirmation()).toContain('供应商、采购交期')
    Object.assign(vm.lines[0], { supplier_id: 'supplier-1', delivery_date: '2099-12-05' })
    await vm.createOrder('confirm')
    expect(vi.mocked(groupsApi.createPurchaseBatch).mock.calls[1]![1].lines).toEqual([
      expect.objectContaining({ purchase_group_line_id: 'group-line-1', actual_purchase_quantity: '12', unit_price: '2' }),
    ])
    expect(state.push).toHaveBeenLastCalledWith({ name: 'purchase-order-confirm', params: { id: 'batch-1' } })
  })

  it('按供应商保存待确认明细只更新这家供应商的行，其他已填内容保留', async () => {
    state.route.query.batch_session_id = '7302e9cf-b54a-4dbf-a947-5078253ef045'
    state.permissions.push('access_control.generate_purchasesheets', 'procurement.view_supplierpurchasesheet')
    const original = groupFixture()
    for (const line of original.progress.lines) Object.assign(line.source_snapshot, {
      section_type_snapshot: 'FABRIC', section_title_snapshot: '面料类', part_name_snapshot: '布料', material_snapshot: 'PU',
      material_attributes_snapshot: { fields: [
        { key: 'specification', label: '规格', value: '210D' },
        { key: 'fabric_color_name', label: '颜色', value: '深蓝' },
      ] },
    })
    original.batch_page = { current_batch_number: null, next_batch_number: 2, submitted_line_ids: [] }
    original.progress.lines.push({ ...original.progress.lines[0]!, id: 'other-line', line_number: 3 })
    original.progress.lines.push({ ...original.progress.lines[0]!, id: 'unpriced-line', line_number: 4 })
    const updated = { ...original, progress: { ...original.progress, lines: original.progress.lines.map((row, index) => ({
      ...row, remaining_purchase_quantity: ['0.0000', '40.0000', '100.0000', '100.0000'][index]!,
    })) } }
    vi.mocked(groupsApi.fetchVersionedPurchaseGroup).mockResolvedValue({ data: original, etag: 'parent-v1' })
    vi.mocked(groupsApi.submitPurchaseSupplierBatch).mockResolvedValue({
      data: { order_id: 'confirmed-batch', batch_number: 2, group: updated }, etag: 'parent-v2',
    })
    const supplierOptions = options()
    supplierOptions.suppliers.push({ id: 'supplier-2', supplier_number: 'S2', supplier_name: '其他供应商', supplier_categories: ['AUXILIARY'] })
    vi.mocked(ordersApi.fetchPurchaseOrderOptions).mockResolvedValue(supplierOptions as never)
    wrapper = mount(PurchaseOrderFormView, { global: { plugins: [ElementPlus], stubs: { ElDatePicker: true } } })
    await flushPromises()
    const vm = wrapper.vm as any
    expect(wrapper.get('.page-heading').text()).toContain('第 2 批')
    const filled = { supplier_id: 'supplier-1', unit_price: '2', delivery_date: '2026-12-05' }
    const lineById = (id: string) => vm.lines.find((line: { purchase_group_line_id: string }) => line.purchase_group_line_id === id)
    Object.assign(lineById('group-line-1'), filled, { actual_purchase_quantity: '100' })
    Object.assign(lineById('group-line-2'), filled, { actual_purchase_quantity: '60' })
    const otherInput = { supplier_id: 'supplier-2', actual_purchase_quantity: '150.125', unit_price: '3.5', delivery_date: '' }
    Object.assign(lineById('other-line'), otherInput)
    const unpricedInput = { supplier_id: 'supplier-1', actual_purchase_quantity: '10', unit_price: '', delivery_date: '' }
    Object.assign(lineById('unpriced-line'), unpricedInput)
    expect(vm.supplierBatchOptions).toEqual([
      { id: 'supplier-1', name: '供应商', count: 3 }, { id: 'supplier-2', name: '其他供应商', count: 1 },
    ])
    vm.openSupplierBatchReview('supplier-1')
    await flushPromises()
    const dialog = new DOMWrapper(document.body).get('[role="dialog"][aria-label="保存供应商采购"]')
    expect(dialog.findAll('th').map(cell => cell.text())).toEqual(['品名', '规格', '颜色', '采购数量', '单价', '采购交期'])
    expect(dialog.findAll('tbody tr')).toHaveLength(3)
    expect(dialog.get('tbody tr').findAll('td').slice(0, 3).map(cell => cell.text())).toEqual(['布料 + PU', '210D', '深蓝'])
    expect(dialog.get('tbody tr input').element).toHaveProperty('value', '2')
    await vm.confirmSupplierBatch()
    expect(groupsApi.submitPurchaseSupplierBatch).toHaveBeenCalledExactlyOnceWith('group-1', expect.objectContaining({
      batch_session_id: '7302e9cf-b54a-4dbf-a947-5078253ef045',
      save_as_draft: true,
      lines: [expect.objectContaining({ purchase_group_line_id: 'group-line-1', actual_purchase_quantity: '100' }),
        expect.objectContaining({ purchase_group_line_id: 'group-line-2', actual_purchase_quantity: '60' })],
    }), 'parent-v1')
    expect(vm.lines.map((row: any) => row.purchase_group_line_id)).toEqual(['group-line-2', 'other-line', 'unpriced-line'])
    expect(vm.lines[0]).toMatchObject({ ...filled, actual_purchase_quantity: '40', unit_price: '' })
    expect(vm.lines[1]).toMatchObject(otherInput)
    expect(vm.lines[2]).toMatchObject(unpricedInput)
    expect(vm.groupEtag).toBe('parent-v2')
    expect(state.push).not.toHaveBeenCalled()
    expect(wrapper!.text()).toContain('待统一确认')
    expect(groupsApi.confirmPurchaseBatchPage).not.toHaveBeenCalled()

    vi.mocked(groupsApi.fetchVersionedPurchaseGroup).mockResolvedValue({ data: updated, etag: 'parent-v2' })
    await vm.loadGroup(true)
    expect(vm.lines.map((row: any) => row.purchase_group_line_id)).toEqual(['group-line-2', 'other-line', 'unpriced-line'])
    expect(vm.lines[1]).toMatchObject(otherInput)
    expect(vm.lines[2]).toMatchObject(unpricedInput)
  })

  it('按下一步打开本批统一确认，保留分家保存，成功后才打开采购表', async () => {
    const session = '7302e9cf-b54a-4dbf-a947-5078253ef045'
    state.route.query.batch_session_id = session
    state.permissions.push('access_control.generate_purchasesheets', 'procurement.view_supplierpurchasesheet')
    const group = groupFixture()
    group.batch_page = {
      current_batch_number: 2, next_batch_number: 3, submitted_line_ids: ['group-line-1'],
      draft_orders: [
        { id: 'draft-a', order_number: 'CG-1', suppliers: ['甲厂'], line_count: 1, total_amount: '80.0000' },
        { id: 'draft-b', order_number: 'CG-2', suppliers: ['乙厂'], line_count: 2, total_amount: '100.0000' },
      ],
    }
    group.progress.lines[0]!.remaining_purchase_quantity = '40'
    group.progress.lines[1]!.remaining_purchase_quantity = '90'
    vi.mocked(groupsApi.fetchVersionedPurchaseGroup).mockResolvedValue({ data: group, etag: 'parent-v2' })
    vi.mocked(groupsApi.confirmPurchaseBatchPage).mockRejectedValueOnce(new Error('timeout'))
      .mockResolvedValue({ data: { ...group, batch_page: { ...group.batch_page, draft_orders: [] } }, etag: 'parent-v3' })
    wrapper = mount(PurchaseOrderFormView, { global: { plugins: [ElementPlus], stubs: { ElDatePicker: true } } })
    await flushPromises()
    const vm = wrapper.vm as any
    Object.assign(vm.lines[1], { supplier_id: 'supplier-1', delivery_date: '2099-12-05', unit_price: '3', actual_purchase_quantity: '20' })

    await wrapper.get('[data-testid="purchase-next"]').trigger('click')
    const dialog = new DOMWrapper(document.body).get('[role="dialog"][aria-label="统一确认采购"]')
    expect(dialog.text()).toContain('甲厂')
    expect(dialog.text()).toContain('乙厂')
    expect(dialog.text()).toContain('本页新增填写')
    expect(groupsApi.confirmPurchaseBatchPage).not.toHaveBeenCalled()
    await vm.confirmSavedSupplierOrders()
    expect(dialog.text()).toContain('确认结果尚未收到')
    expect(state.push).not.toHaveBeenCalled()
    expect(groupsApi.confirmPurchaseBatchPage).toHaveBeenCalledExactlyOnceWith('group-1', {
      batch_session_id: session,
      additional: expect.objectContaining({
        request_id: expect.any(String),
        lines: [expect.objectContaining({ purchase_group_line_id: 'group-line-2', unit_price: '3' })],
      }),
    }, 'parent-v2')
    await vm.confirmSavedSupplierOrders()
    expect(vi.mocked(groupsApi.confirmPurchaseBatchPage).mock.calls[1]).toEqual(vi.mocked(groupsApi.confirmPurchaseBatchPage).mock.calls[0])
    expect(state.push).toHaveBeenLastCalledWith({ name: 'supplier-purchase-sheets', query: { purchase_group_id: 'group-1' } })
  })

  it('刷新后显示先前分配的批次号和剩余材料，重新进入用下一批', async () => {
    state.route.query.batch_session_id = '7302e9cf-b54a-4dbf-a947-5078253ef045'
    const group = groupFixture()
    group.progress.lines[0]!.remaining_purchase_quantity = '0.0000'
    group.progress.lines[1]!.remaining_purchase_quantity = '40.0000'
    group.batch_page = { current_batch_number: 2, next_batch_number: 4, submitted_line_ids: ['group-line-1', 'group-line-2'] }
    vi.mocked(groupsApi.fetchVersionedPurchaseGroup).mockResolvedValue({ data: group, etag: 'parent-v3' })
    const vm = await mountPage(PurchaseOrderFormView)
    expect(groupsApi.fetchVersionedPurchaseGroup).toHaveBeenCalledWith('group-1', '7302e9cf-b54a-4dbf-a947-5078253ef045')
    expect(wrapper!.get('.page-heading').text()).toContain('第 2 批')
    expect(vm.lines.map((line: any) => [line.purchase_group_line_id, line.actual_purchase_quantity])).toEqual([['group-line-2', '40']])

    state.route.query.batch_session_id = 'b934975a-7f54-4306-bb76-7352194cf47d'
    vi.mocked(groupsApi.fetchVersionedPurchaseGroup).mockResolvedValue({
      data: { ...group, batch_page: { current_batch_number: null, next_batch_number: 4, submitted_line_ids: [] } },
      etag: 'parent-v3',
    })
    state.route.fullPath += '?batch_session_id=' + state.route.query.batch_session_id
    await flushPromises()
    expect(groupsApi.fetchVersionedPurchaseGroup).toHaveBeenLastCalledWith('group-1', state.route.query.batch_session_id)
    expect(wrapper!.get('.page-heading').text()).toContain('第 4 批')
  })

  it('单价和交期可在弹窗补填，取消不写入，结果未确认时沿用同一批次请求重试', async () => {
    state.permissions.push('access_control.generate_purchasesheets')
    const vm = await mountPage(PurchaseOrderFormView)
    Object.assign(vm.lines[0], { supplier_id: 'supplier-1', actual_purchase_quantity: '25', unit_price: '', delivery_date: '' })
    vm.openSupplierBatchReview('supplier-1')
    expect(vm.supplierBatchReview.lines).toHaveLength(1)
    await vm.confirmSupplierBatch()
    expect(vm.supplierBatchReview.error).toContain('本批暂无采购材料')
    vm.supplierBatchReview.lines[0].unit_price = '2'
    await vm.confirmSupplierBatch()
    expect(vm.supplierBatchReview.error).toContain('采购交期')
    expect(groupsApi.submitPurchaseSupplierBatch).not.toHaveBeenCalled()
    vm.supplierBatchReview = null
    expect(vm.lines[0]).toMatchObject({ actual_purchase_quantity: '25', unit_price: '', delivery_date: '' })
    vm.openSupplierBatchReview('supplier-1')
    Object.assign(vm.supplierBatchReview.lines[0], { unit_price: '2', delivery_date: '2026-12-05' })
    const updated = groupFixture()
    updated.progress.lines[0]!.remaining_purchase_quantity = '0.0000'
    vi.mocked(groupsApi.submitPurchaseSupplierBatch)
      .mockRejectedValueOnce(new Error('timeout'))
      .mockResolvedValue({ data: { order_id: 'confirmed-batch', batch_number: 2, group: updated }, etag: 'parent-v2' })
    await vm.confirmSupplierBatch()
    expect(vi.mocked(groupsApi.submitPurchaseSupplierBatch).mock.calls[0]?.[1].lines).toEqual([
      expect.objectContaining({ unit_price: '2', delivery_date: '2026-12-05' }),
    ])
    expect(vm.lines[0]).toMatchObject({ unit_price: '2', delivery_date: '2026-12-05' })
    expect(vm.lines).toHaveLength(2)
    expect(vm.canWriteLines).toBe(false)
    expect(vm.batchConflict).toContain('保存结果尚未确认')
    await vm.submitPendingSupplierBatch()
    expect(vi.mocked(groupsApi.submitPurchaseSupplierBatch).mock.calls[1]).toEqual(vi.mocked(groupsApi.submitPurchaseSupplierBatch).mock.calls[0])
    expect(vm.lines.map((row: any) => row.purchase_group_line_id)).toEqual(['group-line-2'])
    expect(vm.canWriteLines).toBe(true)
  })
  it.each([['TUBE', 'TUBE'], ['HARDWARE', 'HARDWARE'], ['PLASTIC', 'PLASTIC_PART'], ['PACKAGING', 'PACKAGING'], ['FABRIC', 'FABRIC'], ['AUXILIARY', 'AUXILIARY']])('冻结目录类别%s优先于名称关键词', async (category, expected) => {
    const group = groupFixture()
    Object.assign(group.progress.lines[0]!.source_snapshot, {
      material_selection_snapshot: { category_key: category }, material_snapshot: '塑料五金件', category_snapshot: '辅料类',
    })
    vi.mocked(groupsApi.fetchVersionedPurchaseGroup).mockResolvedValue({ data: group, etag: 'parent-v1' })
    const vm = await mountPage(PurchaseOrderFormView)
    expect(vm.lines[0].suggested_supplier_category).toBe(expected)
    expect(ordersApi.fetchPurchaseOrderSource).not.toHaveBeenCalled()
  })
  it('无目录类别的历史行按冻结文本兼容，未知目录类别不猜配', async () => {
    const vm = await mountPage(PurchaseOrderFormView)
    const snapshot = groupFixture().progress.lines[0]!.source_snapshot
    expect(vm.groupSupplierCategory(snapshot)).toBe('AUXILIARY')
    expect(vm.groupSupplierCategory({ ...snapshot, section_type_snapshot: 'PROFILE' })).toBe('TUBE')
    expect(vm.groupSupplierCategory({ ...snapshot, part_name_snapshot: '塑料袋' })).toBe('PACKAGING')
    for (const key of ['FUTURE_CATEGORY', '__proto__']) {
      expect(vm.groupSupplierCategory({ ...snapshot, material_selection_snapshot: { category_key: key } })).toBeNull()
    }
    vm.lines[0].suggested_supplier_category = null; vm.bulkSupplierCategory = '辅料'
    expect(vm.bulkSupplierOptions).toEqual([]); expect(vm.bulkSupplierEmptyText).toContain('尚未对应')
    vm.bulkSupplierCategory = '__all__'; expect(vm.bulkSupplierOptions).toHaveLength(1)
  })
  it('未填数量也可按分类统一供应商并同步交期，后填数量仅提交该行', async () => {
    const group = groupFixture()
    Object.assign(group.progress.lines[0]!.source_snapshot, { category_snapshot: '辅料类', material_snapshot: '塑料配件', material_selection_snapshot: { category_key: 'AUXILIARY' } })
    Object.assign(group.progress.lines[1]!.source_snapshot, { category_snapshot: '五金类', material_selection_snapshot: { category_key: 'HARDWARE' } })
    vi.mocked(groupsApi.fetchVersionedPurchaseGroup).mockResolvedValue({ data: group, etag: 'parent-v1' })
    const supplierOptions = options()
    supplierOptions.suppliers.push({ id: 'hardware', supplier_number: 'S2', supplier_name: '五金供应商', supplier_categories: ['HARDWARE'] })
    vi.mocked(ordersApi.fetchPurchaseOrderOptions).mockResolvedValue(supplierOptions as never)
    const vm = await mountPage(PurchaseOrderFormView)
    vm.bulkSupplierCategory = '辅料类'; await flushPromises()
    expect(vm.bulkSupplierOptions.map((supplier: any) => supplier.id)).toEqual(['supplier-1'])
    expect(wrapper!.get('[data-testid="purchase-bulk-supplier"]').getComponent({ name: 'ElSelect' }).props('disabled')).toBe(false)
    vm.applyBulkSupplier('supplier-1'); vm.applyBulkDeliveryDate('2026-11-20')
    expect(vm.lines.map((line: any) => line.supplier_id)).toEqual(['supplier-1', null])
    expect(vm.lines.map((line: any) => line.delivery_date)).toEqual(['2026-11-20', '2026-11-20'])
    vm.bulkSupplierCategory = '五金类'; vm.refreshBulkSupplier(); expect(vm.bulkSupplierId).toBeNull()
    vm.applyBulkSupplier('hardware'); expect(vm.lines.map((line: any) => line.supplier_id)).toEqual(['supplier-1', 'hardware'])
    vm.lines[0].actual_purchase_quantity = '10'; vm.lines[0].unit_price = '2'; await vm.createOrder('list')
    expect(vi.mocked(groupsApi.createPurchaseBatch).mock.calls[0]![1].lines).toEqual([expect.objectContaining({ supplier_id: 'supplier-1', delivery_date: '2026-11-20', actual_purchase_quantity: '10' })])
    vm.bulkSupplierCategory = '__all__'; expect(vm.bulkSupplierOptions).toHaveLength(2)
    vm.applyBulkSupplier('hardware'); expect(vm.lines.map((line: any) => line.supplier_id)).toEqual(['hardware', 'hardware'])
  })
  it('第二个颜色的零余量管材按来源公斤数带入采购，手工改量和清空仍生效', async () => {
    state.route.name = 'purchase-order-create'
    const vm = await mountPage(PurchaseOrderFormView)
    const line = { bom_line_id: 'second', section_type: 'PROFILE', source_unit_text: 'KG',
      suggested_bar_count: 50, raw_bar_length_m: '6', raw_bar_weight_kg: '2', suggested_purchase_weight_kg: '100.0000',
      calculation_snapshot: { purchase_allowance_rule: 'NONE', purchase_allowance_bar_count: 0 } }
    vm.applySource({ can_create: true, selected_bom_id: 'bom-2', bom_options: [], blockers: [], lines: [line] })
    expect(vm.buildPayload().lines[0].actual_purchase_quantity).toBe('100.0000')
    vm.lines[0].actual_purchase_quantity = '98'
    expect(vm.buildPayload().lines[0].actual_purchase_quantity).toBe('98')
    vm.lines[0].actual_purchase_quantity = ''
    expect(vm.buildPayload().lines[0].actual_purchase_quantity).toBeNull()
  })
  it('新生产来源创建总单后进入首批，既有总单从blocker进入', async () => {
    state.route.name = 'purchase-order-create'
    const vm = await mountPage(PurchaseOrderFormView)
    vm.selectedTaskId = 'task-1'
    vm.applySource({ can_create: true, selected_bom_id: 'bom-1', source_revision: 'revision', lines: [{ bom_line_id: 'line-1' }], bom_options: [], blockers: [], preview_lines: [] } as unknown as PurchaseOrderSource)
    await vm.goToDetails()
    expect(groupsApi.createPurchaseGroup).toHaveBeenCalledWith({ production_task_id: 'task-1', bom_id: 'bom-1', source_revision: 'revision' })
    expect(state.push).toHaveBeenLastCalledWith({ name: 'purchase-batch-create', params: { groupId: 'group-1' } })
    vm.source.blockers = [{ code: 'PURCHASE_GROUP_EXISTS', existing_purchase_group_id: 'group-2' }]
    await vm.openExistingGroup(); expect(state.push).toHaveBeenLastCalledWith({ name: 'purchase-group-detail', params: { id: 'group-2' } })
  })
  it('默认采购总单且无视图切换，显式旧单入口仍共用全局页签身份', async () => {
    state.route.name = 'purchase-orders'
    state.permissions.push('procurement.view_supplier')
    state.route.query = {}
    await mountPage(PurchaseOrderListView)
    expect(wrapper!.findComponent(PurchaseGroupList).exists()).toBe(true)
    expect(wrapper!.get('h1').text()).toBe('采购需求')
    expect(wrapper!.find('[aria-label="采购视图"]').exists()).toBe(false)
    expect(wrapper!.find('[aria-label="采购订单清单"]').exists()).toBe(false)
    state.route.query = { view: 'orders' }; await flushPromises()
    expect(wrapper!.find('[aria-label="采购订单清单"]').exists()).toBe(true)
    state.route.query = {}; await flushPromises()
    expect(wrapper!.findComponent(PurchaseGroupList).exists()).toBe(true)
    expect(wrapper!.find('.page-heading__actions [data-testid="purchase-suppliers-entry"]').exists()).toBe(false)
    const route = { name: 'purchase-orders', path: '/purchase-orders', fullPath: '/purchase-orders?view=groups', params: {}, query: { view: 'groups' }, meta: { layout: 'erp' } }
    expect(createPageTab(route)!.id).toBe(createPageTab({ ...route, fullPath: '/purchase-orders?view=orders', query: { view: 'orders' } })!.id)
  })
  it('仅采购查看权也能从总单进入跟踪，不依赖供应商查看权', async () => {
    state.route.name = 'purchase-orders'
    state.route.query = {}
    state.permissions = ['procurement.view_purchaseorder']
    await mountPage(PurchaseOrderListView)
    await wrapper!.get('[data-testid="purchase-tracking-entry"]').trigger('click')
    expect(state.push).toHaveBeenLastCalledWith({ name: 'purchase-tracking' })
    expect(wrapper!.find('[data-testid="purchase-suppliers-entry"]').exists()).toBe(false)
  })
  it('没有采购查看权不显示跟踪入口', async () => {
    state.route.name = 'purchase-orders'
    state.permissions = ['procurement.view_supplier']
    await mountPage(PurchaseOrderListView)
    expect(wrapper!.find('[data-testid="purchase-tracking-entry"]').exists()).toBe(false)
    expect(wrapper!.find('[data-testid="purchase-suppliers-entry"]').exists()).toBe(false)
  })
  it('删除已关联批次先读取子单ETag', async () => {
    vi.spyOn(ElMessageBox, 'confirm').mockResolvedValue('confirm' as never)
    state.route.query = { view: 'orders' }
    const vm = await mountPage(PurchaseOrderListView)
    await vm.removeOrder(purchase())
    expect(ordersApi.deletePurchaseOrder).toHaveBeenCalledWith('batch-1', 'child-v1')
  })
  it('批次优先显示后端入库完成状态，旧字段回退且总单进度与草稿操作不变', async () => {
    const group = groupFixture()
    group.batches = ([['PURCHASING', 'COMPLETED'], ['PURCHASING', 'PURCHASING'], ['DRAFT', 'DRAFT'], ['COMPLETED', undefined], ['SUBMITTED', undefined]] as const)
      .map(([status, display_status], index) => ({ id: `batch-${index}`, order_number: `CGDD-${index}`, batch_number: index + 1, batch_type: 'NORMAL', status, display_status, currency_code_snapshot: 'CNY', total_amount: '100' }))
    vi.mocked(groupsApi.fetchVersionedPurchaseGroup).mockResolvedValue({ data: group, etag: 'parent-v1' })
    const vm = await mountPage(PurchaseGroupDetailView)
    const rows = wrapper!.findAll('.batch-table tbody tr')
    expect(rows.map(row => row.findAll('td')[3]!.text())).toEqual(['采购完成', '采购中', '草稿', '采购完成', '已确认'])
    expect(rows.map(row => row.findAllComponents({ name: 'ElButton' }).length)).toEqual([1, 1, 2, 1, 1])
    expect(vm.group.batches[0].status).toBe('PURCHASING')
    expect(wrapper!.get('.group-summary').text()).toContain('0/2 项 · 采购中')
    expect(wrapper!.get('[data-line-id="group-line-1"]').findAll('td')[7]!.text()).toBe('50.0001 个')
    expect(ordersApi.completePurchaseOrder).not.toHaveBeenCalled()
  })
  it('批次详情头部与新显示状态一致，但不编造完成记录', async () => {
    state.route.name = 'purchase-order-detail'
    state.permissions.push('procurement.view_supplierpurchasesheet')
    vi.mocked(fetchPurchaseOrderReadDetail).mockResolvedValue({ ...purchase(), status: 'PURCHASING', status_display: '采购中', display_status: 'COMPLETED', completed_at: null, completed_by_name: '', completion_remark: '' } as never)
    const vm = await mountPage(PurchaseOrderDetailView)
    const status = wrapper!.get('.heading-identity .detail-tag')
    expect(status.text()).toBe('采购完成'); expect(status.classes()).toContain('success')
    expect(vm.order.status).toBe('PURCHASING')
    expect(wrapper!.get('.heading-actions').text()).toContain('查看采购表')
    await wrapper!.get('#purchase-detail-tab-completion').trigger('click')
    expect(wrapper!.get('.completion-record').text()).toBe('暂无完成记录')
    expect(ordersApi.completePurchaseOrder).not.toHaveBeenCalled()
  })
  it('旧批次详情缺少显示状态时沿原采购状态', async () => {
    vi.mocked(fetchPurchaseOrderReadDetail).mockResolvedValue({ ...purchase(), status: 'PURCHASING', status_display: '采购中' } as never)
    await mountPage(PurchaseOrderDetailView)
    const status = wrapper!.get('.heading-identity .detail-tag')
    expect(status.text()).toBe('采购中'); expect(status.classes()).toContain('info')
  })
  it('原手动完成批次仍完成并保留实际完成记录', async () => {
    vi.mocked(fetchPurchaseOrderReadDetail).mockResolvedValue({ ...purchase(), status: 'COMPLETED', status_display: '已完成采购', completed_at: '2026-11-02T02:00:00Z', completed_by_name: '原完成人', completion_remark: '原完成备注' } as never)
    await mountPage(PurchaseOrderDetailView)
    expect(wrapper!.get('.heading-identity .detail-tag').text()).toBe('采购完成')
    await wrapper!.get('#purchase-detail-tab-completion').trigger('click')
    expect(wrapper!.get('.completion-record .detail-tag').text()).toBe('已完成采购')
    expect(wrapper!.get('.completion-record').text()).toContain('原完成人')
    expect(wrapper!.get('.completion-record').text()).toContain('原完成备注')
  })
  it.each(['PRODUCTION', 'SAMPLE'])('非批次%s详情保持原状态文案和样式', async source_type => {
    vi.mocked(fetchPurchaseOrderReadDetail).mockResolvedValue({ ...purchase(), purchase_group_id: null, source_type, status: 'PURCHASING', status_display: '原采购中', display_status: 'COMPLETED' } as never)
    await mountPage(PurchaseOrderDetailView)
    const status = wrapper!.get('.heading-identity .detail-tag')
    expect(status.text()).toBe('原采购中'); expect(status.classes()).toContain('info')
    expect(groupsApi.fetchVersionedPurchaseGroup).not.toHaveBeenCalled()
  })
  it('仓库查看批次不请求无权父单，仍返回采购入库', async () => {
    state.permissions = ['inventory.receive_material']; state.route.name = 'purchase-inbound-detail'
    const vm = await mountPage(PurchaseOrderDetailView)
    expect(fetchPurchaseOrderReadDetail).toHaveBeenCalled()
    expect(groupsApi.fetchVersionedPurchaseGroup).not.toHaveBeenCalled()
    expect(wrapper!.text()).toContain('已关联采购需求')
    vm.backToList(); expect(state.push).toHaveBeenLastCalledWith({ name: 'purchase-inbounds' })
  })
  it.each([403, 404])('父单%s失败返回旧列表，恢复可读后返回父单', async status => {
    vi.mocked(groupsApi.fetchVersionedPurchaseGroup).mockRejectedValue({ response: { status } })
    const vm = await mountPage(PurchaseOrderDetailView)
    expect(vm.order.id).toBe('batch-1'); expect(vm.errorMessage).toBe(''); expect(vm.groupError).toContain('仍可查看')
    expect(wrapper!.get('.heading-actions .erp-list-button--primary').text()).toBe('返回采购订单')
    vm.backToList(); expect(state.push).toHaveBeenLastCalledWith({ name: 'purchase-orders', query: { view: 'orders' } })
    vi.mocked(groupsApi.fetchVersionedPurchaseGroup).mockResolvedValue({ data: groupFixture(), etag: 'parent-v1' })
    await vm.load(); await flushPromises()
    expect(wrapper!.get('.heading-actions .erp-list-button--primary').text()).toBe('返回采购需求')
    vm.backToList(); expect(state.push).toHaveBeenLastCalledWith({ name: 'purchase-group-detail', params: { id: 'group-1' } })
  })
  it('草稿已有套餐直接编辑，新增套餐首次读取所选产品的订单数量', async () => {
    const vm = await mountPage(PurchaseOrderConfirmView)
    const pricing = { anchor_id: 'a', quantity: 17, unit_price: '3' }
    vm.order.lines = [
      { purchase_group_line_id: 'a', actual_purchase_quantity: '500', set_pricing: pricing },
      { purchase_group_line_id: 'b', actual_purchase_quantity: '350' },
    ]
    await vm.openSet(vm.order.lines[0])
    expect(vm.setSource.set_pricing.quantity).toBe(17)
    expect(groupsApi.fetchVersionedPurchaseGroup).not.toHaveBeenCalled()
    const group = groupFixture()
    group.products = [group.product!, { ...group.product!, product_line_id: 'product-2', order_quantity: '360' }]
    vi.mocked(groupsApi.fetchVersionedPurchaseGroup).mockResolvedValue({ data: group, etag: 'parent-v2' })
    await vm.openSet(vm.order.lines[1])
    await flushPromises()
    expect(wrapper!.getComponent({ name: 'PurchaseSetPricingDialog' }).props('defaultQuantity')).toBe('600')
    await vm.openSet(vm.order.lines[1])
    expect(groupsApi.fetchVersionedPurchaseGroup).toHaveBeenCalledTimes(1)
  })
  it('编辑草稿只传原批次行和类型，不提供新增材料集合', async () => {
    const vm = await mountPage(PurchaseOrderConfirmView)
    vm.order.batch_type = 'SUPPLEMENT'; vm.order.lines = [{ id: 'existing-line', supplier_id: null, delivery_date: null, actual_purchase_quantity: '150', unit_price: null }]
    await vm.saveChanges()
    expect(ordersApi.updatePurchaseOrder).toHaveBeenCalledWith('batch-1', expect.objectContaining({ batch_type: 'SUPPLEMENT', lines: [expect.objectContaining({ id: 'existing-line' })] }), 'child-v1')
    expect(groupsApi.fetchVersionedPurchaseGroup).not.toHaveBeenCalled()
    vm.backToList(); expect(state.push).toHaveBeenLastCalledWith({ name: 'purchase-group-detail', params: { id: 'group-1' } })
    vm.order.purchase_group_id = null
    vm.backToList(); expect(state.push).toHaveBeenLastCalledWith({ name: 'purchase-orders', query: { view: 'orders' } })
  })
})

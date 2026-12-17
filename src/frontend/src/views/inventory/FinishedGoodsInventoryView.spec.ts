import { flushPromises, mount } from '@vue/test-utils'
import ElementPlus from 'element-plus'
import { reactive } from 'vue'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import FinishedGoodsInventoryView from './FinishedGoodsInventoryView.vue'
import AssemblyFinishedReceiptDialog from './AssemblyFinishedReceiptDialog.vue'
import WarehouseConfigurationDialogs from '@/components/inventory/WarehouseConfigurationDialogs.vue'

const api = vi.hoisted(() => ({ stock: vi.fn(), receipts: vi.fn(), outbounds: vi.fn(), options: vi.fn(), warehouses: vi.fn(), zones: vi.fn(), locations: vi.fn() }))
const auth = vi.hoisted(() => ({ hasPermission: vi.fn() }))
const router = vi.hoisted(() => ({ push: vi.fn(), replace: vi.fn(), back: vi.fn() }))
const route = vi.hoisted(() => ({ query: {} as Record<string, string> }))
vi.mock('vue-router', () => ({ useRoute: () => reactive(route), useRouter: () => router }))
vi.mock('@/stores/auth', () => ({ useAuthStore: () => auth }))
vi.mock('@/directives/glassSpotlight', () => ({ vGlassSpotlight: {} }))
vi.mock('@/directives/horizontalOverflow', () => ({ vHorizontalOverflow: {} }))
vi.mock('@/api/inventory', async importOriginal => ({
  ...await importOriginal<object>(), fetchFinishedGoodsInventory: api.stock, fetchFinishedGoodsFilterOptions: api.options,
  fetchFinishedGoodsOutbounds: api.outbounds, fetchReceipts: api.receipts,
  fetchWarehouses: api.warehouses, fetchZones: api.zones, fetchLocations: api.locations,
}))
let wrapper: ReturnType<typeof mount> | undefined
beforeEach(() => {
  vi.resetAllMocks()
  route.query = {}
  router.replace.mockImplementation(async ({ query }) => { reactive(route).query = query })
  auth.hasPermission.mockReturnValue(true)
  api.stock.mockResolvedValue({ results: [], count: 0 })
  api.outbounds.mockResolvedValue({ items: [], total: 0 })
  api.options.mockResolvedValue({ warehouses: [], zones: [] })
  api.warehouses.mockResolvedValue([])
  api.zones.mockResolvedValue([])
  api.locations.mockResolvedValue([])
})
afterEach(() => wrapper?.unmount())

it('整单显示两款数量，查看批次和直接出库沿用已应用的仓库、库区', async () => {
  const products = ['藏青', '深灰'].map((actual_color, index) => ({
    actual_color, product_name: '扶手椅', quantity: index ? 3200 : 1800, unit_name: '张',
  }))
  const row = { inventory_key: 'k', task_number: 'HT26226', production_task_id: 'task1',
    products, product_name: '扶手椅', inventory_quantity: 5000, unit_name: '张', receipt_ids: ['a', 'b'] }
  api.stock.mockResolvedValue({ count: 1, results: [row] })
  api.receipts.mockResolvedValue(products.map((item, index) => ({ ...item, id: String(index),
    receipt_number: 'CPRK-' + index, location_number: 'A1-' + index, remaining_quantity: item.quantity })))
  wrapper = mount(FinishedGoodsInventoryView, { attachTo: document.body, global: { plugins: [ElementPlus] } })
  await flushPromises()
  expect(api.stock).toHaveBeenCalledWith(expect.objectContaining({ page_by: 'task', exclude_sample: true }))
  const vm = wrapper.vm as any
  vm.warehouseFilter = 'w'
  vm.zoneFilter = 'z'
  await vm.loadRows()
  vm.zoneFilter = ''
  expect(wrapper.findAll('.fg-table tbody tr')).toHaveLength(1)
  expect(wrapper.get('.product-list-summary__label').text()).toBe('藏青')
  expect(wrapper.get('.product-list-summary__count').text()).toBe('+1')
  expect(wrapper.get('.fg-table tbody').text()).toContain('5,000')
  expect(wrapper.get('.fg-table .action-select-button').text()).toBe('选择')
  const scope = { production_task_id: 'task1', warehouse_id: 'w', zone_id: 'z' }
  await vm.openStockDetail(row)
  await flushPromises()
  expect(api.receipts).toHaveBeenCalledExactlyOnceWith(scope)
  expect(vm.detailQuantity).toBe('5,000 张')
  vm.openOutbound(row)
  expect(router.push).toHaveBeenCalledExactlyOnceWith({ name: 'finished-goods-outbound-new', query: scope })
})

it.each([
  [true, true, false, true],
  [true, false, false, false],
  [false, true, false, false],
  [false, true, true, false],
])('仓库直入权限 %s、确认权限 %s、装配权限 %s 时按权限选择原入口', async (direct, confirm, add, enabled) => {
  auth.hasPermission.mockImplementation((code: string) =>
    (direct && code === 'inventory.direct_finishedgoodsreceipt') ||
    (confirm && code === 'inventory.confirm_finishedgoodsreceipt') ||
    (add && code === 'inventory.add_finishedgoodsreceipt'))
  wrapper = mount(FinishedGoodsInventoryView, { global: {
    plugins: [ElementPlus], stubs: { ElDialog: true, AssemblyPlanPicker: true, AssemblyFinishedReceiptDialog: true },
  } })
  await flushPromises()
  const button = wrapper.findAll('button').find(b => b.text() === '成品入库')
  expect(!!button).toBe(enabled || add)
  if (!button) return
  await button.trigger('click')
  const picker = wrapper.getComponent({ name: 'AssemblyPlanPicker' })
  expect(picker.props('warehouseDirect')).toBe(enabled)
  picker.vm.$emit('select', 'plan-1')
  await flushPromises()
  const dialog = wrapper.getComponent(AssemblyFinishedReceiptDialog)
  expect(dialog.props('warehouseDirect')).toBe(enabled)
  dialog.vm.$emit('submitted')
  await flushPromises()
  expect(api.stock).toHaveBeenCalledTimes(enabled ? 2 : 1)
})

it('成品汇总保留成品入库和待确认入口', async () => {
  wrapper = mount(FinishedGoodsInventoryView, { global: {
    plugins: [ElementPlus], stubs: { ElDialog: true, AssemblyPlanPicker: true, AssemblyFinishedReceiptDialog: true,
      FinishedReceiptRecordsPanel: { template: '<section data-testid="receipt-panel"><slot/></section>' },
    },
  } })
  await flushPromises()
  expect(wrapper.text()).not.toContain('其他入库')
  expect(wrapper.findAllComponents({ name: 'ElDialog' }).map(dialog => dialog.props('title'))).not.toContain('批量入库')
  await wrapper.findAll('button').find(button => button.text() === '成品入库')!.trigger('click')
  const picker = wrapper.getComponent({ name: 'AssemblyPlanPicker' })
  expect(picker.props('modelValue')).toBe(true)
  picker.vm.$emit('select', 'plan-1')
  await flushPromises()
  const dialog = wrapper.getComponent(AssemblyFinishedReceiptDialog)
  expect(dialog.props('scheduleProductId')).toBe('plan-1')
  expect(router.push).not.toHaveBeenCalled()
  dialog.vm.$emit('closed')
  await flushPromises()
  expect(wrapper.findComponent(AssemblyFinishedReceiptDialog).exists()).toBe(false)
  expect(wrapper.findAll('nav button').map(button => button.text())).toEqual(['库存汇总', '待确认入库'])
  await wrapper.findAll('button').find(button => button.text() === '待确认入库')!.trigger('click')
  expect(wrapper.find('[data-testid="receipt-panel"]').exists()).toBe(true)
  expect(wrapper.get('nav button.active').text()).toBe('待确认入库')
  expect(route.query.tab).toBe('pending')
  expect(router.push).not.toHaveBeenCalled()
})

it('待确认直达、刷新及已有页面内的地址变化保留产品筛选', async () => {
  route.query = { tab: 'pending', production_task_id: 'task-1', product_line_id: 'line-1' }
  wrapper = mount(FinishedGoodsInventoryView, { global: {
    plugins: [ElementPlus], stubs: { ElDialog: true, AssemblyPlanPicker: true,
      FinishedReceiptRecordsPanel: { props: ['warehouseStatus'],
        template: '<section data-testid="pending-panel" :data-status="warehouseStatus"><slot/></section>' } },
  } })
  await flushPromises()
  expect(wrapper.get('nav button.active').text()).toBe('待确认入库')
  expect(wrapper.get('[data-testid="pending-panel"]').attributes('data-status')).toBe('PENDING')
  expect(api.stock).not.toHaveBeenCalled()
  await wrapper.findAll('button').find(button => button.text() === '库存汇总')!.trigger('click')
  await flushPromises()
  expect(route.query).toEqual({ tab: 'stock', production_task_id: 'task-1', product_line_id: 'line-1' })
  reactive(route).query = { tab: 'pending' }
  await flushPromises()
  expect(wrapper.find('[data-testid="pending-panel"]').exists()).toBe(true)
})

it('保留已有库存选择并携带入库批次进入成品出库', async () => {
  api.stock.mockResolvedValue({ count: 1, results: [{
    inventory_key: 'stock-1', task_number: 'TASK-1', product_number: 'PRODUCT-1',
    product_name: '成品', inventory_quantity: 10, actual_color: '黑色', zone_name: 'A区', receipt_ids: ['receipt-1'],
  }] })
  wrapper = mount(FinishedGoodsInventoryView, { global: {
    plugins: [ElementPlus], stubs: { ElDialog: true, AssemblyPlanPicker: true, FinishedReceiptRecordsPanel: true },
  } })
  await flushPromises()
  const outbound = wrapper.findAll('button').find(button => button.text() === '批量出库')!
  expect(outbound.attributes('disabled')).toBeDefined()
  await wrapper.get('input[aria-label="全选库存"]').setValue(true)
  await outbound.trigger('click')
  expect(router.push).toHaveBeenCalledWith({ name: 'finished-goods-outbound-new', query: { receipt_ids: 'receipt-1' } })
})

it('待确认通知打开待确认入库面板', async () => {
  route.query = { tab: 'pending' }
  wrapper = mount(FinishedGoodsInventoryView, { global: {
    plugins: [ElementPlus], stubs: { ElDialog: true, AssemblyPlanPicker: true, FinishedReceiptRecordsPanel: true },
  } })
  await flushPromises()
  expect(wrapper.find('finished-receipt-records-panel-stub').exists()).toBe(true)
  expect(wrapper.find('input[placeholder="搜索生产任务单号、品号、品名、货号、规格或颜色"]').exists()).toBe(false)
})

it('库存首次加载、搜索、重置和翻页都在服务端排除样品', async () => {
  wrapper = mount(FinishedGoodsInventoryView, { global: {
    plugins: [ElementPlus], stubs: { ElDialog: true, AssemblyPlanPicker: true },
  } })
  await flushPromises()
  expect(api.stock).toHaveBeenLastCalledWith(expect.objectContaining({ exclude_sample: true, page: 1 }))
  await wrapper.get('input[placeholder="搜索生产任务单号、品号、品名、货号、规格或颜色"]').setValue('测试品号')
  await wrapper.findAll('button').find(button => button.text() === '应用筛选')!.trigger('click')
  await flushPromises()
  expect(api.stock).toHaveBeenLastCalledWith(expect.objectContaining({ exclude_sample: true, q: '测试品号', page: 1 }))
  await wrapper.findAll('button').find(button => button.text() === '重置')!.trigger('click')
  await flushPromises()
  expect(api.stock).toHaveBeenLastCalledWith(expect.objectContaining({ exclude_sample: true, q: undefined }))
  const pagination = wrapper.findComponent({ name: 'ElPagination' })
  pagination.vm.$emit('update:current-page', 2)
  pagination.vm.$emit('current-change', 2)
  await flushPromises()
  expect(api.stock).toHaveBeenLastCalledWith(expect.objectContaining({ exclude_sample: true, page: 2 }))
})

it.each(['stock', 'pending'])('%s 页签使用成品仓配置，成功保存只刷新筛选选项', async tab => {
  route.query = { tab }
  wrapper = mount(FinishedGoodsInventoryView, { global: {
    plugins: [ElementPlus], stubs: {
      ElDialog: true, AssemblyPlanPicker: true,
      FinishedReceiptRecordsPanel: { template: '<section><slot name="heading"/><slot name="actions"/><slot/></section>' },
    },
  } })
  await flushPromises()
  const configuration = wrapper.findComponent(WarehouseConfigurationDialogs)
  expect(configuration.exists()).toBe(true)
  expect(configuration.props('warehouseType')).toBe('FINISHED')
  expect(api.warehouses).not.toHaveBeenCalled()

  wrapper.findComponent({ name: 'ElDropdown' }).vm.$emit('command', 'warehouse')
  await flushPromises()
  expect(api.warehouses).toHaveBeenCalledOnce()
  expect(configuration.findAllComponents({ name: 'ElDialog' })[0]!.props('modelValue')).toBe(true)
  wrapper.findComponent({ name: 'ElDropdown' }).vm.$emit('command', 'location')
  await flushPromises()
  expect(api.zones).toHaveBeenCalledTimes(2)
  expect(api.locations).toHaveBeenCalledTimes(2)
  expect(configuration.findAllComponents({ name: 'ElDialog' })[1]!.props('modelValue')).toBe(true)

  api.options.mockResolvedValueOnce({ warehouses: [{ id: 'new-finished', warehouse_name: '新增成品仓' }], zones: [] })
  configuration.vm.$emit('saved')
  await flushPromises()
  expect(api.options).toHaveBeenCalledTimes(2)
  expect(api.stock).toHaveBeenCalledTimes(tab === 'stock' ? 1 : 0)
  if (tab === 'stock') {
    expect(wrapper.findAllComponents({ name: 'ElOption' }).some(option => option.props('label') === '新增成品仓')).toBe(true)
  }
})

it('无配置查看权限时隐藏入口，也不加载配置数据', async () => {
  auth.hasPermission.mockReturnValue(false)
  wrapper = mount(FinishedGoodsInventoryView, { global: {
    plugins: [ElementPlus], stubs: { ElDialog: true, AssemblyPlanPicker: true, FinishedReceiptRecordsPanel: true },
  } })
  await flushPromises()
  expect(wrapper.text()).not.toContain('仓库配置')
  expect(api.warehouses).not.toHaveBeenCalled()
  expect(api.zones).not.toHaveBeenCalled()
  expect(api.locations).not.toHaveBeenCalled()
})

import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import ElementPlus, { ElDropdownItem } from 'element-plus'
import WorkshopPlanListView from './WorkshopPlanListView.vue'
import EmployeeAssignmentsDialog from '@/components/workshop/EmployeeAssignmentsDialog.vue'
import type { ScheduleItem } from '@/types/productionScheduling'

const state = vi.hoisted(() => ({
  route: { name: 'workshop-metalworking-plan', path: '/workshop/metalworking', query: { schedule_id: 'schedule-1' } },
  push: vi.fn(),
  replace: vi.fn(),
  fetchScheduleItems: vi.fn(),
  fetchSchedulePlanCategories: vi.fn().mockResolvedValue(['METAL', 'CUTTING', 'SEWING', 'ASSEMBLY']),
  fetchPlanWageStatuses: vi.fn(),
}))
vi.mock('vue-router', () => ({ useRoute: () => state.route, useRouter: () => ({ push: state.push, replace: state.replace }) }))
vi.mock('@/stores/auth', () => ({ useAuthStore: () => ({ user: { id: 7, is_superuser: true }, initialized: true, identityReady: true, identityGeneration: 0, identityRequestGeneration: 0, hasPermission: () => true }) }))
vi.mock('@/api/productionScheduling', () => ({
  fetchScheduleItems: state.fetchScheduleItems,
  fetchSchedulePlanCategories: state.fetchSchedulePlanCategories,
}))
vi.mock('@/api/workshopReporting', () => ({ fetchPlanWageStatuses: state.fetchPlanWageStatuses }))
vi.mock('@/views/workshop/wage-schemes/WageSchemeDetailDialog.vue', () => ({ default: { template: '<div />' } }))

const item: ScheduleItem = {
  id: 'product-plan-1', schedule_id: 'schedule-1', product_line_id: 'line-1', schedule_number: 'PC-1',
  production_task_id: 'task-1', task_number: 'SC-1', sales_order_number: null, customer_name: '客户', customer_id: 'customer-1',
  product: { product_name: '折叠椅', specification: '旧复合规格', specification_display: '45×52×47', color_name: '酒红色', material: '尼龙' },
  planned_quantity: 100, unit_name: '把', image_file_id: null, plan_date: '2026-10-18', craft_names: ['金工'],
  line_number: 1, job_status: 'IN_PROGRESS', job_status_display: '进行中', production_task_status: 'IN_PRODUCTION',
}
let wrapper: VueWrapper | undefined

beforeEach(() => {
  vi.clearAllMocks()
  state.route.name = 'workshop-metalworking-plan'
  state.fetchScheduleItems.mockResolvedValue({ data: [item], meta: { total: 1, page: 1, page_size: 50, total_pages: 1 } })
  state.fetchPlanWageStatuses.mockResolvedValue([])
})
afterEach(() => { wrapper?.unmount(); wrapper = undefined })

async function setup() {
  wrapper = mount(WorkshopPlanListView, { global: { plugins: [ElementPlus], stubs: { EmployeeAssignmentsDialog: true } } })
  await flushPromises()
  return wrapper
}

describe('作业计划列表布局与独立产品字段', () => {
  it('同任务只占一行，裁剪领料直接按任务进入，不带产品颜色', async () => {
    state.route.name = 'workshop-cutting-plan'
    const navy = { ...item, id: 'navy', product_line_id: 'navy-line', planned_quantity: 700,
      product: { ...item.product, color_name: '藏青', material: '涤纶布' } }
    state.fetchScheduleItems.mockResolvedValue({ data: [{ ...item, planned_quantity: 400 }, navy], meta: { total: 1 } })
    const view = await setup()
    expect(view.findAll('.schedule-table-card .el-table__body tbody tr')).toHaveLength(1)
    expect(view.get('.schedule-table-card').text()).toContain('1,100 把')
    expect(view.get('.schedule-pagination').text()).toContain('共 1 单')
    expect(state.fetchScheduleItems).toHaveBeenCalledWith(expect.objectContaining({ page_by: 'task' }))
    const summary = view.get('.product-list-summary')
    expect(summary.get('.product-list-summary__label').text()).toBe('酒红色 / 尼龙')
    expect(summary.get('.product-list-summary__count').text()).toBe('+1')
    await summary.trigger('mouseenter')
    await vi.waitFor(() => {
      const table = document.querySelector('.product-details-popper[aria-hidden="false"] table')
      expect(Array.from(table?.querySelectorAll('th') ?? [], cell => cell.textContent)).toEqual(['颜色', '材质', '数量'])
      expect(Array.from(table!.querySelectorAll('tbody tr'), row => Array.from(row.children, cell => cell.textContent)))
        .toEqual([['酒红色', '尼龙', '400 把'], ['藏青', '涤纶布', '700 把']])
    })
    await summary.trigger('mouseleave')
    await view.get('button[aria-label="选择 SC-1 的操作"]').trigger('click')
    await flushPromises()
    expect(document.querySelector('[role="dialog"][aria-label*="款色明细"]')).toBeNull()
    const issue = view.findAllComponents(ElDropdownItem).find(menu => menu.text() === '生产领料')!
    issue.vm.$emit('click')
    await flushPromises()
    expect(view.findAllComponents(ElDropdownItem).some(menu => menu.text().includes('藏青'))).toBe(false)
    expect(state.push).toHaveBeenCalledExactlyOnceWith({ name: 'material-issue-new', query: {
      production_task_id: item.production_task_id, plan_category: 'CUTTING', issue_scope: 'TASK_CUTTING',
    } })
  })

  it.each(['SEWING', 'ASSEMBLY'])('%s 多色生产领料直接按整单进入，跳过选色', async category => {
    state.route.name = category === 'SEWING' ? 'workshop-sewing-plan' : 'workshop-assembly-plan'
    const navy = { ...item, id: 'navy', product_line_id: 'navy-line', product: { ...item.product, color_name: '藏青' } }
    state.fetchScheduleItems.mockResolvedValue({ data: [item, navy], meta: { total: 1 } })
    const view = await setup()
    await view.get('button[aria-label="选择 SC-1 的操作"]').trigger('click')
    await flushPromises()
    view.findAllComponents(ElDropdownItem).find(menu => menu.text() === '生产领料')!.vm.$emit('click')
    await flushPromises()
    expect(view.findAllComponents(ElDropdownItem).some(menu => menu.text().includes('藏青'))).toBe(false)
    expect(state.push).toHaveBeenCalledExactlyOnceWith({ name: 'material-issue-new', query: {
      production_task_id: item.production_task_id, issue_scope: `TASK_${category}`, plan_category: category,
    } })
  })

  it('金工多色直接按任务领管材', async () => {
    const second = { ...item, id: 'navy', product_line_id: 'navy-line' }
    state.fetchScheduleItems.mockResolvedValue({ data: [item, second], meta: { total: 1 } })
    const view = await setup()
    await view.get('button[aria-label="选择 SC-1 的操作"]').trigger('click')
    await flushPromises()
    view.findAllComponents(ElDropdownItem).find(menu => menu.text() === '生产领料')!.vm.$emit('click')
    expect(state.push).toHaveBeenCalledWith({ name: 'material-issue-new', query: {
      production_task_id: item.production_task_id, plan_category: 'METAL', issue_scope: 'TASK_METAL',
    } })
  })

  it('装配管材、原材料和车缝部位只用一次生产领料', async () => {
    state.route.name = 'workshop-assembly-plan'
    const second = { ...item, id: 'navy', product_line_id: 'navy-line', product: { ...item.product, color_name: '藏青' } }
    state.fetchScheduleItems.mockResolvedValue({ data: [item, second], meta: { total: 1 } })
    const view = await setup()
    await view.get('button[aria-label="选择 SC-1 的操作"]').trigger('click')
    await flushPromises()
    const menus = view.findAllComponents(ElDropdownItem)
    expect(menus.filter(menu => menu.text() === '生产领料')).toHaveLength(1)
    expect(menus.some(menu => menu.text() === '合并领管材')).toBe(false)
    menus.find(menu => menu.text() === '生产领料')!.vm.$emit('click')
    expect(state.push).toHaveBeenCalledWith({ name: 'material-issue-new', query: {
      production_task_id: item.production_task_id, plan_category: 'ASSEMBLY', issue_scope: 'TASK_ASSEMBLY',
    } })
  })

  it('多款按单位分别合计，整单跨过百个排产产品时分批查工价状态', async () => {
    const products = Array.from({ length: 101 }, (_, index) => ({
      ...item, id: String(index), planned_quantity: 1, unit_name: index ? '套' : '件',
      product: { ...item.product, product_name: index ? '茶几' : '折叠椅' },
    }))
    state.fetchScheduleItems.mockResolvedValue({ data: products, meta: { total: 1 } })
    const view = await setup()
    expect(view.get('.schedule-table-card').text()).toContain('1 件 / 100 套')
    expect(view.get('.schedule-table-card').text()).toContain('折叠椅 +1')
    expect(state.fetchPlanWageStatuses.mock.calls.map(([params]) => params.schedule_product_ids.split(',').length)).toEqual([100, 1])
  })
  it.each([
    ['workshop-metalworking-plan', 'METAL'], ['workshop-cutting-plan', 'CUTTING'],
    ['workshop-sewing-plan', 'SEWING'], ['workshop-assembly-plan', 'ASSEMBLY'],
  ])('%s 共用内容区页签、独立规格和颜色 / 材质列', async (routeName, category) => {
    state.route.name = routeName
    const view = await setup()
    expect(view.find('.erp-list-filter .internal-plan-tabs').exists()).toBe(false)
    expect(view.get('.erp-list-data .internal-plan-tabs').findAll('[role="tab"]')).toHaveLength(4)
    const heading = view.get('.erp-list-heading')
    expect(heading.get('h1').text()).toBe('作业计划')
    expect(heading.get('button').text()).toBe('员工派工')
    await heading.get('button').trigger('click')
    expect(view.getComponent(EmployeeAssignmentsDialog).props('category')).toBe(category)
    const headers = view.findAll('.el-table__header th .cell').map(cell => cell.text())
    expect(headers.slice(headers.indexOf('规格'), headers.indexOf('规格') + 3)).toEqual(['规格', '颜色 / 材质', '排产数量'])
    expect(view.find('.product-list-summary__count').exists()).toBe(false)
    const row = view.get('.el-table__body tbody tr').text()
    expect(row).toContain('45×52×47')
    expect(row).not.toContain('旧复合规格')
    expect(row).toContain('酒红色')
    expect(row).toContain('尼龙')
    expect(state.fetchScheduleItems).toHaveBeenCalledWith(expect.objectContaining({ category, schedule_id: 'schedule-1' }))
  })

  it('历史接口缺独立规格或材质时保留原规格并明确空材质，不猜测拆分', async () => {
    state.fetchScheduleItems.mockResolvedValue({ data: [{ ...item, product: { product_name: '折叠椅', specification: '旧规格/原材质', color_name: '蓝色' } }], meta: { total: 1 } })
    const view = await setup()
    const cells = view.findAll('.el-table__body tbody tr td .cell').map(cell => cell.text())
    expect(cells[3]).toBe('旧规格/原材质')
    expect(cells[4]).toBe('蓝色 / —')
  })

  it('页签移动后仍按真实路由切换并保留排产上下文', async () => {
    const view = await setup()
    const sewingTab = view.get('.erp-list-data .internal-plan-tabs').findAll('[role="tab"]').find(tab => tab.text() === '车缝计划')!
    await sewingTab.trigger('click')
    expect(state.push).toHaveBeenCalledWith({ name: 'workshop-sewing-plan', query: { schedule_id: 'schedule-1' } })
  })

  it('刷新、重置、应用筛选同组且仍调用既有查询', async () => {
    const view = await setup()
    const actions = view.get('.erp-list-filter-actions').findAll('button')
    expect(actions.map(button => button.text())).toEqual(['刷新', '重置', '应用筛选'])
    await view.get('.schedule-search input').setValue('折叠椅')
    await actions[2]!.trigger('click'); await flushPromises()
    expect(state.fetchScheduleItems).toHaveBeenLastCalledWith(expect.objectContaining({ search: '折叠椅', page: 1 }))
    await actions[1]!.trigger('click'); await flushPromises()
    expect(state.fetchScheduleItems).toHaveBeenLastCalledWith(expect.objectContaining({ search: undefined, page: 1 }))
    expect((view.get('.schedule-search input').element as HTMLInputElement).value).toBe('')
  })
})

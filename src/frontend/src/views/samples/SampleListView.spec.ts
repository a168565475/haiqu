import { flushPromises, mount } from '@vue/test-utils'
import { createPinia } from 'pinia'
import ElementPlus, { ElDatePicker, ElSelect, ElPagination, ElMessageBox } from 'element-plus'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { AxiosError } from 'axios'
import SampleListView from './SampleListView.vue'
import { useAuthStore } from '@/stores/auth'
import type { SampleFilterOptions, SampleListItem, SampleListSummary } from '@/types/sample'

const api = vi.hoisted(() => ({ rows: vi.fn(), options: vi.fn(), fullOptions: vi.fn(), stats: vi.fn(), detail: vi.fn(), remove: vi.fn(), push: vi.fn(), query: {} as Record<string, string> }))
vi.mock('vue-router', () => ({ useRoute: () => ({ query: api.query }), useRouter: () => ({ push: api.push }) }))
vi.mock('@/api/samples', () => ({
  fetchSamples: api.rows, fetchSampleFilterOptions: api.options, fetchSampleOptions: api.fullOptions, fetchSampleStats: api.stats,
  deleteSample: api.remove, fetchSample: api.detail,
}))

const result = (name: string) => {
  const row: SampleListSummary = {
    id: name, request_number: name, customer_name: '客户', products: [],
    status: 'PMC_REVIEW', status_display: 'PMC待审核', item_summary: { text: '桌子', count: 1 },
    sample_type_display: '售前样', owner: { id: 'owner', display_name: '业务甲' },
    requested_at: '2026-11-05T08:00:00+08:00', requested_due_at: null, latest_shipment: null,
  }
  return { data: [row], meta: { total: 1 } }
}
const wrappers: ReturnType<typeof mount>[] = []
function render(employeeId?: string, permissions: string[] = []) {
  const pinia = createPinia()
  if (employeeId) useAuthStore(pinia).user = {
    id: 1, username: 'test', display_name: '测试员工', is_superuser: false, permissions, data_scope: 'OWN',
    employee: { id: employeeId, employee_code: 'TEST', display_name: '测试员工', status: 'ACTIVE' },
  }
  const wrapper = mount(SampleListView, { global: { plugins: [pinia, ElementPlus] } })
  wrappers.push(wrapper)
  return wrapper
}

beforeEach(() => {
  vi.resetAllMocks()
  api.query = {}
  api.options.mockResolvedValue({ statuses: [], sample_types: [], owner_filters: [] })
  api.stats.mockResolvedValue({ all: 1, pending_completion: 0, pending_payment: 0, pending_pmc: 1, pending_metalwork: 0, pending_cutting: 0, finished: 0 })
})
afterEach(() => { wrappers.splice(0).forEach(wrapper => wrapper.unmount()); vi.restoreAllMocks() })

describe('打样申请列表', () => {
  it('最小摘要可展示，筛选选项仍在加载也不阻塞列表，更多筛选不额外请求', async () => {
    let resolve!: (value: SampleFilterOptions) => void
    api.options.mockReturnValueOnce(new Promise(done => { resolve = done }))
    const data = result('SUMMARY')
    data.data[0]!.products = [{ id: 'product', line_number: 1, category_name: '椅子', product_name: '折叠椅', specification: '大号；颜色：蓝色', total_sample_quantity: 2 }]
    api.rows.mockResolvedValue(data)
    const wrapper = render()
    await flushPromises()
    expect(wrapper.find('.sample-table').text()).toContain('SUMMARY')
    for (const text of ['折叠椅', '大号', '蓝色', '2 PCS', '业务甲']) expect(wrapper.text()).toContain(text)
    expect(api.rows).toHaveBeenCalledTimes(1)
    expect(api.options).toHaveBeenCalledTimes(1)
    expect(api.fullOptions).not.toHaveBeenCalled()
    const owner = wrapper.findAllComponents(ElSelect).find(item => item.classes().includes('owner-filter'))!
    expect(owner.props()).toMatchObject({ loading: true, disabled: true })
    await wrapper.find('.more-filters').trigger('click')
    expect(api.options).toHaveBeenCalledTimes(1)
    resolve({ statuses: [], sample_types: [], owner_filters: [{ id: 'owner', display_name: '业务甲' }] })
    await flushPromises()
    expect(owner.props()).toMatchObject({ loading: false, disabled: false })
    owner.vm.$emit('update:modelValue', 'owner')
    owner.vm.$emit('change', 'owner')
    await flushPromises()
    expect(api.rows).toHaveBeenLastCalledWith(expect.objectContaining({ owner_employee_id: 'owner' }))
  })

  it('筛选选项失败保留列表，单独重试成功后恢复筛选', async () => {
    api.rows.mockResolvedValue(result('OPTIONS-FAILED'))
    api.options.mockRejectedValueOnce(new AxiosError('offline'))
    const wrapper = render()
    await flushPromises()
    expect(wrapper.find('.sample-table').text()).toContain('OPTIONS-FAILED')
    expect(wrapper.find('.filter-options-error').text()).toContain('样品筛选选项加载失败')
    const filters = wrapper.findAllComponents(ElSelect).filter(item => item.classes().some(name => ['status-filter', 'type-filter', 'owner-filter'].includes(name)))
    expect(filters).toHaveLength(3)
    expect(filters.every(item => item.props('disabled'))).toBe(true)
    await wrapper.get('.filter-options-error button').trigger('click')
    await flushPromises()
    expect(api.options).toHaveBeenCalledTimes(2)
    expect(api.rows).toHaveBeenCalledTimes(1)
    expect(wrapper.find('.filter-options-error').exists()).toBe(false)
    expect(filters.every(item => !item.props('disabled'))).toBe(true)
  })

  it('快速搜索时仅接纳最新响应，并保留服务端状态含义', async () => {
    let resolveFirst: (value: unknown) => void = () => {}
    api.rows.mockImplementationOnce(() => new Promise(resolve => { resolveFirst = resolve }))
    api.rows.mockResolvedValueOnce(result('NEW-REQUEST'))
    const wrapper = render()
    await flushPromises()
    const search = wrapper.find('.search-input input')
    await search.setValue('  NEW  ')
    await search.trigger('keydown.enter')
    await flushPromises()
    expect(api.rows).toHaveBeenLastCalledWith(expect.objectContaining({ search: 'NEW', page: 1 }))
    resolveFirst(result('STALE-REQUEST'))
    await flushPromises()
    expect(wrapper.text()).toContain('NEW-REQUEST')
    expect(wrapper.text()).not.toContain('STALE-REQUEST')
    expect(wrapper.text()).toContain('PMC待审核')
    expect(wrapper.find('.sample-table').text()).not.toContain('待厂长确认')
  })

  it('权限拒绝提供错误与重试，不显示新建或假数据', async () => {
    api.rows.mockRejectedValueOnce(new AxiosError('Forbidden', '403', undefined, undefined, { status: 403, data: {} } as never))
    api.rows.mockResolvedValueOnce({ data: [], meta: { total: 0 } })
    const wrapper = render()
    await flushPromises()
    expect(wrapper.find('[role="alert"]').text()).toContain('没有执行该样品操作的权限')
    expect(wrapper.find('.create-button').exists()).toBe(false)
    expect(api.options).toHaveBeenCalledTimes(1)
    expect(wrapper.findAllComponents(ElSelect).find(item => item.classes().includes('owner-filter'))!.props('disabled')).toBe(false)
    await wrapper.find('[role="alert"] button').trigger('click')
    await flushPromises()
    expect(api.rows).toHaveBeenCalledTimes(2)
    expect(wrapper.text()).toContain('暂无打样申请')
  })

  it('移除快捷统计条及请求，保留业务状态筛选', async () => {
    api.rows.mockResolvedValue(result('REAL'))
    const wrapper = render()
    await flushPromises()
    expect(wrapper.find('.quick-views').exists()).toBe(false)
    expect(api.stats).not.toHaveBeenCalled()
    const status = wrapper.findAllComponents(ElSelect).find(component => component.classes().includes('status-filter'))!
    for (const value of ['DIRECTOR_REVIEW', 'WAREHOUSE_PENDING', 'PROCUREMENT_PENDING']) {
      status.vm.$emit('update:modelValue', value)
      status.vm.$emit('change', value)
      await flushPromises()
      expect(api.rows).toHaveBeenLastCalledWith(expect.objectContaining({ status: value, page: 1 }))
    }
  })

  it('中文输入法确认不触发搜索，普通回车只提交一次', async () => {
    api.rows.mockResolvedValue(result('REAL'))
    const wrapper = render()
    await flushPromises()
    api.rows.mockClear()
    const input = wrapper.get('.search-input input')
    await input.setValue('  桌子  ')
    await input.trigger('keydown', { key: 'Enter', isComposing: true })
    await input.trigger('keydown', { key: 'Enter', keyCode: 229 })
    await input.trigger('keyup', { key: 'Enter', isComposing: true })
    await flushPromises()
    expect(api.rows).not.toHaveBeenCalled()
    await input.trigger('keydown', { key: 'Enter' })
    await flushPromises()
    expect(api.rows).toHaveBeenCalledTimes(1)
    expect(api.rows).toHaveBeenLastCalledWith(expect.objectContaining({ page: 1, search: '桌子' }))
  })

  it('放大镜及清空搜索回到第一页并保留客户和状态上下文', async () => {
    api.query = { customer_id: 'customer-1', status: 'DIRECTOR_REVIEW' }
    api.rows.mockResolvedValue({ ...result('REAL'), meta: { total: 100 } })
    const wrapper = render()
    await flushPromises()
    const pager = wrapper.findComponent(ElPagination)
    pager.vm.$emit('update:current-page', 2)
    await wrapper.get('.search-input input').setValue('  桌子  ')
    api.rows.mockClear()
    await wrapper.get('button[aria-label="搜索打样申请列表"]').trigger('click')
    await flushPromises()
    expect(api.rows).toHaveBeenCalledTimes(1)
    expect(api.rows).toHaveBeenLastCalledWith(expect.objectContaining({ page: 1, search: '桌子', customer_id: 'customer-1', status: 'DIRECTOR_REVIEW' }))
    pager.vm.$emit('update:current-page', 2)
    await wrapper.get('.search-input').trigger('mouseenter')
    api.rows.mockClear()
    await wrapper.get('.el-input__clear').trigger('click')
    await flushPromises()
    expect(api.rows).toHaveBeenCalledTimes(1)
    expect(api.rows).toHaveBeenLastCalledWith(expect.objectContaining({ page: 1, customer_id: 'customer-1', status: 'DIRECTOR_REVIEW' }))
    expect(api.rows.mock.lastCall![0]).not.toHaveProperty('search')
  })
})


describe('打样列表筛选和操作边界', () => {
  it('移除批量与视图工具栏、选择框，并使用申请打样按钮', async () => {
    api.rows.mockResolvedValue(result('REAL'))
    const wrapper = render('employee', ['samples.add_samplerequest'])
    await flushPromises()
    expect(wrapper.find('.table-toolbar').exists()).toBe(false)
    expect(wrapper.findAll('.el-checkbox')).toHaveLength(0)
    expect(wrapper.find('.create-button').text()).toBe('申请打样')
    expect(wrapper.find('.erp-list-toolbar .sample-actions .create-button').exists()).toBe(true)
  })

  it('日期筛选发送完整自然日；重置删除日期条件', async () => {
    api.rows.mockResolvedValue(result('REAL'))
    const wrapper = render()
    await flushPromises()
    await wrapper.find('.more-filters').trigger('click')
    wrapper.findComponent(ElDatePicker).vm.$emit('update:modelValue', [new Date(2026, 8, 1), new Date(2026, 8, 10)])
    await wrapper.find('.filters form').trigger('submit')
    await flushPromises()
    const query = api.rows.mock.lastCall![0]
    expect(new Date(query.requested_from)).toEqual(new Date(2026, 8, 1, 0, 0, 0, 0))
    expect(new Date(query.requested_to)).toEqual(new Date(2026, 8, 10, 23, 59, 59, 999))
    await wrapper.find('.reset-button').trigger('click')
    await flushPromises()
    expect(api.rows.mock.lastCall![0]).not.toHaveProperty('requested_from')
    expect(api.rows.mock.lastCall![0]).not.toHaveProperty('requested_to')
  })

  it('状态、类型、业务员和分页提交真实查询；筛选时回第一页', async () => {
    api.rows.mockResolvedValue({ ...result('REAL'), meta: { total: 80 } })
    const wrapper = render()
    await flushPromises()
    for (const [selector, value] of [['.status-filter', 'PMC_REVIEW'], ['.type-filter', 'PRE_SALES'], ['.owner-filter', 'owner-a']]) {
      const control = wrapper.findAllComponents(ElSelect).find(component => component.classes().includes(selector!.slice(1)))!
      control.vm.$emit('update:modelValue', value)
      control.vm.$emit('change', value)
      await flushPromises()
    }
    expect(api.rows.mock.lastCall![0]).toMatchObject({ status: 'PMC_REVIEW', sample_type: 'PRE_SALES', owner_employee_id: 'owner-a', page: 1 })
    const pager = wrapper.findComponent(ElPagination)
    pager.vm.$emit('update:current-page', 2)
    pager.vm.$emit('current-change', 2)
    await flushPromises()
    expect(api.rows.mock.lastCall![0].page).toBe(2)
    await wrapper.find('.search-input input').setValue('客户')
    await wrapper.find('.search-input input').trigger('keydown.enter')
    await flushPromises()
    expect(api.rows.mock.lastCall![0]).toMatchObject({ search: '客户', page: 1 })
  })

  it('查看和申请打样使用既有路由，不从列表伪造业务状态迁移', async () => {
    api.rows.mockResolvedValue(result('REAL'))
    const wrapper = render('employee', ['samples.add_samplerequest'])
    await flushPromises()
    await wrapper.find('.sample-link').trigger('click')
    expect(api.push).toHaveBeenLastCalledWith({ name: 'sample-detail', params: { sampleId: 'REAL' } })
    await wrapper.find('.create-button').trigger('click')
    expect(api.push).toHaveBeenLastCalledWith({ name: 'sample-new' })
  })

  it('摘要没有版本或完整详情时，删除仍先读取最新详情再携带版本', async () => {
    api.rows.mockResolvedValue(result('SUMMARY-DELETE'))
    api.detail.mockResolvedValue({ data: { request_number: '最新申请编号' }, etag: '"latest-version"' })
    api.remove.mockResolvedValue({ deleted_count: 1 })
    const confirm = vi.spyOn(ElMessageBox, 'confirm').mockResolvedValue('confirm' as Awaited<ReturnType<typeof ElMessageBox.confirm>>)
    const wrapper = render('employee', ['samples.delete_samplerequest'])
    await flushPromises()
    expect(api.detail).not.toHaveBeenCalled()
    await wrapper.get('.row-actions button').trigger('click')
    await vi.waitFor(() => expect(wrapper.findAllComponents({ name: 'ElDropdownItem' }).some(item => item.text() === '永久删除')).toBe(true))
    wrapper.findAllComponents({ name: 'ElDropdownItem' }).find(item => item.text() === '永久删除')!.vm.$emit('click')
    await flushPromises()
    expect(api.detail).toHaveBeenCalledWith('SUMMARY-DELETE')
    expect(confirm).toHaveBeenCalledWith(expect.stringContaining('最新申请编号'), '永久删除样品', expect.any(Object))
    expect(api.remove).toHaveBeenCalledWith('SUMMARY-DELETE', '"latest-version"')
    expect(api.rows).toHaveBeenCalledTimes(2)
  })
})

it('新版生产阶段查看进入详情，选择菜单保留固定用料入口', async () => {
  const data = result('NEW-PRODUCTION')
  api.rows.mockResolvedValue({ ...data, data: [{ ...data.data[0], status: 'PRODUCTION_PENDING', application_actions: { is_application: true } }] })
  const wrapper = render()
  await flushPromises()
  await wrapper.find('.row-actions button').trigger('click')
  await vi.waitFor(() => expect(wrapper.findAllComponents({ name: 'ElDropdownItem' }).filter(item => item.text() === '查看')).toHaveLength(1))
  wrapper.findAllComponents({ name: 'ElDropdownItem' }).find(item => item.text() === '查看')!.vm.$emit('click')
  await flushPromises()
  expect(api.push).toHaveBeenCalledWith({ name: 'sample-detail', params: { sampleId: 'NEW-PRODUCTION' } })
  expect(wrapper.findAllComponents({ name: 'ElDropdownItem' }).filter(item => item.text() === '查看用料需求')).toHaveLength(1)
})

it('新版申请尚未完善需求时开放编辑入口', async () => {
  const data = result('WAITING-REQUIREMENTS')
  api.rows.mockResolvedValue({ ...data, data: [{
    ...data.data[0],
    status: 'MATERIALS_PENDING',
    application_actions: { is_application: true, can_resubmit: false, can_edit_products: true },
    edit_capabilities: { mode: 'COMPLETE', can_full_edit: true, can_report_edit: true, can_complete: true, can_cancel: false },
  }] })
  const wrapper = render('employee', ['samples.complete_sample_requirements'])
  await flushPromises()
  await wrapper.find('.row-actions button').trigger('click')
  await vi.waitFor(() => expect(wrapper.findAllComponents({ name: 'ElDropdownItem' }).some(item => item.text() === '编辑')).toBe(true))
  const edit = wrapper.findAllComponents({ name: 'ElDropdownItem' }).find(item => item.text() === '编辑')!
  expect(edit.props('disabled')).toBe(false)
  edit.vm.$emit('click')
  await flushPromises()
  expect(api.push).toHaveBeenCalledWith({ name: 'sample-edit', params: { sampleId: 'WAITING-REQUIREMENTS' } })
})

async function renderMenu(overrides: Partial<SampleListItem> & { allowed_permissions?: string[] }, permissions: string[] = [], scoped = false) {
  const row = {
    ...result('MENU-REQUEST').data[0], status: 'MATERIALS_PENDING',
    application_actions: { is_application: true, can_director_review: false, can_resubmit: false },
    ...overrides,
  }
  api.rows.mockResolvedValue({ data: [row], meta: { total: 1 } })
  const wrapper = render('employee', permissions)
  if (scoped) useAuthStore().user!.module_access_enabled = true
  await flushPromises()
  await wrapper.get('.row-actions button').trigger('click')
  await vi.waitFor(() => expect(wrapper.findAllComponents({ name: 'ElDropdownItem' }).length).toBeGreaterThan(1))
  return { wrapper, items: wrapper.findAllComponents({ name: 'ElDropdownItem' }) }
}

describe('编辑/查看分流与阶段入口', () => {
  const complete = { mode: 'COMPLETE', can_complete: true, can_full_edit: true, can_report_edit: false, can_cancel: false } as const
  const readonly = { ...complete, mode: 'READ_ONLY', can_complete: false } as const
  const application = { is_application: true, can_director_review: false, can_resubmit: false, can_edit_products: true, can_edit_materials: true }

  it.each([
    ['PENDING_COMPLETION', complete, application, ['samples.complete_sample_requirements'], true],
    ['MATERIALS_PENDING', complete, application, ['samples.edit_sample_materials'], true],
    ['MATERIALS_PENDING', complete, application, ['samples.complete_sample_requirements'], true],
    ['MATERIALS_PENDING', readonly, application, ['samples.edit_sample_materials'], true],
    ['MATERIALS_PENDING', readonly, application, ['samples.complete_sample_requirements'], true],
    ['MATERIALS_PENDING', readonly, { ...application, can_edit_materials: false }, ['samples.edit_sample_materials'], false],
    ['MATERIALS_PENDING', complete, { ...application, can_edit_products: false }, ['samples.complete_sample_requirements'], false],
    ['MATERIALS_PENDING', { ...complete, can_complete: false }, application, ['samples.complete_sample_requirements'], true],
    ['MATERIALS_PENDING', { ...complete, can_complete: false }, application, ['samples.edit_sample_materials'], true],
    ['FINISHED', readonly, application, ['samples.edit_sample_materials'], true],
    ['FINISHED', readonly, application, ['samples.complete_sample_requirements'], true],
    ['PROCUREMENT_PENDING', readonly, application, ['samples.edit_sample_materials'], true],
    ['WAREHOUSE_PENDING', readonly, application, ['samples.complete_sample_requirements'], true],
    ['PRODUCTION_PENDING', readonly, application, ['samples.change_samplerequest'], false],
    ['DIRECTOR_REVIEW', readonly, application, ['samples.complete_sample_requirements'], true],
    ['MATERIALS_PENDING', complete, { ...application, is_application: false }, ['samples.complete_sample_requirements', 'samples.edit_sample_materials'], false],
    ['MATERIALS_PENDING', complete, application, ['samples.view_samplerequest'], false],
    ['MATERIALS_PENDING', complete, { is_application: true, can_director_review: false, can_resubmit: false }, ['samples.complete_sample_requirements', 'samples.edit_sample_materials'], false],
  ] as const)('%s：按产品/材料能力分别判断编辑（%#）', async (status, capabilities, actions, permissions, enabled) => {
    const { wrapper, items } = await renderMenu({ status, edit_capabilities: capabilities, application_actions: actions }, [...permissions])
    expect(items.slice(0, 2).map(item => item.text())).toEqual(['编辑', '查看'])
    expect(items[0]!.props('disabled')).toBe(!enabled)
    items[0]!.vm.$emit('click')
    await flushPromises()
    if (enabled) expect(api.push).toHaveBeenLastCalledWith({ name: 'sample-edit', params: { sampleId: 'MENU-REQUEST' } })
    else expect(api.push).not.toHaveBeenCalled()
    items[1]!.vm.$emit('click')
    await flushPromises()
    expect(api.push).toHaveBeenLastCalledWith({ name: 'sample-detail', params: { sampleId: 'MENU-REQUEST' } })
    await wrapper.get('.sample-link').trigger('click')
    expect(api.push).toHaveBeenLastCalledWith({ name: 'sample-detail', params: { sampleId: 'MENU-REQUEST' } })
  })

  it.each([true, false])('启用模块数据范围时以本记录授权决定编辑：%s', async allowed => {
    const { items } = await renderMenu({ status: 'FINISHED', edit_capabilities: readonly, application_actions: application, allowed_permissions: allowed ? ['samples.complete_sample_requirements'] : [] }, ['samples.complete_sample_requirements'], true)
    expect(items[0]!.props('disabled')).toBe(!allowed)
  })

  it.each([true, false])('采购阶段材料能力独立服从本记录授权：%s', async allowed => {
    const { items } = await renderMenu({
      status: 'PROCUREMENT_PENDING', edit_capabilities: readonly, application_actions: application,
      allowed_permissions: allowed ? ['samples.edit_sample_materials'] : [],
    }, ['samples.edit_sample_materials', 'samples.complete_sample_requirements'], true)
    expect(items[0]!.props('disabled')).toBe(!allowed)
    items[0]!.vm.$emit('click')
    await flushPromises()
    if (allowed) expect(api.push).toHaveBeenLastCalledWith({ name: 'sample-edit', params: { sampleId: 'MENU-REQUEST' } })
    else expect(api.push).not.toHaveBeenCalled()
  })

  it.each([
    ['DIRECTOR_REVIEW', '厂长确认', 'sample-director-review', []],
    ['APPLICATION_RETURNED', '查看退回原因', 'sample-director-review', []],
    ['WAREHOUSE_PENDING', '仓库核对', 'sample-warehouse-review', []],
    ['PROCUREMENT_PENDING', '查看采购进度', 'sample-warehouse-review', []],
    ['MATERIALS_READY', '查看供料进度', 'sample-warehouse-review', []],
    ['MATERIAL_ISSUE_PENDING', '发起样品领料', 'sample-material-issue', ['samples.edit_sample_materials']],
    ['MATERIAL_ISSUE_REVIEW', '确认实际领料', 'sample-material-issue-confirm', ['samples.review_sample_materials']],
    ['METALWORK_PENDING', '查看', 'sample-detail', []],
    ['CUTTING_PENDING', '查看', 'sample-detail', []],
    ['PRODUCTION_PENDING', '查看', 'sample-detail', []],
  ] as const)('%s 保留原办理入口', async (status, label, name, permissions) => {
    const { items } = await renderMenu({ status }, [...permissions])
    const action = items.find(item => item.text() === label)!
    expect(action).toBeDefined()
    action.vm.$emit('click')
    await flushPromises()
    expect(api.push).toHaveBeenLastCalledWith({ name, params: { sampleId: 'MENU-REQUEST' } })
    expect(items.some(item => item.text() === '查看用料需求')).toBe(true)
  })

  it('材料阶段移除重复填写入口，保留编辑与查看用料需求', async () => {
    const { items } = await renderMenu({ edit_capabilities: complete, application_actions: application }, ['samples.edit_sample_materials'])
    expect(items.slice(0, 2).map(item => item.text())).toEqual(['编辑', '查看'])
    expect(items.some(item => /填写.*需求/.test(item.text()))).toBe(false)
    expect(items.some(item => item.text() === '查看用料需求')).toBe(true)
    items[0]!.vm.$emit('click')
    await flushPromises()
    expect(api.push).toHaveBeenLastCalledWith({ name: 'sample-edit', params: { sampleId: 'MENU-REQUEST' } })
  })

  it.each([true, false])('退回重提保留独立入口并遵守服务端能力：%s', async canResubmit => {
    const { items } = await renderMenu({ status: 'APPLICATION_RETURNED', application_actions: { ...application, can_resubmit: canResubmit }, edit_capabilities: readonly })
    expect(items.slice(0, 2).map(item => item.text())).toEqual(['编辑', '查看'])
    expect(items[0]!.props('disabled')).toBe(true)
    const resubmit = items.find(item => item.text() === '补充并重提')
    expect(Boolean(resubmit)).toBe(canResubmit)
    if (resubmit) {
      resubmit.vm.$emit('click')
      await flushPromises()
      expect(api.push).toHaveBeenLastCalledWith({ path: '/samples/new', query: { editApplication: 'MENU-REQUEST' } })
    }
  })
})

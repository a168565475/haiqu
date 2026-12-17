import { DOMWrapper, flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { apiClient } from '@/api/request'
import ElementPlus, { ElMessage, ElSelect } from 'element-plus'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import MaterialIssueFormView from './MaterialIssueFormView.vue'
import MaterialIssueDetailView from './MaterialIssueDetailView.vue'
import MaterialIssueListView from './MaterialIssueListView.vue'
import MaterialIssuePartitions from '@/components/workshop/MaterialIssuePartitions.vue'
import SewingColorQuantities from '@/components/workshop/SewingColorQuantities.vue'
import type { MaterialIssueProduct, MaterialRequirement } from '@/types/materialIssue'

const route = vi.hoisted(() => ({ name: '', params: {} as Record<string, string>, query: {} as Record<string, string> }))
const api = vi.hoisted(() => ({ list: vi.fn(), options: vi.fn(), products: vi.fn(), requirements: vi.fn(), detail: vi.fn(),
  direct: vi.fn(), directTasks: vi.fn(), push: vi.fn(), replace: vi.fn(),
  create: vi.fn(), update: vi.fn(), submit: vi.fn(), preview: vi.fn(), confirm: vi.fn(), returned: vi.fn() }))
vi.mock('vue-router', () => ({ useRoute: () => route, useRouter: () => ({ push: api.push, replace: api.replace, back: vi.fn() }) }))
vi.mock('@/stores/auth', () => ({ useAuthStore: () => ({ user: { id: 1, is_superuser: true, employee: { id: 'recipient-1' } }, identityReady: true, identityGeneration: 0, identityRequestGeneration: 0, identityVersion: null, hasPermission: () => true }) }))
vi.mock('@/api/materialIssues', async importOriginal => ({
  ...await importOriginal<typeof import('@/api/materialIssues')>(),
  fetchMaterialIssues: api.list,
  issueMaterialsDirectly: api.direct, fetchDirectIssueTasks: api.directTasks,
  fetchMaterialIssueOptions: api.options, fetchEligibleMaterialIssueProducts: api.products,
  fetchMaterialRequirements: api.requirements, fetchMaterialIssue: api.detail,
  createMaterialIssue: api.create, updateMaterialIssue: api.update, submitMaterialIssue: api.submit,
  previewMaterialIssue: api.preview, confirmMaterialIssue: api.confirm, returnMaterialIssue: api.returned,
}))

const semi: MaterialRequirement = {
  stock_mode: 'PUBLIC_V2', requirement_id: 'receiving-bom-line', stock_item_id: 'pool-1', line_type: 'SEMI',
  section_code: 'SEMI', material_number: 'SEMI-1', material_name: '前脚管', material: '铁', specification: '20mm', color: '黑色', unit: '支',
  required_quantity: '100', internal_issued_quantity: '20', outsourcing_issued_quantity: '0', pending_issue_quantity: '10',
  order_remaining: '70', available_stock: '200', max_issue_quantity: '70', bom_version: 1, validation_errors: [],
  completed_craft: '喷塑', warehouse_zone: '半成品仓 / 一楼',
}
const product: MaterialIssueProduct = { id: 'product-1', product_number: 'P001', product_name: '折叠椅', specification: '', color: '黑色', quantity: '100', unit: '套', image_file_id: null }
const carton: MaterialRequirement = {
  ...semi, line_type: 'RAW', section_code: 'PACKAGING', material_name: '外箱', specification: '30 × 40',
  requirement_id: 'actual-carton', stock_item_id: 'carton-stock', unit: '个', conversion_snapshot: { kind: 'CATALOG', integer_required: true },
}
const metalPipe: MaterialRequirement = {
  ...semi, requirement_id: 'pipe', line_type: 'RAW', section_code: 'PROFILE', material_name: '方管', unit: '支',
  required_quantity: '60', internal_issued_quantity: '6', pending_issue_quantity: '6', order_remaining: '48',
  available_stock: '54', max_issue_quantity: '48', conversion_snapshot: { kind: 'PIPE', pieces_per_bar: 6, raw_bar_length_m: '3.05', cutting_length_mm: 500 },
}
function detail(stockMode: 'PUBLIC_V2' | null = 'PUBLIC_V2') {
  return { id: 'issue-1', stock_mode: stockMode || undefined, issue_number: '领料-001', status: 'DRAFT', status_display: '草稿',
    production_task: { id: 'task-1', task_number: '生产001', customer_name: '客户' }, product,
    workshop: { id: 'workshop-1', name: '装配车间' }, recipient: { id: 'recipient-1', name: '领料人' },
    issue_at: '2026-09-28T09:00:00+08:00', remark: '', line_count: 1,
    created_by: { id: 'employee-1', name: '制单人' }, audit_events: [],
    lines: [{ ...semi, stock_mode: stockMode || undefined, id: 'line-1', requested_quantity: '5', issued_quantity: null }],
  }
}
const wrappers: ReturnType<typeof mount>[] = []
const dialogStub = { props: { modelValue: Boolean, title: String }, template: '<section><slot/><slot name="footer"/></section>' }
const partitionsStub = { template: '<div />', methods: { openInitialRawPicker() {} } }
async function formView(renderPartitions = false, realDialog = false) {
  const wrapper = mount(MaterialIssueFormView, { global: { plugins: [ElementPlus, createPinia()],
    stubs: { MaterialIssuePartitions: renderPartitions ? false : partitionsStub, AppWindowDialog: realDialog ? false : dialogStub } } })
  wrappers.push(wrapper); await flushPromises(); return wrapper
}
async function detailView(value = detail()) {
  route.params = { issueId: 'issue-1' }
  api.detail.mockResolvedValue({ data: value, etag: '"issue-1"' })
  const wrapper = mount(MaterialIssueDetailView, { global: { plugins: [ElementPlus], stubs: { AppWindowDialog: dialogStub } } })
  wrappers.push(wrapper); await flushPromises(); return wrapper
}
function tableValue(wrapper: ReturnType<typeof mount>, label: string): string {
  const table = wrapper.findAll('section.detail-table')[1]!
  const index = table.findAll('thead th').findIndex(cell => cell.text() === label)
  expect(index).toBeGreaterThanOrEqual(0)
  return table.findAll('tbody tr')[0]!.findAll('td')[index]!.text()
}
beforeEach(() => {
  vi.resetAllMocks()
  setActivePinia(createPinia())
  vi.spyOn(apiClient, 'get').mockResolvedValue({ data: new File(['png'], 'server-image.png', { type: 'image/png' }), headers: {} })
  vi.stubGlobal('URL', class extends URL { static createObjectURL = vi.fn(() => 'blob:server-image.png'); static revokeObjectURL = vi.fn() })
  route.name = ''
  route.params = {}
  route.query = { production_task_id: 'task-1', product_line_id: 'product-1', schedule_product_id: 'schedule-product-1', plan_category: 'ASSEMBLY' }
  api.options.mockResolvedValue({ production_tasks: [{ id: 'task-1', task_number: '生产001', customer_name: '客户' }],
    workshops: [{ id: 'workshop-1', name: '装配车间' }], recipients: [{ id: 'recipient-1', name: '领料人', workshop_id: 'workshop-1' }] })
  api.products.mockResolvedValue([product])
  api.requirements.mockResolvedValue({ items: [structuredClone(semi)], blockers: [] })
})
afterEach(() => { wrappers.splice(0).forEach(wrapper => wrapper.unmount()); vi.restoreAllMocks(); vi.unstubAllGlobals() })

describe('领料产品展示', () => {
  it('装配原料、包材和共用管材同一弹窗选择，包材保留实领数，只提交一单', async () => {
    route.query = { production_task_id: 'task-1', plan_category: 'ASSEMBLY', issue_scope: 'TASK_ASSEMBLY' }
    api.requirements.mockResolvedValue({ items: [
      { ...semi, line_type: 'RAW', requirement_id: 'rivets', stock_item_id: 'raw', material_name: '铆钉',
        section_code: 'HARDWARE', unit: '个', quantity_per_set: '4' },
      { ...carton, quantity_per_set: '1' },
      { ...semi, part_names: ['前脚管'], quantity_per_set: '2', color: '银灰' },
      { ...semi, part_names: ['前脚管'], requirement_id: 'white', stock_item_id: 'white', color: '白色' },
      { ...semi, part_names: ['前脚管'], requirement_id: 'long', stock_item_id: 'long', specification: '圆管 16 × 0.7 · 990 mm', color: '银灰',
        conversion_snapshot: { kind: 'PUBLIC_SEMI', public_identity: { identity_key: 'long', identity_snapshot: { semi_kind: 'PIPE' } } },
        bom_attributes: [{ key: 'specification', label: '规格', value: '16' }] },
    ], blockers: [], products: [product, { ...product, id: 'blue', color: '蓝色' }] })
    api.create.mockResolvedValue({ data: { id: 'draft' }, etag: 'v1' })
    api.submit.mockResolvedValue({ data: { id: 'draft' }, etag: 'v2' })
    const view = await formView(true)
    expect(view.text()).not.toContain('合并领管材')
    expect(api.products).not.toHaveBeenCalled()
    expect(view.getComponent(dialogStub).props('modelValue')).toBe(true)
    await view.get('[data-material-name="铆钉"]').trigger('click')
    await view.get('[data-material-name="外箱"]').trigger('click')
    const types = view.findAll('[aria-label="领料类别"] input[type="radio"]')
    await types[1]!.setValue(true)
    const pipeTable = view.get('.selector-content [data-section="PIPE"]')
    expect(pipeTable.text()).toContain('规格 / 壁厚 / 下料长')
    expect(pipeTable.text()).toContain('喷塑颜色')
    expect(view.find('.color-filter').exists()).toBe(false)
    const rows = pipeTable.findAll('.candidate-table tbody tr')
    expect(rows).toHaveLength(3)
    expect(rows[0]!.text()).toContain('银灰')
    expect(rows[1]!.text()).toContain('白色')
    expect(rows[2]!.text()).toContain('990 mm')
    await rows[0]!.get('button').trigger('click')
    expect(view.get('.picker-tip').text()).toContain('已选 3 项')
    await view.findAll('button').find(b => b.text() === '加入本次领料')!.trigger('click')
    await view.get('input[aria-label="外箱申请数量"]').setValue('2')
    await view.get('input[aria-label="按订单"]').setValue('3')
    const values = () => view.findAll<HTMLInputElement>('.quantity-input input').map(el => el.element.value)
    expect(values()).toEqual(['12', '2', ''])
    await view.get('#issue-pipe-sets').setValue('4')
    expect(values()).toEqual(['12', '2', '8'])
    await view.get('.form-action-footer .el-button--primary').trigger('click')
    await flushPromises()
    expect(api.create).toHaveBeenCalledExactlyOnceWith(expect.objectContaining({
      issue_scope: 'TASK_ASSEMBLY', reference_set_count: 3, assembly_set_counts: { pipe: 4, sewing: [] }, lines: [
        { requirement_id: 'rivets', requested_quantity: '12' },
        { requirement_id: 'actual-carton', requested_quantity: '2' },
        { requirement_id: 'receiving-bom-line', requested_quantity: '8' },
      ],
    }))
    expect(api.submit).toHaveBeenCalledExactlyOnceWith('draft', 'v1')
  })

  it('装配草稿分别还原原料、管材和车缝参考数量，重开不覆盖人工调整', async () => {
    route.query = {}
    const navy = { id: 'navy', label: '藏青', quantity_per_set: '1' }
    const rows: MaterialRequirement[] = [
      { ...semi, line_type: 'RAW', requirement_id: 'raw', material_name: '铆钉', quantity_per_set: '4' },
      { ...semi, quantity_per_set: '2' },
      { ...semi, requirement_id: 'seat', material_name: '椅面', product_color_option: navy, product_color_options: [navy] },
    ]
    const saved = { ...detail(), issue_scope: 'TASK_ASSEMBLY', plan_category: 'ASSEMBLY', reference_set_count: 10,
      assembly_set_counts: { pipe: 8, sewing: [{ product_line_id: 'navy', label: '藏青', count: 6 }] }, line_count: 3,
      lines: rows.map((row, i) => ({ ...row, stock_mode: 'PUBLIC_V2' as const, id: row.requirement_id,
        requested_quantity: ['39', '14', '5'][i]!, issued_quantity: null })) }
    const read = await detailView(saved)
    expect(read.text()).toContain('原材料 10、管材 8、车缝藏青 6')
    api.requirements.mockResolvedValue({ items: rows, blockers: [] })
    const view = await formView(true)
    expect(view.findAll<HTMLInputElement>('.reference-set-field input[inputmode=numeric]').map(i => i.element.value)).toEqual(['10', '8', '6'])
    const values = () => view.findAll<HTMLInputElement>('.quantity-input input').map(i => i.element.value)
    expect(values()).toEqual(['39', '14', '5'])
    await view.get('#issue-pipe-sets').setValue('0')
    await view.findAll('button').find(b => b.text() === '保存草稿')!.trigger('click')
    expect(api.update).not.toHaveBeenCalled()
    await view.get('#issue-pipe-sets').setValue('7')
    await view.get('#issue-reference-sets').setValue('12')
    expect(values()).toEqual(['48', '14', '5'])
    await view.get('input[aria-label="车缝按订单"]').setValue('9')
    expect(values()).toEqual(['48', '14', '9'])
  })

  it('装配混选两色专用辅料时只算共用项，不能用车缝数量推算辅料', async () => {
    route.query = { production_task_id: 'task-1', plan_category: 'ASSEMBLY', issue_scope: 'TASK_ASSEMBLY' }
    const colors = ['藏青', '深灰'].map((label, i) => ({ id: 'p-' + i, label, quantity_per_set: '5.95' }))
    const raw = { ...semi, line_type: 'RAW', section_code: 'AUXILIARY', unit: '米' }
    api.requirements.mockResolvedValue({ blockers: [], items: [
      ...colors.map(o => ({ ...raw, material_name: '包边带', requirement_id: o.id, product_color_options: [o] })),
      { ...raw, requirement_id: 'rope', material_name: '袋口绳', quantity_per_set: '0.71' },
      { ...raw, requirement_id: 'unrated', material_name: '缺用量' },
    ] })
    const view = await formView(true)
    for (const row of view.findAll('[data-material-name]')) await row.trigger('click')
    await view.findAll('button').find(b => b.text() === '完成选择')!.trigger('click')
    await view.get('#issue-reference-sets').setValue('10')
    expect(view.findAll<HTMLInputElement>('.quantity-input input').map(i => i.element.value || i.element.placeholder))
      .toEqual(['单色专用，手填', '单色专用，手填', '7.1', '缺单套用量，手填'])
  })

  it('旧管材链接进入装配生产领料，只有管材时直接打开半成品，不能超库存', async () => {
    route.query = { production_task_id: 'task-1', plan_category: 'ASSEMBLY', assembly_tubes: '1' }
    api.requirements.mockResolvedValue({ items: [{ ...semi, part_names: ['前脚管'], quantity_per_set: '2' }], blockers: [] })
    const view = await formView(true)
    expect(api.requirements).toHaveBeenCalledWith('task-1', '', 'workshop-1', undefined, undefined, 'TASK_ASSEMBLY')
    expect(view.getComponent(dialogStub).props('modelValue')).toBe(true)
    expect(view.text()).not.toContain('合并领管材')
    await view.get('.candidate-table tbody tr button').trigger('click')
    await view.findAll('button').find(b => b.text() === '加入本次领料')!.trigger('click')
    expect(view.find('#issue-reference-sets').exists()).toBe(false)
    await view.get('#issue-pipe-sets').setValue('36')
    expect(view.get<HTMLInputElement>('.quantity-input input').element.value).toBe('72')
    await view.get('.form-action-footer .el-button--primary').trigger('click')
    await flushPromises()
    expect(api.create).not.toHaveBeenCalled()
  })

  it.each(['PUBLIC_V2', null] as const)('待审%s超过BOM参考但可用库存足够时不报无法出库', async stockMode => {
    const value = detail(stockMode)
    value.status = 'PENDING_REVIEW'
    Object.assign(value.lines[0]!, { requested_quantity: '80', order_remaining: '0', available_stock: '200', max_issue_quantity: '100' })
    const wrapper = await detailView(value)
    expect(wrapper.find('.error-banner').exists()).toBe(false)
    expect(wrapper.text()).not.toContain('超过订单可领数量')
  })

  it('待审数量未超过物理余额但超过扣占用后的可用库存时提示阻断', async () => {
    const value = detail()
    value.status = 'PENDING_REVIEW'
    Object.assign(value.lines[0]!, { requested_quantity: '80', available_stock: '200', max_issue_quantity: '60' })
    const wrapper = await detailView(value)
    expect(wrapper.get('.error-banner').text()).toContain('扣除其他占用后可领 60')
    expect(wrapper.get('.error-banner').text()).not.toContain('订单可领数量')
  })
  it.each([
    { specification_display: '47*55*79', color: '酒红色', material: 'PE', expected: ['47*55*79', '酒红色', 'PE'] },
    { specification_display: '', color: '', material: '', expected: ['—', '—', '—'] },
  ])('列表规格颜色材质分别显示，空值不回退拼接属性', async ({ expected, ...fields }) => {
    route.query = {}
    api.list.mockResolvedValue({ data: [{ ...detail(), product: { ...product, specification: '47*55*79；颜色：酒红色；材质：PE', ...fields } }], meta: { total: 1 } })
    const wrapper = mount(MaterialIssueListView, { global: { plugins: [ElementPlus] } })
    wrappers.push(wrapper)
    await flushPromises()
    const headers = wrapper.findAll('thead th').map(cell => cell.text())
    const cells = wrapper.findAll('tbody tr')[0]!.findAll('td')
    expect(headers.slice(headers.indexOf('产品'), headers.indexOf('车间') + 1)).toEqual(['产品', '规格', '颜色', '材质', '车间'])
    expect(cells[headers.indexOf('发起来源')]!.text()).toBe('车间发起')
    expect(cells[headers.indexOf('产品')]!.text()).toBe('折叠椅')
    expect(['规格', '颜色', '材质'].map(label => cells[headers.indexOf(label)]!.text())).toEqual(expected)
  })

  it('整单领料单列发起来源，按真实款色逐列去重，历史空单保留领料方式', async () => {
    route.query = {}
    const chair = { product_name: '扶手椅', specification: '52×52', color: '宝蓝', material: '钢管' }
    const base = { ...detail(), product: null }
    api.list.mockResolvedValue({ data: [
      { ...base, id: 'one', is_warehouse_direct: true, issue_scope: 'TASK_METAL',
        product_summary: [chair, { ...chair, color: ' 大红 ' }, { ...chair, color: '大红', material: '' }] },
      { ...base, id: 'two', is_warehouse_direct: false, issue_scope: 'TASK_ASSEMBLY', product_summary: [
        chair, { product_name: '行军床', specification: '190×63', color: '宝蓝', material: '涤纶布' }] },
      { ...base, id: 'three', issue_scope: 'TASK_SEWING', product_summary: [] },
      { ...base, id: 'four', assembly_products: [{ label: '旧款标签' }], product_summary: [chair] },
    ], meta: { total: 4 } })
    const view = mount(MaterialIssueListView, { global: { plugins: [ElementPlus] } })
    wrappers.push(view)
    await flushPromises()
    const headers = view.findAll('thead th').map(cell => cell.text())
    const labels = ['发起来源', '产品', '规格', '颜色', '材质']
    expect(headers.slice(headers.indexOf('状态') + 1, headers.indexOf('车间'))).toEqual(labels)
    expect(view.findAll('tbody tr').map(row => labels.map(label => row.findAll('td')[headers.indexOf(label)]!.text()))).toEqual([
      ['仓库发起', '扶手椅 · 整单管材', '52×52', '宝蓝、大红', '钢管'],
      ['车间发起', '扶手椅、行军床 · 装配整单领料', '52×52、190×63', '宝蓝', '钢管、涤纶布'],
      ['车间发起', '车缝整单领料', '—', '—', '—'],
      ['车间发起', '扶手椅', '52×52', '宝蓝', '钢管'],
    ])
  })

  it('新增和详情使用领料图片接口，不依赖排产查看权限', async () => {
    const imageProduct = { ...product, image_file_id: 'image-1' }
    api.products.mockResolvedValue([imageProduct])
    const form = await formView()
    const detailPage = await detailView({ ...detail(), product: imageProduct })
    for (const wrapper of [form, detailPage]) {
      const image = wrapper.find('.product-preview img')
      expect(image.attributes('src')).toBe('blob:server-image.png')
      expect(apiClient.get).toHaveBeenCalledWith(expect.stringContaining('/api/v1/material-issues/product-images/task-1/image-1/'), expect.objectContaining({ responseType: 'blob', signal: expect.any(AbortSignal) }))
      expect(image.classes()).not.toContain('is-placeholder')
    }
  })
})

describe('公共库存领料按接收订单提交', () => {
  it.each([['SEWING', '车缝车间'], ['ASSEMBLY', '装配车间']])('%s 的套数换算只作用于选中行，保存时保留人工调整', async (category, workshop) => {
    route.query.plan_category = category!
    api.products.mockResolvedValue([{ ...product, unit: '把' }])
    api.options.mockResolvedValue({ production_tasks: [{ id: 'task-1' }], workshops: [{ id: 'workshop-1', name: workshop }], recipients: [] })
    const piece = { ...semi, material_name: '座面裁片', unit: '片', quantity_per_set: '2', max_issue_quantity: '750' }
    const zipper = { ...semi, line_type: 'RAW', requirement_id: 'zipper', material_name: '拉链', unit: '条', quantity_per_set: '1', max_issue_quantity: '500' }
    api.requirements.mockResolvedValue({ items: [piece, zipper], blockers: [] })
    api.create.mockResolvedValue({ data: { id: 'issue-1' }, etag: '"draft"' })
    const wrapper = await formView(true)
    expect(wrapper.getComponent(dialogStub).props()).toMatchObject({ modelValue: true, title: '添加原材料' })
    wrapper.getComponent(dialogStub).vm.$emit('update:modelValue', false)
    await flushPromises()
    expect(wrapper.getComponent(dialogStub).props('modelValue')).toBe(false)
    const pick = async (partition: string, confirm: string) => {
      await wrapper.get(`[data-testid="${partition}-partition"] header button`).trigger('click')
      await wrapper.get('.candidate-table tbody tr').trigger('click')
      await wrapper.findAll('button').find(button => button.text() === confirm)!.trigger('click')
    }
    await pick('semi', '加入本次领料')
    const actions = wrapper.get('[data-testid="raw-partition"] .raw-actions')
    expect(actions.get('button').text()).toContain('添加原材料')
    expect(actions.get('.reference-set-field').text()).toBe('按订单把')
    await actions.get('input[aria-label="按订单"]').setValue('400')
    const pieceInput = wrapper.get<HTMLInputElement>('input[aria-label="座面裁片半成品申请数量"]')
    expect(pieceInput.element.value).toBe('800')
    expect(pieceInput.attributes('aria-invalid')).toBe('true')
    const tooltip = wrapper.get('[data-testid="semi-partition"] .quantity-input')
    await tooltip.trigger('mouseenter')
    await vi.waitFor(() => expect(document.body.textContent).toContain('需 800 片，当前可领 750 片，还差 50 片'))
    await pieceInput.setValue('750')
    expect(pieceInput.attributes('aria-invalid')).toBe('false')
    await pick('raw', '完成选择')
    expect(wrapper.get<HTMLInputElement>('input[aria-label="拉链申请数量"]').element.value).toBe('400')
    expect(pieceInput.element.value).toBe('750')
    await wrapper.findAll('button').find(button => button.text() === '保存草稿')!.trigger('click')
    await flushPromises()
    expect(api.create).toHaveBeenCalledWith(expect.objectContaining({
      reference_set_count: 400, lines: [
        { requirement_id: piece.requirement_id, requested_quantity: '750' }, { requirement_id: 'zipper', requested_quantity: '400' },
      ],
    }))
  })

  it('无计划参数编辑时用原单工序，显示参考套数和保存的人工数量', async () => {
    route.query = {}
    const saved = { ...detail(), product: { ...product, unit: '把' }, plan_category: 'ASSEMBLY', reference_set_count: 400 }
    saved.lines[0]!.requested_quantity = '750'
    const detailPage = await detailView(saved)
    expect(detailPage.text()).toContain('本次参考数量400 把')
    api.requirements.mockResolvedValue({ items: [{ ...semi, quantity_per_set: '2' }], blockers: [] })
    const wrapper = await formView(true)
    expect(wrapper.get<HTMLInputElement>('input[aria-label="按订单"]').element.value).toBe('400')
    expect(wrapper.get<HTMLInputElement>('input[aria-label="前脚管半成品申请数量"]').element.value).toBe('750')
    await wrapper.get('input[aria-label="按订单"]').setValue('300')
    expect(wrapper.get<HTMLInputElement>('input[aria-label="前脚管半成品申请数量"]').element.value).toBe('600')
  })
  it('五金缺用量时明示被排除的材料，复核后只提交填写的合格原料', async () => {
    const detail = '五金件第4行 长铁片 450*15*1.5，缺少用量。'
    api.requirements.mockResolvedValue({
      items: [{ ...semi, material_name: '三角铁片', requirement_id: 'valid', line_type: 'RAW', section_code: 'HARDWARE', unit: '个' }],
      blockers: [{ code: 'CATALOG_SOURCE_INVALID', section_code: 'HARDWARE', excluded_from_issue: true, detail }],
    })
    const wrapper = await formView()
    const vm = wrapper.vm as any
    vm.form.recipient_workshop_employee_id = 'recipient-1'
    vm.selected.valid = '4'
    expect(wrapper.get('.requirement-warning').text()).toContain(detail)
    expect(wrapper.text()).toContain('其他材料可正常申请')
    expect(await vm.confirmOrderQuantities()).toBe(true)
    expect(vm.payload().lines).toEqual([{ requirement_id: 'valid', requested_quantity: '4' }])
    api.requirements.mockResolvedValue({ items: [], blockers: [] })
    expect(await vm.confirmOrderQuantities()).toBe(false)
  })
  it.each([
    { section: 'SEMI', allowed: true, title: '仅半成品属性缺漏仍允许合格原材料提交' },
    { section: 'ACCESSORY', allowed: false, title: '原材料未解析继续阻止原材料提交' },
  ])('$title', async ({ section, allowed }) => {
    api.requirements.mockResolvedValue({
      items: [{ ...semi, requirement_id: 'raw-accessory', line_type: 'RAW', section_code: 'ACCESSORY', unit: '件' }],
      blockers: [{ code: 'INVALID_BOM', section_code: section, detail: 'BOM 属性缺漏' }],
    })
    const wrapper = await formView()
    const vm = wrapper.vm as any
    vm.form.recipient_workshop_employee_id = 'recipient-1'
    vm.selected['raw-accessory'] = '5'
    if (allowed) expect(vm.validate()).toBe('')
    else expect(vm.validate()).toContain('未解析原材料')
  })

  it('PUBLIC_V2半成品只提交接收BOM需求行，不拆来源余额', async () => {
    api.requirements.mockResolvedValue({ items: [{ ...semi, semi_balance_allocations: [
      { balance_id: 'other-order-source-a', max_issue_quantity: '2' },
      { balance_id: 'other-order-source-b', max_issue_quantity: '3' },
    ] }], blockers: [] })
    const wrapper = await formView()
    const vm = wrapper.vm as any
    vm.selected['receiving-bom-line'] = '5'
    expect(vm.payload().lines).toEqual([{ requirement_id: 'receiving-bom-line', requested_quantity: '5' }])
    expect(api.requirements).toHaveBeenCalledWith('task-1', 'product-1', 'workshop-1', undefined, 'ASSEMBLY')
    expect(api.create).not.toHaveBeenCalled()
  })

  it('裁剪申请数量为零或空白时保留选择但不生成领料明细', async () => {
    route.query.plan_category = 'CUTTING'
    api.options.mockResolvedValue({ production_tasks: [{ id: 'task-1' }], workshops: [{ id: 'workshop-1', name: '车缝车间' }], recipients: [] })
    const fabric = { ...semi, line_type: 'RAW', section_code: 'FABRIC', material_name: '靠背面料', unit: '米' }
    api.requirements.mockResolvedValue({ items: [
      fabric,
      { ...fabric, requirement_id: 'receiving-bom-line-2', material_name: '座面面料' },
      { ...fabric, requirement_id: 'receiving-bom-line-3', material_name: '侧袋面料' },
    ], blockers: [] })
    const wrapper = await formView()
    const vm = wrapper.vm as any
    vm.form.recipient_workshop_employee_id = 'recipient-1'
    vm.selected['receiving-bom-line'] = '0'
    vm.selected['receiving-bom-line-2'] = ''
    vm.selected['receiving-bom-line-3'] = '5'

    expect(vm.payload().lines).toEqual([{ requirement_id: 'receiving-bom-line-3', requested_quantity: '5' }])
    expect(vm.validate()).toBe('')

    vm.selected['receiving-bom-line-3'] = '0'
    expect(vm.payload().lines).toEqual([])
    expect(vm.validate()).toContain('至少填写一项大于 0 的领料数量')
  })

  it('按套领料有一项缺单套用量时提示补填，防止保存或提交时漏掉所选材料', async () => {
    const manual = { ...semi, requirement_id: 'manual', material_name: '挂钩', quantity_per_set: null }
    api.requirements.mockResolvedValue({ items: [{ ...semi, quantity_per_set: '1' }, manual], blockers: [] })
    const wrapper = await formView(true)
    const vm = wrapper.vm as any
    vm.selected[semi.requirement_id] = ''
    vm.selected.manual = ''
    await wrapper.get('input[aria-label="按订单"]').setValue('5')
    const input = wrapper.get('input[aria-label="挂钩半成品申请数量"]')
    expect(input.attributes('placeholder')).toContain('手填')
    const warning = vi.spyOn(ElMessage, 'warning')
    for (const [quantity, action] of [['', '保存草稿'], ['0', '提交仓库审核']]) {
      await input.setValue(quantity)
      await wrapper.findAll('button').find(button => button.text() === action)!.trigger('click')
      expect(warning).toHaveBeenLastCalledWith(expect.stringContaining('挂钩：请填写'))
      expect(api.create).not.toHaveBeenCalled()
    }
  })

  it('缺少stock_mode的旧候选仍按既有余额分配提交', async () => {
    api.requirements.mockResolvedValue({ items: [{ ...semi, stock_mode: undefined, semi_balance_allocations: [
      { balance_id: 'legacy-a', max_issue_quantity: '2' }, { balance_id: 'legacy-b', max_issue_quantity: '8' },
    ] }], blockers: [] })
    const wrapper = await formView()
    const vm = wrapper.vm as any
    vm.selected['receiving-bom-line'] = '5'
    expect(vm.payload().lines).toEqual([{ requirement_id: 'legacy-a', requested_quantity: '2' }, { requirement_id: 'legacy-b', requested_quantity: '3' }])
  })

  it('旧库存草稿无法拆分全部申请时保留输入并提示缺口', async () => {
    const legacy = { ...semi, stock_mode: undefined, quantity_per_set: '2', max_issue_quantity: '750',
      semi_balance_allocations: [{ balance_id: 'legacy-a', max_issue_quantity: '750' }] }
    api.requirements.mockResolvedValue({ items: [legacy], blockers: [] })
    const wrapper = await formView(true)
    const vm = wrapper.vm as any
    vm.selected[legacy.requirement_id] = ''
    await wrapper.get('input[aria-label="按订单"]').setValue('400')
    const warning = vi.spyOn(ElMessage, 'warning')
    await wrapper.findAll('button').find(button => button.text() === '保存草稿')!.trigger('click')
    expect(warning).toHaveBeenLastCalledWith(expect.stringContaining('还差 50 支'))
    expect(vm.selected[legacy.requirement_id]).toBe('800')
    expect(api.create).not.toHaveBeenCalled()
  })

  it('编辑公共库存单加载需求携带已读取的issue_id并按接收行回填', async () => {
    route.params = { issueId: 'issue-1' }
    api.detail.mockResolvedValue({ data: detail(), etag: '"issue-1"' })
    const wrapper = await formView()
    const vm = wrapper.vm as any
    expect(api.requirements).toHaveBeenCalledWith('task-1', 'product-1', 'workshop-1', 'issue-1', 'ASSEMBLY')
    expect(vm.selected['receiving-bom-line']).toBe('5')
    expect(vm.editLoadComplete).toBe(true)
  })

  it('旧单编辑仍按旧余额映射回聚合行，不转换为公共领料', async () => {
    route.params = { issueId: 'issue-1' }
    const old = detail(null)
    old.lines[0]!.requirement_id = 'legacy-a'
    api.detail.mockResolvedValue({ data: old, etag: '"issue-1"' })
    api.requirements.mockResolvedValue({ items: [{ ...semi, stock_mode: undefined,
      semi_balance_allocations: [{ balance_id: 'legacy-a', max_issue_quantity: '8' }] }], blockers: [] })
    const wrapper = await formView()
    const vm = wrapper.vm as any
    expect(vm.selected['receiving-bom-line']).toBe('5')
    expect(vm.payload().lines).toEqual([{ requirement_id: 'legacy-a', requested_quantity: '5' }])
    expect(api.requirements).toHaveBeenCalledWith('task-1', 'product-1', 'workshop-1', 'issue-1', 'ASSEMBLY')
  })
})

describe('提交仓库审核时核对本产品剩余需求', () => {
  const fabric = { ...semi, line_type: 'RAW' as const, section_code: 'FABRIC', material_name: '蓝色面料', unit: '米',
    order_remaining: '9', product_order_remaining: '1.2345', max_issue_quantity: '20' }
  const saved = { data: { id: 'issue-1' }, etag: '"saved"' }

  async function filledForm(rows: MaterialRequirement[], quantities: string[]) {
    api.requirements.mockResolvedValue({ items: rows, blockers: [] })
    api.create.mockResolvedValue(saved)
    api.update.mockResolvedValue(saved)
    api.submit.mockResolvedValue(saved)
    const wrapper = await formView(false, true)
    const vm = wrapper.vm as any
    vm.form.recipient_workshop_employee_id = 'recipient-1'
    rows.forEach((row, i) => { vm.selected[row.requirement_id] = quantities[i] })
    return wrapper
  }
  async function clickForm(wrapper: ReturnType<typeof mount>, text: string) {
    await wrapper.findAll('button').find(button => button.text() === text)!.trigger('click')
    await flushPromises()
  }
  function currentDialog() {
    const boxes = document.body.querySelectorAll<HTMLElement>('.app-window-dialog[aria-label*="领料超出"]')
    expect(boxes).toHaveLength(1)
    return new DOMWrapper(boxes[0]!)
  }
  const expectNoReview = () => expect(document.body.querySelector('.app-window-dialog[aria-label*="领料超出"], .el-message-box')).toBeNull()

  it('金工原管显示按根可领，零碎根数不写入，整根由系统换算提交', async () => {
    route.query.plan_category = 'METAL'
    api.options.mockResolvedValue({ production_tasks: [{ id: 'task-1', task_number: '生产001', customer_name: '客户' }],
      workshops: [{ id: 'workshop-1', name: '金工车间' }], recipients: [
        { id: 'recipient-2', name: '其他员工', workshop_id: 'workshop-1' },
        { id: 'recipient-1', name: '登录员工', workshop_id: 'workshop-1' },
      ] })
    api.requirements.mockResolvedValue({ items: [metalPipe], blockers: [] })
    api.create.mockResolvedValue(saved)
    api.submit.mockResolvedValue(saved)
    const wrapper = await formView(true)
    const vm = wrapper.vm as any
    expect(vm.form.recipient_workshop_employee_id).toBe('recipient-1')
    expect(wrapper.find('[data-testid="semi-partition"]').exists()).toBe(false)
    vm.selected.pipe = '0'
    await flushPromises()
    const table = wrapper.get('[data-testid="raw-partition"]')
    const headers = table.findAll('thead th').map(cell => cell.text())
    const cells = table.get('tbody tr').findAll('td')
    expect(cells[headers.indexOf('单位')]!.text()).toBe('根')
    expect(cells[headers.indexOf('原管长度')]!.text()).toBe('3.05 m')
    expect(cells[headers.indexOf('切割长度')]!.text()).toBe('500 mm')
    expect(cells[headers.indexOf('本次可领')]!.text()).toBe('8')
    const input = table.get('input[aria-label="方管申请数量"]')
    await input.setValue('1.5')
    expect(table.get('.quantity-input').classes()).toContain('is-rule-error')
    const warning = vi.spyOn(ElMessage, 'warning')
    await clickForm(wrapper, '保存草稿')
    expect(warning).toHaveBeenLastCalledWith(expect.stringContaining('整根数'))
    expect(api.create).not.toHaveBeenCalled()
    await input.setValue('9')
    await clickForm(wrapper, '提交仓库审核')
    expect(warning).toHaveBeenLastCalledWith(expect.stringContaining('超过当前可领上限'))
    expect(api.create).not.toHaveBeenCalled()
    await input.setValue('3')
    await clickForm(wrapper, '提交仓库审核')
    expect(api.create).toHaveBeenCalledExactlyOnceWith(expect.objectContaining({
      recipient_workshop_employee_id: 'recipient-1', lines: [{ requirement_id: 'pipe', requested_quantity: '18' }],
    }))
    expect(api.submit).toHaveBeenCalledExactlyOnceWith('issue-1', saved.etag)
  })

  it.each([
    { category: 'CUTTING', showSemi: false },
    { category: 'SEWING', showSemi: true },
  ])('$category 按计划类型展示半成品，领料人限定在当前车间', async ({ category, showSemi }) => {
    route.query.plan_category = category
    api.options.mockResolvedValue({ production_tasks: [{ id: 'task-1', task_number: '生产001', customer_name: '客户' }],
      workshops: [{ id: 'workshop-1', name: '车缝车间' }], recipients: [
        { id: 'recipient-2', name: '本车间员工', workshop_id: 'workshop-1' },
        { id: 'recipient-1', name: '登录员工', workshop_id: 'other-workshop' },
      ] })
    const wrapper = await formView(true)
    expect(wrapper.find('[data-testid="raw-partition"]').exists()).toBe(true)
    expect(wrapper.getComponent(dialogStub).props('modelValue')).toBe(false)
    expect(wrapper.find('[data-testid="semi-partition"]').exists()).toBe(showSemi)
    expect((wrapper.vm as any).form.recipient_workshop_employee_id).toBe('')
  })

  it('金工旧草稿读取原单根数，保存时保留原单和待扣数量', async () => {
    route.params = { issueId: 'issue-1' }
    api.detail.mockResolvedValue({
      data: { ...detail(), workshop: { id: 'workshop-1', name: '金工车间' },
        lines: [{ ...metalPipe, id: 'line-1', requested_quantity: '12.0000', issued_quantity: null }] }, etag: '"original"',
    })
    api.requirements.mockResolvedValue({ items: [metalPipe], blockers: [] })
    api.update.mockResolvedValue(saved)
    const wrapper = await formView(true)
    expect(wrapper.getComponent(dialogStub).props('modelValue')).toBe(false)
    expect(wrapper.get<HTMLInputElement>('input[aria-label="方管申请数量"]').element.value).toBe('2')
    await clickForm(wrapper, '保存草稿')
    expect(api.update).toHaveBeenCalledExactlyOnceWith('issue-1', expect.objectContaining({
      lines: [{ requirement_id: 'pipe', requested_quantity: '12' }],
    }), '"original"')
  })

  it.each([
    { requested: '1.2344', remaining: '1.2345' },
    { requested: '1.2345', remaining: '1.2345' },
    { requested: '10', remaining: null },
  ])('填 $requested、产品需求 $remaining 时直接提交一次', async ({ requested, remaining }) => {
    const wrapper = await filledForm([{ ...fabric, product_order_remaining: remaining }], [requested])
    await clickForm(wrapper, '提交仓库审核')
    expectNoReview()
    expect(api.create).toHaveBeenCalledOnce()
    expect(api.submit).toHaveBeenCalledExactlyOnceWith('issue-1', saved.etag)
  })

  it('提交前按最新产品需求提示，返回保留输入，再次确认只提交一次', async () => {
    const pipe = { ...semi, line_type: 'RAW' as const, section_code: 'PIPE', requirement_id: 'pipe',
      material_name: '上下脚', unit: '支', order_remaining: '8', max_issue_quantity: '60',
      conversion_snapshot: { kind: 'PIPE', pieces_per_bar: 6, raw_bar_length_m: '3' } }
    const wrapper = await filledForm([{ ...fabric, product_order_remaining: '5' }, pipe], ['1.2346', '12'])
    api.requirements.mockResolvedValue({ items: [pipe, fabric], blockers: [] })
    await clickForm(wrapper, '提交仓库审核')
    await clickForm(wrapper, '提交仓库审核')
    const box = currentDialog()
    expect(box.text()).toContain('领料超出本产品需求')
    expect(box.findAll('tbody tr.el-table__row')).toHaveLength(2)
    const content = box.text().replace(/\s/g, '')
    for (const value of ['蓝色面料', '1.2345', '1.2346', '0.0001', '上下脚', '12支', '8支', '4支']) expect(content).toContain(value)
    expect(api.create).not.toHaveBeenCalled()
    expect(api.submit).not.toHaveBeenCalled()
    await box.findAll('button').find(button => button.text() === '返回修改')!.trigger('click')
    await flushPromises()
    expect((wrapper.vm as any).selected).toMatchObject({ [fabric.requirement_id]: '1.2346', pipe: '12' })
    expect(api.create).not.toHaveBeenCalled()
    expect(api.update).not.toHaveBeenCalled()
    expect(api.submit).not.toHaveBeenCalled()
    await clickForm(wrapper, '提交仓库审核')
    await currentDialog().findAll('button').find(button => button.text() === '确认提交')!.trigger('click')
    await flushPromises()
    expect(api.create).toHaveBeenCalledOnce()
    expect(api.submit).toHaveBeenCalledExactlyOnceWith('issue-1', saved.etag)
  })

  it('裁剪整单只列超领项，材质、规格、颜色和三列数量分别显示，关闭不提交', async () => {
    route.query = { production_task_id: 'task-1', plan_category: 'CUTTING', issue_scope: 'TASK_CUTTING' }
    api.options.mockResolvedValue({ production_tasks: [{ id: 'task-1', task_number: 'HT-001' }],
      workshops: [{ id: 'workshop-1', name: '车缝车间' }],
      recipients: [{ id: 'recipient-1', name: '领料人', workshop_id: 'workshop-1' }] })
    const cloth: MaterialRequirement = {
      ...fabric, material_name: '布料', color: '测试色卡 / 3# / 藏青', specification: '藏青 / 1.5 / PE / 300*300D',
      material_catalog_id: 'fabric-1', material_selection_snapshot: {
        schema_version: 1, catalog_id: 'fabric-1', catalog_version: 'v1', name: '布料', category_key: 'FABRIC', template_key: 'FABRIC',
        scope: 'BASE', processing_state: 'RAW', processing_stage: 'RAW', unit_id: 'm', unit_name: '米', display_name: '布料',
        attributes: { color: '藏青', width: '1.5', material: 'PE', fabric_spec: '300*300D' },
      },
      product_order_remaining: '955.8', max_issue_quantity: '1200', available_stock: '1200',
    }
    const other = { ...cloth, requirement_id: 'other', stock_item_id: 'pool-2', material_name: '网布' }
    const wrapper = await filledForm([cloth, other], ['1000', '955.8'])
    await clickForm(wrapper, '提交仓库审核')
    const box = currentDialog()
    expect(box.attributes('aria-label')).toContain('HT-001')
    expect(box.findAll('th .cell').map(cell => cell.text())).toEqual(['品名', '材质', '规格', '颜色', '剩余需求', '本次领取', '超出数量'])
    expect(box.findAll('tbody tr.el-table__row td').map(cell => cell.text())).toEqual([
      '布料', 'PE', '门幅1.5 / 300*300D', '测试色卡 / 3# / 藏青', '955.8 米', '1000 米', '44.2 米',
    ])
    await box.get('button[aria-label="关闭"]').trigger('click')
    await flushPromises()
    expectNoReview()
    expect((wrapper.vm as any).selected[cloth.requirement_id]).toBe('1000')
    expect(api.create).not.toHaveBeenCalled()
    expect(api.submit).not.toHaveBeenCalled()
  })

  it('仓库直接领料确认超量后进入出库预览，不自动扣库', async () => {
    route.name = 'material-issue-direct-new'
    route.query = { production_task_id: 'task-1', workshop_id: 'workshop-1', plan_category: 'ASSEMBLY', issue_scope: 'TASK_ASSEMBLY' }
    const wrapper = await filledForm([fabric], ['2'])
    await clickForm(wrapper, '出库预览')
    await currentDialog().findAll('button').find(button => button.text() === '继续核对')!.trigger('click')
    await flushPromises()
    expectNoReview()
    expect(document.body.querySelector('.app-window-dialog[aria-label="仓库确认出库"]')).not.toBeNull()
    expect(api.direct).not.toHaveBeenCalled()
  })

  it('编辑超量时返回修改，再保存草稿直接更新同一张单', async () => {
    route.params = { issueId: 'issue-1' }
    api.detail.mockResolvedValue({ data: detail(), etag: '"original"' })
    const wrapper = await filledForm([fabric], ['2'])
    await clickForm(wrapper, '重新提交审核')
    const box = currentDialog()
    expect(api.update).not.toHaveBeenCalled()
    expect(api.submit).not.toHaveBeenCalled()
    await box.findAll('button').find(button => button.text() === '返回修改')!.trigger('click')
    await flushPromises()
    const reads = api.requirements.mock.calls.length
    await clickForm(wrapper, '保存草稿')
    expectNoReview()
    expect(api.requirements).toHaveBeenCalledTimes(reads)
    expect(api.create).not.toHaveBeenCalled()
    expect(api.update).toHaveBeenCalledExactlyOnceWith('issue-1', expect.objectContaining({
      lines: [{ requirement_id: fabric.requirement_id, requested_quantity: '2' }],
    }), '"original"')
    expect(api.submit).not.toHaveBeenCalled()
  })

  it('同一半成品两个工艺行合计超量，编辑确认后只更新和提交原单一次', async () => {
    route.params = { issueId: 'issue-1' }
    api.detail.mockResolvedValue({ data: detail(), etag: '"original"' })
    const cut = { ...semi, conversion_snapshot: { kind: 'SEMI_PIPE', component_identity: 'front-leg' },
      order_remaining: '40', component_order_remaining: '10' }
    const wrapper = await filledForm([cut, { ...cut, completed_craft: '弯管', requirement_id: 'bent' }], ['7', '5'])
    await clickForm(wrapper, '重新提交审核')
    const box = currentDialog()
    const text = box.text().replace(/\s/g, '')
    expect(text).toContain('12支')
    expect(box.findAll('tbody tr.el-table__row')).toHaveLength(1)
    expect(box.get('tbody td:last-child').text()).toBe('2 支')
    expect(api.update).not.toHaveBeenCalled()
    await box.findAll('button').find(button => button.text() === '确认提交')!.trigger('click')
    await flushPromises()
    expect(api.create).not.toHaveBeenCalled()
    expect(api.update).toHaveBeenCalledExactlyOnceWith('issue-1', expect.objectContaining({
      lines: [{ requirement_id: cut.requirement_id, requested_quantity: '7' }, { requirement_id: 'bent', requested_quantity: '5' }],
    }), '"original"')
    expect(api.submit).toHaveBeenCalledExactlyOnceWith('issue-1', saved.etag)
  })

  it.each([false, true])('库存不足先拦截（加载后库存变化 %s），无法用超量确认绕过校验', async changed => {
    const warning = vi.spyOn(ElMessage, 'warning')
    const wrapper = await filledForm([{ ...fabric, max_issue_quantity: changed ? '30' : '20' }], ['21'])
    api.requirements.mockResolvedValue({ items: [fabric], blockers: [] })
    await clickForm(wrapper, '提交仓库审核')
    expect(warning).toHaveBeenCalledWith(expect.stringContaining('超过当前可领上限'))
    expectNoReview()
    expect(api.create).not.toHaveBeenCalled()
    expect(api.submit).not.toHaveBeenCalled()
  })
})

describe('公共库存领料数量展示与实时预检', () => {
  it.each([
    ['TASK_SEWING', true, true, ['辅料领料明细', '裁片领料明细']],
    ['TASK_SEWING', false, true, ['裁片领料明细']],
    ['TASK_SEWING', true, false, ['辅料领料明细']],
    ['TASK_ASSEMBLY', true, true, ['原材料领料明细', '半成品领料明细']],
  ] as const)('%s 详情按原料 %s 和裁片或部位 %s 的实际记录显示分区', async (scope, raw, part, titles) => {
    const value = detail()
    const line = value.lines[0]!
    value.lines = []
    Object.assign(value, { issue_scope: scope, status: 'PENDING_REVIEW' })
    if (raw) value.lines.push({ ...line, id: 'raw', line_type: 'RAW', material_name: '包边带' })
    if (part) value.lines.push({ ...line, material_name: '管套', color: '藏青', unit: '片', requested_quantity: '1000' })
    value.line_count = value.lines.length
    const view = await detailView(value)
    expect(view.findAll('.detail-table h2').map(item => item.text())).toEqual(titles)
    expect(view.findAll('.detail-table tbody tr')).toHaveLength(value.line_count)
    if (part) {
      const table = view.findAll('.detail-table').at(-1)!
      expect(table.text()).toContain('管套')
      expect(table.text()).toContain('藏青')
      expect(table.text()).toContain('1000')
    }
  })

  it('装配领料单只有原材料时隐藏半成品明细', async () => {
    const value = detail()
    value.status = 'ISSUED'
    Object.assign(value.lines[0]!, metalPipe, { requested_quantity: '12', issued_quantity: '12' })
    const wrapper = await detailView(value)
    expect(wrapper.text()).toContain('方管')
    expect(wrapper.text()).not.toContain('外发回库半成品领料')
    expect(wrapper.get('.detail-footer').text()).not.toContain('半成品领用')
  })

  it.each([
    { line: metalPipe, showSemi: false },
    { line: semi, showSemi: true },
  ])('金工详情按实际记录展示 $line.material_name 对应的明细', async ({ line, showSemi }) => {
    const value = detail()
    value.workshop.name = '金工车间'
    value.status = 'ISSUED'
    Object.assign(value.lines[0]!, line, { requested_quantity: '12', issued_quantity: '12' })
    if (line.line_type === 'RAW') {
      Object.assign(value.lines[0]!, { public_stock_allocations: [{
        id: 'allocation-1', balance_id: 'balance-1', warehouse_zone: '管材仓 / 一楼',
        requested_quantity: '12', stock_quantity: '2', stock_unit: '根', meter_quantity: '6.10',
        before_quantity: '10', after_quantity: '8',
      }] })
    }
    const wrapper = await detailView(value)
    expect(wrapper.findAll('.detail-table h2').map(title => title.text()).includes('外发回库半成品领料')).toBe(showSemi)
    expect(wrapper.get('.detail-footer').text().includes('半成品领用')).toBe(showSemi)
    expect(wrapper.text()).toContain(line.material_name)
    if (line.line_type === 'RAW') {
      for (const table of [wrapper.get('.detail-table'), wrapper.get('[data-testid="public-stock-deductions"]')]) {
        const headers = table.findAll('thead th').map(cell => cell.text())
        const cells = table.get('tbody tr').findAll('td')
        expect(cells[headers.indexOf('原管长度')]!.text()).toBe('3.05 m')
        expect(cells[headers.indexOf('切割长度')]!.text()).toBe('500 mm')
      }
    }
  })

  it('仓库审核金工管材时预检按整根显示', async () => {
    const value = detail()
    value.workshop.name = '金工车间'
    value.status = 'PENDING_REVIEW'
    Object.assign(value.lines[0]!, metalPipe, { requested_quantity: '12' })
    api.preview.mockResolvedValue({ can_confirm: true, lines: [{ line_id: 'line-1',
      available_stock: '54', order_remaining: '30', max_issue_quantity: '48', bar_count: '2' }] })
    const wrapper = await detailView(value)
    await wrapper.findAll('button').find(button => button.text() === '审核通过并出库')!.trigger('click')
    await flushPromises()
    const preview = wrapper.get('[data-testid="issue-live-preview"]')
    const headers = preview.findAll('thead th').map(cell => cell.text())
    const cells = preview.get('tbody tr').findAll('td')
    expect(cells[headers.indexOf('原管长度')]!.text()).toBe('3.05 m')
    expect(cells[headers.indexOf('切割长度')]!.text()).toBe('500 mm')
    expect(preview.text()).toContain('8 根')
    expect(preview.text()).toContain('2 根')
    expect(preview.text()).not.toContain('12 支')
  })

  it('非片单位的裁片可从车间直交，显示行单位并原样提交数量', async () => {
    const direct = { ...semi, component_kind: 'CUT_PIECE' as const, unit: '件', available_stock: '0',
      max_issue_quantity: '0', direct_available_quantity: '20', source_kind: 'CUTTING_DIRECT' as const }
    api.requirements.mockResolvedValue({ items: [direct], blockers: [] })
    const view = await formView()
    const vm = view.vm as any
    vm.selected[direct.requirement_id] = '10'
    expect(vm.payload().lines).toEqual([{ requirement_id: direct.requirement_id, requested_quantity: '10', source_kind: 'CUTTING_DIRECT' }])
    const partition = mount(MaterialIssuePartitions, { props: { requirements: [direct], selected: { [direct.requirement_id]: '10' }, allocations: {} },
      global: { plugins: [ElementPlus], stubs: { AppWindowDialog: dialogStub } } })
    wrappers.push(partition); await flushPromises()
    expect(partition.get('[data-testid="semi-partition"]').text()).toContain('各行单位')
    expect(partition.get('[data-testid="semi-partition"]').text()).not.toContain('裁片按片')
    expect(partition.get('input[aria-label="前脚管半成品申请数量"]').element.closest('.el-input')?.textContent).toContain('件')
    expect(partition.text()).toContain('裁剪车间直交')
    expect(partition.text()).toContain('20 件')
    expect(partition.text()).not.toContain('库存不足')
  })
  it('审核详情将材质、规格、颜色单列展示且不显示已完成工艺列', async () => {
    const value = detail()
    value.status = 'PENDING_REVIEW'
    const wrapper = await detailView(value)
    const table = wrapper.findAll('section.detail-table')[1]!
    const headers = table.findAll('thead th').map(cell => cell.text())
    expect(headers).toContain('材质')
    expect(headers).toContain('规格')
    expect(headers).toContain('颜色')
    expect(headers).not.toContain('已完成工艺 / 库区')
    expect(table.find('tbody tr').text()).toContain('铁')
  })

  it('领料选择区不展示本订单剩余和公共可用量，空白数量仍保留已选物料', async () => {
    const wrapper = mount(MaterialIssuePartitions, { props: { requirements: [semi], selected: { 'receiving-bom-line': '5' }, allocations: {} },
      global: { plugins: [ElementPlus], stubs: { AppWindowDialog: dialogStub } } })
    wrappers.push(wrapper); await flushPromises()
    const partition = wrapper.get('[data-testid="semi-partition"]')
    expect(partition.text()).toContain('本订单需求')
    expect(partition.text()).toContain('本订单已领取')
    expect(partition.text()).toContain('本订单待审核')
    expect(partition.text()).not.toContain('本订单剩余')
    expect(partition.text()).not.toContain('公共可用量')
    expect(partition.text()).toContain('195 支')
    expect(partition.text()).not.toContain('不受来源订单限制')
    expect(partition.text()).not.toContain('批次')

    await wrapper.setProps({ selected: { 'receiving-bom-line': '' } })
    expect(wrapper.get('[data-testid="semi-partition"]').text()).toContain('前脚管')
  })

  it('公共半成品出库后订单剩余与库存快照独立显示', async () => {
    const value = detail()
    value.status = 'ISSUED'
    Object.assign(value.lines[0]!, { issued_quantity: '5', stock_before: '200', stock_after: '195' })
    const wrapper = await detailView(value)
    expect(tableValue(wrapper, '本订单需求')).toBe('100')
    expect(tableValue(wrapper, '本订单剩余')).toBe('70')
    expect(tableValue(wrapper, '本单出库前库存')).toBe('200')
    expect(tableValue(wrapper, '出库后结余')).toBe('195')
  })

  it('公共裁片详情使用冻结行单位提示，旧记录继续保留套说明', async () => {
    const value = detail()
    value.lines[0]!.unit = '件'
    const current = await detailView(value)
    expect(tableValue(current, '单位')).toBe('件')
    expect(current.text()).toContain('半成品按各行单位填写正整数')
    expect(current.text()).not.toContain('裁片按正整数套领取')
    const legacy = await detailView(detail(null))
    expect(legacy.text()).toContain('裁片按正整数套领取')
  })

  it('旧半成品出库记录继续使用历史库存字段，不把库存误称订单需求', async () => {
    const value = detail(null)
    value.status = 'ISSUED'
    Object.assign(value.lines[0]!, { required_quantity: '12', order_remaining: '7', issued_quantity: '5' })
    const wrapper = await detailView(value)
    expect(tableValue(wrapper, '本单出库前库存')).toBe('12')
    expect(tableValue(wrapper, '出库后结余')).toBe('7')
    expect(wrapper.findAll('section.detail-table')[1]!.text()).not.toContain('本订单需求')
    expect(wrapper.get('.detail-footer').text()).not.toContain('从公共库存扣减')
    expect(wrapper.text()).not.toContain('净领数量')
  })

  it('已出库的半成品有退料时，原数量、已退和净领并列显示', async () => {
    const value = detail()
    value.status = 'ISSUED'
    Object.assign(value.lines[0]!, { issued_quantity: '5', returned_quantity: '2', net_issued_quantity: '3' })
    const wrapper = await detailView(value)
    expect(tableValue(wrapper, '实际扣库')).toBe('5')
    expect(tableValue(wrapper, '累计已退')).toBe('2')
    expect(tableValue(wrapper, '净领数量')).toBe('3')
  })

  it('重新核对使用最新公共库存与订单额度，预检不完整阻止确认', async () => {
    const value = detail()
    value.status = 'PENDING_REVIEW'
    api.preview.mockResolvedValueOnce({ can_confirm: true, lines: [{ line_id: 'line-1', available_stock: '9', order_remaining: '6', max_issue_quantity: '6' }] })
    const wrapper = await detailView(value)
    const vm = wrapper.vm as any
    await vm.openConfirmation()
    expect(vm.confirmationRows[0].available_stock).toBe('9')
    expect(vm.confirmationRows[0].order_remaining).toBe('6')
    expect(vm.previewReady).toBe(true)
    api.preview.mockResolvedValueOnce({ can_confirm: true, lines: [] })
    await vm.openConfirmation()
    expect(vm.confirmationRows[0].available_stock).toBeUndefined()
    expect(vm.previewReady).toBe(false)
    await vm.confirmIssue()
    expect(api.confirm).not.toHaveBeenCalled()
    expect(vm.previewError).toContain('预检明细不完整')
  })

  it('公共管材确认采用预检根米，明细仅展示实际库区不展示来源UUID', async () => {
    const value = detail()
    value.status = 'PENDING_REVIEW'
    Object.assign(value.lines[0]!, { line_type: 'RAW', section_code: 'PROFILE', requested_quantity: '12', bar_count: '99', meters: '999.99',
      conversion_snapshot: { kind: 'PIPE', pieces_per_bar: 6, raw_bar_length_m: '3.05' } })
    api.preview.mockResolvedValue({ can_confirm: true, lines: [{ line_id: 'line-1', available_stock: '60', order_remaining: '30', max_issue_quantity: '30', bar_count: '2', meters: '6.10' }] })
    const wrapper = await detailView(value)
    const vm = wrapper.vm as any
    await vm.openConfirmation()
    expect(vm.confirmationRows[0].bar_count).toBe('2')
    expect(vm.confirmationRows[0].meters).toBe('6.10')
    expect(wrapper.get('[data-testid="issue-live-preview"]').text()).not.toContain('999.99')
    Object.assign(vm.issue, { status: 'ISSUED' })
    vm.issue.lines[0].public_stock_allocations = [{ id: 'private-allocation-id', balance_id: 'private-source-id', warehouse_zone: '管材仓 / 一楼', requested_quantity: '12', stock_quantity: '2', stock_unit: '根', meter_quantity: '6.10', before_quantity: '10', after_quantity: '8' }]
    await flushPromises()
    const deductions = wrapper.get('[data-testid="public-stock-deductions"]')
    expect(deductions.text()).toContain('管材仓 / 一楼')
    expect(deductions.text()).toContain('2 根 / 6.1 米')
    expect(deductions.text()).not.toContain('private-source-id')
    expect(deductions.text()).not.toContain('批次')
  })
})

it('旧包材新建链接进入装配，单独领取一种包材可不填套数，也不绑定单一产品', async () => {
  route.query = { production_task_id: 'task-1', issue_scope: 'TASK_PACKAGING' }
  api.requirements.mockResolvedValue({ items: [carton, { ...carton, requirement_id: 'other', material_name: '内袋' }], blockers: [] })
  api.create.mockResolvedValue({ data: { id: 'pkg-draft' }, etag: 'v1' })
  const wrapper = await formView(true)
  expect(api.options).toHaveBeenCalledWith('task-1')
  expect(wrapper.get('h1').text()).toBe('装配整单领料')
  expect(wrapper.getComponent(dialogStub).props('modelValue')).toBe(true)
  expect(api.products).not.toHaveBeenCalled()
  expect(api.requirements).toHaveBeenCalledWith('task-1', '', 'workshop-1', undefined, undefined, 'TASK_ASSEMBLY')
  expect(wrapper.find('[aria-label="选择产品"]').exists()).toBe(false)
  await wrapper.get('[data-material-name="外箱"]').trigger('click')
  await wrapper.findAll('button').find(b => b.text() === '完成选择')!.trigger('click')
  expect(wrapper.get('[data-testid="raw-partition"]').text()).toContain('30 × 40')
  expect(wrapper.find('#issue-reference-sets').exists()).toBe(false)
  await wrapper.get('input[aria-label="外箱申请数量"]').setValue('2')
  await wrapper.findAll('button').find(b => b.text() === '保存草稿')!.trigger('click')
  await flushPromises()
  const payload = api.create.mock.calls[0]![0]
  expect(payload).toMatchObject({ issue_scope: 'TASK_ASSEMBLY', production_task_id: 'task-1', workshop_id: 'workshop-1',
    lines: [{ requirement_id: 'actual-carton', requested_quantity: '2' }] })
  for (const key of ['product_line_id', 'schedule_product_id', 'plan_category']) expect(payload).not.toHaveProperty(key)
})

it.each(['TASK_PACKAGING', 'TASK_ASSEMBLY'])('历史或合并后的 %s 草稿均按原单还原实际包材，修改不另建单据', async scope => {
  route.query = {}
  route.params = { issueId: 'issue-1' }
  const saved = { ...detail(), issue_scope: scope, plan_category: scope === 'TASK_ASSEMBLY' ? 'ASSEMBLY' : '',
    lines: [{ ...carton, id: 'line-1', requested_quantity: '5', issued_quantity: null }] }
  api.detail.mockResolvedValue({ data: saved, etag: '"issue-1"' })
  api.requirements.mockResolvedValue({ items: [carton], blockers: [] })
  api.update.mockResolvedValue({ data: saved, etag: '"issue-2"' })
  const view = await formView(true)
  if (scope === 'TASK_PACKAGING') expect(api.options).toHaveBeenCalledWith('task-1', 'TASK_PACKAGING')
  expect(api.requirements).toHaveBeenCalledWith('task-1', '', 'workshop-1', 'issue-1', undefined, scope)
  expect(view.getComponent(dialogStub).props('modelValue')).toBe(false)
  const quantity = view.get<HTMLInputElement>('input[aria-label="外箱申请数量"]')
  expect(quantity.element.value).toBe('5')
  await quantity.setValue('2')
  await view.findAll('button').find(b => b.text() === '保存草稿')!.trigger('click')
  await flushPromises()
  expect(api.update).toHaveBeenCalledExactlyOnceWith('issue-1', expect.objectContaining({
    issue_scope: scope, lines: [{ requirement_id: 'actual-carton', requested_quantity: '2' }],
  }), '"issue-1"')
  expect(api.create).not.toHaveBeenCalled()
})

it.each(['HARDWARE', 'PACKAGING'])('装配中 %s 的来源问题只拦截相应物料', async section => {
  route.query = { production_task_id: 'task-1', issue_scope: 'TASK_ASSEMBLY', plan_category: 'ASSEMBLY' }
  api.requirements.mockResolvedValue({ items: [carton, { ...carton, requirement_id: 'metal', section_code: 'HARDWARE',
    stock_item_id: 'hardware' }], blockers: [{ code: 'INVALID', detail: '来源待核对', section_code: section }] })
  const view = await formView()
  const vm = view.vm as any
  vm.selected[section === 'PACKAGING' ? 'metal' : carton.requirement_id] = '2'
  expect(vm.validate()).toBe('')
  vm.selected[section === 'PACKAGING' ? carton.requirement_id : 'metal'] = '2'
  expect(vm.validate()).not.toBe('')
})

it('装配审核页显示包材的实际规格和待审占用，需求不足时不误报库存不足', async () => {
  const data = detail(null)
  Object.assign(data, { issue_scope: 'TASK_ASSEMBLY', status: 'PENDING_REVIEW' })
  Object.assign(data.lines[0]!, carton, { requested_quantity: '5', available_stock: '20', order_remaining: '3', max_issue_quantity: '3' })
  const view = await detailView(data)
  expect(view.get('.detail-table').text()).toContain('包材类')
  expect(view.get('.detail-table').text()).toContain('30 × 40')
  expect(view.get('.detail-table').text()).toContain('本订单待审核')
  expect(view.get('.error-banner').text()).toContain('超过包材可领上限')
  expect(view.get('.error-banner').text()).not.toContain('可用库存不足')
  expect(view.get('.detail-footer .el-button--primary').attributes('disabled')).toBeDefined()
})

it.each(['SEWING', 'ASSEMBLY'])('%s 整单自动选原料，保留半成品入口，按共有单耗带量并仅保存所选材料', async category => {
  const scope = `TASK_${category}`
  route.query = { production_task_id: 'task-1', plan_category: category, issue_scope: scope }
  api.options.mockResolvedValue({ production_tasks: [{ id: 'task-1', task_number: '生产001' }],
    workshops: [{ id: 'workshop-1', name: category === 'SEWING' ? '车缝车间' : '装配车间' }], recipients: [] })
  api.requirements.mockResolvedValue({ items: [
    { ...semi, line_type: 'RAW', section_code: 'AUXILIARY', requirement_id: 'tape', stock_item_id: 'tape-stock',
      material_name: '包边带', quantity_per_set: '2', unit: '米' },
    { ...semi, material_name: category === 'SEWING' ? '座面裁片' : '前脚管', color: '红色款 · 黑色' },
  ], blockers: [], products: [
    { ...product, color: '红色', quantity: '1000' }, { ...product, id: 'product-2', color: '蓝色', quantity: '1000' },
  ] })
  api.create.mockResolvedValue({ data: { id: 'draft' }, etag: 'v1' })
  const view = await formView(true)
  expect(api.products).not.toHaveBeenCalled()
  expect(api.requirements).toHaveBeenCalledWith('task-1', '', 'workshop-1', undefined, undefined, scope)
  expect(view.get('.product-preview').text()).toContain('订单数量 2,000 套')
  expect(view.getComponent(dialogStub).props()).toMatchObject({ modelValue: true, title: category === 'SEWING' ? '添加辅料' : '添加原材料' })
  expect(view.text()).toContain(category === 'SEWING' ? '添加裁片' : '添加半成品')
  expect(view.findAll('[data-material-name]')).toHaveLength(1)
  await view.get('[data-material-name]').trigger('click')
  await view.findAll('button').find(b => b.text() === '完成选择')!.trigger('click')
  await view.get('input[aria-label="按订单"]').setValue('12')
  expect(view.get<HTMLInputElement>('input[aria-label="包边带申请数量"]').element.value).toBe('24')
  await view.findAll('button').find(b => b.text() === '保存草稿')!.trigger('click')
  await flushPromises()
  const payload = api.create.mock.calls[0]![0]
  expect(payload).toMatchObject({ issue_scope: scope, production_task_id: 'task-1', workshop_id: 'workshop-1',
    reference_set_count: 12, lines: [{ requirement_id: 'tape', requested_quantity: '24' }] })
  for (const key of ['product_line_id', 'schedule_product_id', 'plan_category']) expect(payload).not.toHaveProperty(key)
})

it.each([
  ['material-issue-new', false], ['material-issue-new', true], ['material-issue-direct-new', true],
] as const)('%s 装配管材独立填写，车缝多色同屏按各色套数带量，保留手填数量（混选 %s）', async (name, mixed) => {
  route.name = name
  route.query = { production_task_id: 'task-1', plan_category: 'ASSEMBLY', issue_scope: 'TASK_ASSEMBLY', workshop_id: 'workshop-1' }
  const colors = ['藏青', '深灰'].map((label, i) => ({ label, id: 'product-' + i, quantity_per_set: '1' }))
  api.requirements.mockResolvedValue({ blockers: [], products: colors.map(({ id, label }) => ({ ...product, id, color: label, quantity: id === 'product-0' ? '1800' : '3200' })), items: [
    { ...semi, part_names: ['前脚管'], quantity_per_set: '2' },
    ...colors.map(option => ({ ...semi, material_name: '椅面', part_names: ['椅面'], unit: '个',
      color: option.label, requirement_id: option.id, stock_item_id: 'stock-' + option.id,
      component_kind: 'SEWN_PART', product_color_option: option, product_color_options: [option] })),
  ] })
  const view = await formView(true)
  const click = async (text: string) => {
    await view.findAll('button').find(button => button.text() === text)!.trigger('click')
    await flushPromises()
  }
  const pipes = view.get('.selector-content [data-section="PIPE"]')
  const parts = view.get('.selector-content [data-section="SEWN_PART"]')
  expect(view.findAll('.candidate-table')).toHaveLength(2)
  expect(pipes.find('.color-filter').exists()).toBe(false)
  expect(parts.text()).not.toContain('前脚管')
  await pipes.get('tbody button').trigger('click')
  const picker = parts.getComponent(ElSelect)
  expect(picker.props('multiple')).toBe(true)
  expect(picker.props('modelValue')).toEqual([])
  expect(parts.text()).toContain('请先选择产品颜色')
  picker.vm.$emit('update:modelValue', colors.map(color => color.id))
  await flushPromises()
  const rows = parts.findAll('tbody tr')
  expect(rows).toHaveLength(2)
  expect(rows[0]!.text()).toContain('藏青')
  expect(rows[1]!.text()).toContain('深灰')
  await rows[0]!.get('button').trigger('click')
  expect(pipes.get('tbody button').text()).toBe('已添加')
  if (mixed) await rows[1]!.get('button').trigger('click')
  await click('加入本次领料')
  await view.get('#issue-pipe-sets').setValue('10')
  const selected = view.get('[data-testid="semi-partition"]')
  expect(selected.findAll('.el-table')).toHaveLength(2)
  expect(selected.get('[data-section="PIPE"] tbody').text()).toContain('前脚管')
  expect(selected.get('[data-section="SEWN_PART"] tbody').text()).toContain('椅面')
  const values = () => view.findAll<HTMLInputElement>('.quantity-input input').map(input => input.element.value)
  expect(values()).toEqual(mixed ? ['20', '', ''] : ['20', ''])
  expect(selected.find('[aria-label="车缝填写颜色"]').exists()).toBe(false)
  const counts = selected.getComponent(SewingColorQuantities)
  if (mixed) {
    await counts.get('button').trigger('click')
    await flushPromises()
  }
  const inputs = counts.findAllComponents({ name: 'ElInput' }).map(item => item.get<HTMLInputElement>('input'))
  expect(inputs.map(input => input.attributes('aria-label'))).toEqual(mixed
    ? ['车缝藏青按订单数量', '车缝深灰按订单数量'] : ['车缝按订单'])
  if (mixed) {
    expect(inputs.map(field => field.element.closest('tr')!.cells[1]!.textContent?.trim())).toEqual(['1,800', '3,200'])
    expect(inputs[0]!.element.closest('.erp-table-editor')).not.toBeNull()
  }
  await inputs[0]!.setValue('7')
  expect(values()).toEqual(mixed ? ['20', '7', ''] : ['20', '7'])
  await selected.get('[data-section="SEWN_PART"] .quantity-input input').setValue('6')
  if (mixed) {
    expect(inputs[1]!.element.value).toBe('')
    await inputs[1]!.setValue('4')
    expect(inputs[0]!.element.value).toBe('7')
    expect(counts.text()).toContain('11 套')
  }
  await view.get('#issue-pipe-sets').setValue('8')
  expect(values()).toEqual(mixed ? ['16', '6', '4'] : ['16', '6'])
  const direct = name === 'material-issue-direct-new'
  if (direct) {
    api.direct.mockResolvedValue({ data: { id: 'direct-id', issue_number: 'LL-001', status: 'ISSUED' } })
    const vm = view.vm as any
    vm.form.recipient_workshop_employee_id = 'recipient-1'
    await click('出库预览')
    const preview = view.get('[data-testid="issue-live-preview"]')
    expect(preview.text()).toContain('藏青')
    expect(preview.text()).toContain('深灰')
    await click('确认出库')
    expect(api.create).not.toHaveBeenCalled()
  } else {
    api.create.mockResolvedValue({ data: { id: 'draft' }, etag: 'v1' })
    await click('保存草稿')
    expect(api.direct).not.toHaveBeenCalled()
  }
  expect(direct ? api.direct : api.create).toHaveBeenCalledExactlyOnceWith(expect.objectContaining({
    reference_set_count: null, assembly_set_counts: { pipe: 8, sewing: [
      { product_line_id: 'product-0', count: 7 },
      ...(mixed ? [{ product_line_id: 'product-1', count: 4 }] : []),
    ] },
    lines: [
      { requirement_id: semi.requirement_id, requested_quantity: '16' },
      { requirement_id: 'product-0', requested_quantity: '6' },
      ...(mixed ? [{ requirement_id: 'product-1', requested_quantity: '4' }] : []),
    ],
  }))
})

it.each(['SEWING', 'ASSEMBLY'])('%s 只按产品归属筛半成品，跨色勾选保留，管材不跟着切换', async category => {
  const sewing = category === 'SEWING'
  route.query = { production_task_id: 'task-1', plan_category: category, issue_scope: `TASK_${category}` }
  api.options.mockResolvedValue({ production_tasks: [{ id: 'task-1', task_number: '生产001' }],
    workshops: [{ id: 'workshop-1', name: sewing ? '车缝车间' : '装配车间' }], recipients: [] })
  const parts = ['红色', '蓝色'].map((label, i) => ({
    ...semi, requirement_id: `part-${i}`, product_color_option: { id: `p-${i}`, label },
    material_name: sewing ? '座面裁片' : '座面', color: `${label}款 · 黑色`, part_names: ['座面'],
    ...(sewing ? { available_stock: '0', max_issue_quantity: '0', direct_available_quantity: '50' } : {}),
  }))
  const empty = { ...parts[0], requirement_id: 'empty', product_color_option: { id: 'empty', label: '白色' },
    available_stock: '0', max_issue_quantity: '0', direct_available_quantity: '0' }
  api.requirements.mockResolvedValue({ blockers: [], items: sewing ? [empty, ...parts] : [...parts, { ...semi, part_names: ['前脚管'] }] })
  const view = await formView(true)
  if (sewing) {
    expect(view.getComponent(dialogStub).props('modelValue')).toBe(true)
    expect(view.get('[data-testid="raw-partition"]').text()).toContain('本任务暂无可选的车缝辅料')
  } else {
    await view.get('[data-testid="semi-partition"] header button').trigger('click')
  }
  const table = () => view.get(sewing ? '.candidate-table tbody' : '.selector-content [data-section="SEWN_PART"] tbody')
  const colors = view.findAll('.color-filter input[type="radio"]')
  expect(colors).toHaveLength(sewing ? 3 : 0)
  const assemblyPicker = () => view.get('.selector-content [data-section="SEWN_PART"] .color-filter').getComponent(ElSelect)
  if (!sewing) {
    assemblyPicker().vm.$emit('update:modelValue', ['p-0'])
    await flushPromises()
  }
  expect(table().text()).toContain('红色款 · 黑色')
  expect(table().text()).not.toContain('蓝色款')
  if (!sewing) {
    expect(table().text()).not.toContain('前脚管')
    expect(view.get('.selector-content [data-section="PIPE"]').text()).toContain('前脚管')
    expect(view.get('.selector-content [data-section="SEWN_PART"] .color-filter').text()).toContain('产品颜色')
  }
  await table().get('tr button').trigger('click')
  if (sewing) {
    await colors[0]!.setValue(true)
    expect(view.get('.candidate-table').text()).toContain('白色暂无可领的裁片')
    await colors.at(-1)!.setValue(true)
    expect(table().text()).not.toContain('红色款')
    expect(table().text()).toContain('蓝色款 · 黑色')
    await table().get('tr button').trigger('click')
    await colors.at(-2)!.setValue(true)
  } else {
    assemblyPicker().vm.$emit('update:modelValue', ['p-0', 'p-1'])
    await flushPromises()
    expect(table().text()).toContain('红色款 · 黑色')
    expect(table().text()).toContain('蓝色款 · 黑色')
    expect(view.get('.selector-content [data-section="PIPE"]').text()).toContain('前脚管')
    await table().findAll('tr button')[1]!.trigger('click')
  }
  expect(table().get('tr button').text()).toBe('已添加')
  await view.findAll('button').find(b => b.text() === '加入本次领料')!.trigger('click')
  const chosen = view.findAll('[data-testid="semi-partition"] tbody tr')
  expect(chosen).toHaveLength(2)
  expect(chosen[0]!.text()).toContain('红色款 · 黑色')
  expect(chosen[1]!.text()).toContain('蓝色款 · 黑色')
  if (!sewing) {
    const open = () => view.get('[data-testid="semi-partition"] header button').trigger('click')
    await open()
    expect(assemblyPicker().props('modelValue')).toEqual(['p-0', 'p-1'])
    assemblyPicker().vm.$emit('update:modelValue', ['p-1'])
    await flushPromises()
    expect(table().text()).not.toContain('红色款')
    expect(table().get('tr button').text()).toBe('已添加')
    view.getComponent(dialogStub).vm.$emit('update:modelValue', false)
    await flushPromises()
    await open()
    expect(assemblyPicker().props('modelValue')).toEqual(['p-0', 'p-1'])
    assemblyPicker().vm.$emit('update:modelValue', ['p-1'])
    await flushPromises()
    await view.findAll('button').find(b => b.text() === '加入本次领料')!.trigger('click')
    const remaining = view.get('[data-testid="semi-partition"]')
    expect(remaining.findAll('tbody tr')).toHaveLength(1)
    expect(remaining.get('tbody tr').text()).toContain('蓝色款 · 黑色')
  }
})

function setupSewingColors() {
  route.query = { production_task_id: 'task-1', plan_category: 'SEWING', issue_scope: 'TASK_SEWING' }
  api.options.mockResolvedValue({ production_tasks: [{ id: 'task-1', task_number: '生产001' }],
    workshops: [{ id: 'workshop-1', name: '车缝车间' }], recipients: [] })
  const navy = { id: 'navy', label: '藏青', quantity_per_set: '5.95' }
  const grey = { id: 'grey', label: '深灰', quantity_per_set: '5.95' }
  const raw = { ...semi, line_type: 'RAW', section_code: 'AUXILIARY', unit: '米', quantity_per_set: null,
    available_stock: '3000', order_remaining: '3000', max_issue_quantity: '3000' }
  api.requirements.mockResolvedValue({ blockers: [], products: [navy, grey].map(o => ({ ...product, id: o.id, color: o.label, unit: '张' })), items: [
    { ...raw, requirement_id: '29', stock_item_id: 'pool-29', material_name: '包边带', color: '#29', product_color_options: [navy] },
    { ...raw, requirement_id: '32', stock_item_id: 'pool-32', material_name: '包边带', color: '#32', product_color_options: [grey] },
    { ...raw, requirement_id: 'rope', material_name: '袋口绳', color: '黑色',
      product_color_options: [{ ...navy, quantity_per_set: '0.71' }, { ...grey, quantity_per_set: '0.82' }] },
    ...[navy, grey].map(o => ({ ...semi, requirement_id: o.id, stock_item_id: 'pool-' + o.id, material_name: '管套', part_names: ['管套'], unit: '片',
      available_stock: '500', order_remaining: '500', max_issue_quantity: '500',
      color: o.label + '款 · 白色', quantity_per_set: null, product_color_option: o, product_color_options: [{ ...o, quantity_per_set: '2' }] })),
  ] })
}

it('车缝按产品色选择辅料后直接选同色裁片，套数只使用当前产品单耗，取消不换色', async () => {
  setupSewingColors()
  const view = await formView(true)
  const choose = async (id: string) => {
    view.get('.color-filter').getComponent(ElSelect).vm.$emit('update:modelValue', [id])
    await flushPromises()
  }
  expect(view.get('.candidate-table').text()).toContain('请先选择产品颜色')
  await choose('navy')
  expect(view.get('.candidate-table').text()).toContain('#29')
  expect(view.get('.candidate-table').text()).not.toContain('#32')
  for (const row of view.findAll('[data-material-name]')) await row.trigger('click')
  await view.findAll('button').find(b => b.text() === '完成选择')!.trigger('click')
  expect(view.getComponent(dialogStub).props()).toMatchObject({ modelValue: true, title: '添加裁片' })
  expect(view.get('.picker-tip').text()).toBe('辅料 2 项 · 裁片 0 项')
  expect(view.get('.candidate-table').text()).toContain('藏青款 · 白色')
  expect(view.get('.candidate-table').text()).not.toContain('深灰款')
  await view.get('.candidate-table tbody tr button').trigger('click')
  expect(view.get('.picker-tip').text()).toBe('辅料 2 项 · 裁片 1 项')
  await view.findAll('button').find(b => b.text() === '加入本次领料')!.trigger('click')
  await view.get('input[aria-label="按订单"]').setValue('100')
  const quantities = () => view.findAll<HTMLInputElement>('.quantity-input input').map(input => input.element.value)
  expect(quantities()).toEqual(['595', '71', ''])
  await view.get('input[aria-label="裁片按订单"]').setValue('100')
  expect(quantities()).toEqual(['595', '71', '200'])
  await view.get('[data-testid="raw-partition"] header button').trigger('click')
  await choose('grey')
  expect(view.get('.candidate-table').text()).toContain('#32')
  view.getComponent(dialogStub).vm.$emit('update:modelValue', false)
  await flushPromises()
  expect(quantities()).toEqual(['595', '71', '200'])
  expect(view.get('.reference-set-field').text()).toContain('藏青')
})

it.each(['material-issue-new', 'material-issue-direct-new'])('%s 车缝多色同款裁片只选一行，辅料和裁片各自按颜色填张数', async name => {
  setupSewingColors()
  route.name = name
  route.query.workshop_id = 'workshop-1'
  const view = await formView(true)
  const picker = view.get('.color-filter').getComponent(ElSelect)
  expect(picker.props('multiple')).toBe(true)
  expect(view.get('.selector-content').findComponent(SewingColorQuantities).exists()).toBe(false)
  picker.vm.$emit('update:modelValue', ['navy', 'grey'])
  await flushPromises()
  expect(view.findAll('[data-material-name]')).toHaveLength(3)
  for (const row of view.findAll('[data-material-name]')) await row.trigger('click')
  await view.findAll('button').find(b => b.text() === '完成选择')!.trigger('click')
  expect(view.findAll('.candidate-table tbody tr')).toHaveLength(1)
  expect(view.get('.candidate-table .plan-colors').text()).toContain('+1')
  expect(view.get('.candidate-table .plan-colors').attributes('aria-label')).toContain('藏青款')
  expect(view.get('.candidate-table .plan-colors').attributes('aria-label')).toContain('深灰款')
  await view.get('.candidate-table tbody tr button').trigger('click')
  await view.findAll('button').find(b => b.text() === '加入本次领料')!.trigger('click')
  const vm = view.vm as any
  expect(vm.selected).toEqual({ '29': '', '32': '', rope: '', navy: '', grey: '' })
  const summary = view.get('[data-testid="raw-partition"]').getComponent(SewingColorQuantities)
  await summary.get('button').trigger('click')
  await flushPromises()
  const inputs = summary.findAllComponents({ name: 'ElInput' })
  expect(inputs.map(input => input.get('input').attributes('aria-label'))).toEqual(['辅料藏青按订单数量', '辅料深灰按订单数量'])
  await inputs[0]!.get('input').setValue('100')
  expect(vm.selected.rope).toBe('')
  await inputs[1]!.get('input').setValue('50')
  expect(vm.selected).toEqual({ '29': '595', '32': '297.5', rope: '112', navy: '', grey: '' })
  const pieces = view.get('[data-testid="semi-partition"]').getComponent(SewingColorQuantities)
  await pieces.get('button').trigger('click')
  await flushPromises()
  const pieceInputs = pieces.findAllComponents({ name: 'ElInput' })
  await pieceInputs[0]!.get('input').setValue('60')
  await pieceInputs[1]!.get('input').setValue('30')
  expect(vm.selected).toEqual({ '29': '595', '32': '297.5', rope: '112', navy: '120', grey: '60' })
  expect(vm.payload().sewing_piece_set_counts).toEqual([{ product_line_id: 'navy', count: 60 }, { product_line_id: 'grey', count: 30 }])
  expect(vm.payload().lines).toHaveLength(5)
  expect(vm.payload().sewing_set_counts).toEqual([{ product_line_id: 'navy', count: 100 }, { product_line_id: 'grey', count: 50 }])
  expect(vm.payload().reference_set_count).toBeNull()
  vm.selected.navy = '191'
  expect(summary.text()).toContain('150 张')
  await inputs[1]!.get('input').setValue('60')
  await flushPromises()
  expect(vm.selected).toEqual({ '29': '595', '32': '357', rope: '120.2', navy: '191', grey: '60' })
  await view.get('[data-testid="raw-partition"] header button').trigger('click')
  expect(picker.props('modelValue')).toEqual(['navy', 'grey'])
  picker.vm.$emit('update:modelValue', ['grey'])
  await flushPromises()
  await view.findAll('button').find(b => b.text() === '完成选择')!.trigger('click')
  expect(vm.selected).toEqual({ '32': '357', rope: '49.2', navy: '191', grey: '60' })
  expect(vm.payload().sewing_set_counts).toEqual([{ product_line_id: 'grey', count: 60 }])
  await view.findAll('button').find(b => b.text() === '加入本次领料')!.trigger('click')
  await view.get('[data-testid="semi-partition"] tbody tr .el-button').trigger('click')
  expect(view.get<HTMLInputElement>('input[aria-label="裁片按订单"]').element.value).toBe('30')
  expect(vm.payload().sewing_piece_set_counts).toEqual([{ product_line_id: 'grey', count: 30 }])
  expect(vm.payload().sewing_set_counts).toEqual([{ product_line_id: 'grey', count: 60 }])
})

it('车缝草稿还原分色张数，保留手调的共用辅料实领数', async () => {
  setupSewingColors()
  route.query = {}
  const saved = { ...detail(), issue_scope: 'TASK_SEWING', plan_category: 'SEWING', reference_set_count: null,
    sewing_set_counts: [{ product_line_id: 'navy', label: '藏青', count: 100 }, { product_line_id: 'grey', label: '深灰', count: 50 }],
    lines: [{ ...detail().lines[0]!, requirement_id: 'rope', material_name: '袋口绳', line_type: 'RAW' as const,
      section_code: 'AUXILIARY', unit: '米', requested_quantity: '120' }] }
  const read = await detailView(saved)
  expect(read.text()).toContain('藏青 100、深灰 50')
  const view = await formView(true)
  const vm = view.vm as any
  expect(view.get('.reference-set-field').text()).toContain('150 张')
  expect(vm.payload().lines).toEqual([{ requirement_id: 'rope', requested_quantity: '120' }])
  await view.get('[data-testid="raw-partition"] header button').trigger('click')
  expect(view.get('.color-filter').getComponent(ElSelect).props('modelValue')).toEqual(['navy', 'grey'])
  await view.findAll('button').find(b => b.text() === '完成选择')!.trigger('click')
  expect(vm.selected.rope).toBe('120')
})

it('车缝详情和再次编辑分开还原辅料和裁片张数，原实领不重算', async () => {
  setupSewingColors()
  route.query = {}
  const line = detail().lines[0]!
  const saved = { ...detail(), issue_scope: 'TASK_SEWING', plan_category: 'SEWING', reference_set_count: null,
    sewing_set_counts: [{ product_line_id: 'grey', label: '深灰', count: 50 }],
    sewing_piece_set_counts: [{ product_line_id: 'grey', label: '深灰', count: 30 }],
    lines: [{ ...line, requirement_id: 'rope', material_name: '袋口绳', line_type: 'RAW' as const,
      section_code: 'AUXILIARY', unit: '米', requested_quantity: '42' },
    { ...line, id: 'line-2', requirement_id: 'grey', material_name: '管套', unit: '片', requested_quantity: '58' }] }
  const read = await detailView(saved)
  expect(read.text()).toContain('辅料深灰 50、裁片深灰 30')
  const view = await formView(true)
  expect(view.get<HTMLInputElement>('input[aria-label="按订单"]').element.value).toBe('50')
  expect(view.get<HTMLInputElement>('input[aria-label="裁片按订单"]').element.value).toBe('30')
  expect((view.vm as any).selected).toEqual({ rope: '42', grey: '58' })
})

it('裁剪整单直接选原材料，显示两色订单总数且只保存选中的网布米数', async () => {
  route.query = { production_task_id: 'task-1', plan_category: 'CUTTING', issue_scope: 'TASK_CUTTING' }
  api.options.mockResolvedValue({ production_tasks: [{ id: 'task-1', task_number: '生产001' }],
    workshops: [{ id: 'workshop-1', name: '车缝车间' }], recipients: [] })
  const mesh = { ...semi, requirement_id: 'mesh', line_type: 'RAW', section_code: 'FABRIC', material_name: '网布',
    material_catalog_id: 'mesh-catalog', color: '测试色卡 / 22 / 黑色', part_names: ['座面', '靠背'],
    material_selection_snapshot: { schema_version: 1, name: '网布', template_key: 'FABRIC', unit_name: '米',
      color_card: '测试色卡', color_code: '22', attributes: { material: '尼龙', color: '黑色', width: '1.5', fabric_spec: '420D' } },
    specification: '1.5门幅', material: '尼龙', unit: '米', required_quantity: '18.4', internal_issued_quantity: '0',
    pending_issue_quantity: '9.2', order_remaining: '9.2', product_order_remaining: '9.2', available_stock: '18.4', max_issue_quantity: '9.2' }
  api.requirements.mockResolvedValue({ items: [mesh], blockers: [], products: [
    { ...product, color: '红色', quantity: '1000' }, { ...product, id: 'product-2', color: '蓝色', quantity: '1000' },
  ] })
  api.create.mockResolvedValue({ data: { id: 'cut-draft' }, etag: 'v1' })
  const view = await formView(true)
  expect(api.products).not.toHaveBeenCalled()
  expect(api.requirements).toHaveBeenCalledWith('task-1', '', 'workshop-1', undefined, undefined, 'TASK_CUTTING')
  expect(view.find('[aria-label="选择产品"]').exists()).toBe(false)
  expect(view.get('.product-preview').text()).toContain('订单数量 2,000 套')
  expect(view.getComponent(dialogStub).props()).toMatchObject({ modelValue: true, title: '添加原材料' })
  expect(view.findAll('[data-material-name]')).toHaveLength(1)
  const choices = view.get('.candidate-table').text()
  expect(choices).toContain('测试色卡 / 22 / 黑色')
  expect(choices).toContain('门幅1.5 / 420D')
  expect(choices).toContain('座面、靠背')
  await view.get('[data-material-name]').trigger('click')
  await view.findAll('button').find(b => b.text() === '完成选择')!.trigger('click')
  await view.get('input[aria-label="网布申请数量"]').setValue('9.2')
  await view.findAll('button').find(b => b.text() === '保存草稿')!.trigger('click')
  await flushPromises()
  const payload = api.create.mock.calls[0]![0]
  expect(payload).toMatchObject({ issue_scope: 'TASK_CUTTING', production_task_id: 'task-1', workshop_id: 'workshop-1',
    lines: [{ requirement_id: 'mesh', requested_quantity: '9.2' }] })
  for (const key of ['product_line_id', 'schedule_product_id', 'plan_category']) expect(payload).not.toHaveProperty(key)
})

it('两色的金工领料按任务保存，根数只换算一次', async () => {
  route.query = { production_task_id: 'task-1', plan_category: 'METAL', issue_scope: 'TASK_METAL' }
  api.options.mockResolvedValue({ production_tasks: [{ id: 'task-1', task_number: '生产001' }],
    workshops: [{ id: 'workshop-1', name: '金工车间' }], recipients: [] })
  api.requirements.mockResolvedValue({ items: [metalPipe], blockers: [], products: [
    { ...product, color: '红色', quantity: '1000', image_file_id: 'red-image' },
    { ...product, id: 'product-2', color: '蓝色', quantity: '1000' },
  ] })
  api.create.mockResolvedValue({ data: { id: 'metal-draft' }, etag: 'v1' })
  const view = await formView(true)
  expect(api.products).not.toHaveBeenCalled()
  expect(api.requirements).toHaveBeenCalledWith('task-1', '', 'workshop-1', undefined, undefined, 'TASK_METAL')
  expect(view.find('[aria-label="选择产品"]').exists()).toBe(false)
  const preview = view.get('.product-preview')
  expect(preview.get('img').attributes('src')).toBe('blob:server-image.png')
  expect(preview.text()).toContain('折叠椅')
  expect(preview.get('.product-list-summary__label').text()).toBe('红色')
  expect(preview.get('.product-list-summary__count').text()).toBe('+1')
  expect(preview.text()).toContain('订单数量 2,000 套')
  expect(view.getComponent(dialogStub).props()).toMatchObject({ modelValue: true, title: '添加原材料' })
  await view.get('[data-material-name]').trigger('click')
  await view.findAll('button').find(b => b.text() === '完成选择')!.trigger('click')
  await view.get('input[aria-label="方管申请数量"]').setValue('2')
  expect(view.getComponent(dialogStub).props('modelValue')).toBe(false)
  await view.findAll('button').find(b => b.text() === '保存草稿')!.trigger('click')
  await flushPromises()
  const payload = api.create.mock.calls[0]![0]
  expect(payload).toMatchObject({ issue_scope: 'TASK_METAL', production_task_id: 'task-1', workshop_id: 'workshop-1',
    lines: [{ requirement_id: 'pipe', requested_quantity: '12' }] })
  for (const key of ['product_line_id', 'schedule_product_id', 'plan_category']) expect(payload).not.toHaveProperty(key)
})

describe('仓库直接领料', () => {
  const directQuery = { production_task_id: 'task-1', workshop_id: 'workshop-1' }

  async function click(view: ReturnType<typeof mount>, text: string) {
    await view.findAll('button').find(button => button.text() === text)!.trigger('click')
    await flushPromises()
  }

  it('选任务后只显示可办作业，提示待审单，单款金工直接带入原计划和产品', async () => {
    route.query = {}
    api.list.mockResolvedValueOnce({ data: [], meta: { total: 0 } })
      .mockResolvedValueOnce({ data: [detail()], meta: { total: 1 } })
    const source = { plan_category: 'METAL', issue_scope: 'PRODUCT', workshop_id: 'workshop-1',
      product_line_id: 'product-1', schedule_product_id: 'plan-1' }
    api.directTasks.mockResolvedValue([{ id: 'task-1', task_number: '生产001', choices: [source] }])
    const view = mount(MaterialIssueListView, { global: { plugins: [ElementPlus], stubs: { AppWindowDialog: dialogStub } } })
    wrappers.push(view)
    await flushPromises()
    expect(view.text()).not.toContain('整单包材领料')
    await click(view, '直接领料')
    const picker = view.getComponent(dialogStub)
    picker.getComponent(ElSelect).vm.$emit('change', 'task-1')
    await flushPromises()
    expect(picker.text()).toContain('领料-001')
    expect(picker.text()).toContain('查看原单')
    expect(picker.text()).not.toContain('裁剪')
    await click(view, '金工')
    expect(api.push).toHaveBeenCalledWith({ name: 'material-issue-direct-new', query: { ...directQuery, ...source } })
  })

  it('沿用金工选料页，不默认仓管为领料人。预览只读，取消不出库，确认一次按根换算提交', async () => {
    route.name = 'material-issue-direct-new'
    route.query = { ...directQuery, plan_category: 'METAL', issue_scope: 'TASK_METAL' }
    api.options.mockResolvedValue({ production_tasks: [{ id: 'task-1', task_number: '生产001' }],
      workshops: [{ id: 'workshop-1', name: '金工车间' }],
      recipients: [{ id: 'recipient-1', name: '领取人', workshop_id: 'workshop-1' }] })
    api.requirements.mockResolvedValue({ items: [metalPipe], blockers: [], products: [product] })
    api.direct.mockResolvedValue({ data: { id: 'direct-id', issue_number: 'LL-001', status: 'ISSUED' } })
    const view = await formView(true)
    expect(view.text()).not.toContain('提交仓库审核')
    expect(view.text()).not.toContain('保存草稿')
    const vm = view.vm as any
    expect(vm.form.recipient_workshop_employee_id).toBe('')
    vm.form.recipient_workshop_employee_id = 'recipient-1'
    await view.get('[data-material-name]').trigger('click')
    await click(view, '完成选择')
    await view.get('input[aria-label="方管申请数量"]').setValue('2')
    await click(view, '出库预览')
    expect(api.requirements).toHaveBeenCalledTimes(2)
    expect(view.get('[data-testid="issue-live-preview"]').text()).toContain('2 根')
    const dialog = view.getComponent({ name: 'MaterialIssueConfirmation' })
    await dialog.findAll('button').find(button => button.text() === '取消')!.trigger('click')
    expect(api.direct).not.toHaveBeenCalled()
    expect(view.find('[data-testid="issue-live-preview"]').exists()).toBe(false)
    await click(view, '出库预览')
    const confirm = view.findAll('button').find(button => button.text() === '确认出库')!
    await Promise.all([confirm.trigger('click'), confirm.trigger('click')])
    await flushPromises()
    expect(api.direct).toHaveBeenCalledTimes(1)
    expect(api.direct.mock.calls[0]![0]).toMatchObject({ ...directQuery, issue_scope: 'TASK_METAL',
      recipient_workshop_employee_id: 'recipient-1', client_request_id: expect.any(String),
      lines: [{ requirement_id: 'pipe', requested_quantity: '12' }] })
    expect(api.create).not.toHaveBeenCalled()
    expect(api.submit).not.toHaveBeenCalled()
    expect(api.replace).toHaveBeenCalledWith({ name: 'material-issue-detail', params: { issueId: 'direct-id' } })
  })

  it('旧的直接包材链接合入装配，锁定任务与车间，预览前库存变化则不出库', async () => {
    route.name = 'material-issue-direct-new'
    route.query = { ...directQuery, issue_scope: 'TASK_PACKAGING', plan_category: 'PACKAGING' }
    const carton = { ...semi, line_type: 'RAW', section_code: 'PACKAGING', unit: '个', material_name: '彩盒' }
    api.requirements.mockResolvedValueOnce({ items: [carton], blockers: [] })
      .mockResolvedValueOnce({ items: [{ ...carton, max_issue_quantity: '2' }], blockers: [] })
    const view = await formView()
    const vm = view.vm as any
    expect(api.requirements).toHaveBeenCalledWith('task-1', '', 'workshop-1', undefined, undefined, 'TASK_ASSEMBLY')
    expect(view.findAllComponents(ElSelect).filter(item => item.props('disabled'))).toHaveLength(2)
    vm.form.recipient_workshop_employee_id = 'recipient-1'
    vm.selected[carton.requirement_id] = '5'
    await click(view, '出库预览')
    expect(api.requirements).toHaveBeenCalledTimes(2)
    expect(view.find('[data-testid="issue-live-preview"]').exists()).toBe(false)
    expect(api.direct).not.toHaveBeenCalled()
  })

  it('仓库选装配可只领包材，校验待审占用后的剩余需求，预览和确认只提交一次', async () => {
    route.name = 'material-issue-direct-new'
    route.query = { ...directQuery, issue_scope: 'TASK_ASSEMBLY', plan_category: 'ASSEMBLY' }
    api.requirements.mockResolvedValue({ items: [{ ...carton, order_remaining: '2', max_issue_quantity: '2' }], blockers: [], products: [] })
    api.direct.mockResolvedValue({ data: { id: 'direct-id', issue_number: 'LL-001', status: 'ISSUED' } })
    const view = await formView(true)
    const vm = view.vm as any
    vm.form.recipient_workshop_employee_id = 'recipient-1'
    await view.get('[data-material-name="外箱"]').trigger('click')
    await click(view, '完成选择')
    const input = view.get('input[aria-label="外箱申请数量"]')
    await input.setValue('3')
    expect(vm.validate()).toContain('超过本任务包材剩余需求')
    await click(view, '出库预览')
    expect(view.find('[data-testid="issue-live-preview"]').exists()).toBe(false)
    await input.setValue('2')
    await click(view, '出库预览')
    const preview = view.get('[data-testid="issue-live-preview"]')
    expect(preview.text()).toContain('外箱')
    expect(preview.text()).toContain('30 × 40')
    expect(preview.text()).toContain('2 个')
    await click(view, '确认出库')
    expect(api.direct).toHaveBeenCalledExactlyOnceWith(expect.objectContaining({
      ...directQuery, issue_scope: 'TASK_ASSEMBLY', reference_set_count: null,
      lines: [{ requirement_id: 'actual-carton', requested_quantity: '2' }],
    }))
    expect(api.create).not.toHaveBeenCalled()
  })
})

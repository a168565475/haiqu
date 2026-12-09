import { DOMWrapper, flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { apiClient } from '@/api/request'
import ElementPlus, { ElMessage, ElMessageBox } from 'element-plus'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import MaterialIssueFormView from './MaterialIssueFormView.vue'
import MaterialIssueDetailView from './MaterialIssueDetailView.vue'
import MaterialIssueListView from './MaterialIssueListView.vue'
import MaterialIssuePartitions from '@/components/workshop/MaterialIssuePartitions.vue'
import type { MaterialIssueProduct, MaterialRequirement } from '@/types/materialIssue'

const route = vi.hoisted(() => ({ params: {} as Record<string, string>, query: {} as Record<string, string> }))
const api = vi.hoisted(() => ({ list: vi.fn(), options: vi.fn(), products: vi.fn(), requirements: vi.fn(), detail: vi.fn(),
  create: vi.fn(), update: vi.fn(), submit: vi.fn(), preview: vi.fn(), confirm: vi.fn(), returned: vi.fn() }))
vi.mock('vue-router', () => ({ useRoute: () => route, useRouter: () => ({ push: vi.fn(), replace: vi.fn(), back: vi.fn() }) }))
vi.mock('@/stores/auth', () => ({ useAuthStore: () => ({ user: { id: 1, is_superuser: true, employee: { id: 'recipient-1' } }, identityReady: true, identityGeneration: 0, identityRequestGeneration: 0, identityVersion: null, hasPermission: () => true }) }))
vi.mock('@/api/materialIssues', async importOriginal => ({
  ...await importOriginal<typeof import('@/api/materialIssues')>(),
  fetchMaterialIssues: api.list,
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
const dialogStub = { template: '<section><slot/><slot name="footer"/></section>' }
async function formView(renderPartitions = false) {
  const wrapper = mount(MaterialIssueFormView, { global: { plugins: [ElementPlus, createPinia()],
    stubs: { MaterialIssuePartitions: !renderPartitions, AppWindowDialog: dialogStub } } })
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
  route.params = {}
  route.query = { production_task_id: 'task-1', product_line_id: 'product-1', schedule_product_id: 'schedule-product-1', plan_category: 'ASSEMBLY' }
  api.options.mockResolvedValue({ production_tasks: [{ id: 'task-1', task_number: '生产001', customer_name: '客户' }],
    workshops: [{ id: 'workshop-1', name: '装配车间' }], recipients: [{ id: 'recipient-1', name: '领料人', workshop_id: 'workshop-1' }] })
  api.products.mockResolvedValue([product])
  api.requirements.mockResolvedValue({ items: [structuredClone(semi)], blockers: [] })
})
afterEach(() => { wrappers.splice(0).forEach(wrapper => wrapper.unmount()); vi.restoreAllMocks(); vi.unstubAllGlobals() })

describe('领料产品展示', () => {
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
    expect(['规格', '颜色', '材质'].map(label => cells[headers.indexOf(label)]!.text())).toEqual(expected)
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
    const wrapper = await formView()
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
    const boxes = document.body.querySelectorAll<HTMLElement>('.el-message-box')
    expect(boxes.length).toBeGreaterThan(0)
    return new DOMWrapper(boxes[boxes.length - 1]!)
  }
  afterEach(() => { ElMessageBox.close() })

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
    const confirm = vi.spyOn(ElMessageBox, 'confirm')
    const wrapper = await filledForm([{ ...fabric, product_order_remaining: remaining }], [requested])
    await clickForm(wrapper, '提交仓库审核')
    expect(confirm).not.toHaveBeenCalled()
    expect(api.create).toHaveBeenCalledOnce()
    expect(api.submit).toHaveBeenCalledExactlyOnceWith('issue-1', saved.etag)
  })

  it('提交前按最新产品需求提示，返回保留输入，再次确认只提交一次', async () => {
    const confirm = vi.spyOn(ElMessageBox, 'confirm')
    const pipe = { ...semi, line_type: 'RAW' as const, section_code: 'PIPE', requirement_id: 'pipe',
      material_name: '上下脚', unit: '支', order_remaining: '8', max_issue_quantity: '60',
      conversion_snapshot: { kind: 'PIPE', pieces_per_bar: 6, raw_bar_length_m: '3' } }
    const wrapper = await filledForm([{ ...fabric, product_order_remaining: '5' }, pipe], ['1.2346', '12'])
    api.requirements.mockResolvedValue({ items: [pipe, fabric], blockers: [] })
    await clickForm(wrapper, '提交仓库审核')
    await clickForm(wrapper, '提交仓库审核')
    expect(confirm).toHaveBeenCalledOnce()
    const box = currentDialog()
    expect(box.text()).toContain('领料超出本产品需求')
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
    const confirm = vi.spyOn(ElMessageBox, 'confirm')
    const reads = api.requirements.mock.calls.length
    await clickForm(wrapper, '保存草稿')
    expect(confirm).not.toHaveBeenCalled()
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
    expect(text).toContain('超出2支')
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
    const confirm = vi.spyOn(ElMessageBox, 'confirm')
    const warning = vi.spyOn(ElMessage, 'warning')
    const wrapper = await filledForm([{ ...fabric, max_issue_quantity: changed ? '30' : '20' }], ['21'])
    api.requirements.mockResolvedValue({ items: [fabric], blockers: [] })
    await clickForm(wrapper, '提交仓库审核')
    expect(warning).toHaveBeenCalledWith(expect.stringContaining('超过当前可领上限'))
    expect(confirm).not.toHaveBeenCalled()
    expect(api.create).not.toHaveBeenCalled()
    expect(api.submit).not.toHaveBeenCalled()
  })
})

describe('公共库存领料数量展示与实时预检', () => {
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

it('整单包材按任务和车间显示实际规格，部分申请的草稿不绑定产品或作业计划', async () => {
  route.query = { production_task_id: 'task-1', issue_scope: 'TASK_PACKAGING' }
  const carton = { ...semi, line_type: 'RAW', section_code: 'PACKAGING', material_name: '外箱', specification: '30 × 40',
    requirement_id: 'actual-carton', unit: '个' }
  api.requirements.mockResolvedValue({ items: [carton, { ...carton, requirement_id: 'other', material_name: '内袋' }], blockers: [] })
  api.create.mockResolvedValue({ data: { id: 'pkg-draft' }, etag: 'v1' })
  const wrapper = await formView(true)
  expect(api.options).toHaveBeenCalledWith('task-1', 'TASK_PACKAGING')
  expect(api.products).not.toHaveBeenCalled()
  expect(api.requirements).toHaveBeenCalledWith('task-1', '', 'workshop-1', undefined, undefined, 'TASK_PACKAGING')
  expect(wrapper.find('[aria-label="选择产品"]').exists()).toBe(false)
  expect(wrapper.get('[data-testid="raw-partition"]').text()).toContain('30 × 40')
  const inputs = wrapper.get('[data-testid="raw-partition"]').findAll('input')
  await inputs[0]!.setValue('2')
  await wrapper.findAll('button').find(b => b.text() === '保存草稿')!.trigger('click')
  await flushPromises()
  const payload = api.create.mock.calls[0]![0]
  expect(payload).toMatchObject({ issue_scope: 'TASK_PACKAGING', production_task_id: 'task-1', workshop_id: 'workshop-1',
    lines: [{ requirement_id: 'actual-carton', requested_quantity: '2' }] })
  for (const key of ['product_line_id', 'schedule_product_id', 'plan_category']) expect(payload).not.toHaveProperty(key)
})

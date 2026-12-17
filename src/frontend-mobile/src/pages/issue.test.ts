import { DOMWrapper, flushPromises, mount } from '@vue/test-utils'
import { reactive } from 'vue'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import IssuePage from './issue.vue'
import IssueRecords from './issue-records.vue'
import { DatePicker, TimePicker, PickerGroup, Picker, showConfirmDialog } from 'vant'
import * as api from '@/api/materialIssues'
import type { MaterialRequirement } from '@/types/materialIssue'

const mocks = vi.hoisted(() => ({
  canCreate: true,
  route: { query: {} as Record<string, string>, fullPath: '/issue' }, replace: vi.fn(), push: vi.fn(),
  guards: {} as Record<string, (to: { path: string; query: Record<string, string> }) => Promise<boolean>>,
}))
vi.mock('vue-router', () => ({
  useRoute: () => mocks.route, useRouter: () => ({ replace: mocks.replace, push: mocks.push }),
  onBeforeRouteLeave: (guard: typeof mocks.guards[string]) => { mocks.guards.leave = guard },
  onBeforeRouteUpdate: (guard: typeof mocks.guards[string]) => { mocks.guards.update = guard },
}))
vi.mock('vant', async importOriginal => {
  const vant = await importOriginal<typeof import('vant')>()
  return { ...vant, showConfirmDialog: vi.fn(vant.showConfirmDialog), showDialog: vi.fn().mockResolvedValue('confirm') }
})
vi.mock('@/stores/auth', () => ({ useAuthStore: () => ({ user: { employee: { id: 'person' } },
  hasPermission: (permission: string) => permission !== 'material_issues.add_materialissue' || mocks.canCreate }) }))
vi.mock('@/utils/requestId', () => ({ createRequestId: () => 'request-one' }))
vi.mock('@/components/WorkPage.vue', () => ({ default: { template: '<div><slot /><slot name="footer" /></div>' } }))
vi.mock('@/api/materialIssues', () => ({
  createMaterialIssue: vi.fn(), fetchMaterialIssue: vi.fn(), fetchMaterialIssueOptions: vi.fn(), fetchMaterialIssueProducts: vi.fn(),
  fetchMaterialRequirements: vi.fn(), submitMaterialIssue: vi.fn(), updateMaterialIssue: vi.fn(),
}))

const ids = {
  production_task_id: '11111111-1111-4111-8111-111111111111', product_line_id: '22222222-2222-4222-8222-222222222222',
  workshop_id: '33333333-3333-4333-8333-333333333333', schedule_product_id: '44444444-4444-4444-8444-444444444444', plan_category: 'METAL',
}
const product = { id: ids.product_line_id, product_number: 'PRODUCT-TEST', product_name: '测试产品', specification: '测试规格', color: '' }
const requirement: MaterialRequirement = {
  requirement_id: 'requirement', stock_item_id: 'stock', stock_mode: 'PUBLIC_V2', line_type: 'RAW', section_code: 'HARDWARE', material_number: 'M-TEST',
  material_name: '测试材料', specification: '测试规格', color: '', unit: '件', required_quantity: '10', internal_issued_quantity: '0',
  outsourcing_issued_quantity: '0', pending_issue_quantity: '0', order_remaining: '10', available_stock: '20', max_issue_quantity: '20', validation_errors: [],
}
const draft = {
  id: '55555555-5555-4555-8555-555555555555', issue_number: 'TEST-ISSUE', status: 'DRAFT' as const, status_display: '草稿', version: 1,
  production_task: { id: ids.production_task_id, task_number: 'TEST-TASK', order_number: '' }, product,
  workshop: { id: ids.workshop_id, name: '金工车间' }, recipient: { id: 'person', name: '测试员工' }, created_by: { id: 'person', name: '测试员工' },
  issue_at: null, remark: '', line_count: 1, lines: [], submitted_at: null, issued_at: null, created_at: '', updated_at: '', audit_events: [],
}
beforeEach(() => {
  vi.resetAllMocks()
  mocks.canCreate = true
  mocks.route = reactive({ query: { ...ids }, fullPath: '/issue' })
  mocks.replace.mockImplementation(async ({ query }) => {
    if (await mocks.guards.update!({ path: '/issue', query })) { mocks.route.query = query; mocks.route.fullPath = `/issue?issue_id=${query.issue_id}` }
  })
  vi.mocked(api.fetchMaterialIssueOptions).mockResolvedValue({
    production_tasks: [{ id: ids.production_task_id, task_number: 'TEST-TASK', order_number: '' }],
    workshops: [{ id: ids.workshop_id, name: '金工车间' }], recipients: [{ id: 'person', name: '测试员工', workshop_id: ids.workshop_id }],
  })
  vi.mocked(api.fetchMaterialIssueProducts).mockResolvedValue([product])
  vi.mocked(api.fetchMaterialRequirements).mockResolvedValue({ source_revision_hash: '', blockers: [], items: [{ ...requirement }] })
  vi.mocked(api.createMaterialIssue).mockResolvedValue({ data: draft, etag: '"v1"' })
  vi.mocked(api.submitMaterialIssue).mockResolvedValue({ data: { ...draft, status: 'PENDING_REVIEW' }, etag: '"v2"' })
})

const materialDialogSelector = '[role="dialog"][aria-label="选择领料物料"]'
function materialDialog() { return new DOMWrapper(document.body).get<HTMLElement>(materialDialogSelector) }
function materialDialogVisible() {
  const popup = new DOMWrapper(document.body).find(materialDialogSelector)
  return popup.exists() && popup.isVisible()
}
async function changeMaterialTab(name: string) {
  await materialDialog().findAll('[role="tab"]').find(tab => tab.text().includes(name))!.trigger('click')
}
async function openMaterialDialog(wrapper: ReturnType<typeof mount>) {
  const button = wrapper.findAll('button').find(item => item.text() === '选择物料')!
  await button.trigger('click')
  return materialDialog()
}
async function finishSelection(action: '确认选择' | '取消') {
  await materialDialog().findAll('button').find(button => button.text() === action)!.trigger('click')
  await flushPromises()
}
async function preparedPage() {
  const wrapper = mount(IssuePage)
  await flushPromises()
  const picker = mocks.route.query.issue_id ? await openMaterialDialog(wrapper) : materialDialog()
  for (const tab of picker.findAll('[role="tab"]')) {
    if (tab.attributes('disabled') !== undefined) continue
    await tab.trigger('click')
    for (const checkbox of picker.findAll('input[type="checkbox"]').filter(item => item.isVisible())) await checkbox.setValue(true)
  }
  await finishSelection('确认选择')
  await wrapper.get('input[inputmode="decimal"]').setValue('2')
  return wrapper
}
function submitButton(wrapper: ReturnType<typeof mount>) {
  return wrapper.findAll('button').find(button => /提交领料申请|继续提交此申请|核对并继续提交/.test(button.text()))!
}
describe('领料申请两步保存恢复', () => {
  it('旧管材链接只打开装配生产领料，管材和原材料独立填数、合单提交', async () => {
    const scope = { production_task_id: ids.production_task_id, workshop_id: ids.workshop_id, issue_scope: 'TASK_ASSEMBLY' as const }
    mocks.route.query = { production_task_id: ids.production_task_id, workshop_id: ids.workshop_id,
      plan_category: 'ASSEMBLY', assembly_tubes: '1' }
    const workshop = { id: ids.workshop_id, name: '装配车间' }
    vi.mocked(api.fetchMaterialIssueOptions).mockResolvedValue({
      production_tasks: [draft.production_task], workshops: [workshop],
      recipients: [{ id: 'person', name: '测试员工', workshop_id: ids.workshop_id }],
    })
    vi.mocked(api.fetchMaterialRequirements).mockResolvedValue({ source_revision_hash: '', blockers: [],
      products: [{ ...product, quantity: '1000', color: '红色', unit: '张' }, { ...product, id: 'blue', quantity: '1000', color: '蓝色', unit: '张' }],
      items: [
        { ...requirement, material_name: '铆钉', quantity_per_set: '1' },
        { ...requirement, requirement_id: 'tube', line_type: 'SEMI', section_code: 'SEMI', stock_item_id: 'silver',
          material_name: '前脚管', color: '银灰', unit: '支', quantity_per_set: '2' },
      ] })
    const saved = { ...draft, issue_scope: scope.issue_scope, workshop, product: null, plan_category: 'ASSEMBLY' }
    vi.mocked(api.createMaterialIssue).mockResolvedValue({ data: saved, etag: '"v1"' })
    vi.mocked(api.submitMaterialIssue).mockResolvedValue({ data: { ...saved, status: 'PENDING_REVIEW' }, etag: '"v2"' })
    const view = mount(IssuePage)
    await flushPromises()
    expect(view.text()).not.toContain('合并领管材')
    expect(api.fetchMaterialRequirements).toHaveBeenCalledWith(expect.objectContaining(scope))
    await materialDialog().get('input[aria-label="选择铆钉"]').setValue(true)
    await changeMaterialTab('半成品')
    expect(materialDialog().find('.picker-colors').exists()).toBe(false)
    await materialDialog().get('[data-section="PIPE"] input[aria-label="选择前脚管"]').setValue(true)
    await finishSelection('确认选择')
    await view.get('.set-count-field input').setValue('3')
    const values = () => view.findAll<HTMLInputElement>('.request-field input').map(input => input.element.value)
    expect(values()).toEqual(['3', ''])
    await view.get('.issue-section-head[data-section="PIPE"] input').setValue('4')
    expect(values()).toEqual(['3', '8'])
    await submitButton(view).trigger('click')
    await flushPromises()
    expect(api.createMaterialIssue).toHaveBeenCalledExactlyOnceWith(expect.objectContaining({
      ...scope, reference_set_count: 3, assembly_set_counts: { pipe: 4, sewing: [] }, lines: [
        expect.objectContaining({ requirement_id: 'requirement', requested_quantity: '3' }),
        expect.objectContaining({ requirement_id: 'tube', requested_quantity: '8' }),
      ],
    }))
    expect(api.submitMaterialIssue).toHaveBeenCalledOnce()
    view.unmount()
  })
  it('装配草稿还原分区、分色参考数量，手改的申请数和重试的版本不受切色影响', async () => {
    mocks.route.query = { issue_id: draft.id }
    const colors = [{ id: 'navy', label: '藏青' }, { id: 'gray', label: '深灰' }]
    const items: MaterialRequirement[] = [
      { ...requirement, quantity_per_set: '1' },
      { ...requirement, requirement_id: 'tube', line_type: 'SEMI', quantity_per_set: '2', unit: '支' },
      ...colors.map(option => ({ ...requirement, line_type: 'SEMI' as const, requirement_id: option.id, material_name: '椅面',
        product_color_option: option, product_color_options: [{ ...option, quantity_per_set: '1' }] })),
    ]
    const workshop = { id: ids.workshop_id, name: '装配车间' }
    const saved = { ...draft, issue_scope: 'TASK_ASSEMBLY' as const, plan_category: 'ASSEMBLY', product: null, workshop,
      issue_at: '2026-09-28T09:00:00+08:00', reference_set_count: 3, assembly_set_counts: { pipe: 4,
        sewing: colors.map((o, i) => ({ product_line_id: o.id, count: 5 + i, label: o.label })) },
      lines: items.map((row, i) => ({ ...row, id: row.requirement_id, requested_quantity: ['2','7','4','6'][i]!, issued_quantity: null })) }
    vi.mocked(api.fetchMaterialIssueOptions).mockResolvedValue({ production_tasks: [draft.production_task],
      workshops: [workshop], recipients: [{ id: 'person', name: '测试员工', workshop_id: ids.workshop_id }] })
    vi.mocked(api.fetchMaterialRequirements).mockResolvedValue({ source_revision_hash: '', blockers: [], items })
    vi.mocked(api.fetchMaterialIssue).mockResolvedValue({ data: saved, etag: '"v1"' })
    vi.mocked(api.updateMaterialIssue).mockResolvedValue({ data: saved, etag: '"v2"' })
    vi.mocked(api.submitMaterialIssue).mockRejectedValue(new Error('暂未提交'))
    const view = mount(IssuePage)
    await flushPromises()
    expect(view.findAll<HTMLInputElement>('.set-count-field input').map(i => i.element.value)).toEqual(['3','4','5'])
    const values = () => view.findAll<HTMLInputElement>('.request-field input').map(i => i.element.value)
    expect(values()).toEqual(['2','7','4','6'])
    await view.get('.sewn-count select').setValue('gray')
    expect(view.get<HTMLInputElement>('.sewn-count input').element.value).toBe('6')
    await submitButton(view).trigger('click')
    await flushPromises()
    expect(api.updateMaterialIssue).not.toHaveBeenCalled()
    await view.get('.sewn-count input').setValue('8')
    expect(values()).toEqual(['2','7','4','8'])
    await submitButton(view).trigger('click')
    await flushPromises()
    expect(api.updateMaterialIssue).toHaveBeenCalledExactlyOnceWith(draft.id, expect.objectContaining({
      reference_set_count: 3, assembly_set_counts: { pipe: 4, sewing: [
        { product_line_id: 'navy', count: 5 }, { product_line_id: 'gray', count: 8 }] },
    }), '"v1"')
    view.unmount()
  })

  it.each(['SEWING', 'ASSEMBLY'] as const)('%s 整单默认打开原料，半成品标出款色，整单套数只用于共有原料', async category => {
    const scope = { production_task_id: ids.production_task_id, workshop_id: ids.workshop_id, issue_scope: `TASK_${category}` as const }
    mocks.route.query = { ...scope, plan_category: category }
    const workshop = { id: ids.workshop_id, name: category === 'SEWING' ? '车缝车间' : '装配车间' }
    vi.mocked(api.fetchMaterialIssueOptions).mockResolvedValue({
      production_tasks: [draft.production_task], workshops: [workshop],
      recipients: [{ id: 'person', name: '测试员工', workshop_id: ids.workshop_id }],
    })
    vi.mocked(api.fetchMaterialRequirements).mockResolvedValue({ source_revision_hash: '', blockers: [],
      products: [{ ...product, quantity: '1000', color: '红色', unit: '张' }, { ...product, id: 'blue', quantity: '1000', color: '蓝色', unit: '张' }],
      items: [
        { ...requirement, section_code: 'AUXILIARY', material_name: '包边带', quantity_per_set: '2', unit: '米' },
        { ...requirement, requirement_id: 'part', line_type: 'SEMI', section_code: 'SEMI', stock_item_id: 'semi', material_name: '座面', color: '蓝色款 · 黑色' },
      ] })
    const saved = { ...draft, issue_scope: scope.issue_scope, workshop, product: null, plan_category: category }
    vi.mocked(api.createMaterialIssue).mockResolvedValue({ data: saved, etag: '"v1"' })
    vi.mocked(api.submitMaterialIssue).mockResolvedValue({ data: { ...saved, status: 'PENDING_REVIEW' }, etag: '"v2"' })
    const wrapper = mount(IssuePage)
    await flushPromises()
    expect(api.fetchMaterialIssueProducts).not.toHaveBeenCalled()
    expect(api.fetchMaterialRequirements).toHaveBeenCalledWith(expect.objectContaining(scope))
    expect(wrapper.text()).toContain('订单数量 2,000 张')
    expect(materialDialogVisible()).toBe(true)
    expect(materialDialog().get('[role="tab"][aria-selected="true"]').text()).toBe(category === 'SEWING' ? '辅料' : '原材料')
    await materialDialog().get('input[aria-label="选择包边带"]').setValue(true)
    if (category === 'SEWING') {
      await finishSelection('确认选择')
      expect(materialDialog().get('[role="tab"][aria-selected="true"]').text()).toBe('裁片')
    } else await changeMaterialTab('半成品')
    expect(materialDialog().text()).toContain('蓝色款 · 黑色')
    await finishSelection('确认选择')
    expect(wrapper.get('.set-count-field .van-field__button').text()).toBe('张')
    await wrapper.get('.set-count-field input').setValue('3')
    expect(wrapper.get<HTMLInputElement>('.request-field input').element.value).toBe('6')
    await submitButton(wrapper).trigger('click')
    await flushPromises()
    const payload = vi.mocked(api.createMaterialIssue).mock.calls[0]![0]
    expect(payload).toMatchObject({ ...scope, reference_set_count: 3, lines: [{ requirement_id: 'requirement', requested_quantity: '6' }] })
    for (const key of ['product_line_id', 'schedule_product_id', 'plan_category']) expect(payload).not.toHaveProperty(key)
    expect(api.submitMaterialIssue).toHaveBeenCalledOnce()
    wrapper.unmount()
  })
  it('多色车缝进弹窗就能选色，确认辅料后只显示同色裁片，套数按所选颜色计算', async () => {
    mocks.route.query = { production_task_id: ids.production_task_id, workshop_id: ids.workshop_id,
      issue_scope: 'TASK_SEWING', plan_category: 'SEWING' }
    vi.mocked(api.fetchMaterialIssueOptions).mockResolvedValue({ production_tasks: [draft.production_task],
      workshops: [{ id: ids.workshop_id, name: '车缝车间' }], recipients: [] })
    const navy = { id: 'navy', label: '藏青', quantity_per_set: '5.95' }
    const grey = { id: 'grey', label: '深灰', quantity_per_set: '5.95' }
    const base = { ...requirement, section_code: 'AUXILIARY', unit: '米', quantity_per_set: null }
    vi.mocked(api.fetchMaterialRequirements).mockResolvedValue({ source_revision_hash: '', blockers: [],
      products: [navy, grey].map(o => ({ ...product, id: o.id, color: o.label, quantity: '500', unit: '张' })),
      items: [
        { ...base, material_name: '包边带', color: '#29', product_color_options: [navy] },
        { ...base, requirement_id: 'grey-tape', material_name: '包边带', color: '#32', product_color_options: [grey] },
        { ...base, requirement_id: 'rope', material_name: '袋口绳', color: '黑色',
          product_color_options: [{ ...navy, quantity_per_set: '0.71' }, { ...grey, quantity_per_set: '0.82' }] },
        ...[navy, grey].map(o => ({ ...base, requirement_id: o.id, line_type: 'SEMI' as const, section_code: 'SEMI',
          material_name: '管套', unit: '片', color: o.label + '款 · 白色', product_color_option: o,
          product_color_options: [{ ...o, quantity_per_set: '2' }] })),
      ] })
    const view = mount(IssuePage)
    await flushPromises()
    const dialog = materialDialog()
    expect(dialog.get('.picker-color-select').attributes('aria-expanded')).toBe('true')
    expect(dialog.findAll('input[type=checkbox]')).toHaveLength(0)
    await dialog.get<HTMLInputElement>('input[value="grey"]').trigger('click')
    expect(dialog.text()).toContain('#32')
    expect(dialog.text()).not.toContain('#29')
    for (const input of dialog.findAll('input[type=checkbox]')) await input.setValue(true)
    await finishSelection('确认选择')
    expect(dialog.get('[role=tab][aria-selected=true]').text()).toBe('裁片')
    expect(dialog.get('footer span').text()).toBe('辅料 2 项 · 裁片 0 项')
    expect(dialog.text()).toContain('深灰款 · 白色')
    expect(dialog.text()).not.toContain('藏青款')
    await dialog.get('input[type=checkbox]').setValue(true)
    await finishSelection('确认选择')
    await view.get('.set-count-field input').setValue('100')
    expect(view.get('.set-count-field').text()).toContain('深灰')
    expect(view.findAll<HTMLInputElement>('.request-field input').map(input => input.element.value)).toEqual(['595', '82', '200'])
    expect(view.text()).not.toContain('这项请按实际领取数量填写')
    view.unmount()
  })
  it.each([false, true])('装配按勾选的车缝颜色分别填写，管材的数量始终保留（混选 %s）', async mixed => {
    mocks.route.query = { production_task_id: ids.production_task_id, workshop_id: ids.workshop_id,
      issue_scope: 'TASK_ASSEMBLY', plan_category: 'ASSEMBLY' }
    vi.mocked(api.fetchMaterialIssueOptions).mockResolvedValue({ production_tasks: [draft.production_task],
      workshops: [{ id: ids.workshop_id, name: '装配车间' }], recipients: [] })
    const colors = ['藏青', '深灰'].map((label, i) => ({ id: 'part-' + i, label, quantity_per_set: '1' }))
    const base = { ...requirement, line_type: 'SEMI' as const, section_code: 'SEMI' }
    vi.mocked(api.fetchMaterialRequirements).mockResolvedValue({ source_revision_hash: '', blockers: [], items: [
      { ...base, material_name: '前脚管', quantity_per_set: '2' },
      ...colors.map(option => ({ ...base, material_name: '椅面', color: option.label, requirement_id: option.id,
        product_color_option: option, product_color_options: [option] })),
    ] })
    const view = mount(IssuePage)
    await flushPromises()
    const dialog = materialDialog()
    const pipeSection = dialog.get('[data-section="PIPE"]')
    const sewnSection = dialog.get('[data-section="SEWN_PART"]')
    expect(pipeSection.find('.picker-colors').exists()).toBe(false)
    expect(sewnSection.text()).not.toContain('前脚管')
    const pipe = pipeSection.get<HTMLInputElement>('input[aria-label="选择前脚管"]')
    await pipe.setValue(true)
    await sewnSection.get('input[aria-label="选择椅面"]').setValue(true)
    await sewnSection.findAll('.picker-colors button')[1]!.trigger('click')
    expect(pipe.element.checked).toBe(true)
    expect(sewnSection.text()).toContain('深灰')
    if (mixed) await dialog.get('input[aria-label="选择椅面"]').setValue(true)
    await finishSelection('确认选择')
    await view.get('.issue-section-head[data-section="PIPE"] input').setValue('5')
    expect(view.findAll('.issue-section-heading').map(header => header.text())).toEqual(['管材', '车缝部位'])
    const values = () => view.findAll<HTMLInputElement>('.request-field input').map(input => input.element.value)
    expect(values()).toEqual(mixed ? ['10', '', ''] : ['10', ''])
    const color = view.get<HTMLSelectElement>('.sewn-count select')
    expect(color.element.options.length).toBe(mixed ? 2 : 1)
    const count = view.get<HTMLInputElement>('.sewn-count input')
    await count.setValue('7')
    expect(values()).toEqual(mixed ? ['10', '7', ''] : ['10', '7'])
    if (mixed) {
      await view.findAll('.request-field input')[1]!.setValue('3')
      await color.setValue('part-1')
      expect(count.element.value).toBe('')
      await count.setValue('4')
      await color.setValue('part-0')
      expect(count.element.value).toBe('7')
      expect(values()).toEqual(['10', '3', '4'])
    }
    view.unmount()
  })

  it.each(['SEWING', 'ASSEMBLY'])('%s 半成品切换产品颜色，保留已选及直交裁片，装配管材不分产品色', async category => {
    const sewing = category === 'SEWING'
    mocks.route.query = { production_task_id: ids.production_task_id, workshop_id: ids.workshop_id,
      issue_scope: `TASK_${category}`, plan_category: category }
    vi.mocked(api.fetchMaterialIssueOptions).mockResolvedValue({ production_tasks: [draft.production_task],
      workshops: [{ id: ids.workshop_id, name: sewing ? '车缝车间' : '装配车间' }], recipients: [] })
    const part = { ...requirement, line_type: 'SEMI' as const, section_code: 'SEMI', material_name: '座面' }
    const parts = ['红色', '蓝色'].map((label, i) => ({
      ...part, requirement_id: 'part-' + i, product_color_option: { id: 'p-' + i, label }, color: label + '款 · 黑色',
      ...(sewing ? { available_stock: '0', max_issue_quantity: '0', direct_available_quantity: '10' } : {}),
    }))
    vi.mocked(api.fetchMaterialRequirements).mockResolvedValue({ source_revision_hash: '', blockers: [],
      items: sewing ? parts : [...parts, { ...part, material_name: '前脚管' }] })
    const wrapper = mount(IssuePage)
    await flushPromises()
    const dialog = materialDialog()
    const colors = dialog.findAll('.picker-colors button')
    expect(colors.map(button => button.text())).toEqual(['红色', '蓝色'])
    expect(dialog.get('[role="tabpanel"]').text()).toContain('红色款 · 黑色')
    expect(dialog.get('[role="tabpanel"]').text()).not.toContain('蓝色款')
    await dialog.get('input[aria-label="选择座面"]').setValue(true)
    await colors[1]!.trigger('click')
    expect(dialog.get('[role="tabpanel"]').text()).toContain('蓝色款 · 黑色')
    expect(dialog.get('[role="tabpanel"]').text()).not.toContain('红色款')
    if (!sewing) expect(dialog.text()).toContain('前脚管')
    await dialog.get('input[aria-label="选择座面"]').setValue(true)
    if (sewing) {
      await changeMaterialTab('辅料')
      expect(dialog.text()).toContain('本任务暂无可选的车缝辅料')
      await changeMaterialTab('裁片')
    }
    expect(dialog.get('.picker-colors [aria-pressed="true"]').text()).toBe('蓝色')
    await finishSelection('确认选择')
    const cards = wrapper.findAll('.material-card')
    expect(cards).toHaveLength(2)
    expect(cards[0]!.text()).toContain('红色款 · 黑色')
    expect(cards[1]!.text()).toContain('蓝色款 · 黑色')
    wrapper.unmount()
  })
  it('整单裁剪进入即弹出原料，不加载单款，按所选面料的实际米数申请', async () => {
    const scope = { production_task_id: ids.production_task_id, workshop_id: ids.workshop_id, issue_scope: 'TASK_CUTTING' as const }
    mocks.route.query = { ...scope, plan_category: 'CUTTING' }
    const workshop = { id: ids.workshop_id, name: '车缝车间' }
    vi.mocked(api.fetchMaterialIssueOptions).mockResolvedValue({
      production_tasks: [draft.production_task], workshops: [workshop],
      recipients: [{ id: 'person', name: '测试员工', workshop_id: ids.workshop_id }],
    })
    vi.mocked(api.fetchMaterialRequirements).mockResolvedValue({ source_revision_hash: '', blockers: [], items: [{
      ...requirement, material_name: '网布', section_code: 'FABRIC', color: '黑色', unit: '米', required_quantity: '18.4',
      specification: '黑色 / 尼龙 / 420D', material_selection_snapshot: { schema_version: 1, attributes: { color: '黑色', material: '尼龙', fabric_spec: '420D' } },
      order_remaining: '9.2', pending_issue_quantity: '9.2', max_issue_quantity: '9.2',
    }] })
    const saved = { ...draft, issue_scope: scope.issue_scope, workshop, product: null, plan_category: 'CUTTING' }
    vi.mocked(api.createMaterialIssue).mockResolvedValue({ data: saved, etag: '"v1"' })
    vi.mocked(api.submitMaterialIssue).mockResolvedValue({ data: { ...saved, status: 'PENDING_REVIEW' }, etag: '"v2"' })
    const wrapper = mount(IssuePage)
    await flushPromises()
    expect(api.fetchMaterialIssueProducts).not.toHaveBeenCalled()
    expect(api.fetchMaterialRequirements).toHaveBeenCalledWith(expect.objectContaining(scope))
    expect(materialDialogVisible()).toBe(true)
    expect(materialDialog().text()).toContain('选择裁剪原材料')
    expect(materialDialog().text()).not.toContain('半成品')
    expect(materialDialog().text().match(/黑色/g)).toHaveLength(1)
    expect(materialDialog().text()).toContain('尼龙 · 420D')
    await materialDialog().get('input[aria-label="选择网布"]').setValue(true)
    await finishSelection('确认选择')
    await wrapper.get('.request-field input').setValue('9.2')
    await submitButton(wrapper).trigger('click')
    await flushPromises()
    const payload = vi.mocked(api.createMaterialIssue).mock.calls[0]![0]
    expect(payload).toMatchObject({ ...scope, lines: [{ requirement_id: 'requirement', requested_quantity: '9.2' }] })
    for (const key of ['product_line_id', 'schedule_product_id', 'plan_category']) expect(payload).not.toHaveProperty(key)
    expect(api.submitMaterialIssue).toHaveBeenCalledOnce()
    wrapper.unmount()
  })
  it('裁剪进入即选面料，取消后正文为空，确认后按米手填', async () => {
    mocks.route.query.plan_category = 'CUTTING'
    vi.mocked(api.fetchMaterialIssueOptions).mockResolvedValue({
      production_tasks: [{ id: ids.production_task_id, task_number: 'TEST-TASK', order_number: '' }],
      workshops: [{ id: ids.workshop_id, name: '车缝车间' }], recipients: [{ id: 'person', name: '测试员工', workshop_id: ids.workshop_id }],
    })
    vi.mocked(api.fetchMaterialRequirements).mockResolvedValue({ source_revision_hash: '', blockers: [], items: [{
      ...requirement, material_name: '蓝色面料', section_code: 'FABRIC', unit: '米', quantity_per_set: '2',
    }] })
    const wrapper = mount(IssuePage)
    await flushPromises()
    expect(materialDialogVisible()).toBe(true)
    expect(materialDialog().findAll('[role="tab"]').map(tab => tab.text())).toEqual(['原材料', '半成品'])
    await materialDialog().get('input[aria-label="选择蓝色面料"]').setValue(true)
    await finishSelection('取消')
    expect(wrapper.find('.material-card').exists()).toBe(false)
    expect(wrapper.findAll('button').filter(button => button.text() === '选择物料')).toHaveLength(1)
    await openMaterialDialog(wrapper)
    const checkbox = materialDialog().get<HTMLInputElement>('input[aria-label="选择蓝色面料"]')
    expect(checkbox.element.checked).toBe(false)
    await checkbox.setValue(true)
    await finishSelection('确认选择')
    expect(wrapper.get('.submit-bar > span').text()).toBe('已选 1 项材料')
    expect(wrapper.find('.set-count-field').exists()).toBe(false)
    const card = wrapper.get('.material-card')
    expect(card.get('.available').text()).toMatch(/现在能领\s*20\s*米/)
    expect(card.get('.request-field label').text()).toBe('这次要领')
    expect(card.get('.request-unit').text()).toBe('米')
    const amount = wrapper.get<HTMLInputElement>('.request-field input')
    expect(amount.element.value).toBe('')
    await amount.setValue('0')
    expect(wrapper.find('.material-card [role="alert"]').exists()).toBe(false)
    await amount.setValue('1.25')
    await submitButton(wrapper).trigger('click'); await flushPromises()
    expect(api.createMaterialIssue).toHaveBeenCalledWith(expect.objectContaining({
      lines: [{ requirement_id: requirement.requirement_id, requested_quantity: '1.25' }],
    }))
    wrapper.unmount()
  })
  it('无新建权限或打开已提交单据时不弹出选料窗', async () => {
    mocks.canCreate = false
    const newPage = mount(IssuePage)
    await flushPromises()
    expect(materialDialogVisible()).toBe(false)
    newPage.unmount()
    mocks.canCreate = true
    mocks.route.query = { issue_id: draft.id }
    vi.mocked(api.fetchMaterialIssue).mockResolvedValue({ data: { ...draft, status: 'PENDING_REVIEW' }, etag: '"v1"' })
    const readOnly = mount(IssuePage)
    await flushPromises()
    expect(readOnly.text()).toContain('等待仓库发料')
    expect(materialDialogVisible()).toBe(false)
    readOnly.unmount()
  })
  it('仅有半成品时默认展示半成品，直接关闭不会加入未确认的材料', async () => {
    mocks.route.query.plan_category = 'SEWING'
    vi.mocked(api.fetchMaterialRequirements).mockResolvedValue({ source_revision_hash: '', blockers: [], items: [{
      ...requirement, line_type: 'SEMI', material_name: '裁片', unit: '片',
    }] })
    const wrapper = mount(IssuePage)
    await flushPromises()
    expect(materialDialog().get('[role="tab"][aria-selected="true"]').text()).toBe('半成品')
    await materialDialog().get('input[aria-label="选择裁片"]').setValue(true)
    await changeMaterialTab('原材料')
    expect(materialDialog().find('input[type="checkbox"]').exists()).toBe(false)
    expect(materialDialog().get('[role="tabpanel"]').text()).toContain('没有可选的原材料')
    await materialDialog().trigger('keydown', { key: 'Escape' })
    await flushPromises()
    expect(materialDialogVisible()).toBe(false)
    expect(wrapper.find('.material-card').exists()).toBe(false)
    await openMaterialDialog(wrapper)
    expect(materialDialog().get<HTMLInputElement>('input[aria-label="选择裁片"]').element.checked).toBe(false)
    wrapper.unmount()
  })
  it('金工原管在手机上按根显示和填写，由系统换算提交', async () => {
    const pipe: MaterialRequirement = { ...requirement, section_code: 'PROFILE', material_name: '方管', unit: '支',
      required_quantity: '60', order_remaining: '60', available_stock: '60', max_issue_quantity: '48',
      conversion_snapshot: { kind: 'PIPE', pieces_per_bar: 6, raw_bar_length_m: '3.05' } }
    vi.mocked(api.fetchMaterialRequirements).mockResolvedValue({ source_revision_hash: '', blockers: [], items: [pipe] })
    const wrapper = mount(IssuePage)
    await flushPromises()
    expect(materialDialogVisible()).toBe(true)
    expect(materialDialog().findAll('[role="tab"]').map(tab => tab.text())).toEqual(['原材料', '半成品'])
    await materialDialog().get('input[aria-label="选择方管"]').setValue(true)
    await finishSelection('确认选择')
    expect(wrapper.get('.submit-bar > span').text()).toBe('已选 1 项材料')
    const input = wrapper.get<HTMLInputElement>('.request-field input')
    expect(wrapper.find('.set-count-field').exists()).toBe(false)
    const card = wrapper.get('.material-card')
    expect(card.get('.available').text()).toMatch(/现在能领\s*8\s*根/)
    expect(card.get('.request-field label').text()).toBe('这次要领')
    expect(card.get('.request-unit').text()).toBe('根')
    expect(input.attributes('inputmode')).toBe('numeric')
    await input.setValue('1.5')
    expect(wrapper.get('.request-field .van-field__error-message').text()).toContain('整根数')
    await submitButton(wrapper).trigger('click')
    await flushPromises()
    expect(api.createMaterialIssue).not.toHaveBeenCalled()
    await input.setValue('3')
    await submitButton(wrapper).trigger('click')
    await flushPromises()
    expect(api.createMaterialIssue).toHaveBeenCalledExactlyOnceWith(expect.objectContaining({
      lines: [{ requirement_id: pipe.requirement_id, requested_quantity: '18' }],
    }))
    wrapper.unmount()
  })

  it('提交前复核产品剩余，超出的面料按四位小数提示，返回保留输入，确认才保存并提交', async () => {
    const wrapper = await preparedPage()
    const input = wrapper.get<HTMLInputElement>('input[inputmode="decimal"]')
    await input.setValue('1.2346')
    vi.mocked(api.fetchMaterialRequirements).mockResolvedValue({ source_revision_hash: '', blockers: [], items: [
      { ...requirement, material_name: '蓝色面料', unit: '米', product_order_remaining: '1.2345' },
    ] })
    await submitButton(wrapper).trigger('click'); await flushPromises()
    expect(showConfirmDialog).toHaveBeenCalledWith(expect.objectContaining({ title: '领料超出本产品需求' }))
    const dialog = new DOMWrapper(document.body.querySelector<HTMLElement>('.van-dialog')!)
    expect(dialog.text()).toContain('蓝色面料')
    expect(dialog.text()).toContain('超出 0.0001 米')
    expect(api.createMaterialIssue).not.toHaveBeenCalled()
    await dialog.get('.van-dialog__cancel').trigger('click'); await flushPromises()
    expect(input.element.value).toBe('1.2346')
    expect(api.createMaterialIssue).not.toHaveBeenCalled()
    expect(api.submitMaterialIssue).not.toHaveBeenCalled()
    await submitButton(wrapper).trigger('click'); await flushPromises()
    await dialog.get('.van-dialog__confirm').trigger('click'); await flushPromises()
    expect(api.createMaterialIssue).toHaveBeenCalledOnce()
    expect(api.submitMaterialIssue).toHaveBeenCalledOnce()
    wrapper.unmount()
  })

  it.each(['2', '8', null])('剩余需求为 %s，领 2 件时直接提交', async remaining => {
    vi.mocked(api.fetchMaterialRequirements).mockResolvedValue({ source_revision_hash: '', blockers: [], items: [
      { ...requirement, order_remaining: '0', product_order_remaining: remaining },
    ] })
    const wrapper = await preparedPage()
    await submitButton(wrapper).trigger('click'); await flushPromises()
    expect(showConfirmDialog).not.toHaveBeenCalled()
    expect(api.submitMaterialIssue).toHaveBeenCalledOnce()
    wrapper.unmount()
  })

  it('编辑时同部位不同工艺合计超量，确认前不修改草稿', async () => {
    mocks.route.query.issue_id = draft.id
    vi.mocked(api.fetchMaterialIssue).mockResolvedValue({ data: { ...draft, issue_at: '2026-09-28T09:00:00+08:00' }, etag: '"v1"' })
    vi.mocked(api.updateMaterialIssue).mockResolvedValue({ data: draft, etag: '"edited"' })
    const semi = { ...requirement, line_type: 'SEMI' as const, unit: '支', component_order_remaining: '3',
      conversion_snapshot: { kind: 'SEMI_PIPE', component_identity: 'front-leg' } }
    vi.mocked(api.fetchMaterialRequirements).mockResolvedValue({ source_revision_hash: '', blockers: [], items: [
      semi, { ...semi, requirement_id: 'bent', completed_craft: '弯管' },
    ] })
    const wrapper = await preparedPage()
    await wrapper.findAll('input[inputmode="decimal"]')[1]!.setValue('2')
    await submitButton(wrapper).trigger('click'); await flushPromises()
    const dialog = new DOMWrapper(document.body.querySelector<HTMLElement>('.van-dialog')!)
    expect(dialog.text()).toContain('剩余需求 3 支，本次领 4 支，超出 1 支')
    expect(api.updateMaterialIssue).not.toHaveBeenCalled()
    expect(api.fetchMaterialRequirements).toHaveBeenLastCalledWith(expect.objectContaining({ issue_id: draft.id }))
    await dialog.get('.van-dialog__confirm').trigger('click'); await flushPromises()
    expect(api.updateMaterialIssue).toHaveBeenCalledOnce()
    expect(api.submitMaterialIssue).toHaveBeenCalledOnce()
    wrapper.unmount()
  })

  it('有五金缺用量仍可提交其他材料，任务级错误仍会拦截', async () => {
    const detail = '五金件第4行 长铁片 450*15*1.5，缺少用量。'
    const page = { source_revision_hash: '', items: [requirement] }
    vi.mocked(api.fetchMaterialRequirements).mockResolvedValue({ ...page, blockers: [
      { code: 'CATALOG_SOURCE_INVALID', section_code: 'HARDWARE', excluded_from_issue: true, detail },
    ] })
    const wrapper = await preparedPage()
    expect(wrapper.text()).toContain(detail)
    expect(wrapper.text()).toContain('其他材料可正常申请')
    await submitButton(wrapper).trigger('click'); await flushPromises()
    expect(api.createMaterialIssue).toHaveBeenCalledWith(expect.objectContaining({
      lines: [{ requirement_id: requirement.requirement_id, requested_quantity: '2' }],
    }))
    expect(api.submitMaterialIssue).toHaveBeenCalledTimes(1)
    wrapper.unmount()
  })

  it('领料提交前 BOM 失效时拦截保存', async () => {
    const wrapper = await preparedPage()
    vi.mocked(api.fetchMaterialRequirements).mockResolvedValue({ source_revision_hash: '', items: [requirement],
      blockers: [{ code: 'BOM_NOT_VERIFIED', detail: '最新 BOM 尚未确认。' }] })
    await submitButton(wrapper).trigger('click'); await flushPromises()
    expect(api.createMaterialIssue).not.toHaveBeenCalled()
    expect(api.submitMaterialIssue).not.toHaveBeenCalled()
    expect(wrapper.text()).toContain('当前原材料需求存在未解析项')
    wrapper.unmount()
  })

  it('填写后库存不足时先提示库存，拦住确认与保存', async () => {
    const wrapper = await preparedPage()
    vi.mocked(api.fetchMaterialRequirements).mockResolvedValue({ source_revision_hash: '', blockers: [], items: [
      { ...requirement, max_issue_quantity: '1', order_remaining: '0' },
    ] })
    await submitButton(wrapper).trigger('click'); await flushPromises()
    expect(wrapper.text()).toContain('申请数量超过当前可领上限')
    expect(showConfirmDialog).not.toHaveBeenCalled()
    expect(api.createMaterialIssue).not.toHaveBeenCalled()
    wrapper.unmount()
  })

  it('车缝可切换裁片库存领取和裁剪直交，按所选余量校验并提交真实来源', async () => {
    mocks.route.query.plan_category = 'SEWING'
    vi.mocked(api.fetchMaterialRequirements).mockResolvedValue({ source_revision_hash: '', blockers: [], items: [{ ...requirement,
      component_kind: 'CUT_PIECE', parent_part_name: '床面', line_type: 'SEMI', unit: '片', direct_available_quantity: '10',
      available_stock: '0', max_issue_quantity: '0', warehouse_zones: ['半成品一区'],
    }] })
    const wrapper = await preparedPage()
    const card = wrapper.get('.material-card')
    expect(card.get('details').text()).toMatch(/所属部位\s*床面/)
    expect(card.text()).toMatch(/现在能领\s*0\s*片/)
    expect(card.text()).toContain('还差 2 片')
    await wrapper.findAll('button').find(button => button.text() === '裁剪直交')!.trigger('click')
    expect(wrapper.find('.request-field .van-field__error-message').exists()).toBe(false)
    expect(card.text()).toMatch(/现在可直交\s*10\s*片/)
    expect(wrapper.text()).not.toContain('库区：半成品一区')
    await submitButton(wrapper).trigger('click'); await flushPromises()
    expect(api.createMaterialIssue).toHaveBeenCalledWith(expect.objectContaining({
      lines: [{ requirement_id: 'requirement', requested_quantity: '2', source_kind: 'CUTTING_DIRECT' }],
    }))
    wrapper.unmount()
  })
  it('装配勾选后按套生成数量，增加材料、取消勾选和提交复核都保留手改值', async () => {
    mocks.route.query.plan_category = 'ASSEMBLY'
    vi.mocked(api.fetchMaterialIssueProducts).mockResolvedValue([{ ...product, unit: '张' }])
    const raw = { ...requirement, quantity_per_set: '2', unit: '个', max_issue_quantity: '750', product_order_remaining: null }
    const semi = { ...raw, requirement_id: 'part', material_name: '车缝部位', stock_item_id: 'part-stock', line_type: 'SEMI' as const,
      quantity_per_set: '1', unit: '片', max_issue_quantity: '500' }
    vi.mocked(api.fetchMaterialRequirements).mockResolvedValue({ source_revision_hash: '', blockers: [], items: [raw, semi] })
    const wrapper = mount(IssuePage)
    await flushPromises()
    const picker = materialDialog()
    expect(picker.isVisible()).toBe(true)
    const [rawTab, semiTab] = picker.findAll('[role="tab"]')
    expect(rawTab!.text()).toContain('原材料')
    expect(semiTab!.text()).toContain('半成品')
    expect(wrapper.findAll('.material-card')).toHaveLength(0)
    await picker.get('input[aria-label="选择测试材料"]').setValue(true)
    await semiTab!.trigger('click')
    expect(picker.get<HTMLInputElement>('input[aria-label="选择车缝部位"]').element.checked).toBe(false)
    await rawTab!.trigger('click')
    expect(picker.get<HTMLInputElement>('input[aria-label="选择测试材料"]').element.checked).toBe(true)
    await finishSelection('确认选择')
    const first = wrapper.get('.material-card')
    expect(wrapper.findAll('.material-card')).toHaveLength(1)
    expect(wrapper.get('.issue-selection').get('button').text()).toBe('选择物料')
    expect(wrapper.get('.issue-selection .set-count-field label').text()).toBe('按订单')
    expect(wrapper.get('.set-count-field .van-field__button').text()).toBe('张')
    expect(wrapper.get('.set-count-field').element.compareDocumentPosition(first.element) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
    await wrapper.get('.set-count-field input').setValue('400')
    const input = first.get<HTMLInputElement>('.request-field input')
    expect(input.element.value).toBe('800')
    expect(first.find('.request-field--invalid').exists()).toBe(true)
    expect(first.text()).toMatch(/现在能领\s*750\s*个/)
    expect(first.text()).toContain('还差 50 个')
    expect(first.text()).not.toContain('需 800 个，当前可领')
    await submitButton(wrapper).trigger('click'); await flushPromises()
    expect(api.createMaterialIssue).not.toHaveBeenCalled()
    await input.setValue('749')
    await openMaterialDialog(wrapper)
    await changeMaterialTab('半成品')
    await materialDialog().get('input[aria-label="选择车缝部位"]').setValue(true)
    await finishSelection('确认选择')
    expect(input.element.value).toBe('749')
    expect(wrapper.findAll('.material-card')[1]!.get<HTMLInputElement>('.request-field input').element.value).toBe('400')
    await wrapper.get('.set-count-field input').setValue('399')
    expect(input.element.value).toBe('798')
    await input.setValue('748')
    await openMaterialDialog(wrapper)
    await changeMaterialTab('半成品')
    await materialDialog().get('input[aria-label="选择车缝部位"]').setValue(false)
    await finishSelection('取消')
    expect(wrapper.findAll('.material-card')).toHaveLength(2)
    expect(input.element.value).toBe('748')
    await openMaterialDialog(wrapper)
    await changeMaterialTab('半成品')
    expect(materialDialog().get<HTMLInputElement>('input[aria-label="选择车缝部位"]').element.checked).toBe(true)
    await materialDialog().get('input[aria-label="选择车缝部位"]').setValue(false)
    await finishSelection('确认选择')
    expect(wrapper.findAll('.material-card')).toHaveLength(1)
    await submitButton(wrapper).trigger('click'); await flushPromises()
    expect(api.createMaterialIssue).toHaveBeenCalledWith(expect.objectContaining({ reference_set_count: 399,
      lines: [{ requirement_id: raw.requirement_id, requested_quantity: '748' }] }))
    wrapper.unmount()
  })
  it('铆钉卡直接给出现在能领、这次要领和缺口，订单及历史领用量在折叠详情中', async () => {
    mocks.route.query.plan_category = 'ASSEMBLY'
    vi.mocked(api.fetchMaterialRequirements).mockResolvedValue({ source_revision_hash: '', blockers: [], items: [{
      ...requirement, material_name: '铆钉', unit: '个', quantity_per_set: '4', max_issue_quantity: '0', available_stock: '0',
      required_quantity: '1800', internal_issued_quantity: '43', pending_issue_quantity: '12',
    }] })
    const wrapper = await preparedPage()
    await wrapper.get('.set-count-field input').setValue('400')
    const card = wrapper.get('.material-card')
    const details = card.get<HTMLDetailsElement>('details')
    expect(details.element.open).toBe(false)
    expect(details.get('summary').text()).toContain('查看详情')
    expect(details.text()).toMatch(/总共需要\s*1800\s*个/)
    expect(details.text()).toMatch(/已经领了\s*43\s*个/)
    expect(details.text()).toMatch(/待审核\s*12\s*个/)
    const summary = card.element.cloneNode(true) as HTMLElement
    summary.querySelector('details')!.remove()
    expect(summary.textContent).toMatch(/现在能领\s*0\s*个/)
    expect(summary.textContent).toContain('这次要领')
    expect(card.get('[role="alert"]').text()).toBe('还差 1600 个')
    expect(summary.textContent).not.toMatch(/总共需要|已经领了|待审核/)
    expect(card.get<HTMLInputElement>('.request-field input').element.value).toBe('1600')
    wrapper.unmount()
  })
  it('缺料可原位撤销，保留手填数量与直交来源；重选不重复，跳过的明细不提交', async () => {
    mocks.route.query.plan_category = 'SEWING'
    const cutPiece: MaterialRequirement = { ...requirement, requirement_id: 'cut', stock_item_id: 'cut-stock', line_type: 'SEMI',
      component_kind: 'CUT_PIECE', material_name: '座面裁片', unit: '片', quantity_per_set: '4', max_issue_quantity: '0', direct_available_quantity: '5' }
    const zipper = { ...requirement, material_name: '拉链', quantity_per_set: '1', product_order_remaining: null }
    vi.mocked(api.fetchMaterialRequirements).mockResolvedValue({ source_revision_hash: '', blockers: [], items: [cutPiece, zipper] })
    const wrapper = await preparedPage()
    await wrapper.get('.set-count-field input').setValue('2')
    const button = (label: string) => wrapper.findAll('button').find(option => option.text() === label)!
    const cutCard = () => wrapper.findAll('.material-card').find(item => item.text().includes('座面裁片'))!
    await button('裁剪直交').trigger('click')
    await cutCard().get('.request-field input').setValue('9')
    expect(cutCard().text()).toContain('还差 4 片')
    await button('这项先不领').trigger('click')
    const zipperInput = wrapper.findAll('.material-card').find(item => item.text().includes('拉链'))!.get('input')
    expect(button('撤销').element.compareDocumentPosition(zipperInput.element) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
    expect(wrapper.findAll('.request-field input')).toHaveLength(1)
    await button('撤销').trigger('click')
    expect(cutCard().get<HTMLInputElement>('.request-field input').element.value).toBe('9')
    expect(button('裁剪直交').attributes('aria-pressed')).toBe('true')
    expect(cutCard().text()).toContain('还差 4 片')
    await button('这项先不领').trigger('click')
    await openMaterialDialog(wrapper)
    await changeMaterialTab('半成品')
    const item = materialDialog().get<HTMLInputElement>('input[aria-label="选择座面裁片"]')
    expect(item.element.checked).toBe(false)
    await item.setValue(true)
    await finishSelection('确认选择')
    expect(wrapper.findAll('.material-card').filter(card => card.text().includes('座面裁片'))).toHaveLength(1)
    expect(button('撤销')).toBeUndefined()
    await cutCard().get('.request-field input').setValue('9')
    await button('这项先不领').trigger('click')
    await submitButton(wrapper).trigger('click'); await flushPromises()
    expect(api.createMaterialIssue).toHaveBeenCalledExactlyOnceWith(expect.objectContaining({ reference_set_count: 2,
      lines: [{ requirement_id: zipper.requirement_id, requested_quantity: '2' }] }))
    wrapper.unmount()
  })
  it.each(['SEWING', 'ASSEMBLY'])('%s 已选材料手改为零或填过又清空时提示填写正数', async category => {
    mocks.route.query.plan_category = category
    const wrapper = mount(IssuePage)
    await flushPromises()
    await materialDialog().get('input[aria-label="选择测试材料"]').setValue(true)
    await finishSelection('确认选择')
    const card = wrapper.get('.material-card')
    const input = card.get<HTMLInputElement>('.request-field input')
    expect(input.element.value).toBe('')
    expect(card.find('[role="alert"]').exists()).toBe(false)
    await input.setValue('0')
    expect(card.get('[role="alert"]').text()).toBe('请填大于 0 的数量')
    expect(input.attributes('aria-invalid')).toBe('true')
    expect(input.attributes('aria-describedby')).toBe(card.get('[role="alert"]').attributes('id'))
    await input.setValue('2')
    expect(card.find('[role="alert"]').exists()).toBe(false)
    expect(input.attributes('aria-invalid')).toBe('false')
    expect(input.attributes('aria-describedby')).toBeUndefined()
    await input.setValue('')
    expect(card.get('[role="alert"]').text()).toBe('请填大于 0 的数量')
    expect(card.findAll('button').some(button => button.text() === '这项先不领')).toBe(true)
    wrapper.unmount()
  })
  it('从记录编辑车缝申请时恢复单据类型和实际申请量，调整套数保留未知单耗的手填数量', async () => {
    mocks.route.query = { issue_id: draft.id }
    const fabric = { ...requirement, quantity_per_set: null }
    vi.mocked(api.fetchMaterialRequirements).mockResolvedValue({ source_revision_hash: '', blockers: [], items: [fabric] })
    vi.mocked(api.fetchMaterialIssue).mockResolvedValue({ data: { ...draft, plan_category: 'SEWING', reference_set_count: 400,
      issue_at: '2026-09-28T09:00:00+08:00', lines: [{ ...fabric, id: 'line', requested_quantity: '4', issued_quantity: null }] }, etag: '"v1"' })
    vi.mocked(api.updateMaterialIssue).mockResolvedValue({ data: { ...draft, plan_category: 'SEWING' }, etag: '"v2"' })
    const wrapper = mount(IssuePage)
    await flushPromises()
    const sets = wrapper.get<HTMLInputElement>('.set-count-field input')
    expect(sets.element.value).toBe('400')
    expect(materialDialogVisible()).toBe(false)
    expect(wrapper.get('.material-card').text()).toContain(fabric.material_name)
    expect(wrapper.find('.set-count-field .van-field__button').exists()).toBe(false)
    expect(wrapper.text()).toContain('缺少 BOM 单位用量')
    await sets.setValue('2147483648')
    await submitButton(wrapper).trigger('click'); await flushPromises()
    expect(api.updateMaterialIssue).not.toHaveBeenCalled()
    await sets.setValue('401')
    expect(wrapper.get<HTMLInputElement>('.request-field input').element.value).toBe('4')
    await submitButton(wrapper).trigger('click'); await flushPromises()
    expect(api.updateMaterialIssue).toHaveBeenCalledWith(draft.id, expect.objectContaining({ reference_set_count: 401,
      lines: [{ requirement_id: fabric.requirement_id, requested_quantity: '4' }] }), '"v1"')
    wrapper.unmount()
  })
  it('编辑已手调到750个的400套申请，仅改备注再提交或重试均沿用750个', async () => {
    mocks.route.query = { issue_id: draft.id }
    const raw = { ...requirement, quantity_per_set: '2', unit: '个', max_issue_quantity: '750', product_order_remaining: null }
    const saved = { ...draft, plan_category: 'ASSEMBLY', reference_set_count: 400, issue_at: '2026-09-28T09:00:00+08:00',
      lines: [{ ...raw, id: 'line', requested_quantity: '750.0000', issued_quantity: null }] }
    vi.mocked(api.fetchMaterialRequirements).mockResolvedValue({ source_revision_hash: '', blockers: [], items: [raw] })
    vi.mocked(api.fetchMaterialIssue).mockResolvedValue({ data: saved, etag: '"v1"' })
    vi.mocked(api.updateMaterialIssue).mockResolvedValue({ data: { ...saved, remark: '这次领750个' }, etag: '"v2"' })
    vi.mocked(api.submitMaterialIssue).mockRejectedValueOnce(new Error('暂未提交'))
    const wrapper = mount(IssuePage)
    await flushPromises()
    const input = wrapper.get<HTMLInputElement>('.request-field input')
    expect(input.element.value).toBe('750')
    await input.setValue('')
    await submitButton(wrapper).trigger('click'); await flushPromises()
    expect(wrapper.text()).toContain('填写大于 0 的申请数量')
    expect(api.updateMaterialIssue).not.toHaveBeenCalled()
    await input.setValue('750')
    await wrapper.get('textarea').setValue('这次领750个')
    await submitButton(wrapper).trigger('click'); await flushPromises()
    expect(api.updateMaterialIssue).toHaveBeenCalledExactlyOnceWith(draft.id, expect.objectContaining({ reference_set_count: 400,
      remark: '这次领750个', lines: [{ requirement_id: raw.requirement_id, requested_quantity: '750' }] }), '"v1"')
    await submitButton(wrapper).trigger('click'); await flushPromises()
    expect(api.updateMaterialIssue).toHaveBeenCalledTimes(1)
    expect(api.submitMaterialIssue).toHaveBeenCalledTimes(2)
    wrapper.unmount()
  })
  it.each([['件', '400 件'], ['', '400']])('记录详情按订单产品单位“%s”显示参考数量', async (unit, expected) => {
    mocks.route.query = { issue_id: draft.id }
    vi.mocked(api.fetchMaterialIssue).mockResolvedValue({ data: { ...draft, product: { ...product, unit }, reference_set_count: 400 }, etag: '"v1"' })
    const wrapper = mount(IssueRecords)
    await flushPromises()
    const label = wrapper.findAll('dt').find(field => field.text() === '本次参考数量')
    expect(label?.element.nextElementSibling?.textContent?.trim()).toBe(expected)
    wrapper.unmount()
  })
  it('非法数量输入和整段粘贴保持原值，不把科学计数法改成另一数量', async () => {
    const wrapper = await preparedPage()
    const input = wrapper.get<HTMLInputElement>('.request-field input')
    for (const value of ['2a', '中文', '-2', '+2', '1e3', '1E3', '1.2.3', '１', '2 3']) {
      await input.setValue(value)
      expect(input.element.value).toBe('2')
    }
    input.element.value = '1e3'
    await input.trigger('input', { inputType: 'insertFromPaste', data: '1e3' })
    expect(input.element.value).toBe('2')
    await submitButton(wrapper).trigger('click'); await flushPromises()
    expect(api.createMaterialIssue).toHaveBeenCalledWith(expect.objectContaining({ lines: [{ requirement_id: 'requirement', requested_quantity: '2' }] }))
    wrapper.unmount()
  })
  it('领料数量可清空，首位小数点补零，合法四位小数按原值提交', async () => {
    const wrapper = await preparedPage()
    const input = wrapper.get<HTMLInputElement>('.request-field input')
    await input.setValue('')
    expect(input.element.value).toBe('')
    expect(wrapper.find('.material-card [role="alert"]').exists()).toBe(false)
    await input.setValue('1e3')
    expect(input.element.value).toBe('')
    await input.setValue('.')
    expect(input.element.value).toBe('0.')
    await input.setValue('.5')
    expect(input.element.value).toBe('0.5')
    await input.setValue('1.2345')
    expect(input.element.value).toBe('1.2345')
    expect(wrapper.find('.request-field .van-field__error-message').exists()).toBe(false)
    await submitButton(wrapper).trigger('click'); await flushPromises()
    expect(api.createMaterialIssue).toHaveBeenCalledWith(expect.objectContaining({ lines: [{ requirement_id: 'requirement', requested_quantity: '1.2345' }] }))
    wrapper.unmount()
  })
  it.each<{ name: string; overrides: Partial<MaterialRequirement>; value: string; error: string }>([
    { name: '四位小数精度', overrides: {}, value: '1.23456', error: '最多四位小数' },
    { name: '装配车间管材整根倍数', overrides: { unit: '支', conversion_snapshot: { kind: 'PIPE', pieces_per_bar: 2, raw_bar_length_m: '6.00' } }, value: '3', error: '2 的正整数倍' },
    { name: '半成品整数', overrides: { line_type: 'SEMI', unit: '套' }, value: '1.5', error: '半成品数量必须为正整数' },
  ])('数字输入仍保留 $name 校验，不截断数值或创建申请', async ({ overrides, value, error }) => {
    if (overrides.conversion_snapshot?.kind === 'PIPE') {
      mocks.route.query.plan_category = 'ASSEMBLY'
      const options = await api.fetchMaterialIssueOptions(ids.production_task_id)
      vi.mocked(api.fetchMaterialIssueOptions).mockResolvedValue({
        ...options, workshops: [{ id: ids.workshop_id, name: '装配车间' }],
      })
    }
    vi.mocked(api.fetchMaterialRequirements).mockResolvedValue({ source_revision_hash: '', blockers: [], items: [{ ...requirement, ...overrides }] })
    const wrapper = await preparedPage()
    const input = wrapper.get<HTMLInputElement>('.request-field input')
    await input.setValue(value)
    expect(input.element.value).toBe(value)
    expect(wrapper.get('.request-field .van-field__error-message').text()).toContain(error)
    await submitButton(wrapper).trigger('click'); await flushPromises()
    expect(api.createMaterialIssue).not.toHaveBeenCalled()
    wrapper.unmount()
  })
  it('只有半成品标签使用独立类别样式，原材料类别保持不变', async () => {
    vi.mocked(api.fetchMaterialRequirements).mockResolvedValue({ source_revision_hash: '', blockers: [], items: [
      { ...requirement },
      { ...requirement, requirement_id: 'semi', stock_item_id: 'semi-stock', line_type: 'SEMI', material_name: '测试半成品', unit: '套' },
    ] })
    const wrapper = await preparedPage()
    const tags = wrapper.findAll('.material-kind')
    expect(tags.map(tag => tag.text())).toEqual(['原材料', '半成品'])
    expect(tags[0]!.classes()).not.toContain('material-kind--semi')
    expect(tags[1]!.classes()).toContain('material-kind--semi')
    wrapper.unmount()
  })
  it('领料人默认登录员工，允许从同车间名单改选，取消时保留原选择', async () => {
    vi.mocked(api.fetchMaterialIssueOptions).mockResolvedValue({
      production_tasks: [{ id: ids.production_task_id, task_number: 'TEST-TASK', order_number: '' }],
      workshops: [{ id: ids.workshop_id, name: '金工车间' }],
      recipients: [
        { id: 'person-two', name: '另一位员工', workshop_id: ids.workshop_id },
        { id: 'person', name: '测试员工', workshop_id: ids.workshop_id },
        { id: 'other-workshop', name: '其他车间员工', workshop_id: 'other' },
      ],
    })
    const wrapper = await preparedPage()
    expect(wrapper.get('.recipient-trigger').text()).toContain('测试员工')
    expect(wrapper.find('select').exists()).toBe(false)
    await wrapper.get('.recipient-trigger').trigger('click'); await flushPromises()
    const picker = wrapper.getComponent(Picker)
    expect(picker.props('columns')).toEqual([{ text: '另一位员工', value: 'person-two' }, { text: '测试员工', value: 'person' }])
    expect(picker.props('visibleOptionNum')).toBe(2)
    picker.vm.$emit('update:modelValue', ['person-two']); await flushPromises()
    await picker.get('.van-picker__cancel').trigger('click'); await flushPromises()
    expect(wrapper.get('.recipient-trigger').text()).toContain('测试员工')
    await wrapper.get('.recipient-trigger').trigger('click'); await flushPromises()
    picker.vm.$emit('update:modelValue', ['person-two']); await flushPromises()
    await picker.get('.van-picker__confirm').trigger('click'); await flushPromises()
    expect(wrapper.get('.recipient-trigger').text()).toContain('另一位员工')
    await submitButton(wrapper).trigger('click'); await flushPromises()
    expect(api.createMaterialIssue).toHaveBeenCalledWith(expect.objectContaining({ recipient_workshop_employee_id: 'person-two' }))
    wrapper.unmount()
  })
  it('账号不在车间名单时需要手选，空名单禁用入口并保留配置提示', async () => {
    const options = await api.fetchMaterialIssueOptions(ids.production_task_id)
    vi.mocked(api.fetchMaterialIssueOptions).mockResolvedValue({
      ...options,
      recipients: [
        { id: 'person-two', name: '本车间员工', workshop_id: ids.workshop_id },
        { id: 'person', name: '登录员工', workshop_id: 'other-workshop' },
      ],
    })
    const wrapper = await preparedPage()
    expect(wrapper.get('.recipient-trigger').text()).toContain('请选择领料人')
    await wrapper.get('.recipient-trigger').trigger('click'); await flushPromises()
    expect(wrapper.getComponent(Picker).props('visibleOptionNum')).toBe(1)
    wrapper.unmount()
    vi.mocked(api.fetchMaterialIssueOptions).mockResolvedValue({
      production_tasks: [{ id: ids.production_task_id, task_number: 'TEST-TASK', order_number: '' }],
      workshops: [{ id: ids.workshop_id, name: '金工车间' }], recipients: [],
    })
    const empty = await preparedPage()
    expect(empty.get('.recipient-trigger').attributes('disabled')).toBeDefined()
    expect(empty.text()).toContain('当前车间没有可用领料人')
    empty.unmount()
  })
  it('数量与单位保留在 Vant 输入体中，超库存仍明确报错且不能创建', async () => {
    const wrapper = await preparedPage()
    const field = wrapper.get('.request-field')
    expect(field.get('.van-field__body input').attributes('inputmode')).toBe('decimal')
    expect(field.get('.van-field__body .request-unit').text()).toBe('件')
    await field.get('input').setValue('21'); await flushPromises()
    expect(field.get('.van-field__error-message').text()).not.toBe('')
    await submitButton(wrapper).trigger('click'); await flushPromises()
    expect(api.createMaterialIssue).not.toHaveBeenCalled()
    wrapper.unmount()
  })
  it('产品信息默认折叠且保留全部内容，使用手机时间入口', async () => {
    const wrapper = await preparedPage()
    expect(wrapper.get('details.product-card').attributes('open')).toBeUndefined()
    expect(wrapper.get('.product-summary').text()).toContain('测试产品')
    expect(wrapper.get('.product-details').text()).toContain('PRODUCT-TEST')
    expect(wrapper.find('input[type="datetime-local"]').exists()).toBe(false)
    expect(wrapper.get('.time-trigger').attributes('aria-haspopup')).toBe('dialog')
    wrapper.unmount()
  })
  it('日期跨月自动修正闰日，确认后保存北京时间且不改变请求编号', async () => {
    const wrapper = await preparedPage()
    await wrapper.get('.time-trigger').trigger('click'); await flushPromises()
    const date = wrapper.getComponent(DatePicker)
    date.vm.$emit('update:modelValue', ['2028', '01', '31']); await flushPromises()
    date.vm.$emit('update:modelValue', ['2028', '02', '31']); await flushPromises()
    expect(date.props('modelValue')).toEqual(['2028', '02', '29'])
    wrapper.getComponent(TimePicker).vm.$emit('update:modelValue', ['08', '05']); await flushPromises()
    const group = wrapper.getComponent(PickerGroup)
    await group.get('.van-picker__confirm').trigger('click'); await flushPromises()
    await group.get('.van-picker__confirm').trigger('click'); await flushPromises()
    expect(wrapper.get('.time-trigger').text()).toContain('2028-02-29 08:05')
    await submitButton(wrapper).trigger('click'); await flushPromises()
    expect(api.createMaterialIssue).toHaveBeenCalledWith(expect.objectContaining({ issue_at: '2028-02-29T08:05:00+08:00', client_request_id: 'request-one' }))
    wrapper.unmount()
  })
  it('取消日期编辑不改变领料时间，重新打开恢复已确认值', async () => {
    const wrapper = await preparedPage()
    const original = wrapper.get('.time-trigger').text()
    await wrapper.get('.time-trigger').trigger('click'); await flushPromises()
    const initialDate = [...wrapper.getComponent(DatePicker).props('modelValue')!]
    wrapper.getComponent(DatePicker).vm.$emit('update:modelValue', ['2027', '01', '31']); await flushPromises()
    wrapper.getComponent(TimePicker).vm.$emit('update:modelValue', ['12', '34']); await flushPromises()
    await wrapper.getComponent(PickerGroup).get('.van-picker__cancel').trigger('click'); await flushPromises()
    expect(wrapper.get('.time-trigger').text()).toBe(original)
    await wrapper.get('.time-trigger').trigger('click'); await flushPromises()
    expect(wrapper.getComponent(DatePicker).props('modelValue')).toEqual(initialDate)
    wrapper.unmount()
  })
  it('历史单据按北京时间回显跨日时分，超出十年窗口也不截断年份', async () => {
    mocks.route.query = { ...ids, issue_id: draft.id }
    vi.mocked(api.fetchMaterialIssue).mockResolvedValue({ data: { ...draft, issue_at: '2000-12-31T20:17:00Z' }, etag: '"v1"' })
    const wrapper = await preparedPage()
    expect(wrapper.get('.time-trigger').text()).toContain('2001-01-01 04:17')
    await wrapper.get('.time-trigger').trigger('click'); await flushPromises()
    const date = wrapper.getComponent(DatePicker)
    expect(date.props('modelValue')).toEqual(['2001', '01', '01'])
    expect(date.props('minDate')!.getFullYear()).toBeLessThanOrEqual(2001)
    expect(wrapper.getComponent(TimePicker).props('modelValue')).toEqual(['04', '17'])
    wrapper.unmount()
  })
  it('创建成功提交失败，重试只提交原单，不新建或无故修改', async () => {
    vi.mocked(api.submitMaterialIssue).mockRejectedValueOnce(new Error('仓库校验未通过'))
    const wrapper = await preparedPage()
    await submitButton(wrapper).trigger('click'); await flushPromises()
    expect(wrapper.text()).toContain('仓库校验未通过')
    expect(mocks.route.query.issue_id).toBe(draft.id)
    await submitButton(wrapper).trigger('click'); await flushPromises()
    expect(api.createMaterialIssue).toHaveBeenCalledTimes(1)
    expect(api.updateMaterialIssue).not.toHaveBeenCalled()
    expect(api.submitMaterialIssue).toHaveBeenCalledTimes(2)
    expect(wrapper.text()).toContain('申请已提交，等待仓库发料')
    wrapper.unmount()
  })
  it('创建结果不明时锁定原内容，沿用相同请求编号和内容恢复', async () => {
    vi.mocked(api.createMaterialIssue).mockRejectedValueOnce(new Error('网络中断'))
    const wrapper = await preparedPage()
    await submitButton(wrapper).trigger('click'); await flushPromises()
    expect(wrapper.text()).toContain('保存结果尚未确认')
    expect(wrapper.get('input[inputmode="decimal"]').attributes('disabled')).toBeDefined()
    expect(wrapper.get('.time-trigger').attributes('disabled')).toBeDefined()
    expect(wrapper.get('.recipient-trigger').attributes('disabled')).toBeDefined()
    await submitButton(wrapper).trigger('click'); await flushPromises()
    const calls = vi.mocked(api.createMaterialIssue).mock.calls
    expect(calls).toHaveLength(2)
    expect(calls[1]![0]).toEqual(calls[0]![0])
    expect(calls[0]![0].client_request_id).toBe('request-one')
    expect(api.submitMaterialIssue).toHaveBeenCalledTimes(1)
    wrapper.unmount()
  })
  it('找回网络中断前的草稿时，用原单号复核，超量可返回继续改原单', async () => {
    vi.mocked(api.createMaterialIssue).mockRejectedValueOnce(new Error('网络中断'))
    const wrapper = await preparedPage()
    await submitButton(wrapper).trigger('click'); await flushPromises()
    vi.mocked(api.fetchMaterialRequirements).mockResolvedValue({ source_revision_hash: '', blockers: [], items: [
      { ...requirement, product_order_remaining: '0' },
    ] })
    await submitButton(wrapper).trigger('click'); await flushPromises()
    const creates = vi.mocked(api.createMaterialIssue).mock.calls
    expect(creates[1]).toEqual(creates[0])
    expect(api.fetchMaterialRequirements).toHaveBeenLastCalledWith(expect.objectContaining({ issue_id: draft.id }))
    const dialog = new DOMWrapper(document.body.querySelector<HTMLElement>('.van-dialog')!)
    expect(dialog.text()).toContain('超出 2 件')
    await dialog.get('.van-dialog__cancel').trigger('click'); await flushPromises()
    expect(api.submitMaterialIssue).not.toHaveBeenCalled()
    expect(mocks.route.query.issue_id).toBe(draft.id)
    expect(wrapper.get('input[inputmode="decimal"]').attributes('disabled')).toBeUndefined()
    wrapper.unmount()
  })
  it('缺失作业计划上下文时显式阻断，不请求材料或保存', async () => {
    mocks.route.query = {}
    const wrapper = mount(IssuePage)
    await flushPromises()
    expect(wrapper.text()).toContain('领料入口信息不完整')
    expect(api.fetchMaterialRequirements).not.toHaveBeenCalled()
    expect(api.createMaterialIssue).not.toHaveBeenCalled()
    wrapper.unmount()
  })
  it('核对发现草稿版本变化时要求重读，不能直接提交未核对的新内容', async () => {
    vi.mocked(api.submitMaterialIssue).mockImplementationOnce(async (_id, _etag, onReconciled) => {
      onReconciled?.({ data: { ...draft, version: 2 }, etag: '"other-version"' })
      throw new Error('记录版本已变化')
    })
    const wrapper = await preparedPage()
    await submitButton(wrapper).trigger('click'); await flushPromises()
    expect(wrapper.text()).toContain('重新读取并核对数量')
    expect(submitButton(wrapper).attributes('disabled')).toBeDefined()
    expect(api.submitMaterialIssue).toHaveBeenCalledTimes(1)
    wrapper.unmount()
  })
  it('创建结果未知时阻止返回、换计划和刷新，允许身份失效后登录', async () => {
    vi.mocked(api.createMaterialIssue).mockRejectedValueOnce(new Error('网络中断'))
    const wrapper = await preparedPage()
    await submitButton(wrapper).trigger('click'); await flushPromises()
    expect(await mocks.guards.leave!({ path: '/', query: {} })).toBe(false)
    expect(await mocks.guards.update!({ path: '/issue', query: { ...ids, schedule_product_id: 'other' } })).toBe(false)
    expect(await mocks.guards.leave!({ path: '/login', query: {} })).toBe(true)
    const blocked = new Event('beforeunload', { cancelable: true })
    window.dispatchEvent(blocked)
    expect(blocked.defaultPrevented).toBe(true)
    wrapper.unmount()
    const afterUnmount = new Event('beforeunload', { cancelable: true })
    window.dispatchEvent(afterUnmount)
    expect(afterUnmount.defaultPrevented).toBe(false)
  })
  it('保存未返回时阻止离开，成功补入原单号并提交后解除保护', async () => {
    let resolveCreate!: (value: { data: typeof draft; etag: string }) => void
    vi.mocked(api.createMaterialIssue).mockReturnValueOnce(new Promise(resolve => { resolveCreate = resolve }))
    const wrapper = await preparedPage()
    await submitButton(wrapper).trigger('click'); await flushPromises()
    expect(await mocks.guards.leave!({ path: '/', query: {} })).toBe(false)
    resolveCreate({ data: draft, etag: '"v1"' }); await flushPromises()
    expect(mocks.route.query.issue_id).toBe(draft.id)
    expect(api.submitMaterialIssue).toHaveBeenCalledTimes(1)
    expect(await mocks.guards.leave!({ path: '/', query: {} })).toBe(true)
    wrapper.unmount()
  })
})

it('旧包材新建链接回到装配领料计划，不另起申请', async () => {
  mocks.route.query = { issue_scope: 'TASK_PACKAGING' }
  mocks.replace.mockResolvedValue(undefined)
  const wrapper = mount(IssuePage)
  try {
    await flushPromises()
    expect(mocks.replace).toHaveBeenCalledExactlyOnceWith({ path: '/production-issue', query: { plan_category: 'ASSEMBLY' } })
    expect(api.fetchMaterialIssueOptions).not.toHaveBeenCalled()
    expect(api.createMaterialIssue).not.toHaveBeenCalled()
  } finally { wrapper.unmount() }
})

it('带任务和车间的旧包材新建链接转到同一任务装配领料', async () => {
  const context = { production_task_id: ids.production_task_id, workshop_id: ids.workshop_id }
  mocks.route.query = { ...context, issue_scope: 'TASK_PACKAGING' }
  const wrapper = mount(IssuePage)
  try {
    await flushPromises()
    expect(mocks.replace).toHaveBeenCalledExactlyOnceWith({
      path: '/issue', query: { ...context, issue_scope: 'TASK_ASSEMBLY', plan_category: 'ASSEMBLY' },
    })
    expect(api.fetchMaterialRequirements).toHaveBeenCalledExactlyOnceWith(expect.objectContaining({
      ...context, issue_scope: 'TASK_ASSEMBLY', plan_category: 'ASSEMBLY',
    }))
    expect(api.createMaterialIssue).not.toHaveBeenCalled()
  } finally { wrapper.unmount() }
})

it.each([false, true])('装配领料显示包材实际规格，按本次实领量一次提交（同时领五金 %s）', async mixed => {
  const scope = { production_task_id: ids.production_task_id, workshop_id: ids.workshop_id, issue_scope: 'TASK_ASSEMBLY' as const }
  const workshop = { id: ids.workshop_id, name: '装配车间' }
  mocks.route.query = { ...scope, plan_category: 'ASSEMBLY' }
  const writer = { ...draft, issue_scope: scope.issue_scope, workshop, plan_category: 'ASSEMBLY', product: null }
  vi.mocked(api.fetchMaterialIssueOptions).mockResolvedValue({
    production_tasks: [draft.production_task], workshops: [workshop],
    recipients: [{ id: 'person', name: '测试员工', workshop_id: ids.workshop_id }],
  })
  vi.mocked(api.createMaterialIssue).mockResolvedValue({ data: writer, etag: 'v1' })
  vi.mocked(api.submitMaterialIssue).mockResolvedValue({ data: { ...writer, status: 'PENDING_REVIEW' }, etag: 'v2' })
  vi.mocked(api.fetchMaterialRequirements).mockResolvedValue({ source_revision_hash: '', blockers: [], items: [
    { ...requirement, material_name: '螺钉', quantity_per_set: '2' },
    { ...requirement, requirement_id: 'box', stock_item_id: 'box', material_name: '外箱', specification: '30 × 40',
      section_code: 'PACKAGING', order_remaining: '2', max_issue_quantity: '2', conversion_snapshot: { kind: 'PACKAGING', integer_required: true } },
  ] })
  const wrapper = mount(IssuePage)
  try {
    await flushPromises()
    expect(api.fetchMaterialIssueOptions).toHaveBeenCalledWith(ids.production_task_id)
    expect(api.fetchMaterialIssueProducts).not.toHaveBeenCalled()
    expect(api.fetchMaterialRequirements).toHaveBeenCalledWith(expect.objectContaining(scope))
    const picker = materialDialog()
    expect(picker.get('[data-section="PACKAGING"]').text()).toContain('30 × 40')
    await picker.get('input[aria-label="选择外箱"]').setValue(true)
    if (mixed) await picker.get('input[aria-label="选择螺钉"]').setValue(true)
    await finishSelection('确认选择')
    expect(wrapper.get('.issue-section-head[data-section="PACKAGING"]').text()).toBe('包材')
    const carton = wrapper.get<HTMLInputElement>('article[aria-label="外箱"] input')
    await carton.setValue('2.5')
    expect(wrapper.text()).toContain('该包材按整数领用')
    await carton.setValue('3')
    expect(wrapper.text()).toContain('还差 1 件')
    await carton.setValue('2')
    if (mixed) {
      await wrapper.get('.set-count-field input').setValue('3')
      expect(wrapper.get<HTMLInputElement>('article[aria-label="螺钉"] input').element.value).toBe('6')
      expect(carton.element.value).toBe('2')
    } else expect(wrapper.find('.set-count-field').exists()).toBe(false)
    await submitButton(wrapper).trigger('click')
    await flushPromises()
    expect(api.createMaterialIssue).toHaveBeenCalledOnce()
    const payload = vi.mocked(api.createMaterialIssue).mock.calls[0]![0]
    expect(payload).toMatchObject({ ...scope, reference_set_count: mixed ? 3 : null, lines: [
      ...(mixed ? [{ requirement_id: 'requirement', requested_quantity: '6' }] : []),
      { requirement_id: 'box', requested_quantity: '2' },
    ] })
    for (const key of ['product_line_id', 'schedule_product_id', 'plan_category']) expect(payload).not.toHaveProperty(key)
    expect(api.submitMaterialIssue).toHaveBeenCalledOnce()
  } finally { wrapper.unmount() }
})

it('装配领料的包材待核对时仍可独立提交普通材料', async () => {
  mocks.route.query = { production_task_id: ids.production_task_id, workshop_id: ids.workshop_id,
    issue_scope: 'TASK_ASSEMBLY', plan_category: 'ASSEMBLY' }
  vi.mocked(api.fetchMaterialRequirements).mockResolvedValue({ source_revision_hash: '', items: [requirement],
    blockers: [{ code: 'PACKAGING_ISSUE_SOURCE_INVALID', section_code: 'PACKAGING', detail: '包材需求来源待核对。' }] })
  const wrapper = await preparedPage()
  try {
    expect(wrapper.text()).toContain('包材需求来源待核对。')
    await submitButton(wrapper).trigger('click')
    await flushPromises()
    expect(api.createMaterialIssue).toHaveBeenCalledWith(expect.objectContaining({
      issue_scope: 'TASK_ASSEMBLY', lines: [{ requirement_id: 'requirement', requested_quantity: '2' }],
    }))
    expect(api.submitMaterialIssue).toHaveBeenCalledOnce()
  } finally { wrapper.unmount() }
})

it('从历史记录重开整单包材草稿时还原原数量，仍按原实际规格取数', async () => {
  mocks.route.query = { issue_id: draft.id }
  const item = { ...requirement, section_code: 'PACKAGING', material_name: '印刷外箱' }
  vi.mocked(api.fetchMaterialRequirements).mockResolvedValue({ source_revision_hash: 'same', items: [item], blockers: [] })
  vi.mocked(api.fetchMaterialIssue).mockResolvedValue({ etag: 'v1', data: { ...draft, product: null, issue_scope: 'TASK_PACKAGING',
    lines: [{ ...item, id: 'line', requested_quantity: '3', issued_quantity: null }] } })
  const wrapper = mount(IssuePage)
  try {
    await flushPromises()
    expect(wrapper.text()).toContain('整单包材领料')
    expect(wrapper.text()).toContain('印刷外箱')
    expect(wrapper.get<HTMLInputElement>('input[inputmode="decimal"]').element.value).toBe('3')
    expect(api.fetchMaterialIssueProducts).not.toHaveBeenCalled()
    expect(api.fetchMaterialRequirements).toHaveBeenCalledWith(expect.objectContaining({ issue_id: draft.id, issue_scope: 'TASK_PACKAGING' }))
    vi.mocked(api.updateMaterialIssue).mockResolvedValue({ etag: 'v2', data: { ...draft, product: null, issue_scope: 'TASK_PACKAGING' } })
    await wrapper.get('input[inputmode="decimal"]').setValue('2')
    await submitButton(wrapper).trigger('click'); await flushPromises()
    expect(api.updateMaterialIssue).toHaveBeenCalledExactlyOnceWith(draft.id, expect.objectContaining({
      issue_scope: 'TASK_PACKAGING', lines: [{ requirement_id: item.requirement_id, requested_quantity: '2' }],
    }), 'v1')
    expect(api.createMaterialIssue).not.toHaveBeenCalled()
  } finally { wrapper.unmount() }
})

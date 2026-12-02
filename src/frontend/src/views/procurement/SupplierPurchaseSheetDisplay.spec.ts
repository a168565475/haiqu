import { enableAutoUnmount, flushPromises, shallowMount } from '@vue/test-utils'
import ElementPlus from 'element-plus'
import { createPinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import * as api from '@/api/purchaseOrders'
import type { PurchaseSheetPreview, SupplierPurchaseSheet } from '@/types/purchaseOrder'
import SupplierPurchaseSheetEditorView from './SupplierPurchaseSheetEditorView.vue'

const permission = vi.hoisted(() => vi.fn())
vi.mock('vue-router', () => ({ useRouter: () => ({ push: vi.fn() }), useRoute: () => ({ params: { id: 'sheet-1' }, query: {} }) }))
vi.mock('@/stores/auth', () => ({ useAuthStore: () => ({ user: { is_superuser: false }, moduleCan: permission, hasPermission: permission }) }))
vi.mock('@/api/purchaseOrders', async original => ({
  ...await original<typeof import('@/api/purchaseOrders')>(),
  fetchSupplierPurchaseSheet: vi.fn(), fetchSupplierPurchaseSheetPreview: vi.fn(),
  saveSupplierPurchaseSheetDisplay: vi.fn(), saveSupplierPurchaseSheet: vi.fn(),
  publishSupplierPurchaseSheet: vi.fn(), downloadSupplierPurchaseSheetXlsx: vi.fn(),
}))

enableAutoUnmount(afterEach)
beforeEach(() => { vi.resetAllMocks(); permission.mockReturnValue(true) })

function makePreview(display: Record<string, string> = {}): PurchaseSheetPreview {
  const cell = (address: string, value: string, formatted = value) => ({
    address, rowspan: 1, colspan: 1, editable: true, editValue: display[address] ?? value,
    runs: [{ text: display[address] ?? formatted, style: {} }], style: {},
  })
  return {
    columns: [80, 80, 80, 0], width: 240, height: 65, images: [],
    margins: { top: 5, left: 5, right: 5, bottom: 5 }, terms: { title: '表面标题' },
    rows: [
      { height: 35, cells: [cell('A1', '品名'), { ...cell('B1', ''), colspan: 2 }, { ...cell('D1', '隐藏列'), editable: false }] },
      { height: 30, cells: [cell('A2', '10', '10.00 元'), cell('B2', '10', '10.00'), cell('C2', '单据备注'), { ...cell('D2', ''), editable: false }] },
      { height: 0, cells: [{ ...cell('A3', '隐藏行'), colspan: 4, editable: false }] },
    ],
  }
}

function makeSheet(template_code = 'FABRIC', status: SupplierPurchaseSheet['status'] = 'DRAFT', display_cells: Record<string, string> = { C2: '单据备注' }): SupplierPurchaseSheet {
  const party = { name: '', address: '', phone: '', contact: '' }
  return {
    id: 'sheet-1', template_code, status, version_number: 1, sheet_number: 'CG-1',
    supplier_name_snapshot: '乙方', template_name: '采购合同', total_amount: '10', line_images: [],
    series_id: 'series-1', purchase_order_id: 'order-1', purchase_order_number: 'CG1', purchase_request_id: null,
    purchase_request_number: null, production_task_number: null, sales_order_number: '', is_historical_unlinked: false,
    supplier_id: 'supplier-1', supplier_number_snapshot: '', supplier_phone_snapshot: '', procurement_batch_number: '',
    is_current: true, template_version_id: '', template_id: '', template_version_number: 1, template_version_name: '',
    status_display: status, seal_image: null, pdf_ready: false, published_at: null, updated_by_name: '', created_at: '', updated_at: '',
    content_snapshot: {
      title: '原始标题', buyer: { ...party, name: '甲方' }, seller: { ...party, name: '乙方' },
      order: { sales_order_number: '', production_task_number: '' }, quality_standards: ['原始标准'], settlement_mode: 'NORMAL', display_cells,
      sheet_number: 'CG-1', purchase_date: '', tax_rate: '', freight_bearer: '', remark: '', payment_and_delivery: '',
      delivery_handover: '', special_instructions: '', dispute_resolution: '', effectiveness: '', show_image: false, seal_status: 'NOT_UPLOADED', total_amount: '10',
      lines: [{ source_purchase_order_line_id: 'line-1', product_name: '', product_specification: '', part_name: '半通',
        specification: '', material: '', quantity: '2', unit: '只', unit_price: '5', amount: '10', delivery_date: '', remark: '' }],
    },
  }
}

async function render(sheet = makeSheet()) {
  vi.mocked(api.fetchSupplierPurchaseSheet).mockResolvedValue({ data: sheet, etag: 'v1' })
  vi.mocked(api.fetchSupplierPurchaseSheetPreview).mockResolvedValue(makePreview(sheet.content_snapshot.display_cells))
  const wrapper = shallowMount(SupplierPurchaseSheetEditorView, {
    global: {
      plugins: [ElementPlus, createPinia()], renderStubDefaultSlot: true,
      stubs: {
        PurchaseSheetOriginalPreview: false,
        ElButton: { props: ['disabled'], template: '<button :disabled="disabled"><slot /></button>' },
        ElAlert: { props: ['title'], template: '<div role="alert">{{ title }}</div>' },
      },
    },
  })
  await flushPromises()
  return wrapper
}

const edit = '[data-testid="sheet-display-edit"]'
const save = '[data-testid="sheet-display-save"]'
const cancel = '[data-testid="sheet-display-cancel"]'
const restore = '[data-testid="sheet-display-restore"]'

describe('供应商采购表右侧表内编辑', () => {
  it.each(['FABRIC', 'GENERIC'])('%s 一打开就能填，只有实际修改才启用保存和取消、锁住侧栏操作', async code => {
    const wrapper = await render(makeSheet(code))
    const value = (address: string) => wrapper.get<HTMLTextAreaElement>(`[aria-label="编辑 ${address}"]`)
    const assertActions = (changed: boolean) => {
      expect(wrapper.get<HTMLButtonElement>(`aside ${save}`).element.disabled).toBe(!changed)
      expect(wrapper.get<HTMLButtonElement>(`aside ${cancel}`).element.disabled).toBe(!changed)
      for (const label of ['导出 Excel', '发布']) {
        const action = wrapper.get('aside').findAll<HTMLButtonElement>('button').find(button => button.text() === label)!
        expect(action.element.disabled).toBe(changed)
      }
      expect(wrapper.get<HTMLButtonElement>('aside button[aria-label="返回供应商采购表"]').element.disabled).toBe(changed)
    }
    expect(wrapper.findAll(save)).toHaveLength(1)
    expect(wrapper.findAll(cancel)).toHaveLength(1)
    expect(wrapper.get('aside .panel-actions').findAll('button').slice(0, 4).map(button => button.text())).toEqual(['导出 Excel', '发布', '保存', '取消'])
    expect(wrapper.get('main').findAll('button').filter(button => ['保存', '取消'].includes(button.text()))).toHaveLength(0)
    expect(wrapper.text()).not.toContain('采购表基础资料')
    expect(wrapper.find('[data-testid="sheet-open-source"]').exists()).toBe(false)
    expect(wrapper.find(edit).exists()).toBe(false)
    expect(wrapper.find('.a4-canvas').exists()).toBe(false)
    expect(wrapper.findAll('td textarea')).toHaveLength(5)
    expect(wrapper.get('[data-cell="B1"]').attributes('colspan')).toBe('2')
    expect(wrapper.get<HTMLElement>('tbody tr:last-child').element.style.visibility).toBe('collapse')
    expect(wrapper.get<HTMLElement>('col:last-child').element.style.visibility).toBe('collapse')
    expect(wrapper.get('td[data-cell="A2"]').text()).toBe('10.00 元')
    expect(value('A2').element.value).toBe('10')
    assertActions(false)
    await value('A2').setValue('9')
    assertActions(true)
    await value('A2').setValue('10')
    assertActions(false)
    await value('B1').setValue('空白的合并格也可填写')
    await value('A2').setValue('按实物结算')
    assertActions(true)
    await wrapper.get(cancel).trigger('click')
    await flushPromises()
    expect(value('A2').element.value).toBe('10')
    expect(value('B1').element.value).toBe('')
    assertActions(false)
    expect(api.saveSupplierPurchaseSheetDisplay).not.toHaveBeenCalled()
    expect(api.fetchSupplierPurchaseSheetPreview).toHaveBeenCalledExactlyOnceWith('sheet-1')
  })

  it('金额、合计、留空及多行文字按原文保存，只刷新表面', async () => {
    const wrapper = await render()
    const changes = { A1: '', B1: '  分两批\n到货  ', A2: '=待确认', B2: '协商价 80 元整', C2: '单据备注' }
    vi.mocked(api.saveSupplierPurchaseSheetDisplay).mockResolvedValue({ data: makeSheet('FABRIC', 'DRAFT', changes), etag: 'v2' })
    vi.mocked(api.fetchSupplierPurchaseSheetPreview).mockResolvedValue(makePreview(changes))
    for (const address of ['A1', 'A2', 'B1', 'B2'] as const) {
      await wrapper.get(`[aria-label="编辑 ${address}"]`).setValue(changes[address])
    }
    await wrapper.get(save).trigger('click')
    await flushPromises()
    expect(api.saveSupplierPurchaseSheetDisplay).toHaveBeenCalledExactlyOnceWith('sheet-1', changes, 'v1')
    expect(api.fetchSupplierPurchaseSheetPreview).toHaveBeenCalledTimes(2)
    expect(wrapper.get<HTMLTextAreaElement>('[aria-label="编辑 B2"]').element.value).toBe(changes.B2)
    expect(wrapper.get('.published-amount').text()).toContain('¥10.00')
    expect(wrapper.get<HTMLTextAreaElement>('[aria-label="编辑 B1"]').element.value).toBe(changes.B1)
    expect(wrapper.get<HTMLButtonElement>(save).element.disabled).toBe(true)
    await wrapper.get(save).trigger('click')
    expect(api.saveSupplierPurchaseSheetDisplay).toHaveBeenCalledTimes(1)
    await wrapper.get('[aria-label="编辑 B2"]').setValue('调整刚保存的合计')
    expect(wrapper.get<HTMLButtonElement>(save).element.disabled).toBe(false)
    await wrapper.get(cancel).trigger('click')
    await flushPromises()
    expect(wrapper.get<HTMLTextAreaElement>('[aria-label="编辑 B2"]').element.value).toBe(changes.B2)
    expect(api.saveSupplierPurchaseSheet).not.toHaveBeenCalled()
    expect(wrapper.find('[data-testid="sheet-open-source"]').exists()).toBe(false)
    expect(wrapper.find('.property-panel').exists()).toBe(false)
  })

  it('版本冲突保留原输入，取消后取得最新版本', async () => {
    const wrapper = await render()
    vi.mocked(api.saveSupplierPurchaseSheetDisplay).mockRejectedValue({ response: { status: 412 } })
    await wrapper.get('[aria-label="编辑 A1"]').setValue('仍在这里')
    await wrapper.get(save).trigger('click')
    await flushPromises()
    expect(wrapper.get<HTMLTextAreaElement>('[aria-label="编辑 A1"]').element.value).toBe('仍在这里')
    expect(wrapper.get('[role="alert"]').text()).toContain('当前输入已保留')
    expect(wrapper.get(save).attributes('disabled')).toBeDefined()
    const newer = makeSheet('FABRIC', 'DRAFT', { A1: '另一版本', C2: '单据备注' })
    vi.mocked(api.fetchSupplierPurchaseSheet).mockResolvedValue({ data: newer, etag: 'v2' })
    vi.mocked(api.fetchSupplierPurchaseSheetPreview).mockResolvedValue(makePreview(newer.content_snapshot.display_cells))
    await wrapper.get(cancel).trigger('click')
    await flushPromises()
    expect(wrapper.get<HTMLTextAreaElement>('[aria-label="编辑 A1"]').element.value).toBe('另一版本')
    expect(wrapper.get<HTMLButtonElement>(save).element.disabled).toBe(true)
    expect(api.fetchSupplierPurchaseSheet).toHaveBeenCalledTimes(2)
    const revised = { A1: '看过新版后填写', C2: '单据备注' }
    vi.mocked(api.saveSupplierPurchaseSheetDisplay).mockResolvedValueOnce({ data: makeSheet('FABRIC', 'DRAFT', revised), etag: 'v3' })
    vi.mocked(api.fetchSupplierPurchaseSheetPreview).mockResolvedValue(makePreview(revised))
    await wrapper.get('[aria-label="编辑 A1"]').setValue(revised.A1)
    await wrapper.get(save).trigger('click')
    await flushPromises()
    expect(api.saveSupplierPurchaseSheetDisplay).toHaveBeenLastCalledWith('sheet-1', revised, 'v2')
    expect(wrapper.get<HTMLTextAreaElement>('[aria-label="编辑 A1"]').element.value).toBe(revised.A1)
    expect(api.saveSupplierPurchaseSheet).not.toHaveBeenCalled()
  })

  it('仅已手填的格子可还原，可撤销或取消整次编辑，保存只移除所选地址', async () => {
    const wrapper = await render(makeSheet('GENERIC', 'DRAFT', { B2: '手填合计', C2: '' }))
    await wrapper.get('[aria-label="编辑 A1"]').trigger('focus')
    expect(wrapper.find(restore).exists()).toBe(false)
    const total = () => wrapper.get<HTMLTextAreaElement>('[aria-label="编辑 B2"]')
    await total().trigger('focus')
    expect(wrapper.find('main .preview-toolbar').exists()).toBe(false)
    expect(wrapper.find(`main ${restore}`).exists()).toBe(false)
    expect(wrapper.get(`aside .panel-actions + ${restore}`).text()).toBe('恢复此格原值')
    await total().setValue('修改中的合计')
    await wrapper.get(restore).trigger('click')
    expect(total().attributes('placeholder')).toContain('保存后')
    expect(total().element.value).toBe('')
    await wrapper.get(restore).trigger('click')
    expect(total().element.value).toBe('修改中的合计')
    await wrapper.get(restore).trigger('click')
    await wrapper.get(cancel).trigger('click')
    expect(total().element.value).toBe('手填合计')
    expect(api.saveSupplierPurchaseSheetDisplay).not.toHaveBeenCalled()

    await wrapper.get('[aria-label="编辑 C2"]').trigger('focus')
    expect(wrapper.get(restore).text()).toBe('恢复此格原值')
    await total().trigger('focus')
    await wrapper.get(restore).trigger('click')
    await wrapper.get('[aria-label="编辑 A1"]').setValue('另一个改动')
    expect(api.fetchSupplierPurchaseSheetPreview).toHaveBeenCalledTimes(1)
    const kept = { A1: '另一个改动', C2: '' }
    vi.mocked(api.saveSupplierPurchaseSheetDisplay).mockResolvedValue({ data: makeSheet('GENERIC', 'DRAFT', kept), etag: 'v2' })
    vi.mocked(api.fetchSupplierPurchaseSheetPreview).mockResolvedValue(makePreview(kept))
    await wrapper.get(save).trigger('click')
    await flushPromises()
    expect(api.saveSupplierPurchaseSheetDisplay).toHaveBeenCalledExactlyOnceWith('sheet-1', kept, 'v1')
    expect(total().element.value).toBe('10')
    expect(api.saveSupplierPurchaseSheet).not.toHaveBeenCalled()
  })

  it('预览尚未生成时没有可写的格或可执行的保存，返回后只在左侧出现草稿操作', async () => {
    let complete!: (preview: PurchaseSheetPreview) => void
    vi.mocked(api.fetchSupplierPurchaseSheetPreview).mockImplementationOnce(() => new Promise(resolve => { complete = resolve }))
    const wrapper = await render()
    expect(wrapper.get('.preview-content').attributes('aria-busy')).toBe('true')
    expect(wrapper.find('main td textarea').exists()).toBe(false)
    expect(wrapper.find('[data-testid="sheet-open-source"]').exists()).toBe(false)
    expect(wrapper.find(`${save}:enabled`).exists()).toBe(false)
    expect(wrapper.find(`${cancel}:enabled`).exists()).toBe(false)
    complete(makePreview())
    await flushPromises()
    expect(wrapper.get('.preview-content').attributes('aria-busy')).toBe('false')
    expect(wrapper.find('main td textarea').exists()).toBe(true)
    expect(wrapper.get<HTMLButtonElement>(`aside ${save}`).element.disabled).toBe(true)
  })

  it('预览失败显示原始错误，可重试并直接填写', async () => {
    vi.mocked(api.fetchSupplierPurchaseSheetPreview).mockRejectedValueOnce({ response: { data: { detail: '采购日期不能为空' } } })
    const wrapper = await render()
    expect(wrapper.get('.preview-error').text()).toContain('采购日期不能为空')
    expect(wrapper.find('td textarea').exists()).toBe(false)
    expect(wrapper.find('[data-testid="sheet-open-source"]').exists()).toBe(false)
    expect(wrapper.text()).not.toContain('采购表基础资料')
    expect(wrapper.find(`${save}:enabled`).exists()).toBe(false)
    expect(wrapper.find(`${cancel}:enabled`).exists()).toBe(false)
    await wrapper.get('main .preview-error button').trigger('click')
    await flushPromises()
    expect(api.fetchSupplierPurchaseSheetPreview).toHaveBeenCalledTimes(2)
    expect(wrapper.find('.preview-error').exists()).toBe(false)
    expect(wrapper.get<HTMLTextAreaElement>('[aria-label="编辑 A1"]').element.value).toBe('品名')
    await wrapper.get('[aria-label="编辑 A1"]').setValue('重试后填写')
    expect(wrapper.get<HTMLButtonElement>(`aside ${save}`).element.disabled).toBe(false)
    expect(api.saveSupplierPurchaseSheetDisplay).not.toHaveBeenCalled()
    expect(api.saveSupplierPurchaseSheet).not.toHaveBeenCalled()
  })

  it('正常导出和发布直接使用当前版本且已发布后只读', async () => {
    const wrapper = await render()
    vi.mocked(api.downloadSupplierPurchaseSheetXlsx).mockResolvedValue(new Blob())
    const click = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => {})
    try {
      await wrapper.get('.panel-actions').findAll('button').find(button => button.text() === '导出 Excel')!.trigger('click')
      await flushPromises()
      expect(api.downloadSupplierPurchaseSheetXlsx).toHaveBeenCalledExactlyOnceWith('sheet-1')
      await wrapper.get('.panel-actions').findAll('button').find(button => button.text() === '发布')!.trigger('click')
      vi.mocked(api.publishSupplierPurchaseSheet).mockResolvedValue({ data: makeSheet('FABRIC', 'PUBLISHED'), etag: 'v2' })
      wrapper.getComponent({ name: 'PurchaseSheetPublishConfirm' }).vm.$emit('confirm')
      await flushPromises()
      expect(api.publishSupplierPurchaseSheet).toHaveBeenCalledExactlyOnceWith('sheet-1', 'v1')
      expect(wrapper.find(edit).exists()).toBe(false)
      expect(wrapper.find('td textarea').exists()).toBe(false)
      expect(wrapper.find(save).exists()).toBe(false)
      expect(wrapper.find(cancel).exists()).toBe(false)
      expect(wrapper.get('td[data-cell="A2"]').text()).toBe('10.00 元')
      expect(wrapper.find('[data-testid="sheet-open-source"]').exists()).toBe(false)
      expect(api.saveSupplierPurchaseSheet).not.toHaveBeenCalled()
      expect(api.saveSupplierPurchaseSheetDisplay).not.toHaveBeenCalled()
    } finally { click.mockRestore() }
  })

  it('通用及样品草稿左侧可维护两类图片，未保存时禁用；原版和已发布合同没有上传入口', async () => {
    const sample = makeSheet('FABRIC')
    sample.content_snapshot.order.source_type = 'SAMPLE'
    for (const sheet of [makeSheet('GENERIC'), sample]) {
      sheet.content_snapshot.show_image = true
      const wrapper = await render(sheet)
      const attachments = wrapper.get('aside .published-other')
      expect(attachments.text()).toContain('产品图片')
      expect(attachments.text()).toContain('甲方盖章')
      const uploads = Array.from<HTMLButtonElement>(attachments.element.querySelectorAll('button'))
      expect(uploads).toHaveLength(2)
      expect(wrapper.get('aside .panel-actions').findComponent({ name: 'ElUpload' }).exists()).toBe(false)
      expect(wrapper.get('main').findComponent({ name: 'ElUpload' }).exists()).toBe(false)
      expect(uploads.map(button => button.disabled)).toEqual([false, false])
      await wrapper.get('[aria-label="编辑 A1"]').setValue('未保存')
      expect(uploads.map(button => button.disabled)).toEqual([true, true])
      await wrapper.get(`aside ${cancel}`).trigger('click')
      await flushPromises()
      expect(uploads.map(button => button.disabled)).toEqual([false, false])
    }
    const original = await render(makeSheet('FABRIC'))
    expect(original.get('aside').text()).toContain('自动带章')
    expect(original.findComponent({ name: 'ElUpload' }).exists()).toBe(false)
    const published = await render(makeSheet('GENERIC', 'PUBLISHED'))
    expect(published.findComponent({ name: 'ElUpload' }).exists()).toBe(false)
  })

  it.each(['STANDARD', 'PACKAGING'] as const)('无%s编辑权限的草稿仍可查看表格，不能编辑', async scope => {
    permission.mockReturnValue(false)
    const wrapper = await render({ ...makeSheet(), purchase_scope: scope })
    expect(wrapper.get('td[data-cell="A1"]').text()).toBe('品名')
    expect(wrapper.find(edit).exists()).toBe(false)
    expect(wrapper.find('td textarea').exists()).toBe(false)
    expect(wrapper.find(save).exists()).toBe(false)
    expect(wrapper.find(cancel).exists()).toBe(false)
    expect(wrapper.find('[data-testid="sheet-open-source"]').exists()).toBe(false)
  })
})

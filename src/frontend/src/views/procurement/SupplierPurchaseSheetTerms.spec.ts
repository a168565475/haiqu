import { enableAutoUnmount, flushPromises, shallowMount } from '@vue/test-utils'
import ElementPlus from 'element-plus'
import { createPinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import * as api from '@/api/purchaseOrders'
import type { PurchaseSheetPreview } from '@/types/purchaseOrder'
import SupplierPurchaseSheetEditorView from './SupplierPurchaseSheetEditorView.vue'

vi.mock('vue-router', () => ({ useRouter: () => ({ push: vi.fn() }), useRoute: () => ({ params: { id: 'sheet-1' }, query: {} }) }))
vi.mock('@/stores/auth', () => ({ useAuthStore: () => ({ user: { is_superuser: true }, moduleCan: () => true }) }))
vi.mock('@/api/purchaseOrders', async original => ({
  ...await original<typeof import('@/api/purchaseOrders')>(),
  fetchSupplierPurchaseSheet: vi.fn(), saveSupplierPurchaseSheet: vi.fn(),
  fetchSupplierPurchaseSheetPreview: vi.fn(), saveSupplierPurchaseSheetDisplay: vi.fn(),
}))

enableAutoUnmount(afterEach)
beforeEach(() => vi.resetAllMocks())

const labels = ['二、支付方式和交期', '三、产品质量标准', '四、送货交接', '五、特别说明', '六、争议解决', '七、合同生效']
const contents = ['交付前付款', '检验合格', '到厂交接', '分两批交货', '双方协商', '双方签章生效']
const terms = {
  payment_and_delivery: contents[0], quality_standards: [contents[1]!], delivery_handover: contents[2],
  special_instructions: contents[3], dispute_resolution: contents[4], effectiveness: contents[5],
}
const formats = ['FABRIC', 'GENERIC'] as const
type Format = typeof formats[number]

function makePreview(format: Format, overrides: Record<string, string> = {}): PurchaseSheetPreview {
  const displayRows = format === 'FABRIC'
    ? labels.flatMap((label, i) => i === 1 ? [label, `1. ${contents[i]}`] : [`${label}：${i === 0 ? '原版交期条款' : contents[i]}`])
    : labels.flatMap((label, i) => [label, i === 1 ? `1. ${contents[i]}` : contents[i]!])
  const rows = displayRows.map((text, index) => {
    const address = `A${index + 10}`
    const value = overrides[address] ?? text
    return { height: 25, cells: [{ address, colspan: 1, rowspan: 1, editable: true, editValue: value, runs: [{ text: value, style: {} }], style: {} }] }
  })
  return {
    columns: [300], rows, width: 300, height: rows.length * 25, images: [],
    margins: { top: 10, left: 10, right: 10, bottom: 10 },
    terms: format === 'FABRIC' ? { ...terms, payment_and_delivery: '原版交期条款' } : terms,
  }
}

async function render(format: Format, status = 'DRAFT', displayCells: Record<string, string> = {}) {
  const data = {
    id: 'sheet-1', status, template_code: format, sheet_number: 'CG-1', version_number: 1,
    supplier_name_snapshot: '乙方', template_name: '采购合同', total_amount: '0', line_images: [],
    content_snapshot: { title: '采购合同', order: {}, buyer: { name: '甲方' }, seller: { name: '乙方' },
      ...terms, display_cells: displayCells, lines: [], settlement_mode: 'NORMAL' },
  }
  vi.mocked(api.fetchSupplierPurchaseSheet).mockResolvedValue({ data, etag: 'v1' } as never)
  vi.mocked(api.fetchSupplierPurchaseSheetPreview).mockResolvedValue(makePreview(format, displayCells))
  const wrapper = shallowMount(SupplierPurchaseSheetEditorView, {
    global: { plugins: [ElementPlus, createPinia()], renderStubDefaultSlot: true, stubs: { ElButton: false, PurchaseSheetOriginalPreview: false } },
  })
  await flushPromises()
  return { wrapper, data }
}

describe.each(formats)('%s 采购表第二至第七条', format => {
  const displayed = format === 'FABRIC' ? ['原版交期条款', ...contents.slice(1)] : contents
  it('直接在右侧合同原格编辑六条，取消还原，保存只提交手填格', async () => {
    const { wrapper, data } = await render(format)
    const expected: Record<string, string> = {}
    expect(wrapper.find('[data-testid="sheet-display-edit"]').exists()).toBe(false)
    expect(wrapper.text()).not.toContain('采购表基础资料')
    expect(wrapper.find('.clause-row, .term-buttons').exists()).toBe(false)
    for (const label of labels) expect(wrapper.get('aside').text()).not.toContain(label)
    for (const [index, value] of displayed.entries()) {
      const input = wrapper.findAll<HTMLTextAreaElement>('main td textarea').find(node => node.element.value.includes(value))!
      const address = input.element.closest('td')!.dataset.cell!
      expected[address] = input.element.value.replace(value, `第 ${index + 2} 条补充\n请确认`)
      await input.setValue(expected[address])
    }
    await wrapper.get('aside [data-testid="sheet-display-cancel"]').trigger('click')
    const inputs = wrapper.findAll<HTMLTextAreaElement>('main td textarea')
    for (const value of displayed) expect(inputs.some(node => node.element.value.includes(value))).toBe(true)
    expect(api.saveSupplierPurchaseSheetDisplay).not.toHaveBeenCalled()
    for (const [address, value] of Object.entries(expected)) {
      await wrapper.get(`main [data-cell="${address}"] textarea`).setValue(value)
    }
    vi.mocked(api.saveSupplierPurchaseSheetDisplay).mockResolvedValue({ data: { ...data, content_snapshot: { ...data.content_snapshot, display_cells: expected } }, etag: 'v2' } as never)
    vi.mocked(api.fetchSupplierPurchaseSheetPreview).mockResolvedValue(makePreview(format, expected))
    await wrapper.get('aside [data-testid="sheet-display-save"]').trigger('click')
    await flushPromises()
    expect(Object.keys(expected)).toHaveLength(6)
    expect(api.saveSupplierPurchaseSheetDisplay).toHaveBeenCalledExactlyOnceWith('sheet-1', expected, 'v1')
    expect(api.saveSupplierPurchaseSheet).not.toHaveBeenCalled()
    for (const [address, value] of Object.entries(expected)) expect(wrapper.get<HTMLTextAreaElement>(`[data-cell="${address}"] textarea`).element.value).toBe(value)
  })

  it('重新打开时沿用已保存的手填质量标准，每行原文保留，其他条款不受影响', async () => {
    const address = format === 'FABRIC' ? 'A12' : 'A13'
    const standard = ' 检查外观 \n\n 检查尺寸 '
    const { wrapper } = await render(format, 'DRAFT', { [address]: standard })
    const quality = wrapper.get<HTMLTextAreaElement>(`main [data-cell="${address}"] textarea`)
    expect(quality.element.value).toBe(standard)
    await quality.setValue('临时输入')
    await wrapper.get('aside [data-testid="sheet-display-cancel"]').trigger('click')
    expect(quality.element.value).toBe(standard)
    const text = wrapper.findAll<HTMLTextAreaElement>('main td textarea').map(input => input.element.value)
    for (const [i, value] of displayed.entries()) {
      if (i !== 1) expect(text.some(line => line.includes(value))).toBe(true)
    }
    expect(api.saveSupplierPurchaseSheetDisplay).not.toHaveBeenCalled()
    expect(api.saveSupplierPurchaseSheet).not.toHaveBeenCalled()
  })

  it('已发布合同的条款只读，预览失败后可以重试', async () => {
    const { wrapper } = await render(format, 'PUBLISHED')
    for (const value of displayed) expect(wrapper.get('.preview-content').text()).toContain(value)
    expect(wrapper.find('[data-testid="sheet-display-edit"]').exists()).toBe(false)
    expect(wrapper.find('main textarea').exists()).toBe(false)
    vi.mocked(api.fetchSupplierPurchaseSheetPreview).mockRejectedValueOnce(new Error('预览暂不可用'))
    const { wrapper: fallback } = await render(format, 'PUBLISHED')
    expect(fallback.find('[data-testid="sheet-open-source"]').exists()).toBe(false)
    expect(fallback.find('main textarea').exists()).toBe(false)
    expect(fallback.text()).not.toContain('采购表基础资料')
    await fallback.get('main .preview-error button').trigger('click')
    await flushPromises()
    for (const value of displayed) expect(fallback.get('main').text()).toContain(value)
    expect(fallback.find('main textarea').exists()).toBe(false)
    expect(fallback.find('[data-testid="sheet-display-cancel"]').exists()).toBe(false)
    expect(fallback.find('[data-testid="sheet-display-save"]').exists()).toBe(false)
    expect(api.saveSupplierPurchaseSheetDisplay).not.toHaveBeenCalled()
    expect(api.saveSupplierPurchaseSheet).not.toHaveBeenCalled()
  })
})

import { flushPromises, mount } from '@vue/test-utils'
import ElementPlus from 'element-plus'
import { describe, expect, it, vi } from 'vitest'
import { fetchMaterialTracking, fetchMaterialTrackingDetail } from '@/api/materialTracking'
import type { MaterialTrackingRow } from '@/types/materialTracking'
import MaterialTrackingView from './MaterialTrackingView.vue'

vi.mock('@/api/materialTracking', () => ({
  fetchMaterialTracking: vi.fn(),
  fetchMaterialTrackingDetail: vi.fn(),
  materialTrackingBomFileUrl: vi.fn(),
}))

const empty = { date: null, batch_count: 0, note: '' }
const product = { name: '示例折叠椅', specification: '标准款', material: '钢管', unit: '把' }
const red = { ...product, color: '红色', quantity: '30' }
const blue = { ...product, color: '蓝色', quantity: '20' }
const task: MaterialTrackingRow = {
  id: 'product-1', task_number: 'TEST-001', product_name: product.name,
  order_quantity: '50', order_unit: '把', color: '', products: [red, blue],
  coating_factories: [], assembly_lines: [], finished_quantities: [], bom: null,
  has_packaging_requirements: false,
  stages: {
    steel_purchase: empty, metal_issue: empty,
    metal_completion: { date: '2026-01-12', batch_count: 1, note: '' },
    metal_report: { date: '2026-01-15', batch_count: 1, note: '' },
    coating_dispatch: empty, coating_receipt: empty, fabric_purchase: empty, fabric_arrival: empty,
    sewn_receipt: empty, plastic_purchase: empty, plastic_receipt: empty, hardware_purchase: empty,
    hardware_receipt: empty, packaging_purchase: empty, packaging_receipt: empty,
    assembly_first: empty, assembly_completion: empty, finished_receipt: empty,
  },
}

describe('材料跟踪的金工记录', () => {
  it('同一任务并列展示合格完成日和报工日，点开各列只列出对应日期、原单和款色', async () => {
    vi.mocked(fetchMaterialTracking).mockResolvedValue({
      data: [task], meta: { total: 1, page: 1, page_size: 20, total_pages: 1 },
    })
    const batch = { party: '', material: '金工', unit: '把', note: '' }
    vi.mocked(fetchMaterialTrackingDetail).mockResolvedValue({
      batches: [
        { ...batch, kind: 'metal_report', date: '2026-01-15', number: 'REPORT-02', products: [blue], quantity: '20' },
        { ...batch, kind: 'metal_completion', date: '2026-01-12', number: 'DONE-01', products: [red], quantity: '30' },
      ],
      fabrics: [], packaging_requirements: '',
    })
    const wrapper = mount(MaterialTrackingView, { global: {
      plugins: [ElementPlus],
      stubs: {
        RouterLink: true,
        AppWindowDialog: {
          props: ['modelValue', 'title'],
          template: '<section v-if="modelValue" role="dialog"><h2>{{ title }}</h2><slot /></section>',
        },
      },
    } })
    try {
      await flushPromises()
      const headers = wrapper.findAll('th').map(cell => cell.text()).filter(label => label.includes('金工'))
      expect(headers).toEqual(['最近金工合格完成日', '最近金工报工日'])
      const row = wrapper.get('.el-table__row')
      expect(row.text()).toContain('TEST-001')
      expect(row.get('.product-list-summary__count').text()).toBe('+1')
      expect(row.findAll('.tracking-cell-link').map(button => button.text())).toEqual(['2026-01-12', '2026-01-15'])

      for (const [label, date, number, color] of [
        ['最近金工合格完成日', '2026-01-12', 'DONE-01', '红色'],
        ['最近金工报工日', '2026-01-15', 'REPORT-02', '蓝色'],
      ]) {
        await row.get(`[aria-label="${label} ${date}"]`).trigger('click')
        await flushPromises()
        expect(fetchMaterialTrackingDetail).toHaveBeenLastCalledWith(task.id, expect.any(AbortSignal))
        const dialog = wrapper.get('[role="dialog"]')
        expect(dialog.get('h2').text()).toBe(`TEST-001 · 示例折叠椅 · ${label}`)
        expect(dialog.findAll('.el-table__row')).toHaveLength(1)
        const cells = dialog.get('.el-table__row').findAll('td').map(cell => cell.text())
        expect(cells.slice(0, 3)).toEqual([date, number, color])
      }
    } finally {
      wrapper.unmount()
    }
  })
})

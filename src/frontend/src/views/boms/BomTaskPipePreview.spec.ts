import { flushPromises, mount } from '@vue/test-utils'
import ElementPlus from 'element-plus'
import { expect, it, vi } from 'vitest'
import BomListView from './BomListView.vue'

const { preview } = vi.hoisted(() => ({ preview: vi.fn() }))
vi.mock('vue-router', () => ({ useRouter: () => ({ push: vi.fn() }) }))
vi.mock('@/stores/auth', () => ({ useAuthStore: () => ({ hasPermission: () => true }) }))
vi.mock('@/api/boms', async original => ({
  ...await original<typeof import('@/api/boms')>(),
  fetchBomFilterOptions: async () => ({ product_categories: [] }),
  fetchBoms: async () => ({ data: [{ id: 'b1', bom_number: 'BOM-A', production_task_number: 'HT-1', section_summary: [] }],
    meta: { total: 1, total_pages: 1 } }),
  fetchBomTaskPipePreview: preview,
}))

it('从列表打开整单管材，展开查看各款已保存的余量，重新打开会重读', async () => {
  const totals = { base_bars: 100, allowance_bars: 5, total_bars: 105, known_total_bars: 105, pending_lines: 0 }
  const saved = { task_number: 'HT-1', product_count: 3, draft_count: 1, verified_count: 1, totals,
    groups: [{ ...totals, id: 'p1', specification: '铁 圆管 25×1', length_m: '3.05', identity_pending: false, boms: [
      { bom_number: 'BOM-A', color: '卡其', part_names: ['背管'], base_bars: 50, allowance_bars: 5, total_bars: 55 },
      { bom_number: 'BOM-B', color: '银灰', part_names: ['背管'], base_bars: 50, allowance_bars: 0, total_bars: 50 },
    ] }] }
  preview.mockResolvedValue(saved)
  const wrapper = mount(BomListView, { attachTo: document.body, global: { plugins: [ElementPlus] } })
  async function open() {
    await wrapper.get('button[aria-label="BOM-A 更多操作"]').trigger('click')
    const entry = await vi.waitFor(() => {
      const item = [...document.querySelectorAll<HTMLElement>('[role="menuitem"]')].find(el => el.textContent?.includes('整单管材预览'))
      expect(item).toBeTruthy()
      return item!
    })
    entry.click()
    await flushPromises()
    return document.querySelector<HTMLElement>('[role="dialog"][aria-label="整单管材预览"]')!
  }
  try {
    await flushPromises()
    const dialog = await open()
    expect(dialog.textContent).toContain('1 款未建')
    expect(dialog.textContent).toContain('105')
    dialog.querySelector<HTMLButtonElement>('button[aria-expanded="false"]')!.click()
    await flushPromises()
    const detail = [...dialog.querySelectorAll('table[aria-label="按款色查看管材明细"] tbody tr')].find(row => row.textContent?.includes('银灰'))
    expect(detail?.textContent).toContain('BOM-B')
    expect([...detail!.querySelectorAll('td')].slice(-3).map(cell => cell.textContent?.trim())).toEqual(['50', '0', '50'])
    dialog.querySelector<HTMLButtonElement>('button[aria-label="关闭"]')!.click()
    await flushPromises()
    saved.draft_count = 0
    saved.verified_count = 2
    const refreshed = await open()
    expect(refreshed.textContent).toContain('2 已确认')
    expect(preview).toHaveBeenCalledTimes(2)
  } finally {
    wrapper.unmount()
  }
})

import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import ElementPlus, { ElSelect, ElUpload, type UploadFile } from 'element-plus'
import { afterEach, expect, it, vi } from 'vitest'
import type { BomColorPlan } from '@/types/bom'
import BomCreateView from './BomCreateView.vue'

const api = vi.hoisted(() => ({
  fetchBomOptions: vi.fn(), previewBomWorkbook: vi.fn(), createBom: vi.fn(), createBomColorDrafts: vi.fn(),
}))
const push = vi.hoisted(() => vi.fn())
vi.mock('@/api/boms', () => api)
vi.mock('vue-router', () => ({
  useRoute: () => ({ query: { production_task_product_id: 'red' } }),
  useRouter: () => ({ push }),
}))

const line = { row: 10, name: '椅面布', section: '面料类', specification: '600D', unit: '米', per_unit: '0.4', total: '40', purchase: '40 米' }
const plan: BomColorPlan = {
  task_number: 'TEST-01', sheet_name: '用料', token: 'preview', etag: '"v1"', warnings: ['请核准版本'],
  products: [
    { id: 'red', name: '折椅', color: '红色', code: 'A', quantity: 100 },
    { id: 'blue', name: '折椅', color: '蓝色', code: 'B', quantity: 100 },
    { id: 'grey', name: '折椅', color: '灰色', code: 'C', quantity: 50 },
  ],
  blocks: [
    { key: '1', title: '红面料', quantity: 100, product_id: 'red', lines: [line] },
    { key: '2', title: '蓝面料', quantity: 100, product_id: 'blue', lines: [{ ...line, row: 11 }] },
    { key: '3', title: '灰面料', quantity: 50, product_id: 'grey', lines: [{ ...line, row: 12, total: '20', purchase: '20 米' }] },
  ],
  common: [{ ...line, row: 14, name: '共用带', total: '100', purchase: '100 米', by_product: { red: '40', blue: '40', grey: '20' }, review: '核对门幅' }],
}
const file = new File(['test'], '用料.xlsx')
let page: VueWrapper
async function open() {
  api.fetchBomOptions.mockResolvedValue({
    production_task_products: [{ id: 'red', task_number: 'TEST-01', product_name: '折椅', order_quantity: '100', existing_bom_count: 0 }],
    history_boms: [],
  })
  api.previewBomWorkbook.mockResolvedValue({ color_plan: plan })
  page = mount(BomCreateView, { global: { plugins: [ElementPlus] } })
  await flushPromises()
}
async function upload(raw: File) {
  page.getComponent(ElUpload).props('onChange')!({ raw } as UploadFile, [])
  await flushPromises()
}
const primary = () => page.get('.wizard-actions .el-button--primary')
const approve = () => page.get('.color-review input[type="checkbox"]').setValue(true)

afterEach(() => {
  page?.unmount()
  vi.clearAllMocks()
})

it('核对专用与共用明细，同件数换款须再次勾选，按确认的新方案建多稿', async () => {
  await open()
  await upload(file)
  expect(primary().text()).toContain('核对分款方案')
  await primary().trigger('click')
  expect(page.get('.color-review').text()).toContain('请核准版本')
  expect(page.get('.lines').text()).toContain('椅面布')
  expect(primary().attributes('disabled')).toBeDefined()
  await page.get('.color-review tbody tr:last-child .el-button').trigger('click')
  const detail = page.get('.lines').text()
  expect(detail).toContain('灰色用量')
  expect(detail).toContain('核对门幅')
  expect(detail.match(/100 米/g)).toHaveLength(1)
  await approve()
  expect(primary().attributes('disabled')).toBeUndefined()
  const selects = page.findAllComponents(ElSelect)
  expect(selects[2]!.props('disabled')).toBe(true)
  selects[0]!.vm.$emit('change', 'grey')
  await flushPromises()
  expect(selects[0]!.props('modelValue')).toBe('red')
  selects[0]!.vm.$emit('change', 'blue')
  await flushPromises()
  expect(selects.map(item => item.props('modelValue'))).toEqual(['blue', 'red', 'grey'])
  expect(page.get('.color-review h3').text()).toContain('蓝色')
  expect(primary().attributes('disabled')).toBeDefined()
  expect(api.createBomColorDrafts).not.toHaveBeenCalled()
  api.createBomColorDrafts.mockResolvedValue({
    drafts: plan.products.map(item => ({ id: 'draft-' + item.id, bom_number: 'TEST-' + item.id, product_id: item.id })),
    replayed: false,
  })
  await approve()
  await primary().trigger('click')
  await flushPromises()
  expect(api.createBom).not.toHaveBeenCalled()
  expect(api.createBomColorDrafts).toHaveBeenCalledWith({
    productionTaskProductId: 'red', token: plan.token, etag: plan.etag, workbook: file, confirmed: true,
    assignments: [{ key: '1', product_id: 'blue' }, { key: '2', product_id: 'red' }, { key: '3', product_id: 'grey' }],
  })
  expect(page.find('.wizard-actions .el-button--primary').exists()).toBe(false)
  expect(page.findAll('.color-review tbody tr')).toHaveLength(3)
  await page.get('.color-review .el-button').trigger('click')
  expect(push).toHaveBeenCalledWith({ name: 'bom-edit', params: { bomId: 'draft-red' } })
})

it('更换文件后旧请求不能覆盖保护提示，旧确认也不能带到新方案', async () => {
  await open()
  await upload(file)
  await primary().trigger('click')
  await approve()
  await page.get('.wizard-actions .el-button').trigger('click')
  let resolveOld!: (value: unknown) => void
  api.previewBomWorkbook.mockReturnValueOnce(new Promise(resolve => { resolveOld = resolve }))
  await upload(file)
  api.previewBomWorkbook.mockRejectedValueOnce(new Error('核对主料色号'))
  await upload(new File(['new'], '另一个版本.xlsx'))
  resolveOld({ color_plan: plan })
  await flushPromises()
  expect(page.get('.error-text').text()).toContain('核对主料色号')
  expect(primary().attributes('disabled')).toBeDefined()
  await upload(file)
  await primary().trigger('click')
  expect(primary().attributes('disabled')).toBeDefined()
  expect(api.createBomColorDrafts).not.toHaveBeenCalled()
  expect(api.createBom).not.toHaveBeenCalled()
})

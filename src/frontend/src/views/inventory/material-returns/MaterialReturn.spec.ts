import { enableAutoUnmount, flushPromises, mount } from '@vue/test-utils'
import ElementPlus, { ElSelect } from 'element-plus'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import * as api from '@/api/materialReturns'
import type { ReturnSource } from '@/types/materialReturn'
import { canOpenPage } from '@/router/pageAccess'
import MaterialReturnFormView from './MaterialReturnFormView.vue'
import MaterialReturnListView from './MaterialReturnListView.vue'

const router = vi.hoisted(() => ({ push: vi.fn(), replace: vi.fn() }))
vi.mock('vue-router', () => ({ useRouter: () => router }))
vi.mock('@/api/materialReturns')
const global = { plugins: [ElementPlus], stubs: { AppWindowDialog: {
  props: ['modelValue'], template: '<aside v-if="modelValue"><slot/><slot name="footer"/></aside>',
} } }
const fabric: ReturnSource = {
  source_id: 'src-1', source_kind: 'PUBLIC', issue_line_id: 'line-1', issue_number: 'LL-1',
  line_type: 'RAW', section_code: 'FABRIC', material_number: 'F-45', material_name: '牛津布',
  specification: '600D', color: '蓝', unit: '米', warehouse_name: '面料仓', zone_name: '一楼',
  issued_quantity: '10', returned_quantity: '2', available_quantity: '8', integer_required: false,
  workshop_name: '裁剪车间', product_name: '折叠椅', part_name: '椅面', processing_status: '',
}
const semi: ReturnSource = { ...fabric, source_id: 'src-2', issue_line_id: 'line-2', issue_number: 'LL-2',
  material_name: '椅座', line_type: 'SEMI', section_code: 'SEMI', unit: '件', integer_required: true }
const record = { id: 'r1', task_id: 'task1', task_number: 'HT001', return_number: 'TL-1', actor_name: '仓管',
  created_at: '2026-11-30T08:00:00+08:00', lines: [{ ...fabric, quantity: '1.5' }, { ...semi, quantity: '1' }] }
enableAutoUnmount(afterEach)
beforeEach(() => {
  vi.resetAllMocks()
  vi.mocked(api.fetchReturnTasks).mockResolvedValue([{ id: 'task1', task_number: 'HT001' }])
  vi.mocked(api.fetchReturnSources).mockResolvedValue({ rows: [fabric, semi,
    { ...fabric, source_id: 'closed', material_name: '已退清材料', available_quantity: '0' }], etag: '"one"' })
  vi.mocked(api.registerMaterialReturn).mockResolvedValue(record)
})

async function fillReturn() {
  const wrapper = mount(MaterialReturnFormView, { attachTo: document.body, global })
  await flushPromises()
  wrapper.getComponent(ElSelect).vm.$emit('change', 'task1')
  await flushPromises()
  await wrapper.findAll('button').find(button => button.text().includes('添加退料材料'))!.trigger('click')
  const picker = wrapper.get('aside')
  expect(picker.text()).not.toContain('已退清材料')
  await picker.findAll('tbody tr').find(row => row.text().includes('牛津布'))!.trigger('click')
  picker.getComponent(ElSelect).vm.$emit('update:modelValue', 'SEMI')
  await flushPromises()
  await picker.findAll('tbody tr').find(row => row.text().includes('椅座'))!.trigger('click')
  await picker.findAll('button').find(button => button.text() === '加入本次退料')!.trigger('click')
  const inputs = wrapper.findAll<HTMLInputElement>('input[aria-label$="本次退料数量"]')
  expect(inputs).toHaveLength(2)
  await inputs[0]!.setValue('1.5')
  inputs[0]!.element.focus()
  await inputs[0]!.trigger('keydown', { key: 'ArrowDown' })
  expect(document.activeElement).toBe(inputs[1]!.element)
  await inputs[1]!.setValue('1')
  return { wrapper, inputs, submit: () => wrapper.get('footer button.el-button--primary').trigger('click') }
}
it('同一任务跨原单、原料和半成品多选，批量填写；数量超限阻止提交', async () => {
  const { wrapper, inputs, submit } = await fillReturn()
  await inputs[1]!.setValue('0.5')
  await submit()
  expect(wrapper.text()).toContain('请填写正整数')
  await inputs[1]!.setValue('9')
  await submit()
  expect(wrapper.text()).toContain('最多可退 8 件')
  expect(api.registerMaterialReturn).not.toHaveBeenCalled()
  await inputs[1]!.setValue('2')
  await submit()
  expect(api.registerMaterialReturn).toHaveBeenCalledWith({ task_id: 'task1', request_id: expect.any(String),
    lines: [{ source_id: 'src-1', quantity: '1.5' }, { source_id: 'src-2', quantity: '2' }] }, '"one"')
  await flushPromises()
  expect(router.replace).toHaveBeenCalledWith({ name: 'material-returns' })
})
it('提交超时复用原请求，余额变化重新读取并保留填数', async () => {
  const { wrapper, inputs, submit } = await fillReturn()
  vi.mocked(api.registerMaterialReturn).mockRejectedValueOnce(new Error('timeout'))
    .mockRejectedValueOnce({ isAxiosError: true, response: { status: 412, data: {} } })
  await submit()
  await flushPromises()
  expect(wrapper.text()).toContain('重试登记')
  expect(inputs[0]!.element.disabled).toBe(true)
  vi.mocked(api.fetchReturnSources).mockResolvedValue({ rows: [fabric, { ...semi, available_quantity: '0' }], etag: '"two"' })
  await submit()
  await flushPromises()
  const calls = vi.mocked(api.registerMaterialReturn).mock.calls
  expect(calls[1]).toEqual(calls[0])
  expect(api.fetchReturnSources).toHaveBeenCalledTimes(2)
  expect(inputs[0]!.element.value).toBe('1.5')
  expect(inputs[1]!.element.value).toBe('1')
  await submit()
  expect(wrapper.text()).toContain('最多可退 0 件')
  expect(api.registerMaterialReturn).toHaveBeenCalledTimes(2)
})
it('仓库菜单打开退料记录，能按生产任务号搜索并核对入库明细', async () => {
  vi.mocked(api.fetchMaterialReturns).mockResolvedValue({ data: [record], meta: { page: 1, page_size: 20, total: 1, total_pages: 1 } })
  const wrapper = mount(MaterialReturnListView, { global })
  await flushPromises()
  expect(wrapper.get('h1').text()).toBe('退料记录')
  await wrapper.get('input').setValue('HT001')
  await wrapper.get('form').trigger('submit')
  expect(api.fetchMaterialReturns).toHaveBeenLastCalledWith({ search: 'HT001', page: 1, page_size: 20 })
  await wrapper.get('tbody tr').trigger('dblclick')
  expect(wrapper.get('aside').text()).toContain('LL-2')
  expect(wrapper.get('aside').text()).toContain('物料编号')
  expect(wrapper.get('aside').text()).toContain('F-45')
  expect(wrapper.get('aside').text()).toContain('一楼')
  for (const name of ['material-returns', 'material-return-new']) {
    const warehouse = { user: { is_superuser: false }, canReadAccessDirectory: false,
      hasPermission: (permission: string) => permission === 'material_issues.review_materialissue' }
    expect(canOpenPage(name, warehouse)).toBe(true)
    expect(canOpenPage(name, { ...warehouse, hasPermission: code => code === 'material_issues.view_materialissue' })).toBe(false)
  }
})

it('无物料编号时退料明细只隐藏编号列，保留品名、领料单号和退料数量', async () => {
  const lines = record.lines.map(line => ({ ...line, material_number: '' }))
  vi.mocked(api.fetchMaterialReturns).mockResolvedValue({
    data: [{ ...record, lines }], meta: { page: 1, page_size: 20, total: 1, total_pages: 1 },
  })
  const wrapper = mount(MaterialReturnListView, { global })
  await flushPromises()
  await wrapper.get('tbody tr').trigger('dblclick')
  const detail = wrapper.get('aside').text()
  expect(detail).not.toContain('物料编号')
  expect(detail).toContain('牛津布')
  expect(detail).toContain('LL-1')
  expect(detail).toContain('椅座')
  expect(detail).toContain('LL-2')
  expect(detail).toContain('1.5')
})

it('整单包材可按实际规格部分退料，并保存对应的领料出库来源', async () => {
  const carton: ReturnSource = { ...fabric, source_id: 'carton-large', section_code: 'PACKAGING',
    material_name: '外箱', product_name: '整单包材', workshop_name: '装配车间', specification: '40×30×20', unit: '个' }
  vi.mocked(api.fetchReturnSources).mockResolvedValue({ rows: [carton, { ...carton, source_id: 'carton-small', specification: '20×15×10' }], etag: 'v1' })
  const wrapper = mount(MaterialReturnFormView, { global })
  await flushPromises()
  wrapper.getComponent(ElSelect).vm.$emit('change', 'task1')
  await flushPromises()
  await wrapper.findAll('button').find(button => button.text().includes('添加退料材料'))!.trigger('click')
  const picker = wrapper.get('aside')
  const matching = picker.findAll('tbody tr').find(row => row.text().includes('20×15×10'))!
  expect(matching.text()).toContain('整单包材')
  expect(matching.text()).toContain('装配车间')
  await matching.trigger('click')
  await picker.findAll('button').find(button => button.text().includes('加入本次退料'))!.trigger('click')
  await wrapper.get('input[aria-label$="本次退料数量"]').setValue('2')
  await wrapper.get('footer button.el-button--primary').trigger('click')
  expect(api.registerMaterialReturn).toHaveBeenCalledWith(expect.objectContaining({ task_id: 'task1',
    lines: [{ source_id: 'carton-small', quantity: '2' }] }), 'v1')
})

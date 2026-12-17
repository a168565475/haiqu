import { enableAutoUnmount, flushPromises, mount } from '@vue/test-utils'
import ElementPlus, { ElSelect } from 'element-plus'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import * as api from '@/api/materialReturns'
import type { ReturnReceivingZone, ReturnSource } from '@/types/materialReturn'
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
const receivingZones = [
  { id: 'zone-1', warehouse_name: '中心仓', zone_name: '一号库区', requires_weight: false },
  { id: 'zone-2', warehouse_name: '周转仓', zone_name: '二号库区', requires_weight: false },
]
function pending(source: ReturnSource, zones: ReturnReceivingZone[] = receivingZones): ReturnSource {
  return { ...source, source_kind: 'REGISTER', source_id: source.issue_line_id, issued_quantity: '0',
    available_quantity: null, warehouse_name: '', zone_name: '', receiving_zones: zones }
}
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
  expect(picker.get('label[for="return-section"]').text()).toBe('材料分区')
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
it('未审核原料按实收，唯一库区自动带出，可和已出库半成品同时登记', async () => {
  vi.mocked(api.fetchReturnSources).mockResolvedValue({ rows: [pending(fabric, receivingZones.slice(0, 1)), semi], etag: '"one"' })
  const { wrapper, inputs, submit } = await fillReturn()
  expect(wrapper.text()).toContain('按实收')
  expect(wrapper.findAll('[aria-label$="收货库区"]')).toHaveLength(1)
  await inputs[0]!.setValue('21.375')
  await submit()
  expect(api.registerMaterialReturn).toHaveBeenCalledWith({ task_id: 'task1', request_id: expect.any(String),
    lines: [{ source_id: 'line-1', quantity: '21.375', zone_id: 'zone-1' }, { source_id: 'src-2', quantity: '1' }] }, '"one"')
})
it('未审核半成品按正整数实收，多个库区要求明确选择，原可选库区失效后重新选择', async () => {
  vi.mocked(api.fetchReturnSources).mockResolvedValue({ rows: [fabric, pending(semi)], etag: '"one"' })
  const { wrapper, inputs, submit } = await fillReturn()
  await submit()
  expect(wrapper.text()).toContain('请选择收货库区')
  const zoneSelect = () => wrapper.findAllComponents(ElSelect).find(select => select.find('input[aria-label$="收货库区"]').exists())!
  await zoneSelect().vm.$emit('update:modelValue', 'zone-2')
  await inputs[1]!.setValue('1.5')
  await submit()
  expect(wrapper.text()).toContain('请填写正整数')
  expect(api.registerMaterialReturn).not.toHaveBeenCalled()
  await inputs[1]!.setValue('14')
  vi.mocked(api.registerMaterialReturn).mockRejectedValueOnce({ isAxiosError: true, response: { status: 412, data: {} } })
  vi.mocked(api.fetchReturnSources).mockResolvedValue({ rows: [fabric, pending(semi, receivingZones.slice(0, 1))], etag: '"two"' })
  await submit()
  await flushPromises()
  expect(vi.mocked(api.registerMaterialReturn).mock.calls[0]![0].lines[1]).toEqual({ source_id: 'line-2', quantity: '14', zone_id: 'zone-2' })
  expect(inputs[1]!.element.value).toBe('14')
  await submit()
  expect(wrapper.text()).toContain('请选择收货库区')
  zoneSelect().vm.$emit('update:modelValue', 'zone-1')
  await submit()
  expect(vi.mocked(api.registerMaterialReturn).mock.lastCall?.[0].lines[1]).toEqual({ source_id: 'line-2', quantity: '14', zone_id: 'zone-1' })
})
it('按收货库区填写实收重量，改选库区及刷新后都忽略已不适用的重量', async () => {
  const weighted = receivingZones.map((zone, index) => ({ ...zone, requires_weight: index === 0 }))
  vi.mocked(api.fetchReturnSources).mockResolvedValue({ rows: [pending(fabric, weighted), semi], etag: '"one"' })
  const { wrapper, submit } = await fillReturn()
  const zoneSelect = wrapper.findAllComponents(ElSelect).find(select => select.find('input[aria-label$="收货库区"]').exists())!
  const weight = () => wrapper.find<HTMLInputElement>('input[aria-label$="实收重量"]')
  expect(weight().exists()).toBe(false)
  zoneSelect.vm.$emit('update:modelValue', 'zone-1')
  await flushPromises()
  await weight().setValue('0')
  await submit()
  expect(wrapper.text()).toContain('请填写大于零的实收重量')
  await weight().setValue('2.7182')
  zoneSelect.vm.$emit('update:modelValue', 'zone-2')
  await flushPromises()
  expect(weight().exists()).toBe(false)
  zoneSelect.vm.$emit('update:modelValue', 'zone-1')
  await flushPromises()
  expect(weight().element.value).toBe('')
  await weight().setValue('3.14')
  vi.mocked(api.registerMaterialReturn).mockRejectedValueOnce({ isAxiosError: true, response: { status: 412, data: {} } })
  vi.mocked(api.fetchReturnSources).mockResolvedValue({ rows: [pending(fabric, receivingZones), semi], etag: '"two"' })
  await submit()
  await flushPromises()
  expect(vi.mocked(api.registerMaterialReturn).mock.calls[0]![0].lines[0]).toEqual({ source_id: 'line-1', quantity: '1.5', zone_id: 'zone-1', weight_quantity: '3.14' })
  expect(weight().exists()).toBe(false)
  await submit()
  expect(vi.mocked(api.registerMaterialReturn).mock.lastCall?.[0].lines[0]).toEqual({ source_id: 'line-1', quantity: '1.5', zone_id: 'zone-1' })
})
it('已选待审领料行在重新读取时失效，仍保留输入且阻止提交', async () => {
  vi.mocked(api.fetchReturnSources).mockResolvedValue({ rows: [pending(fabric, receivingZones.slice(0, 1)), semi], etag: '"one"' })
  const { wrapper, inputs, submit } = await fillReturn()
  vi.mocked(api.registerMaterialReturn).mockRejectedValueOnce({ isAxiosError: true, response: { status: 412, data: {} } })
  vi.mocked(api.fetchReturnSources).mockResolvedValue({ rows: [semi], etag: '"two"' })
  await submit()
  await flushPromises()
  expect(inputs[0]!.element.value).toBe('1.5')
  await submit()
  expect(wrapper.text()).toContain('请移除后重新选择')
  expect(api.registerMaterialReturn).toHaveBeenCalledTimes(1)
})
it('同一收货库区不同采购批次分别列出，并按选中的批次提交', async () => {
  const zones = ['A', 'B'].map(batch => ({ ...receivingZones[0]!, batch_id: batch, batch_label: '采购批次' + batch }))
  vi.mocked(api.fetchReturnSources).mockResolvedValue({ rows: [pending(fabric, zones), semi], etag: '"one"' })
  const { wrapper, submit } = await fillReturn()
  await submit()
  expect(wrapper.text()).toContain('请选择收货库区')
  const select = wrapper.findAllComponents(ElSelect).find(component => component.find('input[aria-label$="收货库区"]').exists())!
  const options = select.findAllComponents({ name: 'ElOption' }).map(option => option.props() as { label: string; value: string })
  expect(options.map(option => option.label)).toEqual(['中心仓 / 一号库区 · 采购批次A', '中心仓 / 一号库区 · 采购批次B'])
  expect(options[0]?.value).not.toEqual(options[1]?.value)
  select.vm.$emit('update:modelValue', options[1]!.value)
  await submit()
  expect(vi.mocked(api.registerMaterialReturn).mock.lastCall?.[0].lines).toEqual([
    { source_id: 'line-1', quantity: '1.5', zone_id: 'zone-1', batch_id: 'B' }, { source_id: 'src-2', quantity: '1' },
  ])
})
it('优先打开可登记的分区，没有收货库区的候选能看到具体原因并禁止勾选', async () => {
  const blocked = { ...pending(semi, []), available_quantity: '0', limit_reason: '该领料行缺少可核对的库存身份。' }
  vi.mocked(api.fetchReturnSources).mockResolvedValue({ rows: [blocked, fabric], etag: '"one"' })
  const wrapper = mount(MaterialReturnFormView, { global })
  await flushPromises()
  wrapper.getComponent(ElSelect).vm.$emit('change', 'task1')
  await flushPromises()
  await wrapper.findAll('button').find(button => button.text().includes('添加退料材料'))!.trigger('click')
  const picker = wrapper.get('aside')
  expect(picker.text()).toContain('牛津布')
  picker.getComponent(ElSelect).vm.$emit('update:modelValue', 'SEMI')
  await flushPromises()
  const row = picker.get('tbody tr')
  expect(row.text()).toContain(blocked.limit_reason)
  expect(row.get<HTMLInputElement>('input[type="checkbox"]').element.disabled).toBe(true)
  await row.trigger('click')
  expect(picker.text()).toMatch(/已选\s*0\s*项/)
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
  expect(wrapper.get('aside').text()).toContain('一楼')
  for (const name of ['material-returns', 'material-return-new']) {
    const warehouse = { user: { is_superuser: false }, canReadAccessDirectory: false,
      hasPermission: (permission: string) => permission === 'material_issues.review_materialissue' }
    expect(canOpenPage(name, warehouse)).toBe(true)
    expect(canOpenPage(name, { ...warehouse, hasPermission: code => code === 'material_issues.view_materialissue' })).toBe(false)
  }
})
it('历史原库区和新实收重量都从已保存的记录展示', async () => {
  const received = { ...pending(fabric), warehouse_name: '材料仓', zone_name: '入库二区', batch_label: '采购批次B', weight_quantity: '2.5000', quantity: '3' }
  vi.mocked(api.fetchMaterialReturns).mockResolvedValue({ data: [{ ...record, lines: [record.lines[0]!, received] }],
    meta: { page: 1, page_size: 20, total: 1, total_pages: 1 } })
  const wrapper = mount(MaterialReturnListView, { global })
  await flushPromises()
  await wrapper.get('tbody tr').trigger('dblclick')
  const detail = wrapper.get('aside')
  expect(detail.text()).toContain('面料仓 / 一楼')
  expect(detail.text()).toContain('材料仓 / 入库二区 · 采购批次B')
  expect(detail.text()).toContain('实收重量（kg）')
  expect(detail.text()).toContain('2.5')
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

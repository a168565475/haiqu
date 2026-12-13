import { flushPromises, mount } from '@vue/test-utils'
import { createPinia } from 'pinia'
import ElementPlus, { ElMessageBox } from 'element-plus'
import { beforeEach, expect, it, vi } from 'vitest'
import { apiClient } from '@/api/request'
import OutsourcingQualityDialog from './OutsourcingQualityDialog.vue'

vi.mock('@/api/request', () => ({ apiClient: { get: vi.fn(), post: vi.fn() } }))
const line = { id: 'line-1', product_name: '折叠椅', part_name: '座面', unit: '件', zone_name: '半成品 A', factory_name: '车缝厂',
  received_quantity: '100.0000', initial_defective_quantity: '4.0000', initial_defect_reason: '跳线',
  accepted_quantity: null, defective_quantity: null, defect_reason: '', target_zone_name: '' }
const detail = { id: 'record-1', source_kind: 'PLAN', receipt_number: 'WR01', order_number: 'WF01', production_task_number: 'HT01', craft_name: '车缝',
  factory_names: ['车缝厂'], receipt_date: '2026-12-09', checked_by_name: '', checked_at: null, status: 'PENDING',
  etag: '"version-1"', can_confirm: true, lines: [line], disposition_zones: { AVAILABLE: [{ id: 'available', name: '半成品 A' }], DEFECTIVE: [{ id: 'bad', name: '不良区' }] } }
beforeEach(() => {
  vi.resetAllMocks()
  vi.mocked(apiClient.get).mockResolvedValue({ data: { data: detail } })
  vi.mocked(apiClient.post).mockResolvedValue({ data: { data: { ...detail, status: 'CHECKED' } } })
})
async function open(edit = true, readOnly = false) {
  const w = mount(OutsourcingQualityDialog, { props: { id: detail.id, edit, readOnly }, global: {
    plugins: [ElementPlus, createPinia()],
    stubs: { AppWindowDialog: { template: '<div><slot/><slot name="footer"/></div>' } },
  } })
  await flushPromises()
  return w
}
it('带出仓管登记的不良数和原因，不重复处分库存，确认携带详情版本', async () => {
  const w = await open()
  expect((w.get('input[aria-label="不良数量"]').element as HTMLInputElement).value).toBe('4')
  expect((w.get('input[aria-label="不良原因"]').element as HTMLInputElement).value).toBe('跳线')
  await w.get('[data-testid="confirm-quality"]').trigger('click')
  await flushPromises()
  expect(apiClient.post).toHaveBeenCalledWith('/api/v1/outsourcing-quality-receipts/record-1/confirm/',
    { lines: [{ id: 'line-1', accepted_quantity: '96', defective_quantity: '4', defect_reason: '跳线', target_zone_id: null }] },
    { headers: { 'If-Match': '"version-1"' } })
  expect(w.emitted('updated')).toHaveLength(1)
})
it('不良增加时要求真实目标不良库区，服务器库存冲突保留输入和具体错误', async () => {
  vi.mocked(apiClient.post).mockRejectedValue({ response: { status: 409, data: { error: { message: '原库区仅有 1 件，请核对领用记录。' } } } })
  const w = await open()
  await w.get('input[aria-label="不良数量"]').setValue('7')
  expect(w.get('[data-testid="confirm-quality"]').attributes('disabled')).toBeDefined()
  const select = w.getComponent({ name: 'ElSelect' })
  expect(select.findAllComponents({ name: 'ElOption' }).map(o => o.props('value'))).toEqual(['bad'])
  select.vm.$emit('update:modelValue', 'bad')
  await flushPromises()
  await w.get('[data-testid="confirm-quality"]').trigger('click')
  await flushPromises()
  expect(apiClient.post).toHaveBeenCalledWith(expect.any(String), { lines: [expect.objectContaining({ accepted_quantity: '93', target_zone_id: 'bad' })] }, expect.anything())
  expect(w.text()).toContain('原库区仅有 1 件')
  expect(w.emitted('updated')).toBeUndefined()
})
it('已检验即使从旧待检列表打开也只能看结果', async () => {
  vi.mocked(apiClient.get).mockResolvedValue({ data: { data: { ...detail, status: 'CHECKED', checked_by_name: '品质员',
    lines: [{ ...line, defective_quantity: '4.0000', accepted_quantity: '96.0000', defect_reason: '跳线' }] } } })
  const w = await open()
  expect(w.find('[data-testid="confirm-quality"]').exists()).toBe(false)
  expect(w.find('input[aria-label="不良数量"]').exists()).toBe(false)
  expect(w.text()).toContain('品质员')
})
it('复核后不良减少必须选择半成品库区，原来的不良库区不带入', async () => {
  const w = await open()
  const bad = w.get('input[aria-label="不良数量"]')
  await bad.setValue('6')
  w.getComponent({ name: 'ElSelect' }).vm.$emit('update:modelValue', 'bad')
  await bad.setValue('2')
  const select = w.getComponent({ name: 'ElSelect' })
  expect(select.props('modelValue')).toBeNull()
  expect(select.findAllComponents({ name: 'ElOption' }).map(o => o.props('value'))).toEqual(['available'])
  expect(w.get('[data-testid="confirm-quality"]').attributes('disabled')).toBeDefined()
  await bad.setValue('2.5')
  expect(w.text()).toContain('整数')
  expect(apiClient.post).not.toHaveBeenCalled()
})
it('提交期间防止双击；过期版本须重新读取当前批次', async () => {
  let fail!: (reason: object) => void
  vi.mocked(apiClient.post).mockImplementationOnce(() => new Promise((_resolve, reject) => { fail = reject }))
  const w = await open()
  const confirm = w.get('[data-testid="confirm-quality"]')
  await confirm.trigger('click')
  await confirm.trigger('click')
  expect(apiClient.post).toHaveBeenCalledTimes(1)
  fail({ response: { status: 412, data: { error: { message: '回货已经更正。' } } } })
  await flushPromises()
  expect(w.text()).toContain('回货已经更正。')
  expect(confirm.attributes('disabled')).toBeDefined()
  vi.mocked(apiClient.get).mockResolvedValue({ data: { data: { ...detail, etag: '"version-2"' } } })
  await w.findAll('button').find(button => button.text() === '重新读取')!.trigger('click')
  await flushPromises()
  await confirm.trigger('click')
  expect(apiClient.post).toHaveBeenLastCalledWith(expect.any(String), expect.anything(), { headers: { 'If-Match': '"version-2"' } })
})
it('已检回货撤回前指明移回的库区和差额，取消不写入，确认再带原版本提交', async () => {
  vi.mocked(apiClient.get).mockResolvedValue({ data: { data: { ...detail, status: 'CHECKED', can_reopen: true,
    lines: [{ ...line, accepted_quantity: '93.0000', defective_quantity: '7.0000', defect_reason: '跳线', target_zone_id: 'bad', target_zone_name: '不良区' }] } } })
  const prompt = vi.spyOn(ElMessageBox, 'confirm').mockRejectedValueOnce('cancel')
  const w = await open(false)
  const reopen = w.get('[data-testid="reopen-quality"]')
  await reopen.trigger('click')
  await flushPromises()
  expect(prompt.mock.calls[0]![0]).toEqual(expect.stringContaining('3 件'))
  expect(prompt.mock.calls[0]![0]).toEqual(expect.stringContaining('不良区 → 半成品 A'))
  expect(apiClient.post).not.toHaveBeenCalled()
  prompt.mockResolvedValueOnce('confirm' as Awaited<ReturnType<typeof ElMessageBox.confirm>>)
  await reopen.trigger('click')
  await flushPromises()
  expect(apiClient.post).toHaveBeenLastCalledWith('/api/v1/outsourcing-quality-receipts/record-1/reopen/', {}, { headers: { 'If-Match': '"version-1"' } })
  expect(w.emitted('updated')).toHaveLength(1)
  prompt.mockRestore()
})

it('从应付查看原质检保留只读，即使本人另有撤回权限', async () => {
  vi.mocked(apiClient.get).mockResolvedValue({ data: { data: { ...detail, status: 'CHECKED', can_reopen: true } } })
  const w = await open(false, true)
  expect(w.find('[data-testid="reopen-quality"]').exists()).toBe(false)
  expect(w.find('[data-testid="confirm-quality"]').exists()).toBe(false)
  expect(apiClient.post).not.toHaveBeenCalled()
})

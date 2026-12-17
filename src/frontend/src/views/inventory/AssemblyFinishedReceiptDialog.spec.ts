import { flushPromises, mount } from '@vue/test-utils'
import ElementPlus from 'element-plus'
import { AxiosError } from 'axios'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import AssemblyFinishedReceiptDialog from './AssemblyFinishedReceiptDialog.vue'

const identity = vi.hoisted(() => ({ user: { id: 7 }, initialized: true, identityReady: true, identityGeneration: 0, identityRequestGeneration: 0 }))
vi.mock('@/stores/auth', () => ({ useAuthStore: () => identity }))
const api = vi.hoisted(() => ({ preview: vi.fn(), submit: vi.fn(), options: vi.fn() }))
let sourceId: string | string[] | null | undefined
vi.mock('vue-router', () => ({ useRouter: () => ({ push: vi.fn() }) }))
vi.mock('@/api/finishedReceipts', () => ({ fetchAssemblyPreview: api.preview, submitAssemblyReceipt: api.submit }))
vi.mock('@/api/inventory', () => ({ fetchInventoryOptions: api.options }))

const planId = '86e0c84b-a809-4689-845b-806012ad342c'
const preview = {
  schedule_product_id: planId, actual_color: '', receipt_date: '2026-09-29', received_total: 0,
  task_number: 'HT-001', product_name: '测试椅', product_number: 'P-001', item_number: 'C-001', specification: '25×25',
  confirmed_received_total: 0, reporting_basis_ready: true,
  maximum_receivable: 10, remaining_receivable: 10, order_maximum: 10, reported_minimum: 10,
  order_quantity: 10, tolerance_percent: '0', unit_name: '张', etag: '"receipt-1"',
}
const wrappers: ReturnType<typeof mount>[] = []
beforeEach(() => {
  vi.resetAllMocks()
  Object.assign(identity, { user: { id: 7 }, initialized: true, identityReady: true, identityGeneration: 0, identityRequestGeneration: 0 })
  sourceId = planId
  sessionStorage.clear()
  api.preview.mockResolvedValue({ ...preview })
  api.submit.mockResolvedValue({ id: 'receipt-1', receipt_number: 'RK-TEST', replayed: false })
  api.options.mockResolvedValue({
    warehouses: [{ id: 'warehouse-1', warehouse_name: '成品仓', warehouse_type: 'FINISHED', status: 'ACTIVE' }],
    zones: [{ id: 'zone-1', warehouse: 'warehouse-1', zone_name: '库区', status: 'ACTIVE' }],
    locations: [{ id: 'location-1', zone: 'zone-1', warehouse_id: 'warehouse-1', location_number: 'A1', status: 'ACTIVE', remaining_box_slots: null }],
  })
})
afterEach(() => { wrappers.splice(0).forEach(wrapper => wrapper.unmount()); vi.restoreAllMocks() })
async function form(warehouseEntry = false) {
  const wrapper = mount(AssemblyFinishedReceiptDialog, {
    props: { scheduleProductId: sourceId, warehouseEntry },
    global: { plugins: [ElementPlus], stubs: { Teleport: true } },
  })
  wrappers.push(wrapper)
  await flushPromises()
  const vm = wrapper.vm as any
  vm.quantities[planId] = '2'
  return { wrapper, vm }
}

describe('装配提交成品入库申请', () => {
  it('弹窗一行显示任务和产品、区分已入库及待确认，并在表格填写本次数量', async () => {
    api.preview.mockResolvedValueOnce({ ...preview, confirmed_received_total: 4, received_total: 7, remaining_receivable: 3 })
    const { wrapper } = await form()
    const table = wrapper.get('table[aria-label="成品入库明细"]')
    expect(table.findAll('th').map(cell => cell.text()).slice(0, 10)).toEqual([
      '生产任务单号', '产品', '品号', '货号', '规格', '颜色', '订单数量', '已入库', '待仓库确认', '剩余可入库',
    ])
    expect(table.findAll('td').map(cell => cell.text()).slice(0, 10)).toEqual([
      'HT-001', '测试椅', 'P-001', 'C-001', '25×25', '—', '10 张', '4 张', '3 张', '3 张',
    ])
    await table.get('input[aria-label="本次入库数量"]').setValue('3')
    await wrapper.findAll('button').find(button => button.text() === '提交')!.trigger('click')
    await flushPromises()
    expect(api.submit).toHaveBeenCalledExactlyOnceWith(expect.objectContaining({ received_quantity: 3 }), preview.etag)
    expect(wrapper.emitted('submitted')).toHaveLength(1)
    expect(wrapper.emitted('closed')).toHaveLength(1)
  })

  it.each(['', '灰色'])('订单颜色为“%s”时都能只提交数量和日期', async color => {
    api.preview.mockResolvedValue({ ...preview, actual_color: color })
    const { wrapper, vm } = await form()
    expect(wrapper.find('[aria-label="成品仓"]').exists()).toBe(false)
    expect(wrapper.find('[aria-label="每箱数量"]').exists()).toBe(false)
    await vm.submit()
    expect(api.submit).toHaveBeenCalledTimes(1)
    expect(api.submit.mock.calls[0]![0]).toEqual({ request_id: expect.any(String), schedule_product_id: planId, receipt_date: preview.receipt_date, received_quantity: 2 })
  })
  it('空颜色仍校验入库数量', async () => {
    const { vm } = await form()
    vm.quantities[planId] = '0'
    await vm.submit()
    expect(api.submit).not.toHaveBeenCalled()
    expect(vm.error).toContain('入库数量必须为正整数')
  })
  it('清空日期时阻止提交', async () => {
    const { vm } = await form()
    vm.date = ''
    await vm.submit()
    expect(api.submit).not.toHaveBeenCalled()
    expect(vm.error).toContain('请选择日期')
  })
})

describe('多色成品入库', () => {
  const secondId = '254c11e6-8e10-4bc9-adb9-e30c9fa08b89'
  const other = { ...preview, schedule_product_id: secondId, actual_color: '深灰', remaining_receivable: 6 }
  beforeEach(() => {
    api.preview.mockResolvedValue({ ...preview, actual_color: '藏青', other_products: [other] })
  })
  it('仓库入口也读取整单，第一行空着时只提交有数量的第二行', async () => {
    const { wrapper, vm } = await form(true)
    expect(api.preview).toHaveBeenCalledWith(planId)
    expect(wrapper.findAll('.quantity-cell input')).toHaveLength(2)
    vm.quantities = { [secondId]: '3' }
    await vm.submit()
    expect(api.submit).toHaveBeenCalledWith(expect.objectContaining({
      schedule_product_id: planId, lines: [{ schedule_product_id: secondId, received_quantity: 3 }],
    }), preview.etag)
  })
  it('各色独立填数、回车向下，一次提交共用日期，重试复用原请求', async () => {
    const { wrapper, vm } = await form()
    const table = wrapper.get('table[aria-label="成品入库明细"]')
    expect(table.findAll(':scope > tbody > tr > td:nth-child(6)').map(cell => cell.text())).toEqual(['藏青', '深灰'])
    expect(table.findAll('input[aria-label="入库日期"]')).toHaveLength(1)
    const inputs = table.findAll('input[inputmode="numeric"]')
    const focus = vi.spyOn(inputs[1]!.element as HTMLInputElement, 'focus')
    await inputs[0]!.trigger('keydown', { key: 'Enter' })
    expect(focus).toHaveBeenCalledOnce()
    await inputs[1]!.setValue('7')
    await vm.submit()
    expect(api.submit).not.toHaveBeenCalled()
    await inputs[1]!.setValue('6')
    api.submit.mockRejectedValueOnce(new AxiosError('响应中断'))
    await vm.submit()
    const lines = [{ schedule_product_id: planId, received_quantity: 2 }, { schedule_product_id: secondId, received_quantity: 6 }]
    expect(api.submit).toHaveBeenCalledExactlyOnceWith({
      request_id: expect.any(String), schedule_product_id: planId, receipt_date: preview.receipt_date, lines,
    }, preview.etag)
    const retry = await form()
    expect(retry.vm.quantities[secondId]).toBe('6')
    await retry.vm.submit()
    expect(api.submit.mock.calls[1]).toEqual(api.submit.mock.calls[0])
    expect(sessionStorage.getItem(`assembly-receipt:${planId}:user:7`)).toBeNull()
  })
  it('未报工的第一行和空行不提交，不影响第二行', async () => {
    api.preview.mockResolvedValue({ ...preview, remaining_receivable: 0, reported_minimum: 0, other_products: [other] })
    const { wrapper, vm } = await form()
    vm.quantities[planId] = ''
    await vm.submit()
    expect(api.submit).not.toHaveBeenCalled()
    const inputs = wrapper.findAll('input[inputmode="numeric"]')
    expect(inputs[0]!.attributes('disabled')).toBeDefined()
    await inputs[1]!.setValue('4')
    await vm.submit()
    expect(api.submit.mock.calls[0]![0].lines).toEqual([{ schedule_product_id: secondId, received_quantity: 4 }])
  })
  it('通过另一款链接打开仍找回旧版单色待核对请求', async () => {
    const payload = { schedule_product_id: secondId, received_quantity: 4, receipt_date: preview.receipt_date, request_id: 'pending-receipt' }
    const key = `assembly-receipt:${secondId}:user:7`
    sessionStorage.setItem(key, JSON.stringify({ payload, etag: '"original"' }))
    const { vm } = await form()
    await vm.submit()
    expect(api.submit).toHaveBeenCalledExactlyOnceWith(payload, '"original"')
    expect(sessionStorage.getItem(key)).toBeNull()
  })
})

describe('成品入库来源参数', () => {
  it.each([
    undefined, null, '', 'plan-1', ` ${planId}`, [planId], [planId, planId],
  ].map(source => [source]))('无效或重复来源 %j 不请求预览和库位，也不能提交', async source => {
    sourceId = source
    const { wrapper, vm } = await form()
    expect(wrapper.text()).toContain('请从装配作业计划的产品行进入成品入库')
    expect(wrapper.findAll('button').find(button => button.text() === '提交')!.attributes('disabled')).toBeDefined()
    await vm.load()
    await vm.submit()
    expect(api.preview).not.toHaveBeenCalled()
    expect(api.options).not.toHaveBeenCalled()
    expect(api.submit).not.toHaveBeenCalled()
  })
  it('合法单值来源只请求额度预览', async () => {
    await form()
    expect(api.preview).toHaveBeenCalledExactlyOnceWith(planId)
    expect(api.options).not.toHaveBeenCalled()
    expect(api.submit).not.toHaveBeenCalled()
  })
  it.each([400, 409])('合法来源被后端以 %s 拦截时保留提示且不能新提交', async status => {
    const message = '只有生产中的订单产品可以办理成品入库。'
    api.preview.mockRejectedValue(Object.assign(new AxiosError(message), { response: { status, data: { error: { message } } } }))
    const { wrapper, vm } = await form()
    expect(wrapper.text()).toContain(message)
    expect(wrapper.findAll('button').find(button => button.text() === '提交')!.attributes('disabled')).toBeDefined()
    await vm.submit()
    expect(api.submit).not.toHaveBeenCalled()
  })
  it('合法来源已有待核对请求时，预览失败仍可用原编号核对', async () => {
    const payload = { request_id: 'pending-receipt', schedule_product_id: planId, location_id: 'location-1', receipt_date: '2026-09-29', received_quantity: 2, quantity_per_box: null, actual_color: '', remark: '' }
    sessionStorage.setItem(`assembly-receipt:${planId}:user:7`, JSON.stringify({ etag: '"receipt-1"', payload }))
    api.preview.mockRejectedValue(new AxiosError('网络不可用'))
    const { wrapper, vm } = await form()
    expect(wrapper.findAll('button').find(button => button.text() === '核对本次提交')!.attributes('disabled')).toBeUndefined()
    await vm.submit()
    expect(api.submit).toHaveBeenCalledExactlyOnceWith(payload, '"receipt-1"')
  })
})

describe('成品入库提交恢复', () => {
  it('数据库迁移未完成时显示原因并保留数量，不进入待核对', async () => {
    const { wrapper, vm } = await form()
    const message = '请先完成成品入库数据库迁移，再提交不指定库位的入库申请。'
    api.submit.mockRejectedValueOnce(Object.assign(new AxiosError(message), {
      response: { status: 409, data: { error: { code: 'DATABASE_MIGRATION_REQUIRED', message } } },
    }))
    await vm.submit()
    expect(wrapper.text()).toContain(message)
    expect(vm.quantities[planId]).toBe('2')
    expect(vm.pending).toBeNull()
    expect(sessionStorage.getItem(`assembly-receipt:${planId}:user:7`)).toBeNull()
  })
  it.each(['', '{broken', '{"payload":{"request_id":"historical-uuid","quantity":2},"etag":"old"}'])('无主历史pending逐字保留、无恢复请求且禁止新UUID提交 %j', async raw => {
    const key = `assembly-receipt:${planId}`
    sessionStorage.setItem(key, raw)
    const { vm, wrapper } = await form()
    await vm.submit()
    expect(wrapper.text()).toContain('管理员人工核对')
    expect(api.preview).not.toHaveBeenCalled(); expect(api.submit).not.toHaveBeenCalled()
    expect(sessionStorage.getItem(key)).toBe(raw)
    expect(sessionStorage.getItem(`${key}:user:7`)).toBeNull()
  })
  it('存储写入失败必须在POST之前停止，不回退临时UUID请求', async () => {
    const { vm } = await form()
    vi.spyOn(Storage.prototype, 'setItem').mockImplementationOnce(() => { throw new Error('storage denied') })
    await vm.submit(); expect(api.submit).not.toHaveBeenCalled()
    expect(sessionStorage.getItem(`assembly-receipt:${planId}:user:7`)).toBeNull()
  })
  it('成功后存储删除异常保留原pending并锁定，不能再发第二个请求', async () => {
    const { vm } = await form()
    vi.spyOn(Storage.prototype, 'removeItem').mockImplementationOnce(() => { throw new Error('storage denied') })
    await vm.submit()
    const raw = sessionStorage.getItem(`assembly-receipt:${planId}:user:7`)
    expect(raw).not.toBeNull(); await vm.submit()
    expect(api.submit).toHaveBeenCalledTimes(1)
    expect(sessionStorage.getItem(`assembly-receipt:${planId}:user:7`)).toBe(raw)
  })
  it('A提交晚回包不能清除A原pending或触发B刷新', async () => {
    const { vm } = await form()
    let finish!: (value: unknown) => void
    api.submit.mockReturnValueOnce(new Promise(resolve => { finish = resolve }))
    const operation = vm.submit(); await flushPromises()
    const key = `assembly-receipt:${planId}:user:7`, raw = sessionStorage.getItem(key)
    identity.user = { id: 8 }; identity.identityGeneration++; identity.identityRequestGeneration++
    finish({ receipt_number: 'late-A' }); await operation
    expect(sessionStorage.getItem(key)).toBe(raw)
    expect(api.preview).toHaveBeenCalledTimes(1)
    expect(sessionStorage.getItem(`assembly-receipt:${planId}:user:8`)).toBeNull()
  })
  it('成功回包只消耗捕获原文，后写入的pending保持锁定', async () => {
    const { vm } = await form()
    let finish!: (value: unknown) => void
    api.submit.mockReturnValueOnce(new Promise(resolve => { finish = resolve }))
    const operation = vm.submit(); await flushPromises()
    const key = `assembly-receipt:${planId}:user:7`
    sessionStorage.setItem(key, 'newer-pending')
    finish({ receipt_number: 'confirmed' }); await operation
    expect(sessionStorage.getItem(key)).toBe('newer-pending')
    await vm.submit(); expect(api.submit).toHaveBeenCalledTimes(1)
  })
  it('原请求已删除时展示服务端原因并解锁，主动再提交才使用新编号', async () => {
    const { wrapper, vm } = await form()
    api.submit.mockRejectedValueOnce(new AxiosError('响应丢失', 'ECONNABORTED'))
    await vm.submit()
    const original = api.submit.mock.calls[0]!
    const message = '本次待入库记录已删除，不能重复提交；如需重新入库，请重新填写。'
    api.submit.mockRejectedValueOnce(Object.assign(new AxiosError(message), {
      response: { status: 409, data: { error: { code: 'RECEIPT_REQUEST_DELETED', message } } },
    }))
    await flushPromises()
    await wrapper.findAll('button').find(button => button.text() === '核对本次提交')!.trigger('click')
    await flushPromises()

    expect(api.submit.mock.calls[1]).toEqual(original)
    expect(api.submit).toHaveBeenCalledTimes(2)
    expect(vm.pending).toBeNull()
    expect(sessionStorage.getItem(`assembly-receipt:${planId}:user:7`)).toBeNull()
    expect(wrapper.text()).toContain(message)
    expect(wrapper.getComponent({ name: 'ElForm' }).props('disabled')).toBe(false)
    expect(wrapper.text()).not.toContain('核对本次提交')

    vm.quantities[planId] = '3'
    await wrapper.findAll('button').find(button => button.text() === '提交')!.trigger('click')
    await flushPromises()
    expect(api.submit).toHaveBeenCalledTimes(3)
    expect(api.submit.mock.calls[2]![0].request_id).not.toBe(original[0].request_id)
    expect(api.submit.mock.calls[2]![0].received_quantity).toBe(3)
  })

  it.each(['RECEIPT_REQUEST_CONFLICT', undefined])('其他未确认409（%s）仍保留原请求和锁定状态', async code => {
    const { wrapper, vm } = await form()
    api.submit.mockRejectedValueOnce(Object.assign(new AxiosError('请求冲突'), {
      response: { status: 409, data: { error: { code, message: '请求冲突' } } },
    }))
    await vm.submit(); await flushPromises()

    expect(vm.pending?.payload).toEqual(api.submit.mock.calls[0]![0])
    expect(sessionStorage.getItem(`assembly-receipt:${planId}:user:7`)).not.toBeNull()
    expect(wrapper.getComponent({ name: 'ElForm' }).props('disabled')).toBe(true)
    expect(wrapper.text()).toContain('核对本次提交')
    expect(api.submit).toHaveBeenCalledTimes(1)
  })

  it.each([409, 412])('原有确定失败（状态%s）仍展示原因并清除待核对请求', async status => {
    const { wrapper, vm } = await form()
    api.submit.mockRejectedValueOnce(Object.assign(new AxiosError('额度已变化'), {
      response: { status, data: { error: { code: 'CONFLICT', message: '额度已变化' } } },
    }))
    await vm.submit(); await flushPromises()

    expect(vm.pending).toBeNull()
    expect(sessionStorage.getItem(`assembly-receipt:${planId}:user:7`)).toBeNull()
    expect(wrapper.text()).toContain('额度已变化')
    expect(wrapper.getComponent({ name: 'ElForm' }).props('disabled')).toBe(false)
    expect(api.submit).toHaveBeenCalledTimes(1)
  })
})

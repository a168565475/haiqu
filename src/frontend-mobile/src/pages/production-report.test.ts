import { flushPromises, mount } from '@vue/test-utils'
import { createMemoryHistory, createRouter } from 'vue-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import Page from './production-report.vue'

const mocks = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn(), permission: vi.fn() }))
vi.mock('@/utils/request', () => ({ apiClient: { get: mocks.get, post: mocks.post } }))
vi.mock('@/stores/auth', () => ({ useAuthStore: () => ({ hasPermission: mocks.permission }) }))
const path = '/api/v1/workshop-reporting/pending-work-reports/'
const pending = { id: 'row-1', etag: '"v1"', employee_name: '测试员工', work_date: '2026-11-29', task_number: 'HT26202', product_name: '折叠椅',
  operation_name: '安装椅背', unit: '次', quantity: 0, workshop_name: '装配车间', production_line: 2, status: 'PENDING', can_confirm: true }
let rows = [pending]
async function open() {
  const router = createRouter({ history: createMemoryHistory(), routes: [{ path: '/production-report', component: Page }] })
  await router.push('/production-report?view=today')
  await router.isReady()
  const view = mount(Page, { global: { plugins: [router], stubs: { WorkPage: { template: '<div><slot /></div>' } } } })
  await flushPromises()
  return view
}
beforeEach(() => {
  vi.resetAllMocks()
  rows = [pending]
  mocks.permission.mockReturnValue(true)
  mocks.get.mockImplementation(async (url, options) => {
    const data = options?.params?.status === 'CONFIRMED' ? [{ ...pending, status: 'CONFIRMED', can_confirm: false }] : rows
    return { data: url === path + 'count/' ? { data: { count: rows.length } } : { data, meta: { total: data.length, page: 1, page_size: 20 } } }
  })
  mocks.post.mockImplementation(async () => { rows = []; return { data: { data: { ...pending, status: 'CONFIRMED' } } } })
})
afterEach(() => { vi.useRealTimers(); vi.restoreAllMocks() })
describe('主管今日报工记录', () => {
  it('其他设备核实后，前台每分钟和回到前台会更新角标与列表；后台及离开页面停止读取', async () => {
    vi.useFakeTimers({ toFake: ['setInterval', 'clearInterval'] })
    const visible = vi.spyOn(document, 'visibilityState', 'get').mockReturnValue('visible')
    const view = await open()
    try {
      rows = []
      await vi.advanceTimersByTimeAsync(60_000); await flushPromises()
      expect(view.find('.pending-count').exists()).toBe(false)
      expect(view.find('.pending-row').exists()).toBe(false)
      rows = [pending, { ...pending, id: 'row-2' }]
      mocks.get.mockClear()
      visible.mockReturnValue('hidden')
      document.dispatchEvent(new Event('visibilitychange'))
      await vi.advanceTimersByTimeAsync(60_000); await flushPromises()
      expect(mocks.get).not.toHaveBeenCalled()
      visible.mockReturnValue('visible')
      document.dispatchEvent(new Event('visibilitychange')); await flushPromises()
      expect(view.findAll('.pending-row')).toHaveLength(2)
      expect(view.get('.pending-count').text()).toBe('2')
    } finally { view.unmount() }
    mocks.get.mockClear()
    document.dispatchEvent(new Event('visibilitychange'))
    await vi.advanceTimersByTimeAsync(60_000); await flushPromises()
    expect(mocks.get).not.toHaveBeenCalled()
  })
  it('正在提交或等待完工确认时后台刷新保留该行，取消后再读取其他端的提交', async () => {
    vi.spyOn(document, 'visibilityState', 'get').mockReturnValue('visible')
    let reject!: (reason: unknown) => void
    mocks.post.mockImplementationOnce(() => new Promise((_, fail) => { reject = fail }))
    const view = await open()
    const readCount = () => mocks.get.mock.calls.filter(([url]) => url === path).length
    try {
      await view.get('.pending-row button').trigger('click')
      rows = []
      document.dispatchEvent(new Event('visibilitychange')); await flushPromises()
      expect(readCount()).toBe(1)
      reject({ response: { data: { error: { field_errors: { confirm_plan_completion: ['确认完成'] } } } } })
      await flushPromises()
      document.dispatchEvent(new Event('visibilitychange')); await flushPromises()
      expect(readCount()).toBe(1)
      expect(view.get('.pending-row').text()).toContain('完成计划并提交')
      expect(mocks.post).toHaveBeenCalledTimes(1)
      await view.get('.pending-row button').trigger('click')
      document.dispatchEvent(new Event('visibilitychange')); await flushPromises()
      expect(readCount()).toBe(2)
      expect(view.find('.pending-row').exists()).toBe(false)
    } finally { view.unmount() }
  })
  it('按行核实 0 数量，提交带行版本，成功重读列表和今日角标', async () => {
    const view = await open()
    expect(view.get('.pending-count').text()).toBe('1')
    expect(view.get('.pending-row').text()).toContain('0 次')
    await view.get('.pending-row button').trigger('click')
    await flushPromises()
    expect(mocks.post).toHaveBeenCalledExactlyOnceWith(path + 'row-1/confirm/', {}, { headers: { 'If-Match': '"v1"' } })
    expect(view.text()).toContain('当天没有待提交的报工')
    expect(view.find('.pending-count').exists()).toBe(false)
    expect(mocks.get.mock.calls.filter(([url]) => url === path + 'count/')).toHaveLength(2)
    await view.findAll('.status-filter button')[1]!.trigger('click'); await flushPromises()
    expect(view.get('.pending-row').text()).toContain('0 次')
    expect(view.find('.pending-row button').exists()).toBe(false)
    view.unmount()
  })
  it('即将完成计划需二次明确提交，取消不重发；筛选昨日不改变今日角标来源', async () => {
    const completion = { response: { data: { error: { field_errors: { confirm_plan_completion: ['本笔将完成计划'] } } } } }
    mocks.post.mockRejectedValueOnce(completion).mockRejectedValueOnce(completion)
    const view = await open()
    await view.get('input[type=date]').setValue('2026-11-28')
    await flushPromises()
    expect(mocks.get).toHaveBeenCalledWith(path, { params: { date: '2026-11-28', page: 1, page_size: 20, status: 'PENDING' } })
    expect(mocks.get.mock.calls.filter(([url]) => url === path + 'count/').every(call => call.length === 1)).toBe(true)
    await view.get('.pending-row button').trigger('click'); await flushPromises()
    await view.get('.pending-row button').trigger('click')
    expect(mocks.post).toHaveBeenCalledTimes(1)
    await view.get('.pending-row button').trigger('click'); await flushPromises()
    await view.findAll('.pending-row button')[1]!.trigger('click'); await flushPromises()
    expect(mocks.post).toHaveBeenLastCalledWith(path + 'row-1/confirm/', { confirm_plan_completion: true }, { headers: { 'If-Match': '"v1"' } })
    view.unmount()
  })
  it('仅查看权限和逐笔不可核实都没有提交入口；无查看权限不会请求列表或数量', async () => {
    mocks.permission.mockImplementation(key => key === 'workshop_reporting.view_workreport')
    const readonly = await open()
    expect(readonly.find('.pending-row button').exists()).toBe(false)
    readonly.unmount()
    mocks.permission.mockReturnValue(true)
    rows = [{ ...pending, can_confirm: false }]
    const denied = await open()
    expect(denied.find('.pending-row button').exists()).toBe(false)
    denied.unmount()
    mocks.get.mockClear()
    mocks.permission.mockReturnValue(false)
    const invisible = await open()
    expect(invisible.text()).toContain('没有查看报工记录的权限')
    expect(mocks.get).not.toHaveBeenCalled()
    invisible.unmount()
  })
})

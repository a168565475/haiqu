import { flushPromises, mount } from '@vue/test-utils'
import { createMemoryHistory, createRouter } from 'vue-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import Page from './production-report.vue'
import { shanghaiToday } from '@/utils/reporting'

const mocks = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn(), permission: vi.fn() }))
vi.mock('@/utils/request', () => ({ apiClient: { get: mocks.get, post: mocks.post } }))
vi.mock('@/stores/auth', () => ({ useAuthStore: () => ({ hasPermission: mocks.permission }) }))
const path = '/api/v1/workshop-reporting/pending-work-reports/'
const groupsPath = path + 'groups/'
const line = { id: 'row-1', etag: '"v1"', employee_name: '测试员工', task_number: 'HT26202', product_name: '折叠椅',
  product_base_name: '折叠椅', product_specification: '58 × 62 × 96 cm', product_color: '松柏绿',
  operation_name: '安装椅背', display_name: '安装椅背', unit: '次', quantity: 0, workshop_name: '装配车间', production_line: 2, status: 'PENDING', can_confirm: true, report_number: null as string | null }
const pending = { task_id: 'task-1', etag: '"group1"', work_date: shanghaiToday(), task_number: line.task_number, status: 'PENDING', can_confirm: true,
  reports: [], employee_count: 2, row_count: 2,
  rows: [line, { ...line, id: 'row-2', employee_name: '测试员工乙', operation_name: '装配椅腿', quantity: 12 }] }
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
    const data = (options?.params?.status === 'CONFIRMED'
      ? [{ ...pending, status: 'CONFIRMED', can_confirm: false, reports: [{ id: 'report-1', report_number: 'WR-001' }],
        rows: pending.rows.map(row => ({ ...row, report_number: row.quantity > 0 ? 'WR-001' : null })) }]
      : rows).map(group => ({ ...group, work_date: options?.params?.date }))
    return { data: url === path + 'count/' ? { data: { count: rows.reduce((n, group) => n + group.row_count, 0) } } : { data, meta: { total: data.length, page: 1, page_size: 20 } } }
  })
  mocks.post.mockImplementation(async (_, body) => { rows = []; return { data: { data: { ...pending, work_date: body.date, status: 'CONFIRMED' } } } })
})
afterEach(() => { vi.useRealTimers(); vi.restoreAllMocks() })
describe('主管今日报工记录', () => {
  it('同一任务的员工按产品和车间分区，逐行对齐显示工序、产线及数量', async () => {
    const other = { ...line, id: 'row-3', workshop_name: '金工车间', operation_name: '切管', display_name: '椅背支撑管', quantity: 9, production_line: 1 }
    const variant = { ...line, id: 'row-4', product_name: '折叠椅 · 58 × 62 × 96 cm · 松柏绿（第4行）' }
    rows = [{ ...pending, row_count: 4, rows: [line, other, pending.rows[1]!, variant] }]
    const view = await open()
    const sections = view.findAll('.product-section')
    expect(sections).toHaveLength(3)
    expect(sections.map(section => section.get('h4').text())).toEqual(['折叠椅', '折叠椅', '折叠椅（第4行）'])
    const first = sections[0]!
    expect(first.findAll('dd').map(cell => cell.text())).toEqual(['装配车间', '58 × 62 × 96 cm', '松柏绿'])
    expect(first.findAll('th').map(cell => cell.text())).toEqual(['员工', '工序', '数量'])
    const details = first.findAll('tbody tr')
    expect(details).toHaveLength(2)
    expect(details[0]!.findAll('td').map(cell => cell.text())).toEqual(['测试员工', '安装椅背 产线 · 2 线', '0 次'])
    expect(details[1]!.get('.quantity').text()).toBe('12 次')
    expect(sections[1]!.text()).toContain('部位 · 椅背支撑管')
    expect(sections[1]!.find('dd').text()).toBe('金工车间')
    expect(view.findAll('.pending-row button')).toHaveLength(1)
    view.unmount()
  })
  it('已提交编号随各产品车间显示，同一编号仅列一次，零数量行标记未出单', async () => {
    const view = await open()
    const confirmedRows = [line, { ...line, id: 'a', quantity: 7, report_number: 'WR-001' },
      { ...line, id: 'b', quantity: 8, report_number: 'WR-001' },
      { ...line, id: 'c', workshop_name: '金工车间', quantity: 3, report_number: 'WR-002' }]
    mocks.get.mockImplementation(async (url, options) => ({ data: url === path + 'count/' ? { data: { count: 0 } } : {
      data: [{ ...pending, status: 'CONFIRMED', can_confirm: false, work_date: options.params.date, rows: confirmedRows,
        row_count: confirmedRows.length, reports: [{id: '1', report_number: 'WR-001'}, {id: '2', report_number: 'WR-002'}] }],
      meta: { total: 1, page: 1, page_size: 20 },
    } }))
    await view.findAll('.status-filter button')[1]!.trigger('click'); await flushPromises()
    const sections = view.findAll('.product-section')
    expect(sections.map(section => section.findAll('.report-numbers li').map(item => item.text()))).toEqual([['WR-001'], ['WR-002']])
    expect(sections[0]!.find('tbody tr').text()).toContain('未出单')
    expect(sections[1]!.text()).not.toContain('未出单')
    view.unmount()
  })
  it('其他设备核实后，前台每分钟和回到前台会更新角标与列表；后台及离开页面停止读取', async () => {
    vi.useFakeTimers({ toFake: ['setInterval', 'clearInterval'] })
    const visible = vi.spyOn(document, 'visibilityState', 'get').mockReturnValue('visible')
    const view = await open()
    try {
      rows = []
      await vi.advanceTimersByTimeAsync(60_000); await flushPromises()
      expect(view.find('.pending-count').exists()).toBe(false)
      expect(view.find('.pending-row').exists()).toBe(false)
      rows = [pending, { ...pending, task_id: 'task-2', task_number: 'HT26203' }]
      mocks.get.mockClear()
      visible.mockReturnValue('hidden')
      document.dispatchEvent(new Event('visibilitychange'))
      await vi.advanceTimersByTimeAsync(60_000); await flushPromises()
      expect(mocks.get).not.toHaveBeenCalled()
      visible.mockReturnValue('visible')
      document.dispatchEvent(new Event('visibilitychange')); await flushPromises()
      expect(view.findAll('.pending-row')).toHaveLength(2)
      expect(view.findAll('.pending-row h3').map(el => el.text())).toEqual(['HT26202', 'HT26203'])
      expect(view.get('.pending-count').text()).toBe('4')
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
    const readCount = () => mocks.get.mock.calls.filter(([url]) => url === groupsPath).length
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
  it('同任务的两名员工两道工序只提交一笔，含 0 数量，成功刷新并可查两条明细', async () => {
    const view = await open()
    expect(view.get('.pending-count').text()).toBe('2')
    expect(view.get('.pending-reports h2').text()).toContain('1 个任务单')
    expect(view.get('.pending-row').text()).toContain('0 次')
    expect(view.get('.pending-row').text()).toContain('装配椅腿')
    expect(view.get('.pending-row').text()).toContain('测试员工乙')
    expect(view.get('.pending-row').text()).toContain('12 次')
    expect(view.findAll('.pending-row button')).toHaveLength(1)
    await view.get('.pending-row button').trigger('click')
    await flushPromises()
    expect(mocks.post).toHaveBeenCalledExactlyOnceWith(groupsPath + 'task-1/confirm/', {date: pending.work_date, row_ids: ['row-1', 'row-2']}, { headers: { 'If-Match': '"group1"' } })
    expect(view.text()).toContain('当天没有待提交的报工')
    expect(view.find('.pending-count').exists()).toBe(false)
    expect(mocks.get.mock.calls.filter(([url]) => url === path + 'count/')).toHaveLength(2)
    await view.findAll('.status-filter button')[1]!.trigger('click'); await flushPromises()
    expect(view.get('.pending-row').text()).toContain('0 次')
    expect(view.get('.pending-row').text()).toContain('WR-001')
    expect(view.find('.pending-row button').exists()).toBe(false)
    view.unmount()
  })
  it('即将完成计划需二次明确提交，取消不重发；筛选昨日不改变今日角标来源', async () => {
    const completion = { response: { data: { error: { field_errors: { confirm_plan_completion: ['本笔将完成计划'] } } } } }
    mocks.post.mockRejectedValueOnce(completion).mockRejectedValueOnce(completion)
    const view = await open()
    await view.get('input[type=date]').setValue('2026-11-28')
    await flushPromises()
    expect(mocks.get).toHaveBeenCalledWith(groupsPath, { params: { date: '2026-11-28', page: 1, page_size: 20, status: 'PENDING' } })
    expect(mocks.get.mock.calls.filter(([url]) => url === path + 'count/').every(call => call.length === 1)).toBe(true)
    await view.get('.pending-row button').trigger('click'); await flushPromises()
    await view.get('.pending-row button').trigger('click')
    expect(mocks.post).toHaveBeenCalledTimes(1)
    await view.get('.pending-row button').trigger('click'); await flushPromises()
    await view.findAll('.pending-row button')[1]!.trigger('click'); await flushPromises()
    expect(mocks.post).toHaveBeenLastCalledWith(groupsPath + 'task-1/confirm/', { date: '2026-11-28', row_ids: ['row-1', 'row-2'], confirm_plan_completion: true }, { headers: { 'If-Match': '"group1"' } })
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
  it('组版本过期不逐条补交，刷新后只能按新名单和版本提交', async () => {
    const conflict = { isAxiosError: true, response: { status: 412, data: { error: { message: '任务单填报已变化，请刷新。' } } } }
    mocks.post.mockRejectedValueOnce(conflict)
    const view = await open()
    await view.get('.pending-row button').trigger('click'); await flushPromises()
    expect(view.get('[role=alert]').text()).toContain('请刷新')
    expect(view.find('.pending-row button').exists()).toBe(false)
    expect(mocks.post).toHaveBeenCalledTimes(1)
    rows = [{ ...pending, etag: '"group2"', row_count: 1, employee_count: 1, rows: [line] }]
    await view.get('.pending-toolbar button').trigger('click'); await flushPromises()
    await view.get('.pending-row button').trigger('click'); await flushPromises()
    expect(mocks.post).toHaveBeenLastCalledWith(groupsPath + 'task-1/confirm/', { date: pending.work_date, row_ids: ['row-1'] }, { headers: { 'If-Match': '"group2"' } })
    view.unmount()
  })
})

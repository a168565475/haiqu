import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { flushPromises, mount } from '@vue/test-utils'
import ElementPlus, { ElDropdownItem } from 'element-plus'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import WorkshopPlanListView from './WorkshopPlanListView.vue'
import AssemblyFinishedReceiptDialog from '@/views/inventory/AssemblyFinishedReceiptDialog.vue'

const api = vi.hoisted(() => ({ items: vi.fn(), categories: vi.fn(), wages: vi.fn(), training: vi.fn(), push: vi.fn(), replace: vi.fn() }))
const state = vi.hoisted(() => ({
  route: { name: 'workshop-metalworking-plan', query: {} },
  superuser: false,
  permissions: new Set<string>(),
}))
vi.mock('@/api/productionScheduling', () => ({ fetchScheduleItems: api.items, fetchSchedulePlanCategories: api.categories }))
vi.mock('@/api/workshopReporting', () => ({ fetchPlanWageStatuses: api.wages }))
vi.mock('@/api/workshopTraining', () => ({ workshopTrainingAvailable: api.training }))
vi.mock('vue-router', () => ({ useRoute: () => state.route, useRouter: () => ({ push: api.push, replace: api.replace }) }))
vi.mock('@/stores/auth', () => ({ useAuthStore: () => ({ user: { id: 7, is_superuser: state.superuser }, initialized: true, identityReady: true, identityGeneration: 0, identityRequestGeneration: 0, hasPermission: (code: string) => state.permissions.has(code) }) }))

const wrappers: ReturnType<typeof mount>[] = []
beforeEach(() => {
  vi.clearAllMocks()
  sessionStorage.clear()
  state.route.name = 'workshop-metalworking-plan'
  state.superuser = false
  api.training.mockResolvedValue(false)
  state.permissions = new Set(['inventory.add_finishedgoodsreceipt', 'inventory.add_internalsemifinishedreceipt', 'inventory.view_internalsemifinishedreceipt'])
  api.wages.mockResolvedValue([])
  api.categories.mockResolvedValue(['METAL', 'CUTTING', 'SEWING', 'ASSEMBLY'])
})
afterEach(() => {
  wrappers.splice(0).forEach(wrapper => wrapper.unmount())
  sessionStorage.clear()
  vi.restoreAllMocks()
})

async function createPlan(status: string | undefined, colors = ['红色']) {
  api.items.mockResolvedValue({ data: colors.map((color, index) => ({
    id: `plan-${index + 1}`, schedule_id: 'schedule-1', production_task_id: 'task-1', task_number: 'HT-001',
    product: { color_name: color }, craft_names: [], planned_quantity: 100, unit_name: '套',
    production_task_status: status, job_status: 'IN_PROGRESS', job_status_display: '进行中',
  })), meta: { total: 1 } })
  const wrapper = mount(WorkshopPlanListView, { global: {
    plugins: [ElementPlus], stubs: { WageSchemeDetailDialog: true, AssemblyFinishedReceiptDialog: true },
  } })
  wrappers.push(wrapper)
  await flushPromises()
  await wrapper.get('.plan-row-actions .action-select-button').trigger('click')
  await flushPromises()
  return wrapper
}

describe('内部计划入库入口的订单状态', () => {
  it('点击裁剪计划发起导航，原金工标签保留自己的高亮和搜索条件', async () => {
    const wrapper = await createPlan('IN_PRODUCTION')
    await wrapper.get('.schedule-search input').setValue('HT26210')
    await wrapper.get('#tab-workshop-cutting-plan').trigger('click')
    await flushPromises()
    expect(api.push).toHaveBeenCalledExactlyOnceWith({ name: 'workshop-cutting-plan', query: { search: 'HT26210' } })
    expect(wrapper.get('.internal-plan-tabs .is-active').text()).toBe('金工计划')
    expect((wrapper.get('.schedule-search input').element as HTMLInputElement).value).toBe('HT26210')
  })
  it.each([false, true])('多色装配直接打开入库明细，优先核对其他颜色的旧请求 %s', async pending => {
    state.route.name = 'workshop-assembly-plan'
    if (pending) sessionStorage.setItem('assembly-receipt:plan-2:user:7', 'saved')
    const wrapper = await createPlan('IN_PRODUCTION', ['红色', '蓝色'])
    const entry = wrapper.findAllComponents(ElDropdownItem).find(item => item.text() === '成品入库')!
    await entry.get('[role="menuitem"]').trigger('click')
    expect(wrapper.getComponent(AssemblyFinishedReceiptDialog).props('scheduleProductId')).toBe(pending ? 'plan-2' : 'plan-1')
    expect(wrapper.findAllComponents(ElDropdownItem).some(item => item.text().includes('蓝色'))).toBe(false)
  })
  it('多色金工半成品直接按生产任务入库，不选颜色也不带第一款', async () => {
    const wrapper = await createPlan('IN_PRODUCTION', ['红色', '蓝色'])
    const entry = wrapper.findAllComponents(ElDropdownItem).find(item => item.text() === '半成品入库')!
    await entry.get('[role="menuitem"]').trigger('click')
    expect(api.push).toHaveBeenCalledExactlyOnceWith({
      name: 'internal-semi-receipt', query: { production_task_id: 'task-1', plan_category: 'METAL' },
    })
  })
  it.each([['cutting', '裁片入库'], ['sewing', '车缝入库']])('多色 %s 从菜单直接进填写页，不带首款', async (workshop, title) => {
    state.route.name = `workshop-${workshop}-plan`
    const wrapper = await createPlan('IN_PRODUCTION', ['红色', '蓝色'])
    const entry = wrapper.findAllComponents(ElDropdownItem).find(item => item.text() === title)!
    await entry.get('[role="menuitem"]').trigger('click')
    expect(wrapper.findAllComponents(ElDropdownItem).some(item => item.text().includes('蓝色'))).toBe(false)
    expect(api.push).toHaveBeenCalledExactlyOnceWith({
      name: 'internal-semi-receipt', query: { schedule_id: 'schedule-1', plan_category: workshop.toUpperCase() },
    })
  })
  it.each([
    ['task:task-1', { production_task_id: 'task-1' }],
    ['plan-2', { schedule_product_id: 'plan-2' }],
  ])('多色金工暂停后按原请求来源 %s 核对待提交结果', async (key, source) => {
    sessionStorage.setItem(`internal-receipt-pending:${key}:METAL:user:7`, 'saved')
    const wrapper = await createPlan('PAUSED', ['红色', '蓝色'])
    const entry = wrapper.findAllComponents(ElDropdownItem).find(item => item.text() === '半成品入库')!
    await entry.get('[role="menuitem"]').trigger('click')
    expect(api.push).toHaveBeenCalledExactlyOnceWith({
      name: 'internal-semi-receipt', query: { ...source, plan_category: 'METAL' },
    })
  })
  it('其他人的整单金工请求不能解锁暂停任务', async () => {
    sessionStorage.setItem('internal-receipt-pending:task:task-1:METAL:user:8', 'other-owner')
    const wrapper = await createPlan('PAUSED', ['红色', '蓝色'])
    const entry = wrapper.findAllComponents(ElDropdownItem).find(item => item.text() === '半成品入库')!
    expect(entry.props('disabled')).toBe(true)
  })
  it.each(['METAL', 'SEWING', 'ASSEMBLY'])('%s 生产中单色任务直接进入对应入库页', async category => {
    state.route.name = ({ METAL: 'workshop-metalworking-plan', SEWING: 'workshop-sewing-plan', ASSEMBLY: 'workshop-assembly-plan' } as Record<string, string>)[category]!
    const wrapper = await createPlan('IN_PRODUCTION')
    const entry = wrapper.findAllComponents(ElDropdownItem).find(item => item.text() === (category === 'ASSEMBLY' ? '成品入库' : category === 'SEWING' ? '车缝入库' : '半成品入库'))!
    expect(entry.props('disabled')).toBe(false)
    await entry.get('[role="menuitem"]').trigger('click')
    if (category === 'ASSEMBLY') {
      const dialog = wrapper.getComponent(AssemblyFinishedReceiptDialog)
      expect(dialog.props('scheduleProductId')).toBe('plan-1')
      expect(api.push).not.toHaveBeenCalled()
      dialog.vm.$emit('closed')
      await flushPromises()
      expect(wrapper.findComponent(AssemblyFinishedReceiptDialog).exists()).toBe(false)
    } else {
      expect(api.push).toHaveBeenCalledWith({
        name: 'internal-semi-receipt', query: category === 'METAL'
          ? { schedule_product_id: 'plan-1', plan_category: category }
          : { schedule_id: 'schedule-1', plan_category: category },
      })
    }
  })

  it.each(['READY', 'COMPLETED', 'PAUSED', 'CANCELLED', undefined])('任务状态 %s 即使作业显示进行中也不能新入库', async status => {
    const wrapper = await createPlan(status)
    const entry = wrapper.findAllComponents(ElDropdownItem).find(item => item.text() === '半成品入库')!
    expect(entry.props('disabled')).toBe(true)
    expect(entry.get('[role="menuitem"]').attributes('title')).toBe('仅生产中的订单可入库')
    await entry.get('[role="menuitem"]').trigger('click')
    expect(api.push).not.toHaveBeenCalled()
  })

  it('已完成装配计划禁用成品入库', async () => {
    state.route.name = 'workshop-assembly-plan'
    const wrapper = await createPlan('COMPLETED')
    const entry = wrapper.findAllComponents(ElDropdownItem).find(item => item.text() === '成品入库')!
    expect(entry.props('disabled')).toBe(true)
    await entry.get('[role="menuitem"]').trigger('click')
    expect(wrapper.findComponent(AssemblyFinishedReceiptDialog).exists()).toBe(false)
    expect(api.push).not.toHaveBeenCalled()
  })

  it.each(['METAL', 'SEWING', 'ASSEMBLY'])('%s 任务暂停后仍可重新进入核对已有原请求', async category => {
    state.route.name = ({ METAL: 'workshop-metalworking-plan', SEWING: 'workshop-sewing-plan', ASSEMBLY: 'workshop-assembly-plan' } as Record<string, string>)[category]!
    const key = category === 'ASSEMBLY' ? 'assembly-receipt:plan-1:user:7' : `internal-receipt-pending:plan-1:${category}:user:7`
    const saved = JSON.stringify({ etag: '"v1"', payload: { request_id: 'original-request', schedule_product_id: 'plan-1', lines: [] } })
    sessionStorage.setItem(key, saved)
    const wrapper = await createPlan('PAUSED')
    const entry = wrapper.findAllComponents(ElDropdownItem).find(item => item.text() === (category === 'ASSEMBLY' ? '成品入库' : category === 'SEWING' ? '车缝入库' : '半成品入库'))!
    expect(entry.props('disabled')).toBe(false)
    await entry.get('[role="menuitem"]').trigger('click')
    if (category === 'ASSEMBLY') {
      expect(wrapper.getComponent(AssemblyFinishedReceiptDialog).props('scheduleProductId')).toBe('plan-1')
      expect(api.push).not.toHaveBeenCalled()
    } else expect(api.push).toHaveBeenCalledOnce()
    expect(sessionStorage.getItem(key)).toBe(saved)
  })

  it.each(['', '{broken', '{"payload":{"request_id":"old"}}'])('历史无主及其他UID标记不解锁暂停任务入口，且逐字保留 %j', async raw => {
    const key = 'internal-receipt-pending:plan-1:METAL'
    sessionStorage.setItem(key, raw); sessionStorage.setItem(`${key}:user:8`, 'other-owner')
    const wrapper = await createPlan('PAUSED')
    const entry = wrapper.findAllComponents(ElDropdownItem).find(item => item.text() === '半成品入库')!
    expect(entry.props('disabled')).toBe(true)
    expect(entry.get('[role="menuitem"]').attributes('title')).toContain('管理员人工核对')
    expect(sessionStorage.getItem(key)).toBe(raw)
    expect(sessionStorage.getItem(`${key}:user:8`)).toBe('other-owner')
  })
  it('会话存储不可读时关闭入口，不能绕过待核对归属检测', async () => {
    const warning = vi.spyOn(console, 'warn').mockImplementation(() => {})
    vi.spyOn(Storage.prototype, 'getItem').mockImplementation(() => { throw new Error('storage unavailable') })
    const wrapper = await createPlan('PAUSED')
    const entry = wrapper.findAllComponents(ElDropdownItem).find(item => item.text() === '半成品入库')!
    expect(entry.props('disabled')).toBe(true)
    expect(warning).toHaveBeenCalledWith('无法读取当前用户待核对入库标记，入口已停用。')
  })

  it.each(['workshop-metalworking-plan', 'workshop-assembly-plan', 'workshop-cutting-plan', 'workshop-sewing-plan'])('%s 缺少权限不显示入库入口', async routeName => {
    state.route.name = routeName
    state.permissions.clear()
    const wrapper = await createPlan('IN_PRODUCTION')
    expect(wrapper.findAllComponents(ElDropdownItem).some(item => /^(半成品|成品|裁片|车缝)入库$/.test(item.text()))).toBe(false)
  })

  it('裁剪计划有裁片入库入口', async () => {
    state.route.name = 'workshop-cutting-plan'
    const wrapper = await createPlan('IN_PRODUCTION')
    expect(wrapper.findAllComponents(ElDropdownItem).some(item => item.text() === '裁片入库')).toBe(true)
  })
})

describe('作业计划的新手引导', () => {
  it.each([
    ['workshop-metalworking-plan', 'METAL'], ['workshop-cutting-plan', 'SEWING'],
    ['workshop-sewing-plan', 'SEWING'], ['workshop-assembly-plan', 'ASSEMBLY'],
  ])('管理员可从 %s 的标题旁直接进入本车间练习', async (route, workshop) => {
    state.route.name = route
    state.superuser = true
    api.training.mockResolvedValue(true)
    const view = await createPlan('IN_PRODUCTION')
    const buttons = view.get('.erp-list-heading').findAll('button')
    expect(buttons.map(button => button.text())).toEqual(['员工派工', '新手引导'])
    expect(api.training).toHaveBeenCalledWith(expect.any(AbortSignal), workshop)
    await buttons[1]!.trigger('click')
    expect(api.push).toHaveBeenCalledWith({ name: 'workshop-training-data', query: { workshop, device: 'desktop' } })
  })
  it('当前车间未开通时隐藏入口', async () => {
    const view = await createPlan('IN_PRODUCTION')
    expect(view.get('.erp-list-heading').text()).not.toContain('新手引导')
  })
})

describe('内部作业计划报工记录入口', () => {
  it('只有入库权限的员工看不到员工派工入口', async () => {
    const view = await createPlan('IN_PRODUCTION')
    expect(view.get('.erp-list-heading').findAll('button').some(button => button.text() === '员工派工')).toBe(false)
  })

  it('金工只显示金工，车缝主管在裁剪和车缝之间切换', async () => {
    api.categories.mockResolvedValueOnce(['METAL'])
    const metal = await createPlan('IN_PRODUCTION')
    expect(metal.findAll('[role="tab"]').map(tab => tab.text())).toEqual(['金工计划'])
    state.route.name = 'workshop-cutting-plan'
    api.categories.mockResolvedValueOnce(['CUTTING', 'SEWING'])
    const sewing = await createPlan('IN_PRODUCTION')
    expect(sewing.findAll('[role="tab"]').map(tab => tab.text())).toEqual(['裁剪计划', '车缝计划'])
    await sewing.findAll('[role="tab"]')[1]!.trigger('click')
    expect(api.push).toHaveBeenCalledWith({ name: 'workshop-sewing-plan', query: {} })
  })

  it('车缝主管从默认金工入口自动打开裁剪计划', async () => {
    api.categories.mockResolvedValueOnce(['CUTTING', 'SEWING'])
    const wrapper = mount(WorkshopPlanListView, { global: { plugins: [ElementPlus], stubs: { WageSchemeDetailDialog: true } } })
    wrappers.push(wrapper)
    await flushPromises()
    expect(api.replace).toHaveBeenCalledWith({ name: 'workshop-cutting-plan', query: {} })
    expect(api.items).not.toHaveBeenCalled()
  })
  it('四个计划共用的操作菜单包含按生产任务查看报工记录的入口', () => {
    const source = readFileSync(
      resolve(process.cwd(), 'src/views/workshop/WorkshopPlanListView.vue'),
      'utf8',
    )

    expect(source).toContain("auth.hasPermission('workshop_reporting.view_workreport')")
    expect(source).toContain('if (result.data.length)')
    expect(source).toContain("if (!status && wageStatusError.value) return '加载失败'")
    expect(source).toContain('function openWorkReportRecords(task: WorkshopPlanTask)')
    expect(source).toContain("if (!values.length) return")
    expect(source).toContain("name: 'work-report-days'")
    expect(source).toContain('production_task_id: row.production_task_id')
    expect(source).toContain('craft_id: wageStatuses.value[row.id]?.craft_id')
    expect(source).toContain("members.find(row => wageStatus(row)?.workshop_id)")
    expect(source).toContain("label: '查看报工记录'")
    expect(source).toContain('label="完成进度"')
    expect(source).toContain('`${status.progress_percent}%`')
    expect(source).toContain('label="预计工价"')
    expect(source).toContain('formatWageMoney(sumWageAmounts(amounts))')
  })

  it('计划表格依次列出任务单号、排产单号、产品、规格和颜色 / 材质', () => {
    const source = readFileSync(
      resolve(process.cwd(), 'src/views/workshop/WorkshopPlanListView.vue'),
      'utf8',
    )

    const taskColumn = source.indexOf('label="生产任务单号"')
    const scheduleColumn = source.indexOf('label="排产单号"')
    const productColumn = source.indexOf('label="产品名称"')
    const specificationColumn = source.indexOf('label="规格"')
    const colorColumn = source.indexOf('label="颜色 / 材质"')
    expect(taskColumn).toBeGreaterThan(-1)
    expect(scheduleColumn).toBeGreaterThan(taskColumn)
    expect(productColumn).toBeGreaterThan(scheduleColumn)
    expect(specificationColumn).toBeGreaterThan(productColumn)
    expect(colorColumn).toBeGreaterThan(specificationColumn)
    expect(source).not.toContain('排产单号 / 生产任务单号')
    expect(source).not.toContain('<img')
  })
})

import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { createMemoryHistory, createRouter } from 'vue-router'
import type { MobileUser } from '@/stores/auth'
import WorkbenchHome from './index.vue'

const mocks = vi.hoisted(() => ({
  permission: vi.fn<(code: string) => boolean>(),
  refresh: vi.fn(),
  fetchCount: vi.fn(),
  fetchCraftScope: vi.fn(),
  resetCraftScope: vi.fn(),
  authState: {
    user: {
      id: 1,
      display_name: '吴杰',
      username: 'wujie',
      is_superuser: false,
      employee: { id: 'emp-1', display_name: '吴杰', primary_department_code: 'DEPT_OUTSOURCING', in_workshop: false },
      permissions: [] as string[],
      effective_access: { roles: [{ id: 'r1', code: 'OUTSOURCING', name: '外协' }] },
    } as MobileUser,
    accountSwitch: null as { identity_version: string; active: boolean; can_return: boolean } | null,
    generation: 1,
  },
}))

vi.mock('@/stores/auth', () => ({
  useAuthStore: () => ({
    get user() { return mocks.authState.user },
    get accountSwitch() { return mocks.authState.accountSwitch },
    get generation() { return mocks.authState.generation },
    hasPermission: mocks.permission,
    refresh: mocks.refresh,
  }),
}))
vi.mock('@/api/pendingWorkReports', () => ({ fetchPendingCount: mocks.fetchCount }))
vi.mock('@/api/outsourcingMobile', () => ({
  fetchOutsourcingCraftScope: mocks.fetchCraftScope,
  resetOutsourcingScopeCache: mocks.resetCraftScope,
}))
vi.mock('@/components/WorkshopTrainingLink.vue', () => ({ default: { template: '<a class="training-stub">新手引导</a>' } }))

let wrapper: VueWrapper | undefined

function makeRouter() {
  return createRouter({
    history: createMemoryHistory(),
    routes: [
      '/',
      '/login',
      '/outsourcing/sewing',
      '/outsourcing/printing',
      '/production-issue',
      '/wage-schemes',
      '/employee-assignments',
      '/production-report',
      '/production-receipt',
      '/configuration',
    ].map(path => ({ path, component: { template: '<div />' } })),
  })
}

beforeEach(() => {
  vi.resetAllMocks()
  mocks.authState.accountSwitch = null
  mocks.authState.generation += 1
  mocks.authState.user = {
    id: 1,
    display_name: '吴杰',
    username: 'wujie',
    is_superuser: false,
    employee: { id: 'emp-1', display_name: '吴杰', primary_department_code: 'DEPT_OUTSOURCING', in_workshop: false },
    permissions: [],
    effective_access: { roles: [{ id: 'r1', code: 'OUTSOURCING', name: '外协' }] },
  }
  mocks.permission.mockReturnValue(true)
  mocks.fetchCount.mockResolvedValue(3)
  mocks.fetchCraftScope.mockResolvedValue({
    crafts: [
      { id: 'c1', name: '车缝', outsourcing_code: 'SEWING' },
      { id: 'c2', name: '丝印', outsourcing_code: 'SCREEN_PRINTING' },
    ],
    factories: [],
    warehouse: { crafts: [{ outsourcing_code: 'SEWING' }, { outsourcing_code: 'SCREEN_PRINTING' }], factories: [] },
  })
  mocks.refresh.mockResolvedValue(undefined)
})

afterEach(() => {
  wrapper?.unmount()
  wrapper = undefined
})

describe('嗨趣工作台首页（第一版选定稿）', () => {
  it('工艺读取失败时保留车间入口，重试成功后只补上获准的工艺', async () => {
    mocks.permission.mockImplementation(code => ['outsourcing.view_outsourcingorder', 'workshop_reporting.view_workreport'].includes(code))
    mocks.fetchCraftScope.mockRejectedValueOnce(new Error('暂时断网'))
    mocks.fetchCraftScope.mockResolvedValueOnce({ crafts: [{ outsourcing_code: 'SEWING' }], warehouse: { crafts: [], factories: [] } })
    const router = makeRouter()
    await router.push('/')
    wrapper = mount(WorkbenchHome, { global: { plugins: [router] } })
    expect(wrapper.findAll('.outsourcing-card')).toHaveLength(0)
    expect(wrapper.get('.pending-number').text()).toBe('—')
    await flushPromises()
    expect(wrapper.findAll('.outsourcing-card')).toHaveLength(0)
    expect(wrapper.find('[data-module-key="report"]').exists()).toBe(true)
    await wrapper.get('button[aria-label="重试加载外发入口"]').trigger('click')
    await flushPromises()
    expect(wrapper.findAll('.outsourcing-card .tile-title').map(n => n.text())).toEqual(['车缝外发'])
    expect(wrapper.find('[role="alert"]').exists()).toBe(false)
  })

  it('照图展示浅蓝横幅、单条待核实报工（点去核实跳转）、外发双大卡与车间三列六宫格，且移除已开通应用卡', async () => {
    mocks.authState.user.is_superuser = true
    const router = makeRouter()
    await router.push('/')
    wrapper = mount(WorkbenchHome, { global: { plugins: [router] } })
    await flushPromises()

    expect(wrapper.get('h1').text()).toBe('嗨趣工作台')
    expect(wrapper.get('.wb-woven-tag').text()).toBe('嗨趣 ERP')
    expect(wrapper.findAll('button').some(button => button.text().includes('退出'))).toBe(false)
    expect(wrapper.get('.wb-avatar').attributes('src')).toContain('avatar-worker')
    expect(wrapper.text()).not.toContain('已开通应用')
    expect(wrapper.get('.wb-pending-bar .pending-number').text()).toBe('3')
    expect(wrapper.get('.wb-pending-bar .pending-cta').text()).toContain('去核实')

    expect(wrapper.findAll('.wb-section h2').map(n => n.text())).toEqual(['外发协同', '生产车间'])
    expect(wrapper.findAll('.outsourcing-card .tile-title').map(n => n.text())).toEqual(['车缝外发', '丝印外发'])
    expect(wrapper.findAll('.workshop-cell .tile-title').map(n => n.text())).toEqual([
      '生产领料',
      '生产报工',
      '生产入库',
      '员工派工',
      '工价方案',
      '车间配置',
    ])

    await wrapper.get('.wb-pending-bar').trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.fullPath).toBe('/production-report?view=today')
  })

  it('外发交接人员优先显示「外发协同」并将「丝印外发」排首；仅单入口时自动变为一张宽卡', async () => {
    const perms = new Set([
      'outsourcing.view_outsourcingorder',
      'outsourcing.confirm_dispatch_outsourcingorder',
      'workshop_reporting.view_workreport',
    ])
    mocks.permission.mockImplementation(code => perms.has(code))
    const router = makeRouter()
    await router.push('/')
    wrapper = mount(WorkbenchHome, { global: { plugins: [router] } })
    await flushPromises()

    expect(wrapper.findAll('.wb-section h2').map(n => n.text())).toEqual(['外发协同', '生产车间'])
    expect(wrapper.findAll('.outsourcing-card .tile-title').map(n => n.text())).toEqual(['丝印外发', '车缝外发'])

    // 仅丝印跟单权限时自动渲染为单张宽卡 (.is-single)
    wrapper.unmount()
    mocks.permission.mockImplementation(code => code === 'outsourcing.manage_cutpieceprinting')
    mocks.fetchCraftScope.mockResolvedValueOnce({
      crafts: [{ id: 'c2', name: '丝印', outsourcing_code: 'SCREEN_PRINTING' }],
      factories: [],
      warehouse: { crafts: [], factories: [] },
    })
    wrapper = mount(WorkbenchHome, { global: { plugins: [router] } })
    await flushPromises()
    expect(wrapper.find('.wb-pending-bar').exists()).toBe(false)
    expect(wrapper.get('.outsourcing-cards').classes()).toContain('is-single')
    expect(wrapper.findAll('.outsourcing-card .tile-title').map(n => n.text())).toEqual(['丝印外发'])
  })

  it('生产车间岗位优先显示「生产车间」，无报工查看权时隐藏待核实横条；代管时保留返回 ERP 入口', async () => {
    mocks.authState.user = {
      id: 2,
      display_name: '吴鹏',
      username: 'wupeng',
      is_superuser: false,
      employee: { id: 'emp-2', display_name: '吴鹏', primary_department_code: 'DEPT_PRODUCTION', in_workshop: true },
      permissions: [],
    }
    mocks.authState.accountSwitch = { identity_version: 'v2', active: true, can_return: true }
    const perms = new Set(['material_issues.view_materialissue', 'material_issues.add_materialissue'])
    mocks.permission.mockImplementation(code => perms.has(code))

    const router = makeRouter()
    await router.push('/')
    wrapper = mount(WorkbenchHome, { global: { plugins: [router] } })
    await flushPromises()

    expect(wrapper.find('.wb-pending-bar').exists()).toBe(false)
    expect(wrapper.findAll('.wb-section h2').map(n => n.text())).toEqual(['生产车间'])
    expect(wrapper.findAll('.workshop-cell .tile-title').map(n => n.text())).toEqual(['生产领料'])
    expect(wrapper.get('a.wb-return-link').attributes('href')).toBe('/')
  })
})

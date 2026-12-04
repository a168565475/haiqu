import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { createMemoryHistory, createRouter } from 'vue-router'
import WorkPage from './WorkPage.vue'
import ProductionSectionTabs from './ProductionSectionTabs.vue'

const permission = vi.hoisted(() => vi.fn())
const fetchCount = vi.hoisted(() => vi.fn())
vi.mock('@/stores/auth', () => ({ useAuthStore: () => ({ hasPermission: permission, generation: 1 }) }))
vi.mock('@/api/pendingWorkReports', () => ({ fetchPendingCount: fetchCount }))

let wrapper: VueWrapper | undefined

function makeRouter() {
  return createRouter({
    history: createMemoryHistory(),
    routes: ['/', '/production-issue', '/production-report', '/production-receipt', '/issue-records'].map(path => ({
      path,
      component: { template: '<div />' },
    })),
  })
}

beforeEach(() => {
  vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] })
  permission.mockReturnValue(true)
  fetchCount.mockReset().mockResolvedValue(0)
})

afterEach(() => {
  wrapper?.unmount()
  wrapper = undefined
  vi.runOnlyPendingTimers()
  vi.useRealTimers()
})

describe('模块顶栏与页签导航', () => {
  it('模块主页左上角返回工作台，子页面左上角返回上级模块', async () => {
    const router = makeRouter()
    await router.push('/production-issue')
    wrapper = mount(WorkPage, {
      props: { title: '生产领料', home: true, section: 'issue' },
      global: { plugins: [router] },
    })
    const homeBack = wrapper.get('[aria-label="返回工作台"]')
    expect(homeBack.text()).toContain('工作台')
    await homeBack.trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.path).toBe('/')

    await router.push('/production-receipt')
    await wrapper.setProps({ title: '半成品入库', home: false, backTo: '/production-receipt' })
    const subBack = wrapper.get('[aria-label="返回"]')
    await subBack.trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.path).toBe('/production-receipt')
  })

  it('生产领料与生产报工页签指向独立模块路径，并正确显示未核实报工数', async () => {
    fetchCount.mockResolvedValueOnce(5)
    const router = makeRouter()
    await router.push('/production-issue')
    wrapper = mount(ProductionSectionTabs, {
      props: { section: 'issue', records: false },
      global: { plugins: [router] },
    })
    expect(wrapper.findAll('a')[0]!.attributes('href')).toBe('/production-issue')
    await wrapper.findAll('a')[1]!.trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.path).toBe('/issue-records')

    wrapper.unmount()
    wrapper = mount(ProductionSectionTabs, {
      props: { section: 'report', records: true },
      global: { plugins: [router] },
    })
    await flushPromises()
    expect(wrapper.get('.pending-count').text()).toBe('5')
    await wrapper.findAll('a')[1]!.trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.fullPath).toBe('/production-report?view=records')
    expect(wrapper.get('[aria-current="page"]').text()).toBe('报工记录')
  })
})

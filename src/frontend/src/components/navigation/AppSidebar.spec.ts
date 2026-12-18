import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { createPinia } from 'pinia'
import { nextTick } from 'vue'
import { createMemoryHistory, createRouter } from 'vue-router'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { router as applicationRouter } from '@/router'
import { useAuthStore } from '@/stores/auth'
import type { AccessScope } from '@/types/access'
import { createPageTab } from '@/utils/pageTabs'
import AppSidebar from './AppSidebar.vue'

const boardEntries = [
  ['production-line-board', '/boards/production-line', '产线大屏'],
  ['warehouse-board', '/boards/warehouse', '仓库大屏'],
  ['production-progress-board', '/boards/production-progress', '生产进度看板'],
  ['production-board', '/boards/production', '生产大屏'],
] as const

const sidebarIconKeys = [
  'workbench', 'outreach-management', 'customer-management', 'sample-management', 'product-management',
  'production-management', 'procurement-management', 'workshop-management', 'warehouse-management',
  'finance-management', 'employee-management', 'boards', 'settings',
] as const

const settingsEntries = [
  ['system-settings', '/settings'],
  ['access-management', '/settings/access'],
  ['reference-data-settings', '/settings/reference-data'],
  ['theme-settings', '/settings/theme'],
  ['wecom-settings', '/settings/wecom'],
  ['email-account-settings', '/settings/email-accounts'],
  ['notification-rules', '/settings/notifications'],
  ['master-data-center', '/settings/master-data'],
  ['production-data', '/settings/production-data'],
  ['inquiry-handling-settings', '/settings/inquiry-handling-time'],
  ['number-rules', '/settings/number-rules'],
] as const

const secondaryIconKeys: Record<string, string[]> = {
  workbench: ['production-workbench', 'production-overview', 'workshop-workbench', 'purchase-workbench', 'sewing-outsourcing-workbench', 'merchandiser-workbench', 'warehouse-workbench'],
  'outreach-management': ['outreach-workbench', 'outreach-assistant', 'outreach-search', 'outreach-companies', 'outreach-sequences', 'outreach-templates', 'outreach-outbound', 'outreach-inbound', 'outreach-suppressions', 'outreach-send-settings', 'outreach-ai-settings'],
  'customer-management': ['customers', 'complaints', 'inquiries', 'quotations', 'sales-orders', 'tasks', 'analytics'],
  'sample-management': ['samples', 'sample-library'],
  'product-management': ['product-catalog', 'material-catalog'],
  'production-management': ['production-tasks', 'boms'],
  'procurement-management': ['purchase-orders', 'suppliers', 'packaging-purchases', 'purchase-plans', 'purchase-tracking', 'purchase-alerts', 'purchase-return-records'],
  'workshop-management': ['workshop-scheduling', 'workshop-internal-plan', 'workshop-material-tracking', 'workshop-configuration', 'workshop-outsourcing', 'workshop-powder-coating', 'workshop-outsourcing-movements', 'workshop-sewing-tracking', 'work-report-days', 'workshop-daily-report', 'wage-schemes', 'workshop-semi-receipt-records', 'workshop-finished-receipt-records'],
  'warehouse-management': ['finished-goods-inventory', 'finished-goods-inbound-records', 'finished-goods-outbounds', 'material-inventory', 'material-receipt-records', 'material-outbound-records', 'material-transfers', 'consumable-management', 'purchase-inbounds', 'purchase-receipt-records', 'purchase-returns', 'material-issues', 'material-returns', 'semi-receipt-records', 'warehouse-outsourcing'],
  'employee-management': ['employee-list', 'attendance-workbench', 'payroll-profiles', 'factory-payroll', 'work-journals'],
  boards: boardEntries.map(([name]) => name),
}

const routeNames = ['home', 'suppliers', 'manager-workbench', 'sales-workbench', 'production-workbench', 'production-overview', 'workshop-workbench', 'purchase-workbench', 'sewing-outsourcing-workbench', 'merchandiser-workbench', 'warehouse-workbench', 'outreach-workbench', 'outreach-companies', 'outreach-search', 'outreach-assistant', 'outreach-sequences', 'outreach-inbound', 'outreach-templates', 'outreach-outbound', 'outreach-suppressions', 'outreach-send-settings', 'outreach-ai-settings', 'customers', 'complaints', 'inquiries', 'quotations', 'sales-orders', 'tasks',
  'samples', 'sample-inventory', 'products', 'raw-materials', 'material-catalog', 'product-catalog', 'production-tasks', 'boms', 'purchase-orders', 'packaging-purchases', 'purchase-plans', 'purchase-tracking', 'purchase-alerts',
  'purchase-inbounds', 'purchase-receipt-records', 'purchase-returns', 'purchase-return-records', 'workshop-configuration', 'workshop-scheduling', 'workshop-metalworking-plan',
  'workshop-material-tracking', 'workshop-outsourcing', 'workshop-powder-coating', 'workshop-outsourcing-movements', 'workshop-sewing-tracking', 'warehouse-outsourcing', 'material-issues', 'material-returns', 'material-returns', 'semi-receipt-records', 'wage-schemes', 'work-report-days', 'workshop-daily-report', 'finished-goods-inventory',
  'workshop-semi-receipt-records', 'workshop-finished-receipt-records',
  'finished-goods-inbound-records', 'finished-goods-outbounds', 'material-receipt-records', 'material-outbound-records',
  'material-inventory', 'material-transfers', 'consumable-management', 'material-inbound-records', 'material-inbound-details', 'employee-list', 'attendance-workbench', 'payroll-profiles', 'factory-payroll', 'work-journals', 'finance-accounts', 'finance-subjects', 'finance-statements', 'finance-purchase-payables', 'finance-receipts', 'finance-outsource-payables', 'finance-supplier-ledger', 'finance-supplier-payments', ...settingsEntries.map(([name]) => name),
  ...boardEntries.map(([name]) => name)]
let wrapper: VueWrapper

async function setup() {
  const pinia = createPinia()
  const auth = useAuthStore(pinia)
  auth.user = { id: 1, username: 'admin', display_name: '测试管理员', is_superuser: true,
    employee: { id: 'admin', employee_code: 'ADMIN', display_name: '管理员', status: 'ACTIVE' }, data_scope: 'ALL', permissions: [
      'customers.view_customeraccount', 'customers.view_customercomplaint', 'inquiries.view_inquiry',
      'quotations.view_quotation', 'workflow.view_businesstask', 'samples.view_samplerequest',
      'samples.view_sampleinventoryline', 'products.view_productinformation', 'products.view_rawmaterialinformation',
      'product_catalog.view_productcatalog', 'material_catalog.view_materialcatalog',
      'production_tasks.view_productiontask', 'boms.view_bom', 'procurement.view_purchaseorder',
      'workshop_config.view_workshop', 'production_scheduling.view_productionschedule',
      'material_issues.view_materialissue', 'workshop_reporting.view_wagescheme',
      'inventory.view_finishedgoodsreceipt', 'inventory.view_materialinbound', 'attendance.view_attendance', 'attendance.view_payroll',
      'outreach.view_leadcompany', 'outreach.view_templateset', 'mailer.view_outboundmessage', 'mailer.view_suppression', 'mailer.view_sendsettings', 'ai_gateway.view_aisettings',
    ] }
  const router = createRouter({ history: createMemoryHistory(), routes: routeNames.map(name => ({
    name, path: settingsEntries.find(([settingName]) => settingName === name)?.[1] || boardEntries.find(([boardName]) => boardName === name)?.[1] || `/${name}`, component: { template: '<div />' },
    meta: { activeMenu: settingsEntries.some(([settingName]) => settingName === name) ? 'settings' : name === 'workshop-metalworking-plan' ? 'workshop-internal-plan' : name },
  })) })
  await router.push('/workshop-metalworking-plan')
  await router.isReady()
  vi.useFakeTimers()
  wrapper = mount(AppSidebar, { attachTo: document.body, global: { plugins: [pinia, router] } })
  return { auth, router }
}

const group = (key: string) => wrapper.get(`[data-menu-key="${key}-management"]`)
const panel = () => wrapper.find('[data-sidebar-flyout]')
const sectionLabels = () => panel().findAll('.app-sidebar__flyout-section').map(section => [
  section.get('.app-sidebar__section-heading').text(),
  section.findAll('.app-sidebar__flyout-label').map(item => item.text()),
])
const advance = async (ms: number) => { await vi.advanceTimersByTimeAsync(ms); await nextTick() }

afterEach(() => {
  wrapper?.unmount()
  vi.restoreAllMocks()
  vi.useRealTimers()
})

describe('全局悬停侧栏', () => {
  it('底部合并为配置入口，其余一级菜单仍渲染对应的确认图标', async () => {
    await setup()
    expect(wrapper.findAll('[data-confirmed-sidebar-icon]')).toHaveLength(sidebarIconKeys.length)
    for (const key of sidebarIconKeys) {
      const entry = wrapper.get(`[data-menu-key="${key}"]`)
      expect(entry.findAll('[data-confirmed-sidebar-icon]')).toHaveLength(1)
      expect(entry.get('[data-confirmed-sidebar-icon]').attributes('data-confirmed-sidebar-icon')).toBe(key)
    }
  })

  it('切换主菜单和底部入口时保持父级选中状态与对应图标', async () => {
    const { router } = await setup()
    expect(group('workshop').classes()).toContain('is-active')
    expect(group('customer').classes()).not.toContain('is-active')
    await router.push('/customers')
    expect(group('customer').classes()).toContain('is-active')
    expect(group('workshop').classes()).not.toContain('is-active')
    expect(group('customer').find('[data-confirmed-sidebar-icon="customer-management"]').exists()).toBe(true)

    for (const [name] of settingsEntries) {
      await router.push({ name })
      const entry = wrapper.get('[data-menu-key="settings"]')
      expect(entry.classes()).toContain('is-active')
      expect(entry.attributes('aria-current')).toBe('page')
      expect(entry.find('[data-confirmed-sidebar-icon="settings"]').exists()).toBe(true)
      expect(wrapper.findAll('.app-sidebar__footer-link.is-active')).toHaveLength(1)
      expect(group('customer').classes()).not.toContain('is-active')
    }
  })

  it('普通浮层标题复用主菜单图标，车间、仓库、财务和获客直接显示分组', async () => {
    await setup()
    for (const entry of wrapper.findAll('button.app-sidebar__menu-item')) {
      const key = entry.attributes('data-menu-key')
      await entry.trigger('mouseenter')
      await advance(100)
      expect(panel().attributes('data-flyout-menu-key')).toBe(key)
      const heading = panel().find('.app-sidebar__flyout-heading')
      if (key === 'finance-management') {
        expect(heading.exists()).toBe(false)
        expect(panel().classes()).toContain('app-sidebar__flyout--grouped')
        expect(sectionLabels()).toEqual([
          ['基础资料', ['公司账户信息', '会计科目']],
          ['应收与收款', ['应收对账单', '收款确认']],
          ['应付与付款', ['采购应付', '外发应付', '供应商往来明细', '供应商付款']],
        ])
        continue
      }
      if (key === 'outreach-management') {
        expect(heading.exists()).toBe(false)
        expect(sectionLabels()).toEqual([
          ['工作台', ['今日工作台', '业务助手']],
          ['找客户', ['全球猎手', '客户列表']],
          ['开发信', ['开发信审核', '开发信模板']],
          ['邮件', ['发送记录', '收到的邮件', '禁止发送名单']],
          ['设置', ['发信设置', 'AI 模型设置']],
        ])
        continue
      }
      if (key === 'workshop-management' || key === 'warehouse-management') {
        expect(heading.exists()).toBe(false)
        expect(panel().findAll('.app-sidebar__section-heading')).toHaveLength(4)
        continue
      }
      expect(heading.get('h2').text()).toBe(entry.get('.app-sidebar__menu-label').text())
      expect(heading.findAll('[data-confirmed-sidebar-icon]')).toHaveLength(1)
      expect(heading.get('[data-confirmed-sidebar-icon]').attributes('data-confirmed-sidebar-icon')).toBe(key)
    }
  })

  it('各组二级菜单按实际顺序渲染，已确认的图标完整显示', async () => {
    const { auth } = await setup()
    auth.user = { ...auth.user!, permissions: [...auth.user!.permissions,
      'product_catalog.view_productcatalog', 'material_catalog.view_materialcatalog'] }
    await nextTick()
    const renderedKeys: string[] = []
    const menuOrder: Record<string, string[]> = {
      'production-management': ['production-tasks', 'boms'],
    }
    for (const [groupKey, keys] of Object.entries(secondaryIconKeys)) {
      await wrapper.get(`[data-menu-key="${groupKey}"]`).trigger('focus')
      expect(panel().findAll('[data-menu-key]').map(item => item.attributes('data-menu-key'))).toEqual(menuOrder[groupKey] ?? keys)
      if (groupKey === 'procurement-management') {
        const entry = panel().get('[data-menu-key="purchase-plans"]')
        expect(entry.get('.app-sidebar__flyout-label').text()).toBe('采购计划表')
        expect(entry.get('svg title').text()).toBe('采购计划表')
      }
      for (const key of keys) {
        const entry = panel().get(`[data-menu-key="${key}"]`)
        expect(entry.findAll('[data-confirmed-secondary-sidebar-icon]')).toHaveLength(1)
        const icon = entry.get('[data-confirmed-secondary-sidebar-icon]')
        expect(icon.attributes('data-confirmed-secondary-sidebar-icon')).toBe(key)
        expect(icon.element.tagName.toLowerCase()).toBe('svg')
        expect(icon.find('path, circle, rect, ellipse, line, polygon, polyline').exists()).toBe(true)
        renderedKeys.push(key)
      }
    }
    const expectedCount = Object.values(secondaryIconKeys).flat().length
    expect(renderedKeys).toHaveLength(expectedCount)
    expect(new Set(renderedKeys).size).toBe(expectedCount)
  })

  it('包材采购显示专用纸箱图标', async () => {
    const { auth } = await setup()
    auth.user = { ...auth.user!, permissions: [...auth.user!.permissions, 'procurement.manage_packagingpurchase'] }
    await nextTick()
    await group('procurement').trigger('focus')
    const icon = panel().get('[data-menu-key="packaging-purchases"] svg')
    expect(icon.get('title').text()).toBe('包材采购')
    expect(icon.find('path.accent').exists()).toBe(true)
  })

  it('二级悬停复用一个背景，不改变当前路由或选中项', async () => {
    const { router } = await setup()
    await group('workshop').trigger('focus')
    const plate = panel().get('[data-sidebar-hover-plate]')
    expect(plate.attributes('data-hover-menu-key')).toBe('')
    for (const key of ['workshop-scheduling', 'workshop-outsourcing']) {
      await panel().get(`[data-menu-key="${key}"]`).trigger('mouseenter')
      expect(wrapper.findAll('[data-sidebar-hover-plate]')).toHaveLength(1)
      expect(panel().get('[data-sidebar-hover-plate]').element).toBe(plate.element)
      expect(plate.attributes('data-hover-menu-key')).toBe(key)
      expect((plate.element as HTMLElement).style.opacity).toBe('1')
      expect(router.currentRoute.value.name).toBe('workshop-metalworking-plan')
      expect(panel().get('[data-menu-key="workshop-internal-plan"]').attributes('aria-current')).toBe('page')
      expect(panel().get(`[data-menu-key="${key}"]`).classes()).not.toContain('is-active')
      expect(group('workshop').classes()).toContain('is-active')
    }
  })

  it.each([
    ['customer', 'complaints', 'analytics'],
  ])('从 %s 的 %s 移入待开放项 %s 时清除背景且不产生导航', async (groupKey, enabledKey, disabledKey) => {
    const { router } = await setup()
    await group(groupKey).trigger('focus')
    const plate = panel().get('[data-sidebar-hover-plate]')
    await panel().get(`[data-menu-key="${enabledKey}"]`).trigger('mouseenter')
    expect(plate.attributes('data-hover-menu-key')).toBe(enabledKey)
    const disabled = panel().get(`[data-menu-key="${disabledKey}"]`)
    await disabled.trigger('mouseenter')
    expect(disabled.attributes('aria-disabled')).toBe('true')
    expect(disabled.attributes('href')).toBeUndefined()
    expect(plate.attributes('data-hover-menu-key')).toBe('')
    expect((plate.element as HTMLElement).style.opacity).toBe('0')
    expect(router.currentRoute.value.name).toBe('workshop-metalworking-plan')
  })

  it.each(['defective-inventory', 'inventory-warning'])('仓库未开放入口 %s 不显示或进入焦点，离开菜单清除悬停背景', async missingKey => {
    const { router } = await setup()
    await group('warehouse').trigger('keydown', { key: 'ArrowRight' })
    expect(panel().find(`[data-menu-key="${missingKey}"]`).exists()).toBe(false)
    expect(panel().findAll('a, button, [tabindex]').map(item => item.attributes('data-menu-key'))).toEqual(secondaryIconKeys['warehouse-management'])
    expect(document.activeElement?.getAttribute('data-menu-key')).toBe('finished-goods-inventory')
    const plate = panel().get('[data-sidebar-hover-plate]')
    await panel().get('[data-menu-key="material-inventory"]').trigger('mouseenter')
    expect(plate.attributes('data-hover-menu-key')).toBe('material-inventory')
    await panel().get('.app-sidebar__flyout-menu').trigger('mouseleave')
    expect(plate.attributes('data-hover-menu-key')).toBe('')
    expect((plate.element as HTMLElement).style.opacity).toBe('0')
    expect(router.currentRoute.value.name).toBe('workshop-metalworking-plan')
  })

  it('进入已选中的二级菜单时清除悬停背景，保留当前页标记', async () => {
    const { router } = await setup()
    await router.push('/customers')
    await group('customer').trigger('focus')
    const plate = panel().get('[data-sidebar-hover-plate]')
    await panel().get('[data-menu-key="complaints"]').trigger('mouseenter')
    expect(plate.attributes('data-hover-menu-key')).toBe('complaints')
    await panel().get('[data-menu-key="customers"]').trigger('mouseenter')
    expect(plate.attributes('data-hover-menu-key')).toBe('')
    expect((plate.element as HTMLElement).style.opacity).toBe('0')
    expect(panel().get('[data-menu-key="customers"]').attributes('aria-current')).toBe('page')
  })

  it('悬停背景贴合所在列，切换菜单后清除背景尺寸和位置', async () => {
    await setup()
    await group('warehouse').trigger('focus')
    const row = panel().get('[data-menu-key="warehouse-outsourcing"]')
    Object.defineProperties(row.element, {
      offsetLeft: { configurable: true, value: 560 },
      offsetTop: { configurable: true, value: 216 },
      offsetWidth: { configurable: true, value: 178 },
      offsetHeight: { configurable: true, value: 44 },
    })
    await row.trigger('mouseenter')
    const style = (panel().get('[data-sidebar-hover-plate]').element as HTMLElement).style
    expect(style.transform).toBe('translate(560px, 216px)')
    expect(style.width).toBe('178px')
    await group('procurement').trigger('focus')
    const plate = panel().get('[data-sidebar-hover-plate]')
    const resetStyle = (plate.element as HTMLElement).style
    expect(resetStyle.transform).toBe('translate(0px, 0px)')
    expect(resetStyle.width).toBe('0px')
    expect(resetStyle.height).toBe('0px')
    expect(plate.isVisible()).toBe(false)
  })

  it('切换分组、离开二级菜单和关闭浮层均清理共享背景', async () => {
    await setup()
    await group('customer').trigger('focus')
    await panel().get('[data-menu-key="complaints"]').trigger('mouseenter')
    expect(panel().get('[data-sidebar-hover-plate]').attributes('data-hover-menu-key')).toBe('complaints')
    await group('warehouse').trigger('focus')
    expect(panel().get('[data-sidebar-hover-plate]').attributes('data-hover-menu-key')).toBe('')

    await panel().get('[data-menu-key="material-inventory"]').trigger('mouseenter')
    await panel().get('.app-sidebar__flyout-menu').trigger('mouseleave')
    expect(panel().get('[data-sidebar-hover-plate]').attributes('data-hover-menu-key')).toBe('')

    await panel().get('[data-menu-key="material-inventory"]').trigger('mouseenter')
    await wrapper.get('nav').trigger('keydown', { key: 'Escape' })
    expect(panel().isVisible()).toBe(false)
    expect(panel().get('[data-sidebar-hover-plate]').attributes('data-hover-menu-key')).toBe('')
    expect((panel().get('[data-sidebar-hover-plate]').element as HTMLElement).style.opacity).toBe('0')

    await group('warehouse').trigger('focus')
    await panel().get('[data-menu-key="material-inventory"]').trigger('mouseenter')
    await wrapper.get('nav').trigger('mouseleave')
    await advance(160)
    expect(panel().isVisible()).toBe(false)
    expect(panel().get('[data-sidebar-hover-plate]').attributes('data-hover-menu-key')).toBe('')
  })

  it('旧产品原料路由保留但菜单隐藏，独立权限可点二级菜单进入新产品管理', async () => {
    expect(applicationRouter.resolve('/product-catalog').name).toBe('product-catalog')
    expect(applicationRouter.resolve('/products').name).toBe('products')
    expect(applicationRouter.resolve('/raw-materials').name).toBe('raw-materials')
    const { auth, router } = await setup()
    auth.user = { ...auth.user!, is_superuser: false, permissions: ['product_catalog.view_productcatalog'] }
    await nextTick()
    await group('product').trigger('focus')
    expect(panel().findAll('[data-menu-key]').map(item => item.attributes('data-menu-key'))).toEqual(['product-catalog'])
    expect(panel().find('[data-menu-key="products"]').exists()).toBe(false)
    expect(panel().find('[data-menu-key="raw-materials"]').exists()).toBe(false)
    await group('product').trigger('click'); await flushPromises()
    expect(router.currentRoute.value.name).toBe('workshop-metalworking-plan')
    await panel().get('[data-menu-key="product-catalog"]').trigger('click'); await flushPromises()
    expect(router.currentRoute.value.name).toBe('product-catalog')
  })
  it('管理员工作台分组隐藏主管与业务员版，保留生产入口', async () => {
    const { router } = await setup()
    await wrapper.get('[data-menu-key="workbench"]').trigger('click')
    expect(panel().findAll('.app-sidebar__flyout-label').map(item => item.text())).toEqual(['生产负责人工作台', '生产总览', '车间主管工作台', '采购工作台', '车缝外协工作台', '跟单工作台', '仓库工作台'])
    await panel().get('[data-menu-key="production-overview"]').trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.name).toBe('production-overview')
    expect(wrapper.get('[data-menu-key="workbench"]').classes()).toContain('is-active')
    await wrapper.get('[data-menu-key="workbench"]').trigger('focus')
    await panel().get('[data-menu-key="production-workbench"]').trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.name).toBe('production-workbench')
  })

  it('仅有客户权限时隐藏工作台分组，保留客户入口', async () => {
    const { auth } = await setup()
    auth.user = { ...auth.user!, username: 'sales', is_superuser: false,
      permissions: ['customers.view_customeraccount'] }
    await nextTick()
    expect(wrapper.find('[data-menu-key="workbench"]').exists()).toBe(false)
    expect(wrapper.find('[data-menu-key="customer-management"]').exists()).toBe(true)
    auth.user = { ...auth.user!, permissions: [] }
    await nextTick()
    expect(wrapper.find('[data-menu-key="workbench"]').exists()).toBe(false)
  })

  it.each([
    ['production_tasks.view_productiontask', ['production-workbench', 'production-overview']],
    ['workshop_reporting.view_workreport', ['workshop-workbench']],
    ['procurement.view_purchaseorder', ['purchase-workbench']],
    ['outsourcing.view_outsourcingorder', ['sewing-outsourcing-workbench']],
  ])('生产入口按源模块权限展示：%s', async (permission, expected) => {
    const { auth } = await setup()
    auth.user = { ...auth.user!, is_superuser: false, permissions: [permission] }
    await nextTick()
    await wrapper.get('[data-menu-key="workbench"]').trigger('click')
    expect(panel().findAll('[data-menu-key]').map(item => item.attributes('data-menu-key'))).toEqual(expected)
  })

  it.each([
    ['production-workbench', '/workbench/production', '生产负责人工作台', 'owner'],
    ['production-overview', '/workbench/production-overview', '生产总览', 'executive'],
    ['workshop-workbench', '/workbench/workshop', '车间主管工作台', 'workshop'],
  ])('%s 提供独立生产视角及页签', (name, path, title, role) => {
    const resolved = applicationRouter.resolve({ name })
    expect(resolved.path).toBe(path)
    expect(resolved.matched.at(-1)?.props.default).toEqual({ role })
    expect(resolved.meta.activeMenu).toBe(name)
    expect(createPageTab(resolved)?.title).toBe(title)
  })

  it.each([
    ['manager-workbench', '/workbench/manager'],
    ['sales-workbench', '/workbench/sales'],
  ])('%s 旧链接保留但转至首页，不恢复旧页签', (name, path) => {
    const resolved = applicationRouter.resolve({ name })
    expect(resolved.path).toBe(path)
    expect(resolved.matched.at(-1)?.redirect).toEqual({ name: 'home' })
    expect(createPageTab(resolved)).toBeNull()
  })

  it('点击看板只展开四个演示入口，不跳转当前业务页面且不要求业务权限', async () => {
    const { auth, router } = await setup()
    auth.user = { ...auth.user!, is_superuser: false, permissions: [] }
    await nextTick()
    await wrapper.get('[data-menu-key="boards"]').trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.name).toBe('workshop-metalworking-plan')
    expect(panel().isVisible()).toBe(true)
    expect(panel().findAll('.app-sidebar__flyout-label').map(item => item.text())).toEqual([
      '产线大屏', '仓库大屏', '生产进度看板', '生产大屏',
    ])
  })

  it.each(boardEntries)('%s 提供真实新标签链接、隔离来源窗口并提示辅助技术', async (name, path, label) => {
    const { router } = await setup()
    await wrapper.get('[data-menu-key="boards"]').trigger('click')
    const entry = panel().get(`[data-menu-key="${name}"]`)
    expect(entry.element.tagName).toBe('A')
    expect(entry.attributes('href')).toBe(path)
    expect(entry.attributes('target')).toBe('_blank')
    expect(entry.attributes('rel')).toBe('noopener noreferrer')
    expect(entry.attributes('aria-label')).toBe(`${label}（在新标签页打开）`)
    entry.element.dispatchEvent(new MouseEvent('click', { bubbles: true, cancelable: true }))
    await flushPromises()
    expect(router.currentRoute.value.name).toBe('workshop-metalworking-plan')
  })

  it('已有业务子菜单继续在当前标签页打开', async () => {
    const { router } = await setup()
    await group('customer').trigger('focus')
    const entry = panel().get('[data-menu-key="customers"]')
    expect(entry.attributes('target')).toBeUndefined()
    expect(entry.attributes('rel')).toBeUndefined()
    await entry.trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.name).toBe('customers')
  })

  it.each([
    ['customer', 'customers'],
    ['sample', 'samples'],
    ['product', 'product-catalog'],
    ['production', 'production-tasks'],
    ['procurement', 'purchase-orders'],
    ['workshop', 'workshop-scheduling'],
    ['warehouse', 'finished-goods-inventory'],
    ['finance', 'finance-accounts'],
    ['employee', 'employee-list'],
  ])('点击%s一级持续展开，选择二级%s才进入页面', async (menu, target) => {
    const { router } = await setup()
    await group(menu).trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.name).toBe('workshop-metalworking-plan')
    expect(group(menu).attributes('aria-expanded')).toBe('true')
    await wrapper.get('nav').trigger('mouseleave')
    await advance(300)
    expect(panel().isVisible()).toBe(true)
    await panel().get(`[data-menu-key="${target}"]`).trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.name).toBe(target)
    expect(panel().isVisible()).toBe(false)
    expect(group(menu).classes()).toContain('is-active')
  })

  it('当前页面对应的一级可展开，点击当前二级或再次点击一级会收起', async () => {
    const { router } = await setup()
    await router.push('/customers')
    await group('customer').trigger('focus')
    await group('customer').trigger('click')
    expect(panel().isVisible()).toBe(true)
    await panel().get('[data-menu-key="customers"]').trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.name).toBe('customers')
    expect(panel().isVisible()).toBe(false)
    await group('customer').trigger('click')
    expect(panel().isVisible()).toBe(true)
    await group('customer').trigger('click')
    expect(panel().isVisible()).toBe(false)
  })

  it('点击固定一组后，其他一级的悬停不切组，再点另一组才切换', async () => {
    const { router } = await setup()
    await group('customer').trigger('mouseenter')
    await advance(50)
    await group('workshop').trigger('click')
    await group('customer').trigger('mouseenter')
    await advance(300)
    expect(router.currentRoute.value.name).toBe('workshop-metalworking-plan')
    expect(panel().attributes('data-flyout-menu-key')).toBe('workshop-management')
    await group('customer').trigger('click')
    expect(panel().attributes('data-flyout-menu-key')).toBe('customer-management')
  })

  it('在导航外点击收起固定展开的二级菜单', async () => {
    await setup()
    await group('workshop').trigger('click')
    expect(panel().isVisible()).toBe(true)
    document.body.dispatchEvent(new MouseEvent('pointerdown', { bubbles: true }))
    await nextTick()
    expect(panel().isVisible()).toBe(false)
  })

  it('点击一级只展开有权限的二级菜单', async () => {
    const { auth, router } = await setup()
    auth.user = { ...auth.user!, username: 'operator', is_superuser: false,
      permissions: ['customers.view_customercomplaint'] }
    await nextTick()
    await group('customer').trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.name).toBe('workshop-metalworking-plan')
    expect(panel().isVisible()).toBe(true)
    expect(panel().find('[data-menu-key="customers"]').exists()).toBe(false)
    expect(panel().get('[data-menu-key="complaints"]').attributes('href')).toBe('/complaints')
  })

  it('仅有原料管理查看权限时展开产品组，并可进入原料管理而不跳转无权产品列表', async () => {
    const { auth, router } = await setup()
    auth.user = { ...auth.user!, username: 'material-catalog-reader', is_superuser: false,
      permissions: ['material_catalog.view_materialcatalog'] }
    await nextTick()
    const navigate = vi.spyOn(router, 'push')
    await group('product').trigger('click')
    await flushPromises()
    expect(navigate).not.toHaveBeenCalled()
    expect(router.currentRoute.value.name).toBe('workshop-metalworking-plan')
    expect(panel().isVisible()).toBe(true)
    expect(panel().findAll('[data-menu-key]').map(item => item.attributes('data-menu-key'))).toEqual(['material-catalog'])
    const entry = panel().get('[data-menu-key="material-catalog"]')
    expect(entry.get('.app-sidebar__flyout-label').text()).toBe('原料管理')
    expect(entry.attributes('href')).toBe('/material-catalog')
    await entry.trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.name).toBe('material-catalog')
    expect(panel().isVisible()).toBe(false)
    expect(group('product').classes()).toContain('is-active')
  })

  it('宽菜单与一级入口垂直居中，靠近边缘时留在侧栏范围内', async () => {
    await setup()
    const sidebar = wrapper.get('.app-sidebar').element
    const warehouse = group('warehouse')
    vi.spyOn(sidebar, 'getBoundingClientRect').mockReturnValue({ top: 62 } as DOMRect)
    const triggerBox = vi.spyOn(warehouse.element, 'getBoundingClientRect').mockReturnValue({ top: 518, height: 64 } as DOMRect)
    const sidebarHeight = vi.spyOn(sidebar, 'clientHeight', 'get').mockReturnValue(1000)

    await warehouse.trigger('focus')
    const flyout = panel().element as HTMLElement
    vi.spyOn(flyout, 'offsetHeight', 'get').mockReturnValue(288)
    window.dispatchEvent(new Event('resize'))
    await nextTick()
    expect(flyout.style.top).toBe('344px')
    sidebarHeight.mockReturnValue(600)
    window.dispatchEvent(new Event('resize'))
    await nextTick()
    expect(flyout.style.top).toBe('312px')
    triggerBox.mockReturnValue({ top: 100, height: 64 } as DOMRect)
    await wrapper.get('.app-sidebar__scroll').trigger('scroll')
    expect(flyout.style.top).toBe('0px')

    await group('procurement').trigger('focus')
    expect(flyout.style.top).toBe('')
  })

  it('车间按四组显示入口，键盘先进入计划排产', async () => {
    await setup()
    await group('workshop').trigger('keydown', { key: 'ArrowRight' })
    expect(sectionLabels()).toEqual([
      ['计划与配置', ['计划排产', '作业计划', '材料跟踪', '生产配置']],
      ['委外跟进', ['委外加工', '喷塑收发', '外协收发', '布面跟踪单']],
      ['报工与工价', ['报工记录', '车间日报', '工价方案']],
      ['交仓记录', ['半成品入库记录', '成品入库记录']],
    ])
    expect(document.activeElement?.getAttribute('data-menu-key')).toBe('workshop-scheduling')
  })

  it.each<{
    scopes: AccessScope[]; unrestricted?: boolean; warehouseDuty?: boolean
    showScheduling: boolean; showWarehouse: boolean
  }>([
    { scopes: ['WORKSHOP'], showScheduling: false, showWarehouse: false },
    { scopes: ['MODULE'], showScheduling: true, showWarehouse: true },
    { scopes: ['MODULE', 'WORKSHOP'], showScheduling: true, showWarehouse: true },
    { scopes: ['WORKSHOP'], unrestricted: true, showScheduling: true, showWarehouse: true },
    { scopes: ['WORKSHOP'], warehouseDuty: true, showScheduling: false, showWarehouse: true },
  ])('车间侧栏按授权展示入口（显示排产 $showScheduling，显示仓库 $showWarehouse）', async ({
    scopes, unrestricted, warehouseDuty, showScheduling, showWarehouse,
  }) => {
    const { auth, router } = await setup()
    const permission = 'production_scheduling.view_productionschedule'
    auth.user = { ...auth.user!, is_superuser: false,
      permissions: [permission, 'workshop_reporting.view_workreport', 'material_issues.view_materialissue',
        'inventory.view_internalsemifinishedreceipt',
        ...(unrestricted ? ['production_scheduling.view_all_productionschedule'] : []),
        ...(warehouseDuty ? ['inventory.receive_material'] : [])],
      effective_access: { active: true, is_superuser: false, roles: [],
        actions: { [permission]: { scopes, sources: [] } }, legacy_sources: [], version: 'test' },
    }
    await router.push('/home')
    expect(wrapper.find('[data-menu-key="warehouse-management"]').exists()).toBe(showWarehouse)
    await group('workshop').trigger('click')
    expect(panel().find('[data-menu-key="workshop-scheduling"]').exists()).toBe(showScheduling)
    expect(panel().get('[data-menu-key="workshop-material-tracking"]').text()).toContain('材料跟踪')
    expect(panel().find('[data-menu-key="work-report-days"]').exists()).toBe(true)
    expect(panel().find('[data-menu-key="workshop-semi-receipt-records"]').exists()).toBe(true)
    expect(panel().find('[data-menu-key="workshop-finished-receipt-records"]').exists()).toBe(false)
    const plan = panel().get('[data-menu-key="workshop-internal-plan"]')
    expect(plan.get('.app-sidebar__flyout-label').text()).toBe('作业计划')
    await plan.trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.name).toBe('workshop-metalworking-plan')
  })

  it('仓库按四组显示入口，车间入库可直接打开记录', async () => {
    const { router } = await setup()
    await group('warehouse').trigger('keydown', { key: 'ArrowRight' })
    expect(sectionLabels()).toEqual([
      ['成品', ['成品汇总', '成品入库记录', '成品出库记录']],
      ['材料', ['材料汇总', '材料入库记录', '材料出库记录', '材料收发', '耗材管理']],
      ['采购收货', ['采购入库', '品质检验', '退货明细']],
      ['车间与委外', ['车间领料', '登记退料', '车间入库', '委外管理']],
    ])
    const inboundIcon = panel().get('[data-menu-key="purchase-receipt-records"] svg')
    expect(inboundIcon.find('rect').exists()).toBe(true)
    expect(inboundIcon.find('path.accent').exists()).toBe(true)
    expect(document.activeElement?.getAttribute('data-menu-key')).toBe('finished-goods-inventory')
    await panel().get('[data-menu-key="semi-receipt-records"]').trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.name).toBe('semi-receipt-records')
  })

  it('仓库按权限显示入口并省掉没有可见入口的组', async () => {
    const { auth, router } = await setup()
    auth.user = { ...auth.user!, is_superuser: false, permissions: ['inventory.view_material_receipt'] }
    await nextTick()
    await group('warehouse').trigger('focus')
    expect(sectionLabels()).toEqual([
      ['材料', ['材料入库记录', '材料出库记录']],
      ['采购收货', ['品质检验']],
    ])
    expect(panel().findAll('[data-menu-key]').map(item => item.attributes('data-menu-key'))).toEqual(['material-receipt-records', 'material-outbound-records', 'purchase-receipt-records'])
    expect(router.currentRoute.value.name).toBe('workshop-metalworking-plan')
  })

  it('仅有供应商查看权时，采购下只显示供应商', async () => {
    const { auth, router } = await setup()
    auth.user = { ...auth.user!, username: 'supplier-reader', is_superuser: false,
      permissions: ['procurement.view_supplier'] }
    await nextTick()
    await group('procurement').trigger('click')
    expect(panel().findAll('[data-menu-key]').map(item => item.attributes('data-menu-key'))).toEqual(['suppliers'])
    await panel().get('[data-menu-key="suppliers"]').trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.name).toBe('suppliers')
    expect(group('procurement').classes()).toContain('is-active')
  })

  it.each([
    ['outsourcing.confirm_dispatch_outsourcingorder', true],
    ['outsourcing.confirm_return_outsourcingorder', true],
    ['material_issues.create_metalprocessingoriginalhandoff', false],
    ['material_issues.confirm_metalprocessingexternalhandoff', false],
  ] as const)('仅有委外操作权限 %s 时可以从仓库进入委外管理', async (permission, movementAccess) => {
    const { auth } = await setup()
    auth.user = { ...auth.user!, username: 'warehouse-receiver', is_superuser: false,
      permissions: [permission] }
    await nextTick()
    await group('warehouse').trigger('focus')
    expect(panel().findAll('[data-menu-key]').map(item => item.attributes('data-menu-key'))).toEqual(['warehouse-outsourcing'])
    expect(wrapper.find('[data-menu-key="workshop-management"]').exists()).toBe(movementAccess)
    if (movementAccess) {
      await group('workshop').trigger('focus')
      expect(panel().findAll('[data-menu-key]').map(item => item.attributes('data-menu-key'))).toEqual(['workshop-outsourcing-movements'])
    }
  })

  it('进入子页面仍默认收起，一级名称精简且唯一', async () => {
    await setup()
    expect(panel().exists()).toBe(false)
    expect(wrapper.findAll('.app-sidebar__menu-label').map(item => item.text())).toEqual(
      ['工作台', '获客', '客户', '样品', '产品', '生产', '采购', '车间', '仓库', '财务', '行政', '看板', '配置'],
    )
    expect(group('workshop').classes()).toContain('is-active')
  })

  it('短暂经过不弹出，停留后只显示对应的一个面板', async () => {
    await setup()
    await group('customer').trigger('mouseenter')
    await advance(50)
    await wrapper.get('nav').trigger('mouseleave')
    await advance(300)
    expect(panel().exists()).toBe(false)
    await group('workshop').trigger('mouseenter')
    await advance(100)
    expect(panel().isVisible()).toBe(true)
    expect(panel().attributes('data-flyout-menu-key')).toBe('workshop-management')
    expect(panel().findAll('[data-menu-key]')).toHaveLength(secondaryIconKeys['workshop-management']!.length)
  })

  it('跨入二级栏取消关闭，离开整个导航后收起', async () => {
    await setup()
    await group('workshop').trigger('mouseenter')
    await advance(100)
    await wrapper.get('nav').trigger('mouseleave')
    await advance(80)
    await panel().trigger('mouseenter')
    await advance(200)
    expect(panel().isVisible()).toBe(true)
    await wrapper.get('nav').trigger('mouseleave')
    await advance(160)
    expect(panel().isVisible()).toBe(false)
  })

  it('快速切换只打开最后一组，路由变化后关闭', async () => {
    const { router } = await setup()
    await group('customer').trigger('mouseenter')
    await advance(40)
    await group('workshop').trigger('mouseenter')
    await advance(100)
    expect(wrapper.findAll('[data-sidebar-flyout]')).toHaveLength(1)
    expect(panel().attributes('data-flyout-menu-key')).toBe('workshop-management')
    await router.push('/customers')
    expect(panel().isVisible()).toBe(false)
    expect(group('customer').classes()).toContain('is-active')
  })

  it('键盘可展开且 Esc 收起，不开放项没有假链接', async () => {
    await setup()
    await group('customer').trigger('keydown', { key: 'ArrowRight' })
    expect(panel().isVisible()).toBe(true)
    const disabled = panel().get('[data-menu-key="analytics"]')
    expect(disabled.attributes('aria-disabled')).toBe('true')
    expect(disabled.attributes('href')).toBeUndefined()
    await wrapper.get('nav').trigger('keydown', { key: 'Escape' })
    expect(panel().isVisible()).toBe(false)
  })

  it('权限刷新后移除失去权限的组并关闭其面板', async () => {
    const { auth } = await setup()
    await group('workshop').trigger('mouseenter')
    await advance(100)
    vi.restoreAllMocks()
    auth.user = { ...auth.user!, username: 'operator', is_superuser: false, permissions: [] }
    await nextTick()
    expect(wrapper.find('[data-menu-key="workshop-management"]').exists()).toBe(false)
    expect(panel().exists()).toBe(false)
    expect(wrapper.find('[data-menu-key="access-management"]').exists()).toBe(false)
    expect(wrapper.find('[data-menu-key="settings"]').exists()).toBe(true) // 已登录用户仍可进入界面主题及个人邮箱配置。
  })

  it('权限和企微不再独立占用侧栏，唯一配置入口进入卡片首页', async () => {
    const { auth, router } = await setup()
    expect(wrapper.findAll('.app-sidebar__footer-link')).toHaveLength(1)
    expect(wrapper.find('[data-menu-key="access-management"]').exists()).toBe(false)
    expect(wrapper.find('[data-menu-key="wecom-settings"]').exists()).toBe(false)
    expect(wrapper.get('[data-menu-key="settings"]').attributes('href')).toBe('/settings')
    await wrapper.get('[data-menu-key="settings"]').trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.name).toBe('system-settings')
    expect(wrapper.get('[data-menu-key="settings"]').attributes('aria-current')).toBe('page')

    auth.user = { ...auth.user!, is_superuser: false, permissions: [] }
    await nextTick()
    expect(wrapper.findAll('.app-sidebar__footer-link')).toHaveLength(1)
    expect(wrapper.find('[data-menu-key="access-management"]').exists()).toBe(false)
    expect(wrapper.find('[data-menu-key="wecom-settings"]').exists()).toBe(false)
  })

  it.each([
    [true, false, false, ['employee-list']],
    [false, true, false, ['attendance-workbench']],
    [false, false, true, ['payroll-profiles', 'factory-payroll']],
    [true, true, false, ['employee-list', 'attendance-workbench']],
    [true, false, true, ['employee-list', 'payroll-profiles', 'factory-payroll']],
    [false, true, true, ['attendance-workbench', 'payroll-profiles', 'factory-payroll']],
    [true, true, true, ['employee-list', 'attendance-workbench', 'payroll-profiles', 'factory-payroll']],
    [false, false, false, []],
  ] as const)('独立显示行政菜单 目录%s 考勤%s 工资%s', async (directory, attendance, payroll, expected) => {
    const { auth } = await setup()
    auth.user = { ...auth.user!, username: 'employee-reader', is_superuser: false,
      permissions: [
        ...(attendance ? ['attendance.view_attendance'] : []),
        ...(payroll ? ['attendance.view_payroll'] : []),
      ],
      effective_access: { active: true, is_superuser: false, roles: [], legacy_sources: [], version: 'menu-test',
        actions: directory ? {
          'access_control.manage_accounts': { scopes: ['MODULE'], sources: [{ type: 'ROLE', scope: 'MODULE', role_id: 'role' }] },
        } : {} },
    }
    await nextTick()
    expect(wrapper.find('.app-sidebar__footer [data-menu-key="wecom-attendance"]').exists()).toBe(false)
    if (!expected.length) {
      expect(wrapper.find('[data-menu-key="employee-management"]').exists()).toBe(false)
      return
    }
    await group('employee').trigger('focus')
    expect(panel().findAll('[data-menu-key]').map(item => item.attributes('data-menu-key'))).toEqual(expected)
  })

  it.each([
    ['attendance.view_attendance', 'attendance-workbench'],
    ['attendance.view_payroll', 'payroll-profiles'],
    ['attendance.view_payroll', 'factory-payroll'],
  ])('只有 %s 权限时可进入 %s 并保留行政菜单选中状态', async (permission, routeName) => {
    const { auth, router } = await setup()
    auth.user = { ...auth.user!, username: 'employee-reader', is_superuser: false, permissions: [permission] }
    await nextTick()
    await group('employee').trigger('click')
    await panel().get(`[data-menu-key="${routeName}"]`).trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.name).toBe(routeName)
    expect(group('employee').classes()).toContain('is-active')
  })

  it('卸载时清除尚未触发的悬停计时器', async () => {
    await setup()
    await group('workshop').trigger('mouseenter')
    wrapper.unmount()
    expect(vi.getTimerCount()).toBe(0)
  })

  it('键盘焦点移到导航外时关闭二级栏', async () => {
    await setup()
    await group('workshop').trigger('focus')
    expect(panel().isVisible()).toBe(true)
    await wrapper.get('nav').trigger('focusout', { relatedTarget: document.body })
    expect(panel().isVisible()).toBe(false)
  })
})

describe('独立演示看板路由', () => {
  it.each(boardEntries)('%s 可按真实地址解析、要求登录并排除 ERP 外壳及页签', (name, path) => {
    const resolved = applicationRouter.resolve(path)
    expect(resolved.name).toBe(name)
    expect(resolved.meta.requiresAuth).toBe(true)
    expect(resolved.meta.layout).toBeUndefined()
    expect(createPageTab(resolved)).toBeNull()
  })
})

describe('行政菜单路由', () => {
  it('已移除旧版企微考勤入口', () => {
    expect(applicationRouter.hasRoute('wecom-attendance')).toBe(false)
  })

  it.each([
    ['/employees', 'employee-list', 'employee-list', '员工管理'],
    ['/attendance/workbench', 'attendance-workbench', 'attendance-workbench', '考勤月表'],
    ['/payroll/profiles', 'payroll-profiles', 'payroll-profiles', '薪资档案'],
    ['/payroll', 'factory-payroll', 'factory-payroll', '工资管理'],
    ['/work-journals', 'work-journals', 'work-journals', '工作日志'],
    ['/settings/wecom', 'wecom-settings', 'settings', '企业微信管理'],
  ])('%s 仍可解析并生成独立业务页签', (path, name, activeMenu, title) => {
    const resolved = applicationRouter.resolve(path)
    expect(resolved.name).toBe(name)
    expect(resolved.meta.requiresAuth).toBe(true)
    expect(resolved.meta.activeMenu).toBe(activeMenu)
    expect(createPageTab(resolved)?.title).toBe(title)
    expect(createPageTab(resolved)?.fullPath).toBe(path)
  })
})

describe('系统配置路由兼容', () => {
  it.each(settingsEntries)('%s 保留真实地址 %s 并选中唯一配置菜单', (name, path) => {
    const resolved = applicationRouter.resolve(path)
    expect(resolved.name).toBe(name)
    expect(resolved.meta.requiresAuth).toBe(true)
    expect(resolved.meta.activeMenu).toBe('settings')
  })
})

describe('材料收发旧路由兼容', () => {
  it.each([
    ['/inventory/material-inbounds', 'material-inbound-details', '收发记录'],
    ['/inventory/materials/inbound', 'manual-material-inbound', '材料收发'],
  ])('%s 保留地址并使用材料收发菜单上下文', (path, name, title) => {
    const resolved = applicationRouter.resolve(path)
    expect(resolved.name).toBe(name)
    expect(resolved.meta.activeMenu).toBe(name === 'material-inbound-details' ? 'material-inbound-records' : 'material-transfers')
    expect(createPageTab(resolved)?.title).toBe(title)
  })
})

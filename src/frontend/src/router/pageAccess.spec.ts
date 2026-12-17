import { describe, expect, it } from 'vitest'
import { sidebarMenuItems } from '@/config/sidebarMenu'
import { canOpenMenu, canOpenPage, type PageAccessReader } from './pageAccess'

function reader(permissions: string[] = [], superuser = false): PageAccessReader {
  return { user: { is_superuser: superuser }, canReadAccessDirectory: superuser, hasPermission: code => permissions.includes(code) }
}

function followedReader(permissions: string[]): PageAccessReader {
  const auth = reader(permissions)
  auth.user!.effective_access = { active: true, is_superuser: false, roles: [], legacy_sources: [], version: 'v1', actions: {} }
  for (const permission of permissions) {
    auth.user!.effective_access.actions[permission] = { scopes: ['FOLLOWED'], sources: [{ type: 'ROLE', scope: 'FOLLOWED' }] }
  }
  return auth
}

describe('岗位菜单与独立页面权限', () => {
  it('车间入库只有同时具备查看、确认和直接入库权限的仓管能直接办，无需排产权限', () => {
    const permissions = ['view', 'confirm', 'direct'].map(action => `inventory.${action}_internalsemifinishedreceipt`)
    for (const missing of permissions) {
      expect(canOpenPage('direct-semi-receipt', reader(permissions.filter(item => item !== missing)))).toBe(false)
    }
    expect(canOpenPage('direct-semi-receipt', reader(permissions))).toBe(true)
    expect(canOpenPage('direct-semi-receipt', reader([], true))).toBe(true)
  })
  it('仓库直接领料要同时具备列表查看与直接发料权限，普通审核不等于直接办理', () => {
    const view = 'material_issues.view_materialissue'
    const direct = 'material_issues.direct_materialissue'
    const key = 'material-issue-direct-new'
    expect(canOpenPage(key, reader([view, 'material_issues.review_materialissue']))).toBe(false)
    expect(canOpenPage(key, reader([direct]))).toBe(false)
    expect(canOpenPage(key, followedReader([view, direct]))).toBe(false)
    expect(canOpenPage(key, reader([view, direct]))).toBe(true)
  })
  it('工作日志独立授权，不能由考勤、企微管理或报工获取', () => {
    const menu = sidebarMenuItems.find(item => item.key === 'employee-management')!.children!
      .find(item => item.key === 'work-journals')!
    for (const permissions of [[], ['attendance.view_attendance', 'access_control.manage_wecom', 'workshop_reporting.view_workreport']]) {
      expect(canOpenMenu(menu, reader(permissions))).toBe(false)
      expect(canOpenPage('work-journals', reader(permissions))).toBe(false)
    }
    expect(canOpenPage('work-journals', reader(['wecom.view_workjournal']))).toBe(true)
  })
  it('仓管按任职进入工作台，仅持有库存查看权的其他岗位不开放', () => {
    const auth = followedReader(['inventory.view_materialinbound'])
    expect(canOpenPage('warehouse-workbench', auth)).toBe(false)
    expect(canOpenPage('warehouse-webview', auth)).toBe(false)
    auth.user!.effective_access!.roles.push({ id: 'warehouse', code: 'WAREHOUSE_KEEPER', name: '仓管' })
    expect(canOpenPage('warehouse-workbench', auth)).toBe(true)
    expect(canOpenPage('warehouse-webview', auth)).toBe(true)
    expect(canOpenPage('warehouse-workbench', reader([], true))).toBe(true)
  })
  it('跟单工作台按有效岗位和生产任务查看权开放', () => {
    const key = 'merchandiser-workbench'
    const task = 'production_tasks.view_productiontask'
    const auth = followedReader([task])
    expect(canOpenPage(key, auth)).toBe(false)
    auth.user!.effective_access!.roles.push({ id: 'role-1', code: 'MERCHANDISER', name: '跟单' })
    expect(canOpenPage(key, auth)).toBe(true)
    auth.hasPermission = () => false
    expect(canOpenPage(key, auth)).toBe(false)
    expect(canOpenPage(key, reader([], true))).toBe(true)
  })
  it('车间入库使用半成品入库查看权，跟单角色保留关联记录入口', () => {
    const key = 'semi-receipt-records'
    const item = sidebarMenuItems.flatMap(group => group.children ?? [group]).find(item => item.key === key)!
    const permission = 'inventory.view_internalsemifinishedreceipt'
    for (const [auth, showMenu, openRecords] of [
      [reader(['inventory.view_materialinbound']), false, false],
      [reader([permission]), true, true],
      [followedReader([permission]), false, true],
    ] as const) {
      expect(canOpenMenu(item, auth)).toBe(showMenu)
      expect(canOpenPage(key, auth)).toBe(openRecords)
    }
  })
  it('材料收发使用收货权限，收发记录查看权限独立保留', () => {
    const item = sidebarMenuItems.flatMap(group => group.children ?? [group]).find(item => item.key === 'material-transfers')!
    expect(item?.label).toBe('材料收发')
    const viewer = reader(['inventory.view_material_receipt'])
    const receiver = reader(['inventory.receive_material'])
    expect(canOpenMenu(item, viewer)).toBe(false)
    expect(canOpenPage('material-transfers', viewer)).toBe(false)
    expect(canOpenPage('material-inbound-records', viewer)).toBe(true)
    expect(canOpenMenu(item, receiver)).toBe(true)
    expect(canOpenPage('material-transfers', receiver)).toBe(true)
  })
  it('采购入库记录允许仓管、品质和独立记录查看权限，跟单继续走关联单据', () => {
    const key = 'purchase-receipt-records'
    const warehouse = sidebarMenuItems.find(item => item.key === 'warehouse-management')!
    const item = warehouse.children!.find(item => item.key === key)!
    for (const permission of ['inventory.receive_material', 'inventory.quality_confirm_material', 'inventory.view_material_receipt']) {
      expect(canOpenMenu(item, reader([permission]))).toBe(true)
      expect(canOpenPage(key, reader([permission]))).toBe(true)
      expect(canOpenPage(key, followedReader([permission]))).toBe(false)
    }
    expect(canOpenPage(key, reader())).toBe(false)
  })
  it('仅跟单范围保留旧明细深链但不开放一般入库菜单，兼岗仍独立生效', () => {
    const permission = 'inventory.receive_material'
    const auth = followedReader([permission])
    const item = sidebarMenuItems.flatMap(group => group.children ?? [group]).find(item => item.key === 'material-transfers')!
    expect(canOpenMenu(item, auth)).toBe(false)
    expect(canOpenPage('material-transfers', auth)).toBe(false)
    auth.user!.effective_access!.actions[permission]!.scopes.push('MODULE')
    expect(canOpenMenu(item, auth)).toBe(true)
    expect(canOpenPage('material-transfers', auth)).toBe(true)
  })
  it.each(['outsourcing.view_outsourcingqualityreceipt', 'outsourcing.confirm_outsourcingqualityreceipt'])(
    '外发检验权限 %s 可单独进入品质检验，无法进入采购入库', permission => {
      const auth = reader([permission])
      expect(canOpenPage('purchase-receipt-records', auth)).toBe(true)
      expect(canOpenPage('purchase-inbounds', auth)).toBe(false)
      expect(canOpenPage('purchase-receipt-records', followedReader([permission]))).toBe(false)
    },
  )
  it('采购保留自己的退货记录，但不显示仓库菜单或进入仓库退货页', () => {
    const auth = reader([
      'procurement.view_purchaseorder', 'procurement.add_purchaseorder', 'procurement.submit_purchaseorder',
      'access_control.confirm_purchasereturn', 'access_control.complete_purchasereturn',
    ])
    const warehouse = sidebarMenuItems.find(item => item.key === 'warehouse-management')!
    expect(warehouse.children!.filter(item => canOpenMenu(item, auth))).toEqual([])
    expect(canOpenPage('purchase-returns', auth)).toBe(false)
    expect(canOpenPage('purchase-orders', auth)).toBe(true)
    expect(canOpenPage('purchase-return-records', auth)).toBe(true)
  })
  it.each(['inventory.receive_material', 'inventory.quality_confirm_material'])('仓管和品质保留仓库退货只读入口：%s', permission => {
    expect(canOpenPage('purchase-returns', reader([permission]))).toBe(true)
    expect(canOpenPage('purchase-return-records', reader([permission]))).toBe(false)
  })
  it('采购来源选择不要求任务或 BOM 独立页面权限', () => {
    const auth = reader(['procurement.add_purchaseorder'])
    expect(canOpenPage('purchase-order-create', auth)).toBe(true)
    for (const page of ['production-tasks', 'production-task-detail', 'boms', 'bom-preview', 'products', 'raw-materials', 'product-catalog', 'material-catalog']) {
      expect(canOpenPage(page, auth), page).toBe(false)
    }
    expect(canOpenPage('purchase-order-create', reader(['procurement.view_purchaseorder']))).toBe(false)
  })
  it('PMC 独立计划权限允许进入编辑页，不能创建生产任务', () => {
    const auth = reader(['production_tasks.view_productiontask', 'access_control.edit_productionplan'])
    expect(canOpenPage('production-task-edit', auth)).toBe(true)
    expect(canOpenPage('production-task-create', auth)).toBe(false)
  })
  it('仅跟单范围可读关联记录但不开放全部库存菜单', () => {
    const auth = reader(['inventory.view_materialinbound', 'inventory.view_finishedgoodsreceipt'])
    auth.user!.effective_access = { active: true, is_superuser: false, roles: [], legacy_sources: [], version: 'v1', actions: {
      'inventory.view_materialinbound': { scopes: ['FOLLOWED'], sources: [{ type: 'ROLE', scope: 'FOLLOWED' }] },
      'inventory.view_finishedgoodsreceipt': { scopes: ['FOLLOWED'], sources: [{ type: 'ROLE', scope: 'FOLLOWED' }] },
    } }
    expect(canOpenPage('material-inventory', auth)).toBe(false)
    expect(canOpenPage('finished-goods-inventory', auth)).toBe(false)
    auth.user!.effective_access.actions['inventory.view_materialinbound']!.scopes.push('MODULE')
    expect(canOpenPage('material-inventory', auth)).toBe(true)
  })
  it('丝印专权可进入委外加工，建单和本人详情仍需专权', () => {
    const follower = followedReader(['outsourcing.manage_cutpieceprinting'])
    const workshop = reader(['outsourcing.view_outsourcingorder', 'outsourcing.add_outsourcingorder'])
    const items = sidebarMenuItems.flatMap(group => group.children ?? [group])
    expect(items.some(item => item.key === 'cut-piece-printing')).toBe(false)
    const menu = items.find(item => item.key === 'workshop-outsourcing')!
    expect(canOpenMenu(menu, follower)).toBe(true)
    expect(canOpenPage('workshop-outsourcing', follower)).toBe(true)
    expect(canOpenPage('workshop-sewing-tracking', follower)).toBe(true)
    expect(canOpenPage('workshop-outsourcing-movements', follower)).toBe(true)
    expect(canOpenPage('workshop-powder-coating', follower)).toBe(false)
    for (const route of ['cut-piece-printing-new', 'cut-piece-printing-detail']) {
      expect(canOpenPage(route, follower)).toBe(true)
      expect(canOpenPage(route, workshop)).toBe(false)
    }
  })
  it('仅跟单范围保留任务关联读取，不开放领料和委外独立菜单或列表', () => {
    const auth = followedReader([
      'production_tasks.view_productiontask', 'material_issues.view_materialissue',
      'outsourcing.view_outsourcingorder', 'material_issues.view_metalprocessingsource',
    ])
    for (const key of ['material-issues', 'workshop-outsourcing', 'workshop-powder-coating', 'workshop-outsourcing-movements', 'sewing-outsourcing-workbench', 'workshop-sewing-tracking']) {
      const item = sidebarMenuItems.flatMap(group => group.children ?? [group]).find(item => item.key === key)!
      expect(canOpenMenu(item, auth), key).toBe(false)
      expect(canOpenPage(key, auth), key).toBe(false)
    }
    expect(canOpenPage('production-task-detail', auth)).toBe(true)
    expect(canOpenPage('material-issue-detail', auth)).toBe(true)
    expect(canOpenPage('workshop-outsourcing-detail', auth)).toBe(true)
    expect(canOpenPage('workshop-outsourcing-tube-detail', auth)).toBe(true)
  })
  it.each([
    ['material_issues.view_materialissue', 'WORKSHOP', 'material-issues'],
    ['outsourcing.view_outsourcingorder', 'MODULE', 'workshop-outsourcing'],
    ['material_issues.view_metalprocessingsource', 'CRAFT', 'workshop-outsourcing'],
    ['outsourcing.view_outsourcingorder', 'MODULE', 'workshop-powder-coating'],
    ['material_issues.view_metalprocessingsource', 'CRAFT', 'workshop-powder-coating'],
  ] as const)('兼岗的独立 %s %s 授权仍可进入 %s', (permission, scope, page) => {
    const auth = followedReader(['material_issues.view_materialissue', 'outsourcing.view_outsourcingorder', 'material_issues.view_metalprocessingsource'])
    auth.user!.effective_access!.actions[permission]!.scopes.push(scope)
    auth.user!.effective_access!.actions[permission]!.sources.push({ type: 'ROLE', scope })
    expect(canOpenPage(page, auth)).toBe(true)
  })
  it('真实旧授权继续独立生效，不被跟单范围遮掉', () => {
    const auth = followedReader(['material_issues.view_materialissue'])
    auth.user!.effective_access!.legacy_sources.push({ type: 'DIRECT', permission: 'material_issues.view_materialissue' })
    expect(canOpenPage('material-issues', auth)).toBe(true)
  })
  it.each([
    { permissions: ['procurement.view_purchaseorder'], expected: [true, false, false, false] },
    { permissions: ['inventory.receive_material'], expected: [false, true, true, false] },
    { permissions: ['inventory.quality_confirm_material'], expected: [false, true, false, true] },
    { permissions: ['procurement.view_purchaseorder', 'inventory.receive_material', 'inventory.quality_confirm_material'], expected: [true, true, true, true] },
  ])('采购和仓库详情及作业入口按实际权限分开：$permissions', ({ permissions, expected }) => {
    const auth = reader(permissions)
    const pages = ['purchase-order-detail', 'purchase-inbound-detail', 'material-purchase-inbound', 'material-quality-confirmation']
    expect(canOpenPage('material-purchase-direct-inbound', auth)).toBe(expected[2])
    expect(canOpenPage('material-purchase-direct-inbound', reader([], true))).toBe(true)
    expect(pages.map(page => canOpenPage(page, auth))).toEqual(expected)
    for (const page of pages) expect(canOpenPage(page, reader([], true)), page).toBe(true)
  })
  it('本轮不改变看板入口', () => {
    for (const page of ['production-line-board', 'warehouse-board', 'production-progress-board', 'production-board']) {
      expect(canOpenPage(page, reader()), page).toBe(true)
    }
  })
  it('无销售权限不会因旧销售开关未启用而显示销售订单', () => {
    const item = sidebarMenuItems.flatMap(group => group.children ?? [group]).find(item => item.key === 'sales-orders')!
    expect(canOpenMenu(item, reader())).toBe(false)
    expect(canOpenMenu(item, reader(['sales_orders.view_salesorder']))).toBe(true)
  })
  it('生产总览跟随业务读取权，真实超级管理员可访问所有可用页面', () => {
    expect(canOpenPage('production-overview', reader())).toBe(false)
    expect(canOpenPage('production-overview', reader(['production_tasks.view_productiontask']))).toBe(true)
    expect(canOpenPage('bom-edit', reader([], true))).toBe(true)
  })

  it('员工或工序查看权即可进入生产配置的侧栏和页面', () => {
    const item = sidebarMenuItems.find(group => group.key === 'workshop-management')!
      .children!.find(child => child.key === 'workshop-configuration')!
    expect(canOpenPage('workshop-configuration', reader())).toBe(false)
    for (const permission of ['workshop_config.view_workshopemployee', 'workshop_config.view_operation']) {
      const auth = reader([permission])
      expect(canOpenMenu(item, auth)).toBe(true)
      expect(canOpenPage('workshop-configuration', auth)).toBe(true)
    }
  })
})

import { describe, expect, it } from 'vitest'
import { notificationRoute } from './notificationTarget'

const id = '12345678-1234-1234-1234-123456789abc'
const target = { object_id: id, target_key: 'bom-detail', route_name: 'bom-preview', params: { bomId: id } }
describe('通知命名路由白名单', () => {
  it('厂长工作通知只进入对应的工作详情', () => {
    const work = { object_id: id, target_key: 'factory-work-detail', route_name: 'factory-work-detail', params: { id } }
    expect(notificationRoute('FACTORY_WORK', work)).toEqual({ name: 'factory-work-detail', params: { id } })
    expect(() => notificationRoute('FACTORY_WORK', { ...work, route_name: 'task-detail' })).toThrow()
    expect(() => notificationRoute('FACTORY_WORK', { ...work, object_id: '22222222-2222-2222-2222-222222222222' })).toThrow()
    expect(() => notificationRoute('FACTORY_WORK', { ...work, query: { redirect: '/settings' } })).toThrow()
  })
  it('客户回信只允许打开收到的邮件列表', () => {
    const reply = { ...target, target_key: 'outreach-inbound', route_name: 'outreach-inbound', params: {} }
    const code = 'OUTREACH_CUSTOMER_REPLIED'
    expect(notificationRoute(code, reply)).toEqual({ name: 'outreach-inbound', params: {} })
    expect(() => notificationRoute(code, { ...reply, route_name: 'outreach-search' })).toThrow()
    expect(() => notificationRoute(code, { ...reply, params: { id } })).toThrow()
    expect(() => notificationRoute(code, { ...reply, query: { redirect: '/settings' } })).toThrow()
  })
  it.each(['PURCHASE_TRACKING_RISK', 'PURCHASE_TRACKING_DIGEST'])('采购跟踪事件 %s 支持单行定位、历史和汇总入口', code => {
    const tracking = { ...target, target_key: 'purchase-tracking', route_name: 'purchase-tracking', params: {} }
    for (const tab of ['arrival', 'coverage']) {
      const query = { tab, production_task_id: id, row_key: `${tab}:${id}`, include_history: 'true' }
      const { tab: _tab, ...pageQuery } = query
      expect(notificationRoute(code, { ...tracking, query })).toEqual({ name: tab === 'coverage' ? 'purchase-alerts' : 'purchase-tracking', params: {}, query: pageQuery })
    }
    expect(notificationRoute(code, { ...tracking, query: {} })).toEqual({ name: 'purchase-tracking', params: {}, query: {} })
    for (const query of [{ tab: 'coverage' }, { tab: 'arrival', include_history: 'true' }, { include_history: 'true' }] as Record<string, string>[]) {
      const { tab: _tab, ...pageQuery } = query
      expect(notificationRoute(code, { ...tracking, query })).toEqual({ name: query.tab === 'coverage' ? 'purchase-alerts' : 'purchase-tracking', params: {}, query: pageQuery })
    }
  })
  it('采购跟踪不接受任意路由、附加参数或非法查询值', () => {
    const tracking = { ...target, target_key: 'purchase-tracking', route_name: 'purchase-tracking', params: {}, query: { tab: 'coverage', production_task_id: id, row_key: `coverage:${id}` } }
    const invalidTargets = [
      { ...tracking, target_key: 'role-policy' }, { ...tracking, route_name: 'settings-access' },
      { ...tracking, object_id: 'not-a-uuid' }, { ...tracking, params: { id } },
      { ...tracking, query: { ...tracking.query, redirect: '//evil.test' } },
      { ...tracking, query: { ...tracking.query, tab: 'unknown' } },
      { ...tracking, query: { ...tracking.query, production_task_id: 'not-a-uuid' } },
      { ...tracking, query: { ...tracking.query, row_key: '../outside' } },
      { ...tracking, query: { ...tracking.query, row_key: 'a'.repeat(241) } },
      { ...tracking, query: { ...tracking.query, include_history: 'false' } },
    ]
    for (const value of invalidTargets) expect(() => notificationRoute('PURCHASE_TRACKING_RISK', value)).toThrow()
    expect(() => notificationRoute('BOM_CONFIRMED', tracking)).toThrow()
  })
  it('岗位策略按服务端目标进入采购来源、当前跟单任务及财务列表', () => {
    const policy = { ...target, target_key: 'role-policy' }
    expect(notificationRoute('PRODUCTION_TASK_BOMS_CONFIRMED', { ...policy, route_name: 'purchase-order-create', params: {} }))
      .toEqual({ name: 'purchase-order-create', params: {}, query: { production_task_id: id } })
    expect(notificationRoute('ASSEMBLY_FINISHED_RECEIPT_CONFIRMED', { ...policy, route_name: 'production-task-detail', params: { taskId: id } })).toEqual({ name: 'production-task-detail', params: { taskId: id } })
    expect(notificationRoute('FINANCE_RECEIPT_CHANGED', { ...policy, route_name: 'finance-receipts', params: {} })).toEqual({ name: 'finance-receipts', params: {} })
    expect(notificationRoute('TUBE_OUTSOURCING_ORDER_CREATED', { ...policy, route_name: 'workshop-outsourcing-tube-detail', params: { id } }).name).toBe('workshop-outsourcing-tube-detail')
  })
  it('岗位新目标仍拒绝错配页面、额外参数和删除通知的伪造目标', () => {
    const policy = { ...target, target_key: 'role-policy' }
    expect(() => notificationRoute('PRODUCTION_TASK_UPDATED', policy)).toThrow()
    expect(() => notificationRoute('FINANCE_RECEIPT_CHANGED', { ...policy, route_name: 'finance-receipts', params: { id } })).toThrow()
    expect(() => notificationRoute('WORK_REPORT_DELETED', policy)).toThrow()
    expect(() => notificationRoute('OUTSOURCING_FACTORY_DISABLED', policy)).toThrow()
  })
  it('使用route_name而非语义target_key', () => {
    expect(notificationRoute('BOM_CONFIRMED', target)).toEqual({ name: 'bom-preview', params: { bomId: id } })
  })
  it('任务BOM聚合使用任务UUID并进入BOM列表，旧单BOM预览继续兼容', () => {
    expect(notificationRoute('PRODUCTION_TASK_BOMS_CONFIRMED', {
      object_id: id, target_key: 'task-boms', route_name: 'boms', params: {},
    })).toEqual({ name: 'boms', params: {} })
    expect(() => notificationRoute('PRODUCTION_TASK_BOMS_CONFIRMED', target)).toThrow()
    expect(() => notificationRoute('PRODUCTION_TASK_BOMS_CONFIRMED', {
      ...target, route_name: 'boms', params: { bomId: id },
    })).toThrow()
  })
  it.each([
    { ...target, route_name: 'https://evil.test/' },
    { ...target, route_name: 'settings-access' },
    { ...target, params: { bomId: '//evil.test' } },
    { ...target, params: { bomId: id, url: 'https://evil.test' } },
    { ...target, object_id: '事件编号' },
  ])('拒绝外部URL、任意路由和非法参数 %#', value => {
    expect(() => notificationRoute('BOM_CONFIRMED', value)).toThrow()
  })
  it('未知事件、尚未就绪半成品事件不可跳转', () => {
    expect(() => notificationRoute('UNKNOWN', target)).toThrow()
    expect(() => notificationRoute('SEMI_FINISHED_RECEIPT_SUBMITTED', target)).toThrow()
    expect(() => notificationRoute('__proto__', target)).toThrow()
  })
  it('入库成功指向真实记录列表，装配事件由前端固定构造记录页签', () => {
    const semi = { ...target, route_name: 'semi-receipt-records', params: {} }
    expect(notificationRoute('INTERNAL_SEMI_RECEIPT_CONFIRMED', semi)).toEqual({ name: semi.route_name, params: {} })
    const assembly = { ...target, route_name: 'finished-goods-inventory', params: {} }
    expect(notificationRoute('ASSEMBLY_FINISHED_RECEIPT_CONFIRMED', assembly)).toEqual({ name: assembly.route_name, params: {}, query: { tab: 'records' } })
    expect(() => notificationRoute('INTERNAL_SEMI_RECEIPT_CONFIRMED', { ...semi, params: { receiptId: id } })).toThrow()
    expect(() => notificationRoute('ASSEMBLY_FINISHED_RECEIPT_CONFIRMED', { ...assembly, params: { receiptId: id } })).toThrow()
    expect(() => notificationRoute('ASSEMBLY_FINISHED_RECEIPT_CONFIRMED', { ...assembly, object_id: 'not-a-uuid' })).toThrow()
    expect(() => notificationRoute('ASSEMBLY_FINISHED_RECEIPT_CONFIRMED', semi)).toThrow()
  })
  it('出库成功只接受真实出库详情；所有消息输入均不得附加query', () => {
    const outbound = { ...target, route_name: 'finished-goods-outbound-detail', params: { outboundId: id } }
    expect(notificationRoute('FINISHED_GOODS_OUTBOUND_CONFIRMED', outbound)).toEqual({ name: outbound.route_name, params: { outboundId: id } })
    expect(() => notificationRoute('FINISHED_GOODS_OUTBOUND_CONFIRMED', { ...outbound, params: { receiptId: id } })).toThrow()
    const forgedBom = { ...target, query: { tab: 'records' } }
    const forgedAssembly = { ...target, route_name: 'finished-goods-inventory', params: {}, query: { tab: 'records' } }
    expect(() => notificationRoute('BOM_CONFIRMED', forgedBom)).toThrow()
    expect(() => notificationRoute('ASSEMBLY_FINISHED_RECEIPT_CONFIRMED', forgedAssembly)).toThrow()
  })
  it.each([
    ['SAMPLE_EFFECTIVE', 'sample-detail'], ['SAMPLE_RETURNED', 'sample-detail'],
    ['SAMPLE_REQUIREMENTS_COMPLETED', 'sample-material-detail'], ['SAMPLE_MATERIALS_SUBMITTED', 'sample-warehouse-review'],
    ['SAMPLE_MATERIAL_SHORTAGE', 'sample-material-detail'], ['SAMPLE_MATERIALS_AVAILABLE', 'sample-material-issue'],
    ['SAMPLE_MATERIAL_ISSUE_SUBMITTED', 'sample-material-issue-confirm'], ['SAMPLE_MATERIAL_ISSUED', 'sample-detail'],
    ['SAMPLE_PRODUCTION_READY', 'sample-detail'],
  ])('打样事件%s只进入已登记的真实样品页面', (code, route) => {
    const sampleId = 'abcdef12-1234-1234-1234-123456789abc'
    expect(notificationRoute(code!, { ...target, route_name: route!, params: { sampleId } })).toEqual({ name: route, params: { sampleId } })
    expect(() => notificationRoute(code!, { ...target, route_name: 'material-issue-detail', params: { issueId: id } })).toThrow()
  })
  it('委外通知只进入管材外发单页面，已退役的通用委外目标一律拒绝', () => {
    const regular = { ...target, route_name: 'warehouse-outsourcing-detail', params: { orderId: id } }
    const tube = { ...regular, route_name: 'warehouse-outsourcing-tube-detail', params: { id } }
    expect(notificationRoute('TUBE_OUTSOURCING_ORDER_CREATED', tube).name).toBe(tube.route_name)
    expect(() => notificationRoute('OUTSOURCING_ORDER_CREATED', regular)).toThrow()
    expect(() => notificationRoute('OUTSOURCING_ORDER_CREATED', tube)).toThrow()
    expect(() => notificationRoute('TUBE_OUTSOURCING_ORDER_CREATED', regular)).toThrow()
    expect(() => notificationRoute('OUTSOURCING_LOSS_RECORDED', { ...target, route_name: 'workshop-outsourcing-detail', params: { orderId: id } })).toThrow()
    expect(() => notificationRoute('OUTSOURCING_RECONCILED', tube)).toThrow()
    const policy = { ...target, target_key: 'role-policy' }
    expect(() => notificationRoute('COATING_REWORK_READY', { ...policy, route_name: 'warehouse-outsourcing-rework-detail', params: { orderId: id } })).toThrow()
    expect(() => notificationRoute('OUTSOURCING_RETURN_CONFIRMED', { ...policy, route_name: 'warehouse-outsourcing-detail', params: { orderId: id } })).toThrow()
    expect(notificationRoute('OUTSOURCING_RETURN_CONFIRMED', { ...policy, route_name: 'warehouse-outsourcing-tube-detail', params: { id } }).name).toBe('warehouse-outsourcing-tube-detail')
  })
  it('旧管材通知兼容车间直交入口，旧管材参数严格保留对应对象', () => {
    for (const params of [{ id }, { orderId: id }] as Record<string, string>[]) {
      expect(notificationRoute('TUBE_OUTSOURCING_ORDER_CREATED', {
        ...target, route_name: 'workshop-outsourcing-tube-detail', params,
      })).toEqual({ name: 'workshop-outsourcing-tube-detail', params: { id } })
    }
    for (const params of [{ orderId: id }, { id, orderId: id }, { id, url: 'https://evil.test' }] as Record<string, string>[]) {
      expect(() => notificationRoute('TUBE_OUTSOURCING_ORDER_CREATED', {
        ...target, route_name: 'warehouse-outsourcing-tube-detail', params,
      })).toThrow()
    }
    const forgedTube = {
      ...target, route_name: 'workshop-outsourcing-tube-detail', params: { id }, query: { source: 'RAW_PIPE' },
    }
    expect(() => notificationRoute('TUBE_OUTSOURCING_ORDER_CREATED', forgedTube)).toThrow()
  })
  it('更正使用固定目标，已退役的管材少回通知及删除知悉拒绝任何伪造目标', () => {
    expect(notificationRoute('WORK_REPORT_CORRECTED', { ...target, route_name: 'work-report-day-detail', params: { productionDate: '2026-10-21' } }).name).toBe('work-report-day-detail')
    for (const params of [{ id }, { orderId: id }] as Record<string, string>[]) {
      expect(() => notificationRoute('TUBE_OUTSOURCING_SHORTAGE_RECORDED', { ...target, route_name: 'workshop-outsourcing-tube-detail', params })).toThrow()
      expect(() => notificationRoute('TUBE_OUTSOURCING_SHORTAGE_RECORDED', { ...target, target_key: 'role-policy', route_name: 'workshop-outsourcing-tube-detail', params })).toThrow()
    }
    expect(() => notificationRoute('WORK_REPORT_DELETED', target)).toThrow()
  })
  it('检验目标参数允许采购单UUID而非到货UUID；日期路由严格校验', () => {
    expect(notificationRoute('MATERIAL_INSPECTION_CONFIRMED', { ...target, route_name: 'purchase-order-detail', params: { id } }).name).toBe('purchase-order-detail')
    const report = { ...target, route_name: 'work-report-day-detail', params: { productionDate: '2026-10-21' } }
    expect(notificationRoute('WORK_REPORT_SAVED', report).params.productionDate).toBe('2026-10-21')
    expect(() => notificationRoute('WORK_REPORT_SAVED', { ...report, params: { productionDate: '2026-02-30' } })).toThrow()
    expect(notificationRoute('MATERIAL_RECEIPT_RECORDED', { ...target, route_name: 'material-quality-confirmation', params: {} }))
      .toEqual({ name: 'material-quality-confirmation', params: {}, query: { receipt: id } })
  })
  it('企业智能体做完后台任务：打开“我的智能体”页，由它打开那个对话', () => {
    const notice = { ...target, target_key: 'assistant-conversation', route_name: 'assistant-mine', params: {} }
    expect(notificationRoute('ASSISTANT_TASK', notice)).toEqual({ name: 'assistant-mine', params: {}, query: { conversation: id } })
    expect(() => notificationRoute('ASSISTANT_TASK', { ...notice, route_name: 'finance-receipts' })).toThrow()
  })
  it('包材待办定位生产任务，包材风险进入相同采购范围', () => {
    const notice = { ...target, target_key: 'role-policy', route_name: 'packaging-purchase-create', params: {} }
    expect(notificationRoute('PACKAGING_BOMS_CONFIRMED', notice))
      .toEqual({ name: 'packaging-purchase-create', params: {}, query: { production_task_id: id } })
    const tracking = { ...target, target_key: 'purchase-tracking', route_name: 'purchase-tracking', params: {} }
    expect(notificationRoute('PURCHASE_TRACKING_RISK', { ...tracking, query: { tab: 'coverage', purchase_scope: 'PACKAGING' } }))
      .toEqual({ name: 'purchase-alerts', params: {}, query: { purchase_scope: 'PACKAGING' } })
    expect(() => notificationRoute('PURCHASE_TRACKING_RISK', { ...tracking, query: { purchase_scope: 'invalid' } })).toThrow()
  })
})

import type { NotificationTarget } from '@/types/notifications'

const uuid = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i
// 和后端固定事件登记表对应；target_key 是语义标识，不能当作路由名。
const routes: Record<string, [string, string?]> = {
  FACTORY_WORK: ['factory-work-detail', 'id'],
  OUTREACH_CUSTOMER_REPLIED: ['outreach-inbound'],
  PRODUCTION_TASK_CONFIRMED: ['production-task-detail', 'taskId'],
  BOM_CONFIRMED: ['bom-preview', 'bomId'],
  PRODUCTION_TASK_BOMS_CONFIRMED: ['boms'],
  PACKAGING_BOMS_CONFIRMED: ['packaging-purchase-create'],
  SUPPLIER_PURCHASE_SHEET_PUBLISHED: ['supplier-purchase-sheet-editor', 'id'],
  MATERIAL_RECEIPT_RECORDED: ['material-quality-confirmation'],
  MATERIAL_INSPECTION_CONFIRMED: ['purchase-order-detail', 'id'],
  PURCHASE_ORDER_COMPLETED: ['purchase-order-detail', 'id'],
  PRODUCTION_PLAN_CREATED: ['workshop-scheduling-detail', 'scheduleId'],
  MATERIAL_ISSUE_SUBMITTED: ['material-issue-detail', 'issueId'],
  INTERNAL_SEMI_RECEIPT_CONFIRMED: ['semi-receipt-records'],
  SEMI_FINISHED_RECEIPT_SUBMITTED: ['semi-receipt-records'],
  ASSEMBLY_FINISHED_RECEIPT_SUBMITTED: ['finished-goods-inventory'],
  ASSEMBLY_FINISHED_RECEIPT_CONFIRMED: ['finished-goods-inventory'],
  FINISHED_GOODS_OUTBOUND_CONFIRMED: ['finished-goods-outbound-detail', 'outboundId'],
  WAGE_SCHEME_SUBMITTED: ['wage-scheme-detail', 'schemeId'],
  WAGE_SCHEME_DECIDED: ['wage-scheme-detail', 'schemeId'],
  WORK_REPORT_SAVED: ['work-report-day-detail', 'productionDate'],
  WORK_REPORT_CORRECTED: ['work-report-day-detail', 'productionDate'],
  OUTSOURCING_LOSS_RECORDED: ['workshop-outsourcing-detail', 'orderId'],
  TUBE_OUTSOURCING_SHORTAGE_RECORDED: ['workshop-outsourcing-tube-detail', 'id'],
  OUTSOURCING_ORDER_CREATED: ['warehouse-outsourcing-detail', 'orderId'],
  TUBE_OUTSOURCING_ORDER_CREATED: ['warehouse-outsourcing-tube-detail', 'id'],
  SAMPLE_SUBMITTED: ['sample-detail', 'sampleId'],
  SAMPLE_EFFECTIVE: ['sample-detail', 'sampleId'],
  SAMPLE_RETURNED: ['sample-detail', 'sampleId'],
  SAMPLE_REQUIREMENTS_COMPLETED: ['sample-material-detail', 'sampleId'],
  SAMPLE_MATERIALS_SUBMITTED: ['sample-warehouse-review', 'sampleId'],
  SAMPLE_MATERIAL_SHORTAGE: ['sample-material-detail', 'sampleId'],
  SAMPLE_MATERIALS_AVAILABLE: ['sample-material-issue', 'sampleId'],
  SAMPLE_MATERIAL_ISSUE_SUBMITTED: ['sample-material-issue-confirm', 'sampleId'],
  SAMPLE_MATERIAL_ISSUED: ['sample-detail', 'sampleId'],
  SAMPLE_PRODUCTION_READY: ['sample-detail', 'sampleId'],
  SAMPLE_COMPLETED: ['sample-detail', 'sampleId'],
  SAMPLE_INVENTORY_RECEIVED: ['sample-inventory-receipt-detail', 'receiptId'],
}

// 已保存的旧通知保留原目标；管材车间直交的新通知也继续进入车间详情。
const compatibleRoutes: Record<string, string> = {
  OUTSOURCING_ORDER_CREATED: 'workshop-outsourcing-detail',
  TUBE_OUTSOURCING_ORDER_CREATED: 'workshop-outsourcing-tube-detail',
}

const taskTarget: [string, string] = ['production-task-detail', 'taskId']
const outsideTargets: Array<[string, string]> = [
  ['warehouse-outsourcing-detail', 'orderId'], ['workshop-outsourcing-detail', 'orderId'],
  ['warehouse-outsourcing-tube-detail', 'id'], ['workshop-outsourcing-tube-detail', 'id'],
]
// 新岗位策略逐收件人生成目标；仅允许已登记事件的有限页面组合。
const rolePolicyRoutes: Record<string, Array<[string, string?]>> = {
  PRODUCTION_TASK_UPDATED: [taskTarget], PRODUCTION_TASK_STATUS_CHANGED: [taskTarget], PRODUCTION_EXPENSE_CHANGED: [taskTarget],
  BOM_UPDATED: [['bom-preview', 'bomId']],
  PRODUCTION_TASK_BOMS_CONFIRMED: [['purchase-order-create'], taskTarget],
  MATERIAL_RECEIPT_RECORDED: [['purchase-order-detail', 'id']],
  PRODUCTION_PLAN_UPDATED: [['workshop-scheduling-detail', 'scheduleId']],
  PRODUCTION_PLAN_VOIDED: [['workshop-scheduling-detail', 'scheduleId']],
  MATERIAL_ISSUE_ISSUED: [['material-issue-detail', 'issueId'], taskTarget],
  INTERNAL_SEMI_RECEIPT_CONFIRMED: [taskTarget], ASSEMBLY_FINISHED_RECEIPT_CONFIRMED: [taskTarget],
  FINISHED_GOODS_OUTBOUND_CONFIRMED: [taskTarget], WORK_REPORT_CORRECTED: [taskTarget],
  OUTSOURCING_ORDER_CREATED: outsideTargets.slice(0, 2), TUBE_OUTSOURCING_ORDER_CREATED: outsideTargets.slice(2),
  OUTSOURCING_ORDER_CANCELLED: outsideTargets, OUTSOURCING_DISPATCH_CONFIRMED: outsideTargets,
  OUTSOURCING_RETURN_CONFIRMED: outsideTargets, OUTSOURCING_LOSS_RECORDED: outsideTargets.slice(0, 2),
  TUBE_OUTSOURCING_SHORTAGE_RECORDED: outsideTargets.slice(2), OUTSOURCING_RECONCILED: outsideTargets,
  COATING_REWORK_READY: [['warehouse-outsourcing-rework-detail', 'orderId']],
  COATING_UNSPRAYED_RETURNED: [['warehouse-outsourcing-detail', 'orderId']],
  COATING_REWORK_DISPATCHED: [['warehouse-outsourcing-rework-detail', 'orderId']],
  COATING_REWORK_RECEIVED: [['warehouse-outsourcing-rework-detail', 'orderId']],
  FINANCE_STATEMENT_CHANGED: [['finance-statements']], FINANCE_RECEIPT_CHANGED: [['finance-receipts']],
}

export function notificationRoute(eventCode: string, target: NotificationTarget): { name: string; params: Record<string, string>; query?: Record<string, string> } {
  // 采购跟踪只接受服务端登记的列表定位；其他事件仍禁止输入 query。
  if (['PURCHASE_TRACKING_RISK', 'PURCHASE_TRACKING_DIGEST'].includes(eventCode)) {
    if (!target || target.target_key !== 'purchase-tracking' || target.route_name !== 'purchase-tracking'
      || typeof target.object_id !== 'string' || !uuid.test(target.object_id)
      || !target.params || typeof target.params !== 'object' || Array.isArray(target.params) || Object.keys(target.params).length
      || !target.query || typeof target.query !== 'object' || Array.isArray(target.query)) {
      throw new Error('通知跳转目标不受支持，请刷新消息。')
    }
    const query = target.query
    const keys = Object.keys(query)
    if (keys.length && (keys.some(key => !['tab', 'production_task_id', 'row_key', 'include_history', 'purchase_scope'].includes(key))
      || (Object.hasOwn(query, 'tab') && !['arrival', 'coverage'].includes(query.tab || ''))
      || (Object.hasOwn(query, 'production_task_id') && (typeof query.production_task_id !== 'string' || !uuid.test(query.production_task_id)))
      || (Object.hasOwn(query, 'row_key') && (typeof query.row_key !== 'string' || !/^[a-zA-Z0-9:_-]{1,240}$/.test(query.row_key)))
      || (Object.hasOwn(query, 'include_history') && query.include_history !== 'true')
      || (Object.hasOwn(query, 'purchase_scope') && !['PACKAGING', 'STANDARD', 'ALL'].includes(query.purchase_scope || '')))) {
      throw new Error('通知跳转参数无效。')
    }
    const { tab, ...pageQuery } = query
    return { name: tab === 'coverage' ? 'purchase-alerts' : 'purchase-tracking', params: {}, query: pageQuery }
  }
  const original = Object.hasOwn(routes, eventCode) ? routes[eventCode] : undefined
  const policy = target?.target_key === 'role-policy'
  const alternatives = policy && Object.hasOwn(rolePolicyRoutes, eventCode) ? rolePolicyRoutes[eventCode]! : []
  const allowed = policy ? [...(original ? [original] : []), ...alternatives].find(([name]) => name === target.route_name) : original
  const compatibleRoute = !policy && Object.hasOwn(compatibleRoutes, eventCode) ? compatibleRoutes[eventCode] : undefined
  if (!allowed || !target || typeof target.object_id !== 'string' || !uuid.test(target.object_id)
    || (target.route_name !== allowed[0] && (!compatibleRoute || target.route_name !== compatibleRoute))
    || !target.params || typeof target.params !== 'object' || Array.isArray(target.params)
    || Object.hasOwn(target, 'query')) {
    throw new Error('通知跳转目标不受支持，请刷新消息。')
  }
  const parameter = allowed[1]
  const keys = Object.keys(target.params)
  if (!parameter) {
    if (keys.length) throw new Error('通知跳转参数无效。')
    if (eventCode === 'PACKAGING_BOMS_CONFIRMED' || (eventCode === 'PRODUCTION_TASK_BOMS_CONFIRMED' && allowed[0] === 'purchase-order-create')) {
      return { name: allowed[0], params: {}, query: { production_task_id: target.object_id } }
    }
    if (eventCode === 'MATERIAL_RECEIPT_RECORDED' && allowed[0] === 'material-quality-confirmation') {
      return { name: allowed[0], params: {}, query: { receipt: target.object_id } }
    }
    // 只由此已登记事件构造现有记录页签；后端/消息输入不支持任意query。
    if (eventCode === 'ASSEMBLY_FINISHED_RECEIPT_SUBMITTED') return { name: allowed[0], params: {}, query: { tab: 'pending' } }
    if (['SEMI_FINISHED_RECEIPT_SUBMITTED', 'ASSEMBLY_FINISHED_RECEIPT_CONFIRMED'].includes(eventCode)) return { name: allowed[0], params: {}, query: { tab: 'records' } }
    return { name: allowed[0], params: {} }
  }
  // 旧管材通知误用了 orderId，真实详情路由参数为 id；仅兼容这两个已登记事件。
  const legacyTubeParameter = ['TUBE_OUTSOURCING_ORDER_CREATED', 'TUBE_OUTSOURCING_SHORTAGE_RECORDED'].includes(eventCode)
    && target.route_name === 'workshop-outsourcing-tube-detail' && keys.length === 1 && keys[0] === 'orderId'
  const value = target.params[legacyTubeParameter ? 'orderId' : parameter]
  const valid = parameter === 'productionDate'
    ? typeof value === 'string' && /^\d{4}-\d{2}-\d{2}$/.test(value)
      && Number.isFinite(Date.parse(value)) && new Date(value).toISOString().slice(0, 10) === value
    : typeof value === 'string' && uuid.test(value)
  if (keys.length !== 1 || !valid) throw new Error('通知跳转参数无效。')
  if (eventCode === 'FACTORY_WORK' && (target.target_key !== 'factory-work-detail' || value !== target.object_id)) {
    throw new Error('工作通知与目标不一致，请刷新消息。')
  }
  const name = eventCode === 'TUBE_OUTSOURCING_ORDER_CREATED' && target.route_name === compatibleRoute
    ? target.route_name : allowed[0]
  return { name, params: { [parameter]: value! } }
}

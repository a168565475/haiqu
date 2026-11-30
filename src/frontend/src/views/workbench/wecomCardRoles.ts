import type { AuthUser } from '@/types/auth'

export const roleCards = {
  warehouse: { title: '仓库待办', metrics: [['purchase', '采购待收货'], ['issue', '生产待发料'], ['inbound', '交仓待入库']] },
  purchase: { title: '采购待办', metrics: [['shortage', '待采购物料'], ['due_today', '今天应到'], ['overdue', '逾期未到齐']] },
  merchandising: { title: '跟单待办', metrics: [['need', '包材待下单'], ['late', '包材逾期未齐'], ['owing', '丝印厂待交']] },
  sewing: { title: '车缝外协待办', metrics: [['send', '待发料'], ['today', '今天应回'], ['overdue', '逾期未回齐']] },
  director: { title: '车间主管待办', metrics: [['late', '排产已超期'], ['today', '今天到期'], ['planned', '待确认开工']] },
  production: { title: '生产待办', metrics: [['overdue', '逾期任务'], ['due_soon', '近期到期'], ['unscheduled', '待排产']] },
  quality: { title: '品质待办', metrics: [['pending', '收货待检'], ['unread', '未读消息']] },
  finance: { title: '财务待办', metrics: [['WAITING_PRICE', '待补价格'], ['WAITING_FINANCE_CONFIRM', '待财务确认'], ['WAITING_PAYMENT', '待付款']] },
  receivables: { title: '财务待办', metrics: [['UNSETTLED', '未核销对账单'], ['PARTIAL', '部分核销对账单'], ['unread', '未读消息']] },
  sales: { title: '业务待办', metrics: [['PENDING', '待处理任务'], ['IN_PROGRESS', '进行中任务'], ['unread', '未读消息']] },
  worker: { title: '我的车间待办', metrics: [['assignments', '今日派工'], ['unread', '未读消息']] },
  technical: { title: '技术待办', metrics: [['bom', '待确认 BOM'], ['unread', '未读消息']] },
  metalSample: { title: '金工打样待办', metrics: [['METALWORK_PENDING', '待上传金工参数'], ['unread', '未读消息']] },
  fabricSample: { title: '布面打样待办', metrics: [['CUTTING_PENDING', '待上传裁剪参数'], ['unread', '未读消息']] },
  coating: { title: '喷塑收发待办', metrics: [['OVERDUE', '回货已逾期'], ['DUE_TODAY', '今天应回'], ['NEAR_DUE', '近期应回']] },
  administration: { title: '行政待办', metrics: [['PENDING', '待处理任务'], ['unread', '未读消息']] },
  support: { title: '技术支持待办', metrics: [['PENDING', '待处理任务'], ['unread', '未读消息']] },
  personal: { title: '我的工作台', metrics: [['unread', '未读消息']] },
} as const
export type CardKind = keyof typeof roleCards

// 兼岗优先匹配自己的主部门；同部门的主管、打样工和普通工仍使用各自的卡。
const profiles: [CardKind, string, string[]][] = [
  ['warehouse', 'DEPT_WAREHOUSE', ['WAREHOUSE_KEEPER']],
  ['director', 'DEPT_PRODUCTION', ['METAL_DIRECTOR', 'SEWING_DIRECTOR', 'ASSEMBLY_DIRECTOR']],
  ['sewing', 'DEPT_OUTSOURCING', ['OUTSOURCING']],
  ['merchandising', 'DEPT_ADMIN', ['MERCHANDISER']],
  ['purchase', 'DEPT_PURCHASE', ['PURCHASING']],
  ['finance', 'DEPT_FINANCE', ['FINANCE', 'CASHIER']],
  ['quality', 'DEPT_QUALITY', ['QUALITY']],
  ['metalSample', 'DEPT_PRODUCTION', ['METAL_SAMPLING']],
  ['fabricSample', 'DEPT_PRODUCTION', ['FABRIC_SAMPLING']],
  ['coating', 'DEPT_PRODUCTION', ['COATING_MATERIALS']],
  ['production', 'DEPT_PRODUCTION', ['FACTORY_MANAGER']],
  ['production', 'DEPT_GENERAL', ['GENERAL_MANAGER']],
  ['production', 'DEPT_PMC', ['PMC']],
  ['sales', 'DEPT_BUSINESS', ['SALESPERSON', 'ACCOUNT_MANAGER']],
  ['technical', 'DEPT_TECHNICAL', ['TECHNICAL']],
  ['administration', 'DEPT_ADMIN', ['ADMINISTRATION']],
]
const departmentDefaults: Record<string, CardKind> = {
  DEPT_WAREHOUSE: 'warehouse', DEPT_PURCHASE: 'purchase', DEPT_FINANCE: 'finance', DEPT_QUALITY: 'quality',
  DEPT_GENERAL: 'production', DEPT_PMC: 'production', DEPT_OUTSOURCING: 'sewing', DEPT_BUSINESS: 'sales',
  DEPT_ADMIN: 'administration', DEPT_TECHNICAL: 'technical', DEPT_SUPPORT: 'support', DEPT_PRODUCTION: 'worker',
}
export function workbenchRole(user: AuthUser | null): CardKind {
  const department = user?.employee?.primary_department_code ?? ''
  const roles = user?.effective_access?.roles.map(role => role.code) ?? []
  const matches = profiles.filter(([, , codes]) => codes.some(code => roles.includes(code)))
  const names = user?.effective_access?.roles.map(role => role.name) ?? []
  const customRole = names.some(n => ['金工车间', '缝纫车间', '装配车间'].includes(n)) ? 'worker'
    : names.includes('中台') ? 'sales' : names.includes('管理员') ? 'support' : undefined
  const kind = (matches.find(([, dept]) => dept === department) ?? matches[0])?.[0]
    ?? customRole ?? (user?.employee?.in_workshop ? 'worker' : departmentDefaults[department] ?? 'personal')
  if (kind === 'finance' && !user?.is_superuser && !user?.permissions.includes('finance.view_purchasepayable')) return 'receivables'
  return kind
}

export function wecomCardHref(path: string, wecom: boolean) {
  return wecom ? 'wxwork://openurl?url=' + encodeURIComponent(new URL(path, location.origin).href) : path
}

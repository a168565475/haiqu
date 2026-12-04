import type { MobileUser } from '@/stores/auth'
import { canViewEmployeeAssignments } from '@/utils/employeeAssignments'
import { canEnterWageSchemes } from '@/utils/wageSchemes'

export type PermissionChecker = (permission: string) => boolean

export type MobileDomainKey = 'outsourcing' | 'workshop' | 'warehouse' | 'procurement' | 'sales'

export type OutsourcingCraftCode = 'SEWING' | 'SCREEN_PRINTING'

export interface MobileModuleDefinition {
  key: string
  title: string
  subtitle: string
  group: MobileDomainKey
  path: string
  artworkKey:
    | 'outsourcing-sewing'
    | 'outsourcing-printing'
    | 'workshop-issue'
    | 'workshop-report'
    | 'workshop-receipt'
    | 'workshop-assignments'
    | 'workshop-wages'
    | 'workshop-config'
  craftCode?: OutsourcingCraftCode
  canAccess: (hasPermission: PermissionChecker, allowedCrafts?: ReadonlySet<string> | null) => boolean
}

export interface MobileDomainGroup {
  key: MobileDomainKey
  title: string
}

export interface VisibleModuleGroup extends MobileDomainGroup {
  modules: MobileModuleDefinition[]
}

export interface ModuleSortContext {
  user?: Pick<MobileUser, 'is_superuser' | 'employee' | 'effective_access'> | null
  allowedOutsourcingCrafts?: ReadonlySet<string> | null
  warehouseCrafts?: ReadonlySet<string>
}

// 默认分组基准顺序（当只有多项查看权、无法区分主责时，固定为「外发协同」在前、「生产车间」在后）
export const DEFAULT_DOMAIN_GROUPS: readonly MobileDomainGroup[] = [
  { key: 'outsourcing', title: '外发协同' },
  { key: 'workshop', title: '生产车间' },
  { key: 'warehouse', title: '仓储物流' },
  { key: 'procurement', title: '采购跟进' },
  { key: 'sales', title: '客户与销售' },
]

const OUTSOURCING_HANDOFF_PERMISSIONS = [
  'outsourcing.confirm_dispatch_outsourcingorder',
  'outsourcing.confirm_return_outsourcingorder',
] as const

const OUTSOURCING_ACTION_PERMISSIONS = [
  ...OUTSOURCING_HANDOFF_PERMISSIONS,
  'outsourcing.add_outsourcingorder',
  'outsourcing.cancel_outsourcingorder',
  'outsourcing.complete_outsourcingorder',
  'outsourcing.manage_cutpieceprinting',
] as const

const WORKSHOP_ACTION_PERMISSIONS = [
  'material_issues.add_materialissue',
  'material_issues.submit_materialissue',
  'workshop_reporting.add_workreport',
  'inventory.add_finishedgoodsreceipt',
  'inventory.add_internalsemifinishedreceipt',
  'workshop_reporting.add_wagescheme',
  'workshop_reporting.change_wagescheme',
  'workshop_reporting.submit_wagescheme',
  'workshop_config.change_workshopemployee',
] as const

export function canEnterMaterialIssue(hasPermission: PermissionChecker) {
  return hasPermission('material_issues.view_materialissue')
    || hasPermission('material_issues.add_materialissue')
    || hasPermission('material_issues.submit_materialissue')
}

export function canEnterProductionReport(hasPermission: PermissionChecker) {
  return hasPermission('workshop_reporting.view_workreport')
    || hasPermission('workshop_reporting.add_workreport')
}

export function canEnterProductionReceipt(hasPermission: PermissionChecker) {
  return hasPermission('inventory.add_finishedgoodsreceipt')
    || (hasPermission('inventory.view_internalsemifinishedreceipt')
      && hasPermission('inventory.add_internalsemifinishedreceipt'))
}

export function canEnterWorkshopConfig(hasPermission: PermissionChecker) {
  return hasPermission('workshop_config.view_workshopemployee')
}

export function canTransferPrintedPieces(hasPermission: PermissionChecker) {
  return hasPermission('outsourcing.confirm_dispatch_outsourcingorder')
}

export function canEnterSewingOutsourcing(
  hasPermission: PermissionChecker,
  allowedCrafts?: ReadonlySet<string> | null,
) {
  const hasBase = hasPermission('outsourcing.view_outsourcingorder')
    || hasPermission('outsourcing.confirm_dispatch_outsourcingorder')
    || hasPermission('outsourcing.confirm_return_outsourcingorder')
  if (!hasBase) return false
  if (allowedCrafts) return allowedCrafts.has('SEWING')
  return true
}

export function canEnterPrintingOutsourcing(
  hasPermission: PermissionChecker,
  allowedCrafts?: ReadonlySet<string> | null,
) {
  const hasBase = hasPermission('outsourcing.manage_cutpieceprinting')
    || hasPermission('outsourcing.view_outsourcingorder')
    || hasPermission('outsourcing.confirm_dispatch_outsourcingorder')
    || hasPermission('outsourcing.confirm_return_outsourcingorder')
  if (!hasBase) return false
  if (allowedCrafts) return allowedCrafts.has('SCREEN_PRINTING')
  return true
}

export function hasAnyOutsourcingPermission(hasPermission: PermissionChecker) {
  return canEnterSewingOutsourcing(hasPermission) || canEnterPrintingOutsourcing(hasPermission)
}

export { canEnterWageSchemes, canViewEmployeeAssignments }

export const MOBILE_MODULES: readonly MobileModuleDefinition[] = [
  {
    key: 'outsourcing-sewing',
    title: '车缝外发',
    subtitle: '查看车缝外发进度与收发记录',
    group: 'outsourcing',
    path: '/outsourcing/sewing',
    artworkKey: 'outsourcing-sewing',
    craftCode: 'SEWING',
    canAccess: canEnterSewingOutsourcing,
  },
  {
    key: 'outsourcing-printing',
    title: '丝印外发',
    subtitle: '查看丝印进度与办理拉货交接',
    group: 'outsourcing',
    path: '/outsourcing/printing',
    artworkKey: 'outsourcing-printing',
    craftCode: 'SCREEN_PRINTING',
    canAccess: canEnterPrintingOutsourcing,
  },
  // 生产车间严格固定三列宫格顺序：生产领料、生产报工、生产入库、员工派工、工价方案、车间配置
  {
    key: 'issue',
    title: '生产领料',
    subtitle: '领原管、裁片与半成品',
    group: 'workshop',
    path: '/production-issue',
    artworkKey: 'workshop-issue',
    canAccess: hasPermission => canEnterMaterialIssue(hasPermission),
  },
  {
    key: 'report',
    title: '生产报工',
    subtitle: '班组填报与记录',
    group: 'workshop',
    path: '/production-report',
    artworkKey: 'workshop-report',
    canAccess: hasPermission => canEnterProductionReport(hasPermission),
  },
  {
    key: 'receipt',
    title: '生产入库',
    subtitle: '半成品与成品交仓',
    group: 'workshop',
    path: '/production-receipt',
    artworkKey: 'workshop-receipt',
    canAccess: hasPermission => canEnterProductionReceipt(hasPermission),
  },
  {
    key: 'assignments',
    title: '员工派工',
    subtitle: '工序安排与批量派工',
    group: 'workshop',
    path: '/employee-assignments',
    artworkKey: 'workshop-assignments',
    canAccess: hasPermission => canViewEmployeeAssignments(hasPermission),
  },
  {
    key: 'wages',
    title: '工价方案',
    subtitle: '工序定价与送审',
    group: 'workshop',
    path: '/wage-schemes',
    artworkKey: 'workshop-wages',
    canAccess: hasPermission => canEnterWageSchemes(hasPermission),
  },
  {
    key: 'configuration',
    title: '车间配置',
    subtitle: '车间岗位与任职',
    group: 'workshop',
    path: '/configuration',
    artworkKey: 'workshop-config',
    canAccess: hasPermission => canEnterWorkshopConfig(hasPermission),
  },
]

function resolvePrimaryDomain(
  hasPermission: PermissionChecker,
  user?: ModuleSortContext['user'],
): 'outsourcing' | 'workshop' {
  if (user?.is_superuser) return 'outsourcing'

  const roleCodes = new Set((user?.effective_access?.roles ?? []).map(role => role.code))
  const inWorkshop = Boolean(user?.employee?.in_workshop)
    || ['METAL_DIRECTOR', 'ASSEMBLY_DIRECTOR', 'SEWING_DIRECTOR'].some(code => roleCodes.has(code))
  const inOutsourcing = !inWorkshop && (
    user?.employee?.primary_department_code === 'DEPT_OUTSOURCING'
    || roleCodes.has('OUTSOURCING')
    || roleCodes.has('MERCHANDISER')
  )

  const hasOutsourcingAction = OUTSOURCING_ACTION_PERMISSIONS.some(code => hasPermission(code))
  const hasWorkshopAction = WORKSHOP_ACTION_PERMISSIONS.some(code => hasPermission(code))

  // 1. 办理权限单侧明确时，优先按实际可办理的主责业务排序
  if (hasOutsourcingAction && !hasWorkshopAction) return 'outsourcing'
  if (hasWorkshopAction && !hasOutsourcingAction) return 'workshop'

  // 2. 两侧均有办理权或均仅查看权时，用已有车间归属/岗位区分主责
  if (inOutsourcing && !inWorkshop) return 'outsourcing'
  if (inWorkshop && !inOutsourcing) return 'workshop'

  // 3. 只有多项查看权限、无法判断主责时，按参考图固定「外发协同」在前、「生产车间」在后
  return 'outsourcing'
}

function sortOutsourcingModules(
  modules: MobileModuleDefinition[],
  hasPermission: PermissionChecker,
  { user, warehouseCrafts }: ModuleSortContext,
): MobileModuleDefinition[] {
  if (modules.length <= 1 || user?.is_superuser) return modules
  // 现场获准办理丝印拉货交接或跟单丝印办理的人员，将「丝印外发」排在首位方便一点即进
  const prioritizePrinting = (canTransferPrintedPieces(hasPermission)
      && (!warehouseCrafts || (warehouseCrafts.has('SCREEN_PRINTING') && warehouseCrafts.has('SEWING'))))
    || (hasPermission('outsourcing.manage_cutpieceprinting') && !hasPermission('outsourcing.add_outsourcingorder'))
  if (!prioritizePrinting) return modules
  return [...modules].sort((a, b) => (a.key === 'outsourcing-printing' ? -1 : b.key === 'outsourcing-printing' ? 1 : 0))
}

export function getVisibleModules(
  hasPermission: PermissionChecker,
  context: ModuleSortContext = {},
): MobileModuleDefinition[] {
  return getVisibleModuleGroups(hasPermission, context).flatMap(group => group.modules)
}

export function getVisibleModuleGroups(
  hasPermission: PermissionChecker,
  context: ModuleSortContext = {},
): VisibleModuleGroup[] {
  const visible = MOBILE_MODULES.filter(item => item.canAccess(hasPermission, context.allowedOutsourcingCrafts))
  const primary = resolvePrimaryDomain(hasPermission, context.user)

  const orderedGroups = [...DEFAULT_DOMAIN_GROUPS].sort((a, b) => {
    if (a.key === primary && b.key !== primary) return -1
    if (b.key === primary && a.key !== primary) return 1
    return 0
  })

  return orderedGroups
    .map(group => {
      const groupModules = visible.filter(item => item.group === group.key)
      return {
        ...group,
        modules: group.key === 'outsourcing'
          ? sortOutsourcingModules(groupModules, hasPermission, context)
          : groupModules,
      }
    })
    .filter(group => group.modules.length > 0)
}

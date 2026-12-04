import { describe, expect, it } from 'vitest'
import {
  canEnterMaterialIssue,
  canEnterPrintingOutsourcing,
  canEnterProductionReceipt,
  canEnterProductionReport,
  canEnterSewingOutsourcing,
  canTransferPrintedPieces,
  getVisibleModuleGroups,
  getVisibleModules,
} from './modules'

describe('手机端模块筛选与岗位主责优先排序', () => {
  it('无任何业务权限时收起全部分组，不显示空卡片', () => {
    const none = () => false
    expect(getVisibleModules(none)).toEqual([])
    expect(getVisibleModuleGroups(none)).toEqual([])
  })

  it('多项纯查看权限无法区分主责时，固定「外发协同」在前、「生产车间」在后，且车间按指定六宫格顺序排列', () => {
    const viewOnly = new Set([
      'outsourcing.view_outsourcingorder',
      'material_issues.view_materialissue',
      'workshop_reporting.view_workreport',
      'production_scheduling.view_productionschedule',
      'workshop_config.view_workshopemployee',
    ])
    const groups = getVisibleModuleGroups(code => viewOnly.has(code))
    expect(groups.map(g => g.key)).toEqual(['outsourcing', 'workshop'])
    expect(groups[0]!.modules.map(m => m.title)).toEqual(['车缝外发', '丝印外发'])
    const customRole = getVisibleModuleGroups(code => viewOnly.has(code), {
      user: { is_superuser: false, employee: null, effective_access: {
        roles: [{ id: 'finance', code: 'FINANCE_DIRECTOR', name: '财务主管' }],
      } },
    })
    expect(customRole[0]!.title).toBe('外发协同')
    expect(groups[1]!.modules.map(m => m.title)).toEqual([
      '生产领料',
      '生产报工',
      '员工派工',
      '车间配置',
    ])
  })

  it('全权限账号在生产车间分组内严格按：领料、报工、入库、派工、工价、车间配置排序，不重复放入待核实报工', () => {
    const groups = getVisibleModuleGroups(() => true, { user: { is_superuser: true, employee: null } })
    expect(groups.map(g => g.key)).toEqual(['outsourcing', 'workshop'])
    expect(groups[1]!.modules.map(m => m.title)).toEqual([
      '生产领料',
      '生产报工',
      '生产入库',
      '员工派工',
      '工价方案',
      '车间配置',
    ])
  })

  it('现场外发交接人员优先显示「外发协同」，获准丝印拉货交接时「丝印外发」排在首位', () => {
    const perms = new Set([
      'outsourcing.view_outsourcingorder',
      'outsourcing.confirm_dispatch_outsourcingorder',
      'workshop_reporting.view_workreport',
      'production_scheduling.view_productionschedule',
    ])
    const groups = getVisibleModuleGroups(code => perms.has(code), {
      user: {
        is_superuser: false,
        employee: { id: 'emp-out', display_name: '外发专员', primary_department_code: 'DEPT_OUTSOURCING', in_workshop: false },
        effective_access: { roles: [{ id: 'r1', code: 'OUTSOURCING', name: '外协' }] },
      },
    })
    expect(groups.map(g => g.title)).toEqual(['外发协同', '生产车间'])
    expect(groups[0]!.modules.map(m => m.title)).toEqual(['丝印外发', '车缝外发'])
    expect(canTransferPrintedPieces(code => perms.has(code))).toBe(true)
    const restricted = getVisibleModuleGroups(code => perms.has(code), {
      allowedOutsourcingCrafts: new Set(['SCREEN_PRINTING', 'SEWING']),
      warehouseCrafts: new Set(['SEWING']),
    })
    expect(restricted[0]!.modules.map(m => m.title)).toEqual(['车缝外发', '丝印外发'])
  })

  it('生产车间人员即使同时具备外发查看权限，也优先将「生产车间」排在最前；仅有报工权时只显示「生产报工」', () => {
    const directorPerms = new Set([
      'outsourcing.view_outsourcingorder',
      'material_issues.view_materialissue',
      'material_issues.add_materialissue',
      'workshop_reporting.view_workreport',
      'workshop_reporting.add_workreport',
      'inventory.view_internalsemifinishedreceipt',
      'inventory.add_internalsemifinishedreceipt',
    ])
    const directorGroups = getVisibleModuleGroups(code => directorPerms.has(code), {
      user: {
        is_superuser: false,
        employee: { id: 'emp-ws', display_name: '车间主任', primary_department_code: 'DEPT_PRODUCTION', in_workshop: true },
      },
    })
    expect(directorGroups.map(g => g.title)).toEqual(['生产车间', '外发协同'])
    expect(directorGroups[0]!.modules.map(m => m.title)).toEqual(['生产领料', '生产报工', '生产入库'])

    // 只有报工权限的员工只看到生产报工一项
    const reporterOnly = getVisibleModuleGroups(code => code === 'workshop_reporting.add_workreport')
    expect(reporterOnly).toHaveLength(1)
    expect(reporterOnly[0]!.title).toBe('生产车间')
    expect(reporterOnly[0]!.modules.map(m => m.title)).toEqual(['生产报工'])
  })

  it('按后端可用工艺范围过滤单入口：仅丝印权限时只保留「丝印外发」宽卡', () => {
    const merchandiser = (code: string) => code === 'outsourcing.manage_cutpieceprinting'
    expect(canEnterSewingOutsourcing(merchandiser)).toBe(false)
    expect(canEnterPrintingOutsourcing(merchandiser)).toBe(true)
    expect(canEnterPrintingOutsourcing(merchandiser, new Set())).toBe(false)
    const groups = getVisibleModuleGroups(merchandiser)
    expect(groups).toHaveLength(1)
    expect(groups[0]!.modules.map(m => m.title)).toEqual(['丝印外发'])

    // 外协查看被工艺范围限制为仅 SEWING 时，只显示车缝外发
    const scoped = (code: string) => code === 'outsourcing.view_outsourcingorder'
    const sewingOnly = getVisibleModuleGroups(scoped, { allowedOutsourcingCrafts: new Set(['SEWING']) })
    expect(sewingOnly[0]!.modules.map(m => m.title)).toEqual(['车缝外发'])
  })

  it('车间细分入口权限保持严格核对', () => {
    expect(canEnterMaterialIssue(c => c === 'material_issues.view_materialissue')).toBe(true)
    expect(canEnterProductionReport(c => c === 'workshop_reporting.view_workreport')).toBe(true)
    expect(canEnterProductionReceipt(c => c === 'inventory.view_internalsemifinishedreceipt')).toBe(false)
    expect(
      canEnterProductionReceipt(c =>
        c === 'inventory.view_internalsemifinishedreceipt' || c === 'inventory.add_internalsemifinishedreceipt'),
    ).toBe(true)
  })
})

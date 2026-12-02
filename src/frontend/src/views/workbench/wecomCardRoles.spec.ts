import { describe, expect, it } from 'vitest'
import type { AuthUser } from '@/types/auth'
import { roleCards, workbenchRole } from './wecomCardRoles'

function employee(department: string, codes: string[], inWorkshop = false): AuthUser {
  return { id: 1, username: 'employee', display_name: '员工', is_superuser: false,
    employee: { id: 'e', employee_code: 'E1', display_name: '员工', status: 'ACTIVE', in_workshop: inWorkshop, primary_department_code: department },
    data_scope: 'SELF', permissions: [], effective_access: {
      active: true, is_superuser: false, actions: {}, version: '1', legacy_sources: [], roles: codes.map(code => ({ id: code, name: code, code })),
    } }
}
describe('企微岗位卡片', () => {
  it.each([
    ['WAREHOUSE_KEEPER','warehouse'], ['PURCHASING','purchase'], ['MERCHANDISER','merchandising'], ['OUTSOURCING','sewing'],
    ['ASSEMBLY_DIRECTOR','director'], ['METAL_DIRECTOR','director'], ['SEWING_DIRECTOR','director'], ['FACTORY_MANAGER','production'],
    ['GENERAL_MANAGER','production'], ['PMC','production'], ['QUALITY','quality'], ['FINANCE','receivables'], ['CASHIER','receivables'],
    ['SALESPERSON','sales'], ['ACCOUNT_MANAGER','sales'], ['TECHNICAL','technical'], ['ADMINISTRATION','administration'],
    ['METAL_SAMPLING','metalSample'], ['FABRIC_SAMPLING','fabricSample'], ['COATING_MATERIALS','coating'],
  ])('%s 按自身岗位显示 %s', (code, expected) => { expect(workbenchRole(employee('HAIQU', [code]))).toBe(expected) })
  it('兼岗按主部门选取，同生产部的主任与一线员工分别显示', () => {
    expect(workbenchRole(employee('DEPT_PURCHASE', ['WAREHOUSE_KEEPER', 'PURCHASING']))).toBe('purchase')
    expect(workbenchRole(employee('DEPT_PRODUCTION', ['METAL_DIRECTOR'], true))).toBe('director')
    expect(workbenchRole(employee('HAIQU', [], true))).toBe('worker')
    expect(workbenchRole(employee('HAIQU', ['自定义']))).toBe('personal')
    expect(workbenchRole(employee('DEPT_FINANCE', []))).toBe('receivables')
    const finance = employee('DEPT_FINANCE', ['FINANCE'])
    finance.permissions = ['finance.view_purchasepayable']
    expect(workbenchRole(finance)).toBe('finance')
  })
  it('每种卡最多三项，清单入口在该岗位内唯一', () => {
    for (const card of Object.values(roleCards)) {
      expect(card.metrics.length).toBeLessThanOrEqual(3)
      expect(new Set(card.metrics.map(([key]) => key)).size).toBe(card.metrics.length)
    }
  })
})

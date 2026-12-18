import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { createMemoryHistory, createRouter } from 'vue-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { ElButton, ElDatePicker, ElInputNumber, ElSelect } from 'element-plus'
import EmployeeListView from './EmployeeListView.vue'
import FactoryPayrollProfilePanel from './FactoryPayrollProfilePanel.vue'
import FactoryPayrollView from '@/views/attendance/FactoryPayrollView.vue'
import { useAuthStore } from '@/stores/auth'
import type { AccessEmployee } from '@/types/access'

const api = vi.hoisted(() => ({ getEmployees: vi.fn(), getDepartments: vi.fn(), getRoles: vi.fn(), getTeams: vi.fn(), getCatalog: vi.fn(), adjustEmployees: vi.fn(), renameEmployee: vi.fn() }))
vi.mock('@/api/access', async original => ({ ...await original<object>(), ...api }))
const payroll = vi.hoisted(() => ({ getPayrollMonth: vi.fn(), generatePayrollMonth: vi.fn(), getEmployeePayrollProfiles: vi.fn(), bulkSaveEmployeePayrollProfiles: vi.fn() }))
vi.mock('@/api/attendance', () => payroll)
vi.mock('@/directives/horizontalOverflow', () => ({ vHorizontalOverflow: {} }))
const departments = [
  { id: 'company', unit_code: 'HAIQU', unit_name: '嗨趣', parent_id: null, status: 'ACTIVE' },
  { id: 'production', unit_code: 'DEPT_PRODUCTION', unit_name: '生产部', parent_id: 'company', status: 'ACTIVE' },
  { id: 'quality', unit_name: '品质部', parent_id: 'company', status: 'ACTIVE' },
]
const departmentButton = (wrapper: ReturnType<typeof mount>, title: string) =>
  wrapper.get(`nav[aria-label="部门架构"] button[title="${title}"]`)
const employeeRowIds = (wrapper: ReturnType<typeof mount>) =>
  wrapper.findAll('tbody tr').map(row => row.attributes('data-employee-id'))
const wrappers: ReturnType<typeof mount>[] = []
let pinia: ReturnType<typeof createPinia>
function employee(index: number, overrides: Partial<AccessEmployee> = {}): AccessEmployee {
  return { id: `employee-${index}`, employee_code: `EMP-${index}`, display_name: index < 3 ? '同名员工' : `员工${index}`, status: 'ACTIVE', username: `user-${index}`, account_active: true, account_protected: false, team_id: null, department: '生产部', role_ids: [], etag: `"employee-${index}"`, ...overrides }
}
function grant(...permissions: string[]) {
  const auth = useAuthStore()
  auth.user = { ...auth.user!, username: 'ordinary-manager', is_superuser: false, effective_access: { active: true, is_superuser: false, roles: [], legacy_sources: [], version: 'v1', actions: Object.fromEntries(permissions.map(permission => [permission, { scopes: ['MODULE'], sources: [{ type: 'ROLE', scope: 'MODULE' }] }])) } }
}
async function render(path = '/employees') {
  const router = createRouter({ history: createMemoryHistory(), routes: [
    { path: '/employees', component: EmployeeListView },
    { path: '/payroll', component: FactoryPayrollView },
    { path: '/payroll/profiles', component: FactoryPayrollProfilePanel },
    { path: '/settings/access', name: 'access-management', component: { template: '<div>账号</div>' } },
  ] })
  await router.push(path); await router.isReady()
  const wrapper = mount({ template: '<router-view />' }, { global: { plugins: [pinia, router], components: { ElButton }, stubs: { ElDropdown: { template: '<div><slot/><slot name="dropdown"/></div>' }, ElDropdownMenu: { template: '<div><slot/></div>' }, ElDropdownItem: { props: ['disabled'], template: '<button :disabled="disabled"><slot/></button>' }, EmployeeDirectoryDialog: true, DepartmentMappingDialog: true, EmployeeDepartmentsDialog: true, DeleteManagementDialog: true, AppWindowDialog: { props: ['modelValue', 'title'], template: '<section v-if="modelValue" role="dialog"><h2>{{ title }}</h2><slot /><slot name="footer" /></section>' } } } })
  wrappers.push(wrapper); await flushPromises(); return { wrapper, router }
}
async function renderPayrollProfiles() {
  const { wrapper } = await render('/payroll/profiles')
  expect(wrapper.get('h1').text()).toBe('薪资档案')
  expect(payroll.getPayrollMonth).not.toHaveBeenCalled()
  return wrapper
}
function button(wrapper: ReturnType<typeof mount>, label: string) { return wrapper.findAll('button').find(element => element.text() === label || (label === '下一页' && element.classes().includes('btn-next')) || (label === '上一页' && element.classes().includes('btn-prev')))! }
beforeEach(() => {
  vi.resetAllMocks(); pinia = createPinia(); setActivePinia(pinia)
  useAuthStore().applyAuthResponse({ authenticated: true, user: { id: 1, username: 'admin', display_name: '管理员', is_superuser: true, employee: { id: 'admin', employee_code: 'ADMIN', display_name: '管理员', status: 'ACTIVE' }, permissions: [], data_scope: 'ALL' } })
  vi.spyOn(useAuthStore(), 'initialize').mockResolvedValue()
  api.getEmployees.mockResolvedValue([employee(1), employee(2), employee(3, { status: 'LEFT', account_active: false }), employee(4, { username: null, account_active: null })])
  api.getDepartments.mockResolvedValue(departments); api.getRoles.mockResolvedValue([]); api.getTeams.mockResolvedValue([]); api.getCatalog.mockResolvedValue([])
})
afterEach(() => wrappers.splice(0).forEach(wrapper => wrapper.unmount()))

describe('员工主列表', () => {
  it('组织管理员可修改姓名，只提交所选员工和去除空格的姓名', async () => {
    grant('organizations.manage_organization')
    const { wrapper } = await render()
    await button(wrapper, '修改姓名').trigger('click')
    expect(wrapper.get('[aria-label="员工姓名"]').element).toHaveProperty('value', '同名员工')
    await wrapper.get('[aria-label="员工姓名"]').setValue('  新姓名  ')
    await button(wrapper, '确认保存').trigger('click'); await flushPromises()
    expect(api.renameEmployee).toHaveBeenCalledExactlyOnceWith(employee(1), '新姓名')
    expect(wrapper.find('[aria-label="员工姓名"]').exists()).toBe(false)
    expect(api.getEmployees).toHaveBeenCalledTimes(2)
  })
  it('空姓名不发送请求，保存失败保留输入并显示错误', async () => {
    const { wrapper } = await render()
    await button(wrapper, '修改姓名').trigger('click')
    await wrapper.get('[aria-label="员工姓名"]').setValue('  ')
    await button(wrapper, '确认保存').trigger('click'); await flushPromises()
    expect(api.renameEmployee).not.toHaveBeenCalled()
    expect(wrapper.get('[role="alert"]').text()).toContain('请输入员工姓名')
    api.renameEmployee.mockRejectedValueOnce(new Error('failed'))
    await wrapper.get('[aria-label="员工姓名"]').setValue('未保存的姓名')
    await button(wrapper, '确认保存').trigger('click'); await flushPromises()
    expect(wrapper.get('[aria-label="员工姓名"]').element).toHaveProperty('value', '未保存的姓名')
    expect(wrapper.get('[role="alert"]').text()).toContain('操作失败')
  })
  it('只有账号权限时不显示修改姓名', async () => {
    grant('access_control.manage_accounts')
    const { wrapper } = await render()
    expect(button(wrapper, '修改姓名')).toBeUndefined()
  })
  it('使用统一员工列表，标题位于筛选卡片内，不自动读取企微', async () => {
    const { wrapper } = await render()
    expect(api.getEmployees).toHaveBeenCalledOnce(); expect(api.getRoles).toHaveBeenCalledOnce(); expect(api.getDepartments).toHaveBeenCalledOnce()
    expect(employeeRowIds(wrapper)).toEqual(['employee-1', 'employee-2', 'employee-3', 'employee-4'])
    expect(wrapper.findComponent({ name: 'EmployeeDirectoryDialog' }).attributes('modelvalue')).toBe('false')
    expect(wrapper.text()).not.toContain('统一员工档案供账号、考勤与车间配置使用。')
    expect(wrapper.text()).not.toContain('部门归属不会自动分配角色')
    expect(wrapper.get('.employee-filters.access-box h1').text()).toBe('员工')
    expect(wrapper.text()).not.toContain('工厂薪资档案')
    expect(payroll.getEmployeePayrollProfiles).not.toHaveBeenCalled()
    expect(wrapper.findAll('th').map(cell => cell.text())).not.toContain('部门')
    expect(wrapper.findAll('th').map(cell => cell.text())).not.toContain('企业微信部门')
  })
  it('左侧按架构包含下级并按员工去重，直属和未分配分开统计', async () => {
    api.getDepartments.mockResolvedValueOnce([...departments,
      { id: 'assembly', unit_name: '装配组', parent_id: 'production', status: 'ACTIVE' },
    ])
    api.getEmployees.mockResolvedValueOnce([
      employee(1, { department_ids: ['production', 'assembly'] }),
      employee(2, { department_ids: ['assembly'] }),
      employee(3, { department_ids: ['company'] }),
      employee(4, { department_ids: [] }),
      employee(5, { department_ids: undefined }),
    ])
    const { wrapper } = await render()
    expect(wrapper.find('[aria-label="部门筛选"]').exists()).toBe(false)
    expect(departmentButton(wrapper, '全部部门').attributes('aria-label')).toBe('全部部门，5 人')
    expect(departmentButton(wrapper, '生产部').attributes('aria-label')).toBe('生产部，2 人')
    expect(departmentButton(wrapper, '未分配部门').attributes('aria-label')).toBe('未分配部门，1 人')
    await departmentButton(wrapper, '生产部').trigger('click')
    expect(employeeRowIds(wrapper)).toEqual(['employee-1', 'employee-2'])
    await departmentButton(wrapper, '嗨趣（直属）').trigger('click')
    expect(employeeRowIds(wrapper)).toEqual(['employee-3'])
  })
  it.each(['员工管理', '工厂薪资档案'])('%s 按生产部实际车间分组，兼岗不重复，查询和清空保留所选车间', async page => {
    const tree = [...departments, { id: 'warehouse', unit_code: 'DEPT_WAREHOUSE', unit_name: '仓储部', parent_id: 'company', status: 'ACTIVE' }]
    const employees = [
      employee(1, { display_name: '人员甲', department: '仓储部、生产部', department_ids: ['warehouse', 'production'],
        workshop_name: '金工车间', wecom_departments: [{ id: 5, name: '装配车间' }] }),
      employee(2, { display_name: '人员乙', department_ids: ['production'], workshop_name: '装配车间' }),
      employee(3, { display_name: '人员丙', department_ids: ['production'], workshop_name: '' }),
      employee(4, { display_name: '人员丁', department: '仓储部', department_ids: ['warehouse'], workshop_name: '金工车间' }),
    ]
    const isPayroll = page === '工厂薪资档案'
    if (isPayroll) {
      useAuthStore().user!.permissions = ['attendance.view_payroll', 'attendance.manage_payroll']
      payroll.getEmployeePayrollProfiles.mockResolvedValue({
        rows: employees.map(e => ({
          employee_id: e.id, display_name: e.display_name, employee_code: e.employee_code, department_name: e.department,
          department_ids: e.department_ids, workshop_name: e.workshop_name, in_factory: true, pay_type: 'HOURLY',
          base_salary: 2000, full_attendance_bonus: null, social_security_personal: 123.45, payroll_remark: '',
        })),
        department_tree: tree, departments: [], counts: { factory: 4, non_factory: 0, all: 4, left: 0 }, default_full_attendance_bonus: 80,
      })
    } else {
      api.getDepartments.mockResolvedValue(tree)
      api.getEmployees.mockResolvedValue(employees)
    }
    const wrapper = isPayroll ? await renderPayrollProfiles() : (await render()).wrapper
    const select = (name: string) => departmentButton(wrapper, name).trigger('click')
    const names = () => wrapper.findAll('tbody td[title^="人员"]').map(cell => cell.text())
    expect(departmentButton(wrapper, '全部部门').attributes('aria-label')).toBe('全部部门，4 人')
    expect(wrapper.get('thead').text()).not.toContain('部门')
    expect(wrapper.findAll('thead th')).toHaveLength(wrapper.findAll('colgroup col').length)
    expect(wrapper.get('tbody tr').findAll('td')).toHaveLength(wrapper.findAll('thead th').length)
    expect(wrapper.get('nav[aria-label="部门架构"]').text()).not.toMatch(/品质部|嗨趣（直属）|未分配部门/)
    await select('生产部')
    expect(names()).toEqual(['人员甲', '人员乙', '人员丙'])
    for (const name of ['金工车间', '装配车间', '未分配车间']) {
      expect(departmentButton(wrapper, name).attributes('aria-label')).toBe(`${name}，1 人`)
    }
    await select('金工车间')
    expect(names()).toEqual(['人员甲'])
    const remark = '[aria-label="人员甲发薪备注"]'
    if (isPayroll) await wrapper.get(remark).setValue('保留金工备注')
    const search = wrapper.get(isPayroll ? '[aria-label="搜索薪资档案"]' : '[aria-label="搜索员工"]')
    await search.setValue('人员乙')
    await button(wrapper, '查询').trigger('click')
    expect(names()).toEqual([])
    expect(wrapper.find('nav button[title="金工车间"]').exists()).toBe(false)
    expect(wrapper.get('nav[aria-label="部门架构"]').findAll('button').map(item => item.attributes('aria-label')))
      .toEqual(['全部部门，1 人', '生产部，1 人', '装配车间，1 人'])
    expect(wrapper.get(isPayroll ? 'td.empty' : '.access-empty').text()).toContain('金工车间')
    await search.setValue('')
    await search.trigger('keyup.enter')
    expect(names()).toEqual(['人员甲'])
    expect(departmentButton(wrapper, '金工车间').attributes('aria-pressed')).toBe('true')
    await select('装配车间')
    expect(names()).toEqual(['人员乙'])
    await select('未分配车间')
    expect(names()).toEqual(['人员丙'])
    await select('仓储部')
    expect(names()).toEqual(['人员丁', '人员甲'])
    await select('金工车间')
    if (isPayroll) {
      expect(wrapper.get(remark).element).toHaveProperty('value', '保留金工备注')
      expect(payroll.getEmployeePayrollProfiles).toHaveBeenCalledExactlyOnceWith({ scope: 'factory' })
      expect(payroll.bulkSaveEmployeePayrollProfiles).not.toHaveBeenCalled()
      expect(api.getEmployees).not.toHaveBeenCalled()
    } else {
      expect(api.getEmployees).toHaveBeenCalledOnce()
      expect(payroll.getEmployeePayrollProfiles).not.toHaveBeenCalled()
    }
  })
  it('工资草稿修改实际发薪日后须按新日期重算才能锁定，锁定后仅可选工资月份', async () => {
    useAuthStore().user!.permissions = ['attendance.view_payroll', 'attendance.manage_payroll']
    const month = '2026-12'
    const draft = {
      month, exists: true, batch: { status: 'DRAFT', pay_date: '2027-01-25' }, departments: [], items: [],
      summary: { employee_count: 0, base_salary_total: 0, piece_work_total: 0, gross_salary_total: 0,
        social_security_total: 0, income_tax_total: 0, net_salary_total: 0, company_total_cost: 0 },
    }
    const pay_date = '2027-01-10'
    payroll.getPayrollMonth.mockResolvedValueOnce(draft)
      .mockResolvedValueOnce({ ...draft, batch: { status: 'DRAFT', pay_date } })
      .mockResolvedValueOnce({ ...draft, batch: { status: 'CONFIRMED', pay_date } })
    payroll.generatePayrollMonth.mockResolvedValueOnce({ month, created: 0, updated: 0 })

    const path = '/payroll?month=2026-12'
    const { wrapper } = await render(path)
    const picker = wrapper.findAllComponents(ElDatePicker).find(c => c.props('type') === 'date')!
    expect(picker.props('modelValue')).toBe('2027-01-25')
    expect(button(wrapper, '核对锁定').element).toHaveProperty('disabled', false)
    picker.vm.$emit('update:modelValue', pay_date)
    await flushPromises()
    expect(button(wrapper, '核对锁定').element).toHaveProperty('disabled', true)
    expect(payroll.generatePayrollMonth).not.toHaveBeenCalled()
    await button(wrapper, '刷新考勤并重算').trigger('click')
    await flushPromises()
    expect(payroll.generatePayrollMonth).toHaveBeenCalledExactlyOnceWith({ month, pay_date })
    expect(button(wrapper, '核对锁定').element).toHaveProperty('disabled', false)

    const { wrapper: locked } = await render(path)
    expect(locked.text()).toContain('已核对锁定')
    expect(locked.findAllComponents(ElDatePicker).map(c => c.props('type'))).toEqual(['month'])
  })
  it('没有工资查看权限时不能从独立网址读取薪资档案', async () => {
    grant('attendance.view_attendance')
    const { wrapper } = await render('/payroll/profiles')
    expect(wrapper.text()).toContain('无权查看薪资档案')
    expect(payroll.getEmployeePayrollProfiles).not.toHaveBeenCalled()
  })
  it('薪资档案用 ID 匹配部门，切部门保留未保存的修改', async () => {
    useAuthStore().user!.permissions = ['attendance.view_payroll', 'attendance.manage_payroll']
    const profile = { department_name: '同名部门', in_factory: true, pay_type: 'HOURLY', base_salary: 2000,
      full_attendance_bonus: null, social_security_personal: 123.45, payroll_remark: '' }
    payroll.getEmployeePayrollProfiles.mockResolvedValue({
      rows: [
        { ...profile, employee_id: 'employee-1', display_name: '人员甲', department_ids: ['production'] },
        { ...profile, employee_id: 'employee-2', display_name: '人员乙', department_ids: ['quality'] },
      ], department_tree: departments, departments: [], counts: { factory: 2, non_factory: 0, all: 2, left: 0 }, default_full_attendance_bonus: 80,
    })
    const wrapper = await renderPayrollProfiles()
    await departmentButton(wrapper, '生产部').trigger('click')
    expect(departmentButton(wrapper, '生产部').attributes('aria-pressed')).toBe('true')
    expect(wrapper.get('tbody').text()).toContain('人员甲')
    expect(wrapper.get('tbody').text()).not.toContain('人员乙')
    await wrapper.get('[aria-label="人员甲发薪备注"]').setValue('保留输入')
    await departmentButton(wrapper, '品质部').trigger('click')
    expect(wrapper.get('tbody').text()).toContain('人员乙')
    expect(wrapper.get('tbody').text()).not.toContain('人员甲')
    await departmentButton(wrapper, '全部部门').trigger('click')
    expect(wrapper.get('[aria-label="人员甲发薪备注"]').element).toHaveProperty('value', '保留输入')
    expect(wrapper.text()).toContain('保存全部修改 (1)')
    expect(payroll.getEmployeePayrollProfiles).toHaveBeenCalledExactlyOnceWith({ scope: 'factory' })
    const amount = wrapper.findAllComponents(ElInputNumber).find(c => c.props('ariaLabel') === '人员乙个人社保（元）')!
    expect(amount.props('valueOnClear')).toBe(123.45)
    amount.vm.$emit('update:modelValue', 0)
    amount.vm.$emit('change', 0)
    await flushPromises()
    payroll.bulkSaveEmployeePayrollProfiles.mockResolvedValueOnce({ saved: 2 })
    await button(wrapper, '保存全部修改 (2)').trigger('click')
    await flushPromises()
    const saved = payroll.bulkSaveEmployeePayrollProfiles.mock.calls[0]![0]
    expect(saved[0]).toMatchObject({ employee_id: 'employee-1', payroll_remark: '保留输入' })
    expect(saved[0]).not.toHaveProperty('social_security_personal')
    expect(saved[1]).toMatchObject({ employee_id: 'employee-2', social_security_personal: 0 })
  })
  it('薪资按姓名、编码和部门本地查询，清空或滚动后保留草稿且不重复读取', async () => {
    useAuthStore().user!.permissions = ['attendance.view_payroll', 'attendance.manage_payroll']
    const rows = Array.from({ length: 60 }, (_, i) => ({
      employee_id: `employee-${i}`, display_name: `人员${i}`, employee_code: `CODE-${i}`,
      department_ids: [i === 59 ? 'quality' : 'production'], department_name: i === 59 ? '品质部' : '生产部',
      in_factory: true, pay_type: 'HOURLY', base_salary: 2000, full_attendance_bonus: null,
      social_security_personal: 123.45, payroll_remark: '',
    }))
    payroll.getEmployeePayrollProfiles.mockResolvedValue({
      rows, department_tree: departments, departments: [],
      counts: { factory: 60, non_factory: 0, all: 60, left: 0 }, default_full_attendance_bonus: 80,
    })
    const wrapper = await renderPayrollProfiles()
    const search = wrapper.get('[aria-label="搜索薪资档案"]')
    const scroll = wrapper.get('.fp-panel .erp-list-table-scroll')
    const remark = '[aria-label="人员0发薪备注"]'
    await wrapper.get(remark).setValue('不丢失')
    // 品质部排在生产部之前，最后一行是生产部的人员58。
    expect(wrapper.find('[aria-label="人员59发薪备注"]').exists()).toBe(true)
    expect(wrapper.find('[aria-label="人员58发薪备注"]').exists()).toBe(false)
    scroll.element.scrollTop = 57 * 40
    await scroll.trigger('scroll')
    expect(wrapper.find(remark).exists()).toBe(false)
    expect(wrapper.find('[aria-label="人员59发薪备注"]').exists()).toBe(false)
    expect(wrapper.find('[aria-label="人员58发薪备注"]').exists()).toBe(true)
    await search.setValue(' code-59 ')
    await search.trigger('keyup.enter')
    expect(scroll.element.scrollTop).toBe(0)
    expect(wrapper.findAll('tbody tr')).toHaveLength(1)
    expect(wrapper.get('tbody').text()).toContain('人员59')
    expect(departmentButton(wrapper, '品质部').attributes('aria-label')).toBe('品质部，1 人')
    expect(wrapper.find('nav button[title="生产部"]').exists()).toBe(false)
    await search.setValue('')
    await search.trigger('keyup.enter')
    await departmentButton(wrapper, '生产部').trigger('click')
    await search.setValue('code-59')
    await search.trigger('keyup.enter')
    expect(wrapper.get('tbody').text()).toContain('暂无员工记录')
    await search.setValue('人员52')
    await button(wrapper, '查询').trigger('click')
    expect(wrapper.get('tbody').text()).toContain('人员52')
    await search.setValue('生产部')
    await button(wrapper, '查询').trigger('click')
    expect(wrapper.findAll('tbody tr')).toHaveLength(59)
    await departmentButton(wrapper, '全部部门').trigger('click')
    await search.setValue('')
    await search.trigger('keyup.enter')
    expect(wrapper.findAll('tbody tr')).toHaveLength(60)
    expect(wrapper.get(remark).element).toHaveProperty('value', '不丢失')
    expect(wrapper.text()).toContain('保存全部修改 (1)')
    expect(payroll.getEmployeePayrollProfiles).toHaveBeenCalledExactlyOnceWith({ scope: 'factory' })
    expect(payroll.bulkSaveEmployeePayrollProfiles).not.toHaveBeenCalled()
  })
  it('仅有薪资查看权限时仍可从标题切到只读档案，切换范围不读取员工目录', async () => {
    grant()
    useAuthStore().user!.permissions = ['attendance.view_payroll']
    payroll.getEmployeePayrollProfiles.mockResolvedValue({
      rows: [], department_tree: departments, departments: [], counts: { factory: 0, non_factory: 0, all: 0, left: 0 }, default_full_attendance_bonus: 80,
    })
    const wrapper = await renderPayrollProfiles()
    expect(payroll.getEmployeePayrollProfiles).toHaveBeenCalledExactlyOnceWith({ scope: 'factory' })
    expect(wrapper.text()).toContain('80 元/月')
    expect(wrapper.text()).not.toContain('保存全部修改')
    expect(wrapper.text()).not.toContain('工厂部门白名单')
    expect(wrapper.text()).not.toContain('状态操作')
    await wrapper.findAll('nav button').find(item => item.text().includes('已离职'))!.trigger('click')
    await flushPromises()
    expect(payroll.getEmployeePayrollProfiles).toHaveBeenLastCalledWith({ scope: 'left' })
    expect(api.getEmployees).not.toHaveBeenCalled()
  })
  it.each<{ departments: AccessEmployee['wecom_departments']; values: string[] }>([
    { departments: undefined, values: [] },
    { departments: null, values: [] },
    { departments: [], values: [] },
    { departments: [{ id: 5, name: '生产部' }], values: ['5'] },
    { departments: [{ id: 9, name: null }], values: ['9'] },
    { departments: [{ id: 5, name: '生产部' }, { id: 12, name: '技术支持' }, { id: 9, name: null }], values: ['12', '5', '9'] },
  ])('列表不展示两个部门字段，企微筛选仍只用实际来源 $values', async ({ departments, values }) => {
    api.getEmployees.mockResolvedValueOnce([employee(1, { department: 'ERP归属部门', wecom_departments: departments })])
    const { wrapper } = await render()
    expect(wrapper.find('.employee-wecom-department').exists()).toBe(false)
    expect(wrapper.get('tbody').text()).not.toMatch(/ERP归属部门|生产部|技术支持/)
    const select = wrapper.findAllComponents(ElSelect).find(c => c.props('ariaLabel') === '企业微信部门筛选')!
    const choices = select.findAllComponents({ name: 'ElOption' }).map(c => c.props('value')).sort()
    expect(choices).toEqual([...values, 'all', 'none'])
  })
  it('表格不展示员工编码与登录账号，仍可按账号定位同名员工和操作账号', async () => {
    const username = 'wecom_0123456789abcdef0123456789abcdef'
    api.getEmployees.mockResolvedValueOnce([employee(1, { username }), employee(2, { username: null, account_active: null })])
    const { wrapper } = await render()
    const table = wrapper.get('.employee-table-scroll table')
    const headers = table.findAll('th').map(cell => cell.text())
    expect(headers).not.toContain('员工编码')
    expect(headers).not.toContain('登录账号')
    expect(table.findAll('col')).toHaveLength(headers.length)
    expect(table.get('tbody tr').findAll('td')).toHaveLength(headers.length)
    expect(table.text()).not.toContain('EMP-1')
    expect(table.text()).not.toContain(username)
    expect(table.get('[data-employee-id="employee-2"]').text()).toContain('未开通')
    await wrapper.get('[aria-label="搜索员工"]').setValue(username)
    await button(wrapper, '查询').trigger('click')
    expect(employeeRowIds(wrapper)).toEqual(['employee-1'])
    await button(wrapper, '重置密码').trigger('click')
    expect(wrapper.get('[role="dialog"]').text()).toContain(username)
  })
  it('登录方式后显示真实登录时间与次数，区分未登录、无账号和未知数据', async () => {
    api.getEmployees.mockResolvedValue([
      employee(1, {last_login:'2026-10-23T03:30:00Z', login_count:3}),
      employee(2, {last_login:null, login_count:0}),
      employee(3, {username:null, last_login:null, login_count:null}),
      employee(4),
    ])
    const { wrapper } = await render()
    const headers = wrapper.findAll('th').map(cell => cell.text())
    expect(headers.slice(-4)).toEqual(['登录方式','最后登录时间','登录次数','操作'])
    expect(wrapper.findAll('.employee-login-count').map(cell => cell.text())).toEqual(['3','0','—','UNKNOWN'])
    expect(wrapper.findAll('.employee-last-login').map(cell => cell.text())).toEqual([new Date('2026-10-23T03:30:00Z').toLocaleString('zh-CN',{hour12:false}),'未登录','—','UNKNOWN'])
  })
  it('查询员工编码并按员工/账号状态筛选，空结果明确显示', async () => {
    const { wrapper } = await render()
    await wrapper.get('[aria-label="搜索员工"]').setValue('EMP-2'); await button(wrapper, '查询').trigger('click')
    expect(employeeRowIds(wrapper)).toEqual(['employee-2'])
    wrapper.findAllComponents(ElSelect).find(c => c.props('ariaLabel') === '员工状态筛选')!.vm.$emit('update:modelValue', 'LEFT'); await flushPromises()
    expect(wrapper.text()).toContain('没有符合条件的员工')
    await wrapper.get('[aria-label="搜索员工"]').setValue(''); await button(wrapper, '查询').trigger('click')
    expect(employeeRowIds(wrapper)).toEqual(['employee-3'])
    wrapper.findAllComponents(ElSelect).find(c => c.props('ariaLabel') === '员工状态筛选')!.vm.$emit('update:modelValue', 'all')
    wrapper.findAllComponents(ElSelect).find(c => c.props('ariaLabel') === '账号状态')!.vm.$emit('update:modelValue', 'none'); await flushPromises()
    expect(employeeRowIds(wrapper)).toEqual(['employee-4'])
  })
  it('角色分配筛选重置页码，并与部门和员工状态组合生效', async () => {
    api.getEmployees.mockResolvedValueOnce([
      ...Array.from({ length: 51 }, (_, index) => employee(index + 1, {role_ids: [], department_ids: ['production']})),
      employee(52, {role_ids: ['role-a', 'role-b'], department_ids: ['production']}),
      employee(53, {role_ids: ['role-a'], department_ids: ['quality'], status: 'LEFT'}),
    ])
    const { wrapper } = await render()
    await button(wrapper, '下一页').trigger('click')
    const select = (label: string, value: string) => wrapper.findAllComponents(ElSelect).find(c => c.props('ariaLabel') === label)!.vm.$emit('update:modelValue', value)
    select('角色分配筛选', 'assigned'); await flushPromises()
    expect(wrapper.get('.access-pagination .el-pager .is-active').text()).toBe('1')
    expect(employeeRowIds(wrapper)).toEqual(['employee-52', 'employee-53'])
    await departmentButton(wrapper, '生产部').trigger('click'); await flushPromises()
    expect(wrapper.findAll('tbody tr')).toHaveLength(1)
    select('员工状态筛选', 'LEFT'); await flushPromises()
    expect(wrapper.text()).toContain('没有符合条件的员工')
    select('员工状态筛选', 'all'); select('角色分配筛选', 'unassigned'); await flushPromises()
    expect(wrapper.findAll('tbody tr')).toHaveLength(50)
    expect(employeeRowIds(wrapper)).not.toContain('employee-52')
    select('角色分配筛选', 'all'); await departmentButton(wrapper, '全部部门').trigger('click'); await flushPromises()
    expect(wrapper.text()).toContain('共 53 人')
  })
  it('部门联动具体角色筛选，按角色ID匹配多角色员工，换部门清除旧角色', async () => {
    api.getRoles.mockResolvedValue([
      {id:'assembly', department_id:'production', display_name:'装配车间', archived:false},
      {id:'metal', department_id:'production', display_name:'金工车间', archived:false},
      {id:'quality-role', department_id:'quality', display_name:'装配车间', archived:false},
    ])
    api.getEmployees.mockResolvedValueOnce([
      ...Array.from({length:51}, (_, index) => employee(index + 1, {role_ids:['metal'], department_ids:['production']})),
      employee(52, {role_ids:['metal','assembly'], department_ids:['production','quality']}),
      employee(53, {role_ids:['quality-role'], department_ids:['quality']}),
    ])
    const { wrapper } = await render()
    const select = (label: string) => wrapper.findAllComponents(ElSelect).find(c => c.props('ariaLabel') === label)!
    await departmentButton(wrapper, '生产部').trigger('click'); await flushPromises()
    expect(select('角色筛选').findAllComponents({name:'ElOption'}).map(option => option.props('value'))).toEqual(['all','assembly','metal'])
    await button(wrapper, '下一页').trigger('click')
    select('角色筛选').vm.$emit('update:modelValue', 'assembly'); await flushPromises()
    expect(wrapper.get('.access-pagination .el-pager .is-active').text()).toBe('1')
    expect(employeeRowIds(wrapper)).toEqual(['employee-52'])
    await departmentButton(wrapper, '品质部').trigger('click'); await flushPromises()
    expect(select('角色筛选').props('modelValue')).toBe('all')
    expect(select('角色筛选').findAllComponents({name:'ElOption'}).map(option => option.props('value'))).toEqual(['all','quality-role'])
    select('角色筛选').vm.$emit('update:modelValue', 'quality-role'); await flushPromises()
    expect(employeeRowIds(wrapper)).toEqual(['employee-53'])
    select('角色分配筛选').vm.$emit('update:modelValue', 'unassigned'); await flushPromises()
    expect(wrapper.text()).toContain('没有符合条件的员工')
    select('角色分配筛选').vm.$emit('update:modelValue', 'all')
    await departmentButton(wrapper, '全部部门').trigger('click'); await flushPromises()
    expect(select('角色筛选').findAllComponents({name:'ElOption'})).toHaveLength(4)
    expect(wrapper.text()).toContain('共 53 人')
  })
  it('分页后筛选回到第一页，刷新失败不把旧名单当成功', async () => {
    api.getEmployees.mockResolvedValueOnce(Array.from({ length: 51 }, (_, index) => employee(index + 1)))
    const { wrapper } = await render()
    await button(wrapper, '下一页').trigger('click'); expect(employeeRowIds(wrapper)).toEqual(['employee-51'])
    await wrapper.get('[aria-label="搜索员工"]').setValue('EMP-1'); await button(wrapper, '查询').trigger('click')
    expect(wrapper.get('.access-pagination .el-pager .is-active').text()).toBe('1')
    api.getEmployees.mockRejectedValueOnce(new Error('offline'))
    await button(wrapper, '刷新员工').trigger('click'); await flushPromises()
    expect(wrapper.find('[role="alert"]').exists()).toBe(true); expect(wrapper.findAll('tbody tr')).toHaveLength(0)
  })
  it('只有组织权限时可维护部门，不提供员工读取和删除', async () => {
    grant('organizations.manage_organization')
    const { wrapper } = await render()
    expect(button(wrapper, '从企业微信读取')).toBeUndefined(); expect(button(wrapper, '权限管理')).toBeUndefined()
    expect(api.getDepartments).toHaveBeenCalledOnce()
    await button(wrapper, '部门管理').trigger('click'); await flushPromises()
    expect(api.getDepartments).toHaveBeenCalledOnce()
    expect(wrapper.findComponent({ name: 'EmployeeDepartmentsDialog' }).props('employee')).toEqual(employee(1))
  })
  it('两个入口使用相同操作：就地分配角色，管理员也能选择和删除', async () => {
    const { wrapper, router } = await render()
    await button(wrapper, '分配角色').trigger('click'); await flushPromises()
    expect(wrapper.get('[role="dialog"]').text()).toContain('分配员工角色')
    expect(router.currentRoute.value.path).toBe('/employees')
    await button(wrapper, '取消').trigger('click')
    await wrapper.get('[aria-label="选择本页员工"]').setValue(true)
    expect(wrapper.findAll('tbody tr.selected')).toHaveLength(4)
    expect(wrapper.get('.employee-filters').text()).not.toContain('删除所选')
    expect(wrapper.get('.employee-batch-toolbar').text()).toContain('已选 4 人')
    await button(wrapper, '删除所选').trigger('click')
    expect(wrapper.findComponent({ name: 'DeleteManagementDialog' }).props('items')).toHaveLength(4)
    expect(wrapper.findComponent({ name: 'DeleteManagementDialog' }).props('kind')).toBe('employees')
  })
  it.each(['按映射补充部门', '从企业微信读取'])('%s入口默认启用部门映射', async label => {
    const { wrapper } = await render()
    await button(wrapper, label).trigger('click')
    expect(wrapper.findComponent({ name: 'EmployeeDirectoryDialog' }).props('initialApplyDepartments')).toBe(true)
  })
  it('企业微信部门和本地部门按ID组合筛选，多部门员工也能匹配', async () => {
    api.getEmployees.mockResolvedValueOnce([
      employee(1, { department_ids: ['production', 'quality'], wecom_departments: [{ id: 5, name: '生产部' }, { id: 6, name: '品质部' }] }),
      employee(2, { department_ids: ['quality'], wecom_departments: [{ id: 5, name: '生产部' }] }),
      employee(3, { department_ids: [], wecom_departments: [] }),
      employee(4, { department_ids: undefined, wecom_departments: null }),
    ])
    const { wrapper } = await render()
    const select = (label: string, value: string) => wrapper.findAllComponents(ElSelect).find(c => c.props('ariaLabel') === label)!.vm.$emit('update:modelValue', value)
    await departmentButton(wrapper, '品质部').trigger('click'); select('企业微信部门筛选', '6'); await flushPromises()
    expect(employeeRowIds(wrapper)).toEqual(['employee-1'])
    expect(wrapper.find('nav button[title="未分配部门"]').exists()).toBe(false)
    select('企业微信部门筛选', 'none'); await flushPromises()
    await departmentButton(wrapper, '未分配部门').trigger('click')
    expect(employeeRowIds(wrapper)).toEqual(['employee-3'])
    await departmentButton(wrapper, '全部部门').trigger('click'); select('企业微信部门筛选', 'all'); await flushPromises()
    expect(wrapper.findAll('tbody tr')).toHaveLength(4)
  })
  it('批量部门联动对应角色，点击调整同时提交所选员工及版本', async () => {
    api.getRoles.mockResolvedValue([
      { id: 'prod-role', department_id: 'production', display_name: '生产员工', archived: false },
      { id: 'quality-role', department_id: 'quality', display_name: '质检员', archived: false },
      { id: 'archived-role', department_id: 'production', display_name: '停用角色', archived: true },
    ])
    api.adjustEmployees.mockResolvedValue({ updated_count: 2 })
    const { wrapper } = await render()
    await wrapper.get('[aria-label="选择员工 EMP-1"]').setValue(true)
    await wrapper.get('[aria-label="选择员工 EMP-2"]').setValue(true)
    const department = wrapper.findAllComponents(ElSelect).find(c => c.props('ariaLabel') === '批量调整部门')!
    const roles = wrapper.findAllComponents(ElSelect).find(c => c.props('ariaLabel') === '批量调整角色')!
    expect(department.props('multiple')).toBe(true)
    expect(roles.props('multiple')).toBe(true)
    department.vm.$emit('update:modelValue', ['production']); await flushPromises()
    expect(roles.findAllComponents({ name: 'ElOption' }).map(option => option.props('value'))).toEqual(['prod-role'])
    roles.vm.$emit('update:modelValue', ['prod-role']); await flushPromises()
    department.vm.$emit('update:modelValue', ['production', 'quality']); await flushPromises()
    expect(roles.props('modelValue')).toEqual([])
    expect(roles.findAllComponents({ name: 'ElOption' }).map(option => option.props('value'))).toEqual(['prod-role', 'quality-role'])
    roles.vm.$emit('update:modelValue', ['prod-role', 'quality-role']); await flushPromises()
    await button(wrapper, '调整').trigger('click'); await flushPromises()
    expect(api.adjustEmployees).toHaveBeenCalledWith({items: [{id: 'employee-1', etag: '"employee-1"'}, {id: 'employee-2', etag: '"employee-2"'}], department_ids: ['production', 'quality'], role_ids: ['prod-role', 'quality-role']})
    expect(wrapper.get('.employee-batch-toolbar').text()).toContain('已选 0 人')
  })
  it('角色只来自本次所选部门，失败保留本次选择并显示错误', async () => {
    api.getEmployees.mockResolvedValue([employee(1, {department_ids: ['production', 'quality']}), employee(2, {department_ids: ['quality']})])
    api.getRoles.mockResolvedValue([{id:'prod-role', department_id:'production', display_name:'生产员工', archived:false}, {id:'quality-role', department_id:'quality', display_name:'质检员', archived:false}])
    api.adjustEmployees.mockRejectedValue(new Error('offline'))
    const { wrapper } = await render()
    await wrapper.get('[aria-label="选择本页员工"]').setValue(true)
    const roles = wrapper.findAllComponents(ElSelect).find(c => c.props('ariaLabel') === '批量调整角色')!
    expect(roles.findAllComponents({ name: 'ElOption' })).toHaveLength(0)
    wrapper.findAllComponents(ElSelect).find(c => c.props('ariaLabel') === '批量调整部门')!.vm.$emit('update:modelValue', ['quality']); await flushPromises()
    expect(roles.findAllComponents({ name: 'ElOption' }).map(option => option.props('value'))).toEqual(['quality-role'])
    roles.vm.$emit('update:modelValue', ['quality-role']); await flushPromises()
    await button(wrapper, '调整').trigger('click'); await flushPromises()
    expect(api.adjustEmployees.mock.calls[0]![0]).toMatchObject({department_ids:['quality'], role_ids:['quality-role']})
    expect(wrapper.get('.employee-batch-toolbar').text()).toContain('已选 2 人')
    expect(wrapper.get('[role="alert"]').text()).toContain('操作失败')
  })
  it.each([{departmentIds:[]}, {departmentIds:['production']}])('角色留空时显式覆盖清空，部门以本次选择 $departmentIds 为准', async ({departmentIds}) => {
    api.adjustEmployees.mockResolvedValue({updated_count:1})
    const { wrapper } = await render()
    await wrapper.get('[aria-label="选择员工 EMP-1"]').setValue(true)
    wrapper.findAllComponents(ElSelect).find(c => c.props('ariaLabel') === '批量调整部门')!.vm.$emit('update:modelValue', departmentIds); await flushPromises()
    await button(wrapper, '调整').trigger('click'); await flushPromises()
    expect(api.adjustEmployees).toHaveBeenCalledWith({items:[{id:'employee-1',etag:'"employee-1"'}], department_ids:departmentIds, role_ids:[]})
  })
  it('仅组织管理员不能执行需要同时覆盖部门和角色的批量调整', async () => {
    grant('organizations.manage_organization')
    api.adjustEmployees.mockResolvedValue({updated_count:1})
    const { wrapper } = await render()
    await wrapper.get('[aria-label="选择员工 EMP-1"]').setValue(true)
    const selects = wrapper.findAllComponents(ElSelect)
    expect(selects.some(c => c.props('ariaLabel') === '批量调整角色')).toBe(false)
    expect(selects.some(c => c.props('ariaLabel') === '批量调整部门')).toBe(false)
    expect(button(wrapper, '删除所选')).toBeUndefined()
    expect(button(wrapper, '调整')).toBeUndefined()
    expect(api.adjustEmployees).not.toHaveBeenCalled()
  })
  it('没有目录权限不读员工；权限被撤回清除旧名单与弹窗', async () => {
    grant()
    const { wrapper } = await render()
    expect(api.getEmployees).not.toHaveBeenCalled(); expect(wrapper.text()).toContain('无权限管理权限')
    grant('access_control.manage_accounts'); await flushPromises()
    await button(wrapper, '从企业微信读取').trigger('click')
    grant(); await flushPromises()
    expect(wrapper.findAll('tbody tr')).toHaveLength(0); expect(wrapper.findComponent({ name: 'EmployeeDirectoryDialog' }).exists()).toBe(false)
  })
  it('在途读取晚到不能恢复已撤权名单', async () => {
    let finish!: (rows: AccessEmployee[]) => void
    api.getEmployees.mockImplementationOnce(() => new Promise(resolve => { finish = resolve }))
    const { wrapper } = await render()
    grant(); await flushPromises(); finish([employee(1)]); await flushPromises()
    expect(employeeRowIds(wrapper)).toEqual([])
  })
})

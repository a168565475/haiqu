import { flushPromises, mount } from '@vue/test-utils';
import { createMemoryHistory, createRouter } from 'vue-router';
import { createPinia, setActivePinia } from 'pinia';
import ElementPlus, { ElSelect } from 'element-plus';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import {
  accessStubs,
  currentPage,
  employeeIds,
  button as findButton,
  optionValues,
  select
} from '@/views/settings/access/spec-helpers';
import { useAuthStore } from '@/stores/auth';
import type { AccessEmployee } from '@/types/access';
import EmployeeListView from './index.vue';

const api = vi.hoisted(() => ({
  getEmployees: vi.fn(),
  getDepartments: vi.fn(),
  getRoles: vi.fn(),
  getTeams: vi.fn(),
  getCatalog: vi.fn(),
  adjustEmployees: vi.fn(),
  renameEmployee: vi.fn(),
  setUsername: vi.fn()
}));
vi.mock('@/api/access', async original => ({ ...(await original<object>()), ...api }));
const departments = [
  { id: 'company', unit_code: 'HAIQU', unit_name: '嗨趣', parent_id: null, status: 'ACTIVE' },
  { id: 'production', unit_code: 'DEPT_PRODUCTION', unit_name: '生产部', parent_id: 'company', status: 'ACTIVE' },
  { id: 'quality', unit_name: '品质部', parent_id: 'company', status: 'ACTIVE' }
];
const departmentButton = (wrapper: ReturnType<typeof mount>, title: string) =>
  wrapper.get(`nav[aria-label="部门架构"] button[title="${title}"]`);
const employeeRowIds = employeeIds;
const wrappers: ReturnType<typeof mount>[] = [];
let pinia: ReturnType<typeof createPinia>;
function employee(index: number, overrides: Partial<AccessEmployee> = {}): AccessEmployee {
  return {
    id: `employee-${index}`,
    employee_code: `EMP-${index}`,
    display_name: index < 3 ? '同名员工' : `员工${index}`,
    status: 'ACTIVE',
    username: `user-${index}`,
    account_active: true,
    account_protected: false,
    team_id: null,
    department: '生产部',
    role_ids: [],
    etag: `"employee-${index}"`,
    ...overrides
  };
}
function grant(...permissions: string[]) {
  const auth = useAuthStore();
  auth.user = {
    ...auth.user!,
    username: 'ordinary-manager',
    is_superuser: false,
    effective_access: {
      active: true,
      is_superuser: false,
      roles: [],
      legacy_sources: [],
      version: 'v1',
      actions: Object.fromEntries(
        permissions.map(permission => [
          permission,
          { scopes: ['MODULE'], sources: [{ type: 'ROLE', scope: 'MODULE' }] }
        ])
      )
    }
  };
}
async function render(path = '/employees') {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/employees', component: EmployeeListView },
      { path: '/settings/access', name: 'access-management', component: { template: '<div>账号</div>' } }
    ]
  });
  await router.push(path);
  await router.isReady();
  const wrapper = mount(
    { template: '<router-view />' },
    {
      attachTo: document.body,
      global: {
        plugins: [pinia, router, ElementPlus],
        stubs: {
          ...accessStubs,
          EmployeeDirectoryDialog: true,
          DepartmentMappingDialog: true,
          EmployeeDepartmentsDialog: true,
          DeleteManagementDialog: true
        }
      }
    }
  );
  wrappers.push(wrapper);
  await flushPromises();
  return { wrapper, router };
}
const pagerClass: Record<string, string> = { 下一页: '.btn-next', 上一页: '.btn-prev' };
function button(wrapper: ReturnType<typeof mount>, label: string) {
  return pagerClass[label] ? wrapper.get(pagerClass[label]) : findButton(wrapper, label);
}
beforeEach(() => {
  vi.resetAllMocks();
  pinia = createPinia();
  setActivePinia(pinia);
  useAuthStore().applyAuthResponse({
    authenticated: true,
    user: {
      id: 1,
      username: 'admin',
      display_name: '管理员',
      is_superuser: true,
      employee: { id: 'admin', employee_code: 'ADMIN', display_name: '管理员', status: 'ACTIVE' },
      permissions: [],
      data_scope: 'ALL'
    }
  });
  vi.spyOn(useAuthStore(), 'initialize').mockResolvedValue();
  api.getEmployees.mockResolvedValue([
    employee(1),
    employee(2),
    employee(3, { status: 'LEFT', account_active: false }),
    employee(4, { username: null, account_active: null })
  ]);
  api.getDepartments.mockResolvedValue(departments);
  api.getRoles.mockResolvedValue([]);
  api.getTeams.mockResolvedValue([]);
  api.getCatalog.mockResolvedValue([]);
});
afterEach(() => wrappers.splice(0).forEach(wrapper => wrapper.unmount()));

describe('员工主列表', () => {
  it('组织管理员可修改姓名，只提交所选员工和去除空格的姓名', async () => {
    grant('organizations.manage_organization');
    const { wrapper } = await render();
    await button(wrapper, '修改姓名').trigger('click');
    expect(wrapper.get('[aria-label="员工姓名"]').element).toHaveProperty('value', '同名员工');
    await wrapper.get('[aria-label="员工姓名"]').setValue('  新姓名  ');
    await button(wrapper, '确认保存').trigger('click');
    await flushPromises();
    expect(api.renameEmployee).toHaveBeenCalledExactlyOnceWith(employee(1), '新姓名');
    expect(wrapper.find('[aria-label="员工姓名"]').exists()).toBe(false);
    expect(api.getEmployees).toHaveBeenCalledTimes(2);
  });
  it('空姓名不发送请求，保存失败保留输入并显示错误', async () => {
    const { wrapper } = await render();
    await button(wrapper, '修改姓名').trigger('click');
    await wrapper.get('[aria-label="员工姓名"]').setValue('  ');
    await button(wrapper, '确认保存').trigger('click');
    await flushPromises();
    expect(api.renameEmployee).not.toHaveBeenCalled();
    expect(wrapper.get('[role="alert"]').text()).toContain('请输入员工姓名');
    api.renameEmployee.mockRejectedValueOnce(new Error('failed'));
    await wrapper.get('[aria-label="员工姓名"]').setValue('未保存的姓名');
    await button(wrapper, '确认保存').trigger('click');
    await flushPromises();
    expect(wrapper.get('[aria-label="员工姓名"]').element).toHaveProperty('value', '未保存的姓名');
    expect(wrapper.get('[role="alert"]').text()).toContain('操作失败');
  });
  it('只有账号权限时不显示修改姓名', async () => {
    grant('access_control.manage_accounts');
    const { wrapper } = await render();
    expect(button(wrapper, '修改姓名')).toBeUndefined();
  });
  it('账号管理员可设置登录名，只提交所选员工和去除空格的登录名', async () => {
    const username = 'wecom_0123456789abcdef0123456789abcdef';
    api.getEmployees.mockResolvedValue([employee(1, { username })]);
    grant('access_control.manage_accounts');
    const { wrapper } = await render();
    await button(wrapper, '设置登录名').trigger('click');
    expect(wrapper.get('[role="dialog"]').text()).toContain(username);
    await wrapper.get('[aria-label="登录名"]').setValue('  13800138000  ');
    await button(wrapper, '确认保存').trigger('click');
    await flushPromises();
    expect(api.setUsername).toHaveBeenCalledExactlyOnceWith(employee(1, { username }), '13800138000');
    expect(wrapper.find('[aria-label="登录名"]').exists()).toBe(false);
    expect(api.getEmployees).toHaveBeenCalledTimes(2);
  });
  it('空登录名不发送请求', async () => {
    const { wrapper } = await render();
    await button(wrapper, '设置登录名').trigger('click');
    await wrapper.get('[aria-label="登录名"]').setValue('  ');
    await button(wrapper, '确认保存').trigger('click');
    await flushPromises();
    expect(api.setUsername).not.toHaveBeenCalled();
    expect(wrapper.get('[role="alert"]').text()).toContain('请输入登录名');
  });
  it('受保护的账号和没有账号权限时不能设置登录名，没有账号的员工不显示', async () => {
    api.getEmployees.mockResolvedValue([employee(1, { account_protected: true })]);
    const { wrapper } = await render();
    expect(button(wrapper, '设置登录名').attributes('disabled')).toBeDefined();
    grant('organizations.manage_organization');
    api.getEmployees.mockResolvedValue([employee(1)]);
    const other = await render();
    expect(button(other.wrapper, '设置登录名').attributes('disabled')).toBeDefined();
    api.getEmployees.mockResolvedValue([employee(4, { username: null, account_active: null })]);
    const none = await render();
    expect(button(none.wrapper, '设置登录名')).toBeUndefined();
  });
  it('使用统一员工列表，标题位于筛选卡片内，不自动读取企微', async () => {
    const { wrapper } = await render();
    expect(api.getEmployees).toHaveBeenCalledOnce();
    expect(api.getRoles).toHaveBeenCalledOnce();
    expect(api.getDepartments).toHaveBeenCalledOnce();
    expect(employeeRowIds(wrapper)).toEqual(['employee-1', 'employee-2', 'employee-3', 'employee-4']);
    expect(wrapper.findComponent({ name: 'EmployeeDirectoryDialog' }).attributes('modelvalue')).toBe('false');
    expect(wrapper.text()).not.toContain('统一员工档案供账号、考勤与车间配置使用。');
    expect(wrapper.text()).not.toContain('部门归属不会自动分配角色');
    expect(wrapper.get('h1').text()).toBe('员工');
    expect(wrapper.text()).not.toContain('工厂薪资档案');
    expect(wrapper.findAll('th').map(cell => cell.text())).not.toContain('部门');
    expect(wrapper.findAll('th').map(cell => cell.text())).not.toContain('企业微信部门');
  });
  it('左侧按架构包含下级并按员工去重，直属和未分配分开统计', async () => {
    api.getDepartments.mockResolvedValueOnce([
      ...departments,
      { id: 'assembly', unit_name: '装配组', parent_id: 'production', status: 'ACTIVE' }
    ]);
    api.getEmployees.mockResolvedValueOnce([
      employee(1, { department_ids: ['production', 'assembly'] }),
      employee(2, { department_ids: ['assembly'] }),
      employee(3, { department_ids: ['company'] }),
      employee(4, { department_ids: [] }),
      employee(5, { department_ids: undefined })
    ]);
    const { wrapper } = await render();
    expect(wrapper.find('[aria-label="部门筛选"]').exists()).toBe(false);
    expect(departmentButton(wrapper, '全部部门').attributes('aria-label')).toBe('全部部门，5 人');
    expect(departmentButton(wrapper, '生产部').attributes('aria-label')).toBe('生产部，2 人');
    expect(departmentButton(wrapper, '未分配部门').attributes('aria-label')).toBe('未分配部门，1 人');
    await departmentButton(wrapper, '生产部').trigger('click');
    expect(employeeRowIds(wrapper)).toEqual(['employee-1', 'employee-2']);
    await departmentButton(wrapper, '嗨趣（直属）').trigger('click');
    expect(employeeRowIds(wrapper)).toEqual(['employee-3']);
  });
  it('按生产部实际车间分组，兼岗不重复，查询和清空保留所选车间', async () => {
    const tree = [
      ...departments,
      { id: 'warehouse', unit_code: 'DEPT_WAREHOUSE', unit_name: '仓储部', parent_id: 'company', status: 'ACTIVE' }
    ];
    api.getDepartments.mockResolvedValue(tree);
    api.getEmployees.mockResolvedValue([
      employee(1, {
        display_name: '人员甲',
        department: '仓储部、生产部',
        department_ids: ['warehouse', 'production'],
        workshop_name: '金工车间',
        wecom_departments: [{ id: 5, name: '装配车间' }]
      }),
      employee(2, { display_name: '人员乙', department_ids: ['production'], workshop_name: '装配车间' }),
      employee(3, { display_name: '人员丙', department_ids: ['production'], workshop_name: '' }),
      employee(4, {
        display_name: '人员丁',
        department: '仓储部',
        department_ids: ['warehouse'],
        workshop_name: '金工车间'
      })
    ]);
    const { wrapper } = await render();
    const choose = (name: string) => departmentButton(wrapper, name).trigger('click');
    const names = () => wrapper.findAll('[data-employee-id]').map(cell => cell.text());
    expect(departmentButton(wrapper, '全部部门').attributes('aria-label')).toBe('全部部门，4 人');
    expect(wrapper.get('thead').text()).not.toContain('部门');
    expect(wrapper.get('nav[aria-label="部门架构"]').text()).not.toMatch(/品质部|嗨趣（直属）|未分配部门/);
    await choose('生产部');
    expect(names()).toEqual(['人员甲', '人员乙', '人员丙']);
    for (const name of ['金工车间', '装配车间', '未分配车间']) {
      expect(departmentButton(wrapper, name).attributes('aria-label')).toBe(`${name}，1 人`);
    }
    await choose('金工车间');
    expect(names()).toEqual(['人员甲']);
    const search = wrapper.get('[aria-label="搜索员工"]');
    await search.setValue('人员乙');
    await button(wrapper, '查询').trigger('click');
    expect(names()).toEqual([]);
    expect(wrapper.find('nav button[title="金工车间"]').exists()).toBe(false);
    expect(
      wrapper
        .get('nav[aria-label="部门架构"]')
        .findAll('button')
        .map(item => item.attributes('aria-label'))
    ).toEqual(['全部部门，1 人', '生产部，1 人', '装配车间，1 人']);
    expect(wrapper.text()).toContain('金工车间没有符合条件的员工');
    await search.setValue('');
    await search.trigger('keydown', { key: 'Enter' });
    expect(names()).toEqual(['人员甲']);
    expect(departmentButton(wrapper, '金工车间').attributes('aria-pressed')).toBe('true');
    await choose('装配车间');
    expect(names()).toEqual(['人员乙']);
    await choose('未分配车间');
    expect(names()).toEqual(['人员丙']);
    await choose('仓储部');
    expect(names()).toEqual(['人员丁', '人员甲']);
    expect(api.getEmployees).toHaveBeenCalledOnce();
  });
  it.each<{ departments: AccessEmployee['wecom_departments']; values: string[] }>([
    { departments: undefined, values: [] },
    { departments: null, values: [] },
    { departments: [], values: [] },
    { departments: [{ id: 5, name: '生产部' }], values: ['5'] },
    { departments: [{ id: 9, name: null }], values: ['9'] },
    {
      departments: [
        { id: 5, name: '生产部' },
        { id: 12, name: '技术支持' },
        { id: 9, name: null }
      ],
      values: ['12', '5', '9']
    }
  ])('列表不展示两个部门字段，企微筛选仍只用实际来源 $values', async ({ departments: wecomDepartments, values }) => {
    api.getEmployees.mockResolvedValueOnce([
      employee(1, { department: 'ERP归属部门', wecom_departments: wecomDepartments })
    ]);
    const { wrapper } = await render();
    expect(wrapper.find('.employee-wecom-department').exists()).toBe(false);
    expect(wrapper.get('tbody').text()).not.toMatch(/ERP归属部门|生产部|技术支持/);
    const choices = optionValues(wrapper, '企业微信部门筛选').sort();
    expect(choices).toEqual([...values, 'all', 'none']);
  });
  it('表格不展示员工编码与登录账号，仍可按账号定位同名员工和操作账号', async () => {
    const username = 'wecom_0123456789abcdef0123456789abcdef';
    api.getEmployees.mockResolvedValueOnce([
      employee(1, { username }),
      employee(2, { username: null, account_active: null })
    ]);
    const { wrapper } = await render();
    const table = wrapper.get('.employee-table');
    const headers = table.findAll('th').map(cell => cell.text());
    expect(headers).not.toContain('员工编码');
    expect(headers).not.toContain('登录账号');
    expect(table.get('.el-table__row').findAll('td')).toHaveLength(headers.length);
    expect(table.text()).not.toContain('EMP-1');
    expect(table.text()).not.toContain(username);
    expect(table.findAll('.el-table__row')[1].text()).toContain('未开通');
    await wrapper.get('[aria-label="搜索员工"]').setValue(username);
    await button(wrapper, '查询').trigger('click');
    expect(employeeRowIds(wrapper)).toEqual(['employee-1']);
    await button(wrapper, '重置密码').trigger('click');
    expect(wrapper.get('[role="dialog"]').text()).toContain(username);
  });
  it('登录方式后显示真实登录时间与次数，区分未登录、无账号和未知数据', async () => {
    api.getEmployees.mockResolvedValue([
      employee(1, { last_login: '2026-10-23T03:30:00Z', login_count: 3 }),
      employee(2, { last_login: null, login_count: 0 }),
      employee(3, { username: null, last_login: null, login_count: null }),
      employee(4)
    ]);
    const { wrapper } = await render();
    const headers = wrapper.findAll('th').map(cell => cell.text());
    expect(headers.slice(-4)).toEqual(['登录方式', '最后登录时间', '登录次数', '操作']);
    expect(wrapper.findAll('.employee-login-count').map(cell => cell.text())).toEqual(['3', '0', '—', 'UNKNOWN']);
    expect(wrapper.findAll('.employee-last-login').map(cell => cell.text())).toEqual([
      '2026-10-23 11:30',
      '未登录',
      '—',
      'UNKNOWN'
    ]);
  });
  it('查询员工编码并按员工/账号状态筛选，空结果明确显示', async () => {
    const { wrapper } = await render();
    await wrapper.get('[aria-label="搜索员工"]').setValue('EMP-2');
    await button(wrapper, '查询').trigger('click');
    expect(employeeRowIds(wrapper)).toEqual(['employee-2']);
    select(wrapper, '员工状态筛选').vm.$emit('update:modelValue', 'LEFT');
    await flushPromises();
    expect(wrapper.text()).toContain('没有符合条件的员工');
    await wrapper.get('[aria-label="搜索员工"]').setValue('');
    await button(wrapper, '查询').trigger('click');
    expect(employeeRowIds(wrapper)).toEqual(['employee-3']);
    select(wrapper, '员工状态筛选').vm.$emit('update:modelValue', 'all');
    select(wrapper, '账号状态').vm.$emit('update:modelValue', 'none');
    await flushPromises();
    expect(employeeRowIds(wrapper)).toEqual(['employee-4']);
  });
  it('角色分配筛选重置页码，并与部门和员工状态组合生效', async () => {
    api.getEmployees.mockResolvedValueOnce([
      ...Array.from({ length: 51 }, (_, index) =>
        employee(index + 1, { role_ids: [], department_ids: ['production'] })
      ),
      employee(52, { role_ids: ['role-a', 'role-b'], department_ids: ['production'] }),
      employee(53, { role_ids: ['role-a'], department_ids: ['quality'], status: 'LEFT' })
    ]);
    const { wrapper } = await render();
    await button(wrapper, '下一页').trigger('click');
    const choose = (label: string, value: string) => select(wrapper, label).vm.$emit('update:modelValue', value);
    choose('角色分配筛选', 'assigned');
    await flushPromises();
    expect(currentPage(wrapper)).toBe('1');
    expect(employeeRowIds(wrapper)).toEqual(['employee-52', 'employee-53']);
    await departmentButton(wrapper, '生产部').trigger('click');
    await flushPromises();
    expect(employeeRowIds(wrapper)).toHaveLength(1);
    choose('员工状态筛选', 'LEFT');
    await flushPromises();
    expect(wrapper.text()).toContain('没有符合条件的员工');
    choose('员工状态筛选', 'all');
    choose('角色分配筛选', 'unassigned');
    await flushPromises();
    expect(employeeRowIds(wrapper)).toHaveLength(50);
    expect(employeeRowIds(wrapper)).not.toContain('employee-52');
    choose('角色分配筛选', 'all');
    await departmentButton(wrapper, '全部部门').trigger('click');
    await flushPromises();
    expect(wrapper.text()).toContain('共 53 条');
  });
  it('部门联动具体角色筛选，按角色ID匹配多角色员工，换部门清除旧角色', async () => {
    api.getRoles.mockResolvedValue([
      { id: 'assembly', department_id: 'production', display_name: '装配车间', archived: false },
      { id: 'metal', department_id: 'production', display_name: '金工车间', archived: false },
      { id: 'quality-role', department_id: 'quality', display_name: '装配车间', archived: false }
    ]);
    api.getEmployees.mockResolvedValueOnce([
      ...Array.from({ length: 51 }, (_, index) =>
        employee(index + 1, { role_ids: ['metal'], department_ids: ['production'] })
      ),
      employee(52, { role_ids: ['metal', 'assembly'], department_ids: ['production', 'quality'] }),
      employee(53, { role_ids: ['quality-role'], department_ids: ['quality'] })
    ]);
    const { wrapper } = await render();
    await departmentButton(wrapper, '生产部').trigger('click');
    await flushPromises();
    expect(optionValues(wrapper, '角色筛选')).toEqual(['all', 'assembly', 'metal']);
    await button(wrapper, '下一页').trigger('click');
    select(wrapper, '角色筛选').vm.$emit('update:modelValue', 'assembly');
    await flushPromises();
    expect(currentPage(wrapper)).toBe('1');
    expect(employeeRowIds(wrapper)).toEqual(['employee-52']);
    await departmentButton(wrapper, '品质部').trigger('click');
    await flushPromises();
    expect(select(wrapper, '角色筛选').props('modelValue')).toBe('all');
    expect(optionValues(wrapper, '角色筛选')).toEqual(['all', 'quality-role']);
    select(wrapper, '角色筛选').vm.$emit('update:modelValue', 'quality-role');
    await flushPromises();
    expect(employeeRowIds(wrapper)).toEqual(['employee-53']);
    select(wrapper, '角色分配筛选').vm.$emit('update:modelValue', 'unassigned');
    await flushPromises();
    expect(wrapper.text()).toContain('没有符合条件的员工');
    select(wrapper, '角色分配筛选').vm.$emit('update:modelValue', 'all');
    await departmentButton(wrapper, '全部部门').trigger('click');
    await flushPromises();
    expect(select(wrapper, '角色筛选').findAllComponents({ name: 'ElOption' })).toHaveLength(4);
    expect(wrapper.text()).toContain('共 53 条');
  });
  it('分页后筛选回到第一页，刷新失败不把旧名单当成功', async () => {
    api.getEmployees.mockResolvedValueOnce(Array.from({ length: 51 }, (_, index) => employee(index + 1)));
    const { wrapper } = await render();
    await button(wrapper, '下一页').trigger('click');
    expect(employeeRowIds(wrapper)).toEqual(['employee-51']);
    await wrapper.get('[aria-label="搜索员工"]').setValue('EMP-1');
    await button(wrapper, '查询').trigger('click');
    expect(currentPage(wrapper)).toBe('1');
    api.getEmployees.mockRejectedValueOnce(new Error('offline'));
    await button(wrapper, '刷新员工').trigger('click');
    await flushPromises();
    expect(wrapper.find('[role="alert"]').exists()).toBe(true);
    expect(employeeRowIds(wrapper)).toHaveLength(0);
  });
  it('只有组织权限时可维护部门，不提供员工读取和删除', async () => {
    grant('organizations.manage_organization');
    const { wrapper } = await render();
    expect(button(wrapper, '从企业微信读取')).toBeUndefined();
    expect(button(wrapper, '权限管理')).toBeUndefined();
    expect(api.getDepartments).toHaveBeenCalledOnce();
    await button(wrapper, '部门管理').trigger('click');
    await flushPromises();
    expect(api.getDepartments).toHaveBeenCalledOnce();
    expect(wrapper.findComponent({ name: 'EmployeeDepartmentsDialog' }).props('employee')).toEqual(employee(1));
  });
  it('两个入口使用相同操作：就地分配角色，管理员也能选择和删除', async () => {
    const { wrapper, router } = await render();
    await button(wrapper, '分配角色').trigger('click');
    await flushPromises();
    expect(wrapper.get('[role="dialog"]').text()).toContain('分配员工角色');
    expect(router.currentRoute.value.path).toBe('/employees');
    await button(wrapper, '取消').trigger('click');
    await wrapper.get('[aria-label="选择本页员工"]').setValue(true);
    expect(wrapper.findAll('tbody tr.selected')).toHaveLength(4);
    expect(wrapper.get('[data-testid="employee-filters"]').text()).not.toContain('删除所选');
    expect(wrapper.get('.employee-batch-toolbar').text()).toContain('已选 4 人');
    await button(wrapper, '删除所选').trigger('click');
    expect(wrapper.findComponent({ name: 'DeleteManagementDialog' }).props('items')).toHaveLength(4);
    expect(wrapper.findComponent({ name: 'DeleteManagementDialog' }).props('kind')).toBe('employees');
  });
  it.each(['按映射补充部门', '从企业微信读取'])('%s入口默认启用部门映射', async label => {
    const { wrapper } = await render();
    await button(wrapper, label).trigger('click');
    expect(wrapper.findComponent({ name: 'EmployeeDirectoryDialog' }).props('initialApplyDepartments')).toBe(true);
  });
  it('企业微信部门和本地部门按ID组合筛选，多部门员工也能匹配', async () => {
    api.getEmployees.mockResolvedValueOnce([
      employee(1, {
        department_ids: ['production', 'quality'],
        wecom_departments: [
          { id: 5, name: '生产部' },
          { id: 6, name: '品质部' }
        ]
      }),
      employee(2, { department_ids: ['quality'], wecom_departments: [{ id: 5, name: '生产部' }] }),
      employee(3, { department_ids: [], wecom_departments: [] }),
      employee(4, { department_ids: undefined, wecom_departments: null })
    ]);
    const { wrapper } = await render();
    const choose = (label: string, value: string) => select(wrapper, label).vm.$emit('update:modelValue', value);
    await departmentButton(wrapper, '品质部').trigger('click');
    choose('企业微信部门筛选', '6');
    await flushPromises();
    expect(employeeRowIds(wrapper)).toEqual(['employee-1']);
    expect(wrapper.find('nav button[title="未分配部门"]').exists()).toBe(false);
    choose('企业微信部门筛选', 'none');
    await flushPromises();
    await departmentButton(wrapper, '未分配部门').trigger('click');
    expect(employeeRowIds(wrapper)).toEqual(['employee-3']);
    await departmentButton(wrapper, '全部部门').trigger('click');
    choose('企业微信部门筛选', 'all');
    await flushPromises();
    expect(employeeRowIds(wrapper)).toHaveLength(4);
  });
  it('批量部门联动对应角色，点击调整同时提交所选员工及版本', async () => {
    api.getRoles.mockResolvedValue([
      { id: 'prod-role', department_id: 'production', display_name: '生产员工', archived: false },
      { id: 'quality-role', department_id: 'quality', display_name: '质检员', archived: false },
      { id: 'archived-role', department_id: 'production', display_name: '停用角色', archived: true }
    ]);
    api.adjustEmployees.mockResolvedValue({ updated_count: 2 });
    const { wrapper } = await render();
    await wrapper.get('[aria-label="选择员工 EMP-1"]').setValue(true);
    await wrapper.get('[aria-label="选择员工 EMP-2"]').setValue(true);
    const department = select(wrapper, '批量调整部门');
    const roles = select(wrapper, '批量调整角色');
    expect(department.props('multiple')).toBe(true);
    expect(roles.props('multiple')).toBe(true);
    department.vm.$emit('update:modelValue', ['production']);
    await flushPromises();
    expect(roles.findAllComponents({ name: 'ElOption' }).map(option => option.props('value'))).toEqual(['prod-role']);
    roles.vm.$emit('update:modelValue', ['prod-role']);
    await flushPromises();
    department.vm.$emit('update:modelValue', ['production', 'quality']);
    await flushPromises();
    expect(roles.props('modelValue')).toEqual([]);
    expect(roles.findAllComponents({ name: 'ElOption' }).map(option => option.props('value'))).toEqual([
      'prod-role',
      'quality-role'
    ]);
    roles.vm.$emit('update:modelValue', ['prod-role', 'quality-role']);
    await flushPromises();
    await button(wrapper, '调整').trigger('click');
    await flushPromises();
    expect(api.adjustEmployees).toHaveBeenCalledWith({
      items: [
        { id: 'employee-1', etag: '"employee-1"' },
        { id: 'employee-2', etag: '"employee-2"' }
      ],
      department_ids: ['production', 'quality'],
      role_ids: ['prod-role', 'quality-role']
    });
    expect(wrapper.get('.employee-batch-toolbar').text()).toContain('已选 0 人');
  });
  it('角色只来自本次所选部门，失败保留本次选择并显示错误', async () => {
    api.getEmployees.mockResolvedValue([
      employee(1, { department_ids: ['production', 'quality'] }),
      employee(2, { department_ids: ['quality'] })
    ]);
    api.getRoles.mockResolvedValue([
      { id: 'prod-role', department_id: 'production', display_name: '生产员工', archived: false },
      { id: 'quality-role', department_id: 'quality', display_name: '质检员', archived: false }
    ]);
    api.adjustEmployees.mockRejectedValue(new Error('offline'));
    const { wrapper } = await render();
    await wrapper.get('[aria-label="选择本页员工"]').setValue(true);
    const roles = select(wrapper, '批量调整角色');
    expect(roles.findAllComponents({ name: 'ElOption' })).toHaveLength(0);
    select(wrapper, '批量调整部门').vm.$emit('update:modelValue', ['quality']);
    await flushPromises();
    expect(roles.findAllComponents({ name: 'ElOption' }).map(option => option.props('value'))).toEqual([
      'quality-role'
    ]);
    roles.vm.$emit('update:modelValue', ['quality-role']);
    await flushPromises();
    await button(wrapper, '调整').trigger('click');
    await flushPromises();
    expect(api.adjustEmployees.mock.calls[0]![0]).toMatchObject({
      department_ids: ['quality'],
      role_ids: ['quality-role']
    });
    expect(wrapper.get('.employee-batch-toolbar').text()).toContain('已选 2 人');
    expect(wrapper.get('[role="alert"]').text()).toContain('操作失败');
  });
  it.each([{ departmentIds: [] }, { departmentIds: ['production'] }])(
    '角色留空时显式覆盖清空，部门以本次选择 $departmentIds 为准',
    async ({ departmentIds }) => {
      api.adjustEmployees.mockResolvedValue({ updated_count: 1 });
      const { wrapper } = await render();
      await wrapper.get('[aria-label="选择员工 EMP-1"]').setValue(true);
      select(wrapper, '批量调整部门').vm.$emit('update:modelValue', departmentIds);
      await flushPromises();
      await button(wrapper, '调整').trigger('click');
      await flushPromises();
      expect(api.adjustEmployees).toHaveBeenCalledWith({
        items: [{ id: 'employee-1', etag: '"employee-1"' }],
        department_ids: departmentIds,
        role_ids: []
      });
    }
  );
  it('仅组织管理员不能执行需要同时覆盖部门和角色的批量调整', async () => {
    grant('organizations.manage_organization');
    api.adjustEmployees.mockResolvedValue({ updated_count: 1 });
    const { wrapper } = await render();
    await wrapper.get('[aria-label="选择员工 EMP-1"]').setValue(true);
    const selects = wrapper.findAllComponents(ElSelect);
    expect(selects.some(c => c.props('ariaLabel') === '批量调整角色')).toBe(false);
    expect(selects.some(c => c.props('ariaLabel') === '批量调整部门')).toBe(false);
    expect(button(wrapper, '删除所选')).toBeUndefined();
    expect(button(wrapper, '调整')).toBeUndefined();
    expect(api.adjustEmployees).not.toHaveBeenCalled();
  });
  it('没有目录权限不读员工；权限被撤回清除旧名单与弹窗', async () => {
    grant();
    const { wrapper } = await render();
    expect(api.getEmployees).not.toHaveBeenCalled();
    expect(wrapper.text()).toContain('无权限管理权限');
    grant('access_control.manage_accounts');
    await flushPromises();
    await button(wrapper, '从企业微信读取').trigger('click');
    grant();
    await flushPromises();
    expect(employeeRowIds(wrapper)).toHaveLength(0);
    expect(wrapper.findComponent({ name: 'EmployeeDirectoryDialog' }).exists()).toBe(false);
  });
  it('在途读取晚到不能恢复已撤权名单', async () => {
    let finish!: (rows: AccessEmployee[]) => void;
    api.getEmployees.mockImplementationOnce(
      () =>
        new Promise(resolve => {
          finish = resolve;
        })
    );
    const { wrapper } = await render();
    grant();
    await flushPromises();
    finish([employee(1)]);
    await flushPromises();
    expect(employeeRowIds(wrapper)).toEqual([]);
  });
});

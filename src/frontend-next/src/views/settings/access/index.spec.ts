import { flushPromises, mount } from '@vue/test-utils';
import { type LocationQueryRaw, createMemoryHistory, createRouter } from 'vue-router';
import { createPinia, setActivePinia } from 'pinia';
import ElementPlus, { ElMessage, ElOption, ElSelect } from 'element-plus';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { hasAnyUnsavedChanges } from '@/hooks/use-unsaved-changes';
import { pageInstanceKey } from '@/utils/pageInstanceKey';
import { useAuthStore } from '@/stores/auth';
import type { AccessEmployee, AccessRole, CatalogEntry } from '@/types/access';
import AccessManagementView from './index.vue';
import { accessStubs, button, currentPage, employeeIds } from './spec-helpers';
import type { AccessPage } from './use-access-page';

const api = vi.hoisted(() => ({
  getRoles: vi.fn(),
  getEmployees: vi.fn(),
  getTeams: vi.fn(),
  getCatalog: vi.fn(),
  getDepartments: vi.fn(),
  setRoleDepartment: vi.fn(),
  assignRoles: vi.fn(),
  setTeamMembers: vi.fn(),
  updateTeam: vi.fn(),
  getScopeOptions: vi.fn(),
  saveGrants: vi.fn()
}));
vi.mock('@/api/access', async original => ({ ...(await original<object>()), ...api }));
const role: AccessRole = {
  id: '10000000-0000-4000-8000-000000000001',
  role_code: 'ROLE_ONE',
  display_name: '测试角色',
  description: '',
  department_id: null,
  archived: false,
  assigned_employee_count: 0,
  grants: [],
  etag: 'role-v1'
};
function employee(index: number): AccessEmployee {
  return {
    id: `00000000-0000-4000-8000-${String(index).padStart(12, '0')}`,
    employee_code: `EMP-${index}`,
    workshop_name: index === 101 ? '装配车间' : '金工车间',
    display_name: index === 1 || index === 101 ? '同名员工' : `员工${index}`,
    status: 'ACTIVE',
    username: `account_${index}`,
    account_active: true,
    account_protected: false,
    team_id: null,
    department: '生产部',
    department_ids: ['department-production'],
    role_ids: [],
    etag: `employee-${index}-v1`
  };
}
const target = employee(101);
const wrappers: ReturnType<typeof mount>[] = [];
let pinia: ReturnType<typeof createPinia>;
function grantDraft(wrapper: ReturnType<typeof mount>) {
  const { setupState } = wrapper.findComponent(AccessManagementView).vm.$ as unknown as {
    setupState: { page: AccessPage };
  };
  return setupState.page.roleGrants.grants;
}
async function render(query: LocationQueryRaw = {}, realPermissionCells = false) {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/settings/access', name: 'access-management', component: AccessManagementView },
      { path: '/employees', name: 'employee-list', component: AccessManagementView, props: { employeesOnly: true } }
    ]
  });
  await router.push({ path: query.tab === 'employees' ? '/employees' : '/settings/access', query });
  await router.isReady();
  const wrapper = mount(
    {
      setup: () => ({ pageInstanceKey }),
      template:
        '<RouterView v-slot="{ Component, route }"><div :key="pageInstanceKey(route, 1)"><component :is="Component" /></div></RouterView>'
    },
    {
      attachTo: document.body,
      global: { plugins: [pinia, router, ElementPlus], stubs: { ...accessStubs, PermissionCell: !realPermissionCells } }
    }
  );
  wrappers.push(wrapper);
  await flushPromises();
  return { wrapper, router };
}
beforeEach(() => {
  pinia = createPinia();
  setActivePinia(pinia);
  vi.resetAllMocks();
  const auth = useAuthStore();
  auth.applyAuthResponse({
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
  vi.spyOn(auth, 'initialize').mockResolvedValue();
  vi.spyOn(ElMessage, 'warning').mockImplementation(() => ({ close: vi.fn() }));
  vi.spyOn(ElMessage, 'success').mockImplementation(() => ({ close: vi.fn() }));
  api.getRoles.mockResolvedValue([role]);
  api.getEmployees.mockResolvedValue(Array.from({ length: 101 }, (_, index) => employee(index + 1)));
  api.getTeams.mockResolvedValue([]);
  api.getCatalog.mockResolvedValue([]);
  api.assignRoles.mockResolvedValue(target);
  api.getDepartments.mockResolvedValue([
    {
      id: 'department-production',
      unit_code: 'DEPT_PRODUCTION',
      unit_name: '生产部',
      parent_id: null,
      status: 'ACTIVE',
      sort_order: 40,
      etag: 'dep-v1'
    },
    {
      id: 'department-support',
      unit_code: 'DEPT_SUPPORT',
      unit_name: '技术支持',
      parent_id: null,
      status: 'ACTIVE',
      sort_order: 110,
      etag: 'dep-v1'
    }
  ]);
});
afterEach(() => {
  wrappers.splice(0).forEach(wrapper => wrapper.unmount());
  vi.restoreAllMocks();
});

describe('角色权限按模块与行批量勾选', () => {
  const entry = (code: string, resource: string, action: string, extra: Partial<CatalogEntry> = {}): CatalogEntry => ({
    code,
    resource,
    action,
    label: code,
    resource_name: resource,
    action_name: action,
    module: 'production_tasks',
    module_name: '生产',
    scopes: ['MODULE', 'WORKSHOP'],
    available: true,
    integration_stage: 5,
    implied_permissions: [],
    ...extra
  });
  const entries = [
    entry('production.view', '任务', 'view'),
    entry('production.add', '任务', 'add'),
    entry('production.finish', '任务', 'special'),
    entry('production.delete', '任务', 'delete', { available: false }),
    entry('schedule.view', '排产', 'view'),
    entry('customers.view', '客户', 'view', {
      module: 'customers',
      module_name: '客户',
      scopes: ['OWN', 'TEAM', 'ALL']
    })
  ];
  beforeEach(() => {
    api.getCatalog.mockResolvedValue(entries);
    api.getScopeOptions.mockResolvedValue({
      enabled: true,
      workshops: [{ id: 'metal', name: '金工', active: true }],
      crafts: []
    });
  });
  async function selectModule(wrapper: ReturnType<typeof mount>, value = 'production-management') {
    wrapper
      .findAllComponents(ElSelect)
      .find(item => item.props('ariaLabel') === '业务分区')!
      .vm.$emit('update:modelValue', value);
    await flushPromises();
  }
  function draft(wrapper: ReturnType<typeof mount>) {
    return grantDraft(wrapper).value;
  }
  it('行全选包含专项操作、跳过未开放项，单项取消后显示半选，未保存不发送写请求', async () => {
    const { wrapper } = await render({}, true);
    await wrapper.get('[aria-label="任务本行全选"]').setValue(true);
    expect(draft(wrapper)).toEqual([
      { permission: 'production.view', scope: 'MODULE' },
      { permission: 'production.add', scope: 'MODULE' },
      { permission: 'production.finish', scope: 'MODULE' }
    ]);
    expect(wrapper.get('[aria-label="任务本行全选"]').attributes('aria-checked')).toBe('true');
    await button(wrapper, '配置 1').trigger('click');
    expect((wrapper.get('[aria-label="production.finish"]').element as HTMLInputElement).checked).toBe(true);
    await button(wrapper, '关闭').trigger('click');
    await wrapper.get('[aria-label="production.add"]').setValue(false);
    expect((wrapper.get('[aria-label="任务本行全选"]').element as HTMLInputElement).indeterminate).toBe(true);
    await wrapper.get('[aria-label="任务本行全选"]').setValue(true);
    await wrapper.get('[aria-label="任务本行全选"]').setValue(false);
    expect(draft(wrapper)).toEqual([]);
    expect(api.saveGrants).not.toHaveBeenCalled();
  });
  it('模块全选覆盖搜索隐藏的同行模块，保留已有资源与多范围，沿用确认保存和版本信息', async () => {
    const retained: AccessRole['grants'] = [
      { permission: 'production.view', scope: 'WORKSHOP', resource_ids: ['metal'] },
      { permission: 'customers.view', scope: 'OWN' },
      { permission: 'customers.view', scope: 'TEAM' }
    ];
    api.getRoles.mockResolvedValue([{ ...role, grants: retained }]);
    api.saveGrants.mockResolvedValue(role);
    const { wrapper } = await render({}, true);
    expect(wrapper.get('[aria-label="本模块全选"]').attributes('disabled')).toBeDefined();
    await selectModule(wrapper);
    expect(wrapper.get('[aria-label="本模块全选"]').attributes('aria-checked')).toBe('mixed');
    await wrapper.get('[aria-label="搜索模块"]').setValue('任务');
    await wrapper.get('[aria-label="搜索模块"]').trigger('keyup.enter');
    expect(wrapper.find('[aria-label="排产本行全选"]').exists()).toBe(false);
    await wrapper.get('[aria-label="本模块全选"]').setValue(true);
    const expected = [
      ...retained,
      { permission: 'production.add', scope: 'MODULE' },
      { permission: 'production.finish', scope: 'MODULE' },
      { permission: 'schedule.view', scope: 'MODULE' }
    ];
    expect(draft(wrapper)).toEqual(expected);
    expect(wrapper.get('[aria-label="本模块全选"]').attributes('aria-checked')).toBe('true');
    await button(wrapper, '查看变更并保存').trigger('click');
    expect(wrapper.get('[role="dialog"]').text()).toContain('3 项变化');
    expect(api.saveGrants).not.toHaveBeenCalled();
    await button(wrapper, '确认保存').trigger('click');
    await flushPromises();
    expect(api.saveGrants).toHaveBeenCalledExactlyOnceWith(
      expect.objectContaining({ id: role.id, etag: role.etag }),
      expected
    );
  });
  it('模块取消只移除本模块可用权限，撤销恢复原范围；新客户权限默认本人', async () => {
    const retained: AccessRole['grants'] = [
      { permission: 'production.view', scope: 'WORKSHOP', resource_ids: ['metal'] },
      { permission: 'production.delete', scope: 'MODULE' }
    ];
    api.getRoles.mockResolvedValue([{ ...role, grants: retained }]);
    const { wrapper } = await render({}, true);
    await wrapper.get('[aria-label="客户本行全选"]').setValue(true);
    expect(draft(wrapper)).toContainEqual({ permission: 'customers.view', scope: 'OWN' });
    await selectModule(wrapper);
    await wrapper.get('[aria-label="本模块全选"]').setValue(true);
    await wrapper.get('[aria-label="本模块全选"]').setValue(false);
    expect(draft(wrapper)).toEqual([
      { permission: 'production.delete', scope: 'MODULE' },
      { permission: 'customers.view', scope: 'OWN' }
    ]);
    await button(wrapper, '撤销修改').trigger('click');
    expect(draft(wrapper)).toEqual(retained);
  });
  it('看板内可单独勾选知识库查看和专项操作，筛选无结果时不误报没有独立权限', async () => {
    const knowledge: Partial<CatalogEntry> = { module: 'knowledge_base', module_name: '知识库', scopes: ['MODULE'] };
    api.getCatalog.mockResolvedValue([
      entry('knowledge_base.view_knowledge', '知识库', 'view', knowledge),
      entry('knowledge_base.view_secret_knowledge', '知识库', 'special', knowledge),
      entry('knowledge_base.manage_knowledge', '知识库', 'special', knowledge)
    ]);
    const { wrapper } = await render({}, true);
    await selectModule(wrapper, 'boards');
    await wrapper.get('[aria-label="knowledge_base.view_knowledge"]').setValue(true);
    expect(draft(wrapper)).toEqual([{ permission: 'knowledge_base.view_knowledge', scope: 'MODULE' }]);
    await button(wrapper, '配置 2').trigger('click');
    await wrapper.get('[aria-label="knowledge_base.view_secret_knowledge"]').setValue(true);
    expect(draft(wrapper).map(grant => grant.permission)).toEqual([
      'knowledge_base.view_knowledge',
      'knowledge_base.view_secret_knowledge'
    ]);
    await button(wrapper, '关闭').trigger('click');
    await wrapper.get('[aria-label="搜索模块"]').setValue('其他模块');
    await wrapper.get('[aria-label="搜索模块"]').trigger('keyup.enter');
    expect(wrapper.get('.access-empty').text()).toContain('没有匹配的业务模块');
    expect(api.saveGrants).not.toHaveBeenCalled();
  });
  it('没有可用权限的行与模块不可全选', async () => {
    api.getCatalog.mockResolvedValue([entries[3]]);
    const { wrapper } = await render({}, true);
    await selectModule(wrapper);
    expect(wrapper.get('[aria-label="任务本行全选"]').attributes('disabled')).toBeDefined();
    expect(wrapper.get('[aria-label="本模块全选"]').attributes('disabled')).toBeDefined();
  });
  it('按菜单全选生产包含 BOM，采购入库权限归仓库，工作台说明复用业务权限', async () => {
    api.getCatalog.mockResolvedValue([
      entries[0],
      entry('boms.view_bom', 'BOM', 'view', { module: 'boms', module_name: 'BOM' }),
      entry('inventory.receive_material', 'inventory.materialinbound', 'special', {
        module: 'inventory',
        module_name: '库存',
        resource_name: '材料入库'
      })
    ]);
    const { wrapper } = await render({}, true);
    await selectModule(wrapper);
    expect(wrapper.get('.access-matrix').text()).toContain('BOM');
    expect(wrapper.get('.access-matrix').text()).not.toContain('材料入库');
    await wrapper.get('[aria-label="本模块全选"]').setValue(true);
    expect(draft(wrapper).map(grant => grant.permission)).toEqual(['production.view', 'boms.view_bom']);
    await selectModule(wrapper, 'warehouse-management');
    await wrapper.get('[aria-label="本模块全选"]').setValue(true);
    expect(draft(wrapper).map(grant => grant.permission)).toEqual([
      'production.view',
      'boms.view_bom',
      'inventory.receive_material'
    ]);
    await selectModule(wrapper, 'workbench');
    expect(wrapper.text()).toContain('没有独立权限项');
    expect(wrapper.get('[aria-label="本模块全选"]').attributes('disabled')).toBeDefined();
  });
  it('停用角色、保存中和版本冲突均禁止批量修改', async () => {
    api.getRoles.mockResolvedValue([{ ...role, archived: true }]);
    const archived = await render({}, true);
    expect(archived.wrapper.get('[aria-label="任务本行全选"]').attributes('disabled')).toBeDefined();
    api.getRoles.mockResolvedValue([role]);
    const { wrapper } = await render({}, true);
    await selectModule(wrapper);
    await wrapper.get('[aria-label="本模块全选"]').setValue(true);
    await button(wrapper, '查看变更并保存').trigger('click');
    let reject!: (error: unknown) => void;
    api.saveGrants.mockImplementation(
      () =>
        new Promise((_, fail) => {
          reject = fail;
        })
    );
    await button(wrapper, '确认保存').trigger('click');
    expect(wrapper.get('[aria-label="本模块全选"]').attributes('disabled')).toBeDefined();
    reject({ isAxiosError: true, response: { status: 412 } });
    await flushPromises();
    expect(wrapper.get('[aria-label="任务本行全选"]').attributes('disabled')).toBeDefined();
    expect(wrapper.get('[aria-label="本模块全选"]').attributes('disabled')).toBeDefined();
  });
});

describe('企微成员进入现有员工角色分配', () => {
  it('销售团队改成员：已有的带出来，别的团队的写明在哪，存的是整份名单', async () => {
    api.getDepartments.mockResolvedValue([
      { id: 'business', unit_code: 'DEPT_BUSINESS', unit_name: '业务部', status: 'ACTIVE' }
    ]);
    api.getEmployees.mockResolvedValue([
      { ...employee(1), department_ids: ['business'] },
      { ...employee(2), department_ids: ['business', 'production'] },
      { ...employee(3), department_ids: ['business'], status: 'LEFT' },
      { ...employee(4), department_ids: ['business'], team_id: 'another-team' },
      employee(5)
    ]);
    const rest = { is_active: true, manager_id: 'boss', manager_name: '经理' };
    api.getTeams.mockResolvedValue([
      { ...rest, id: 'team', name: '业务团队', member_ids: [employee(1).id], etag: 'team-v1' },
      { ...rest, id: 'another-team', name: '二组', member_ids: [employee(4).id], etag: 'other-v1' }
    ]);
    const { wrapper } = await render();
    await button(wrapper, '销售团队').trigger('click');
    await button(wrapper, '修改成员').trigger('click');
    const select = wrapper.findAllComponents(ElSelect).find(item => item.props('ariaLabel') === '销售团队成员')!;
    expect(select.props('modelValue')).toEqual([employee(1).id]);
    expect(select.findAllComponents(ElOption).map(item => item.props('label'))).toEqual([
      '同名员工',
      '员工2',
      '员工4（现在在二组）'
    ]);
    select.vm.$emit('update:modelValue', [employee(2).id, employee(4).id]);
    await flushPromises();
    expect(wrapper.text()).toContain('1 人会从原来的团队转过来');
    await button(wrapper, '确认保存').trigger('click');
    await flushPromises();
    expect(api.setTeamMembers).toHaveBeenCalledExactlyOnceWith(
      expect.objectContaining({ id: 'team', etag: 'team-v1' }),
      [employee(2).id, employee(4).id]
    );
  });

  it('换客户经理：保存前说清楚原来的人看不到了', async () => {
    api.getDepartments.mockResolvedValue([
      { id: 'business', unit_code: 'DEPT_BUSINESS', unit_name: '业务部', status: 'ACTIVE' }
    ]);
    api.getEmployees.mockResolvedValue([{ ...employee(2), department_ids: ['business'] }]);
    api.getTeams.mockResolvedValue([
      {
        id: 'team',
        name: '一组',
        manager_id: 'boss',
        manager_name: '老经理',
        member_ids: [],
        is_active: true,
        etag: 'v1'
      }
    ]);
    const { wrapper } = await render();
    await button(wrapper, '销售团队').trigger('click');
    await button(wrapper, '修改团队').trigger('click');
    const select = wrapper.findAllComponents(ElSelect).find(item => item.props('ariaLabel') === '客户经理')!;
    select.vm.$emit('update:modelValue', employee(2).id);
    await flushPromises();
    expect(wrapper.text()).toContain('老经理看不到了');
    await button(wrapper, '确认保存').trigger('click');
    await flushPromises();
    expect(api.updateTeam).toHaveBeenCalledWith(expect.objectContaining({ id: 'team' }), {
      name: '一组',
      manager_id: employee(2).id
    });
  });
  it('分配角色只列出当前两个部门的角色，已有跨部门角色保留', async () => {
    const current = {
      ...employee(1),
      department: '生产部、技术支持',
      department_ids: ['department-production', 'department-support'],
      role_ids: ['previous-role']
    };
    api.getEmployees.mockResolvedValue([current]);
    api.getRoles.mockResolvedValue([
      { ...role, department_id: 'department-production' },
      { ...role, id: 'support-role', display_name: '技术角色', department_id: 'department-support' },
      { ...role, id: 'other-role', display_name: '财务角色', department_id: 'department-finance' },
      { ...role, id: 'unclassified-role', display_name: '未分类角色' },
      { ...role, id: 'previous-role', display_name: '原有角色', department_id: 'department-finance' }
    ]);
    const { wrapper } = await render({ tab: 'employees', employee_id: current.id });
    const choices = wrapper.findAll('[role="dialog"] .access-check-grid label');
    expect(choices.map(item => item.text())).toEqual(['测试角色', '技术角色']);
    expect(wrapper.get('[role="dialog"]').text()).toContain('原有角色（本次保留）');
    await choices[0]!.get('input').setValue(true);
    await button(wrapper, '确认保存').trigger('click');
    await flushPromises();
    expect(api.assignRoles).toHaveBeenCalledExactlyOnceWith(expect.objectContaining({ id: current.id }), [
      'previous-role',
      role.id
    ]);
  });
  it('只有一个部门时不按部门名称混入其他部门的角色', async () => {
    api.getRoles.mockResolvedValue([
      { ...role, department_id: 'department-production' },
      { ...role, id: 'other-role', display_name: '其他角色', department_id: 'department-support' }
    ]);
    const { wrapper } = await render({ tab: 'employees', employee_id: employee(1).id });
    expect(wrapper.findAll('[role="dialog"] .access-check-grid label').map(item => item.text())).toEqual(['测试角色']);
  });
  it('员工角色ID正序或逆序不改变展示、分配选项顺序和选中状态', async () => {
    api.getRoles.mockResolvedValue([
      { ...role, department_id: 'department-production' },
      { ...role, id: 'support-role', display_name: '技术角色', department_id: 'department-support' },
      { ...role, id: 'unselected-role', display_name: '未分配角色', department_id: 'department-production' }
    ]);
    for (const roleIds of [
      [role.id, 'support-role'],
      ['support-role', role.id]
    ]) {
      const current = {
        ...employee(1),
        department: '生产部、技术支持',
        department_ids: ['department-production', 'department-support'],
        role_ids: roleIds
      };
      api.getEmployees.mockResolvedValue([current]);
      const { wrapper } = await render({ tab: 'employees', employee_id: current.id });
      expect(wrapper.findAll('.access-role-tags .access-tag').map(item => item.text())).toEqual([
        '测试角色',
        '技术角色'
      ]);
      const choices = wrapper.findAll('[role="dialog"] .access-check-grid label');
      expect(choices.map(item => item.text())).toEqual(['测试角色', '技术角色', '未分配角色']);
      expect(
        choices.map(item => {
          const input = item.get('input').element as HTMLInputElement;
          return { id: input.value, checked: input.checked };
        })
      ).toEqual([
        { id: role.id, checked: true },
        { id: 'support-role', checked: true },
        { id: 'unselected-role', checked: false }
      ]);
      expect(api.assignRoles).not.toHaveBeenCalled();
      wrapper.unmount();
      wrappers.splice(wrappers.indexOf(wrapper), 1);
    }
  });
  it('没有当前部门时不提供全部角色，也不能提交', async () => {
    api.getEmployees.mockResolvedValue([{ ...employee(1), department: '', department_ids: [] }]);
    const { wrapper } = await render({ tab: 'employees', employee_id: employee(1).id });
    expect(wrapper.findAll('[role="dialog"] .access-check-grid label')).toHaveLength(0);
    expect(wrapper.get('[role="dialog"]').text()).toContain('请先设置员工部门');
    expect(button(wrapper, '确认保存').attributes('disabled')).toBeDefined();
    expect(api.assignRoles).not.toHaveBeenCalled();
  });
  it('配置外层通过公开关闭检查保留编辑子窗，取消后才可关闭，页签也不会被挤掉', async () => {
    const { wrapper } = await render();
    const view = wrapper.findComponent(AccessManagementView).vm;
    expect(view.canClose()).toBe(true);
    await button(wrapper, '＋ 新建角色').trigger('click');
    expect(view.canClose()).toBe(false);
    expect(ElMessage.warning).toHaveBeenLastCalledWith('请先完成或关闭当前编辑窗口。');
    expect(hasAnyUnsavedChanges()).toBe(true);
    await button(wrapper, '取消').trigger('click');
    expect(view.canClose()).toBe(true);
    expect(hasAnyUnsavedChanges()).toBe(false);
  });
  it('配置外层关闭不能丢弃未保存授权，撤销后解除保护', async () => {
    const { wrapper } = await render();
    const view = wrapper.findComponent(AccessManagementView).vm;
    grantDraft(wrapper).value = [{ permission: 'customers.view_customeraccount', scope: 'ALL' }];
    await flushPromises();
    expect(view.canClose()).toBe(false);
    expect(ElMessage.warning).toHaveBeenLastCalledWith('请先保存或撤销当前修改。');
    expect(hasAnyUnsavedChanges()).toBe(true);
    await button(wrapper, '撤销修改').trigger('click');
    expect(view.canClose()).toBe(true);
  });
  it('角色部门正在保存时拒绝关闭，完成刷新后可关闭', async () => {
    let finish!: (value: AccessRole) => void;
    api.setRoleDepartment.mockImplementationOnce(
      () =>
        new Promise(resolve => {
          finish = resolve;
        })
    );
    const { wrapper } = await render();
    const view = wrapper.findComponent(AccessManagementView).vm;
    await button(wrapper, '调整部门').trigger('click');
    await button(wrapper, '确认保存').trigger('click');
    expect(view.canClose()).toBe(false);
    expect(ElMessage.warning).toHaveBeenLastCalledWith('请先保存或撤销当前修改。');
    finish(role);
    await flushPromises();
    expect(view.canClose()).toBe(true);
  });
  it('销售团队客户经理使用可搜索下拉，只列业务部且不显示编号', async () => {
    api.getDepartments.mockResolvedValue([
      { id: 'business', unit_code: 'DEPT_BUSINESS', unit_name: '业务部', status: 'ACTIVE' }
    ]);
    api.getEmployees.mockResolvedValue([
      { ...employee(1), department: '业务部', department_ids: ['business'] },
      employee(2)
    ]);
    const { wrapper } = await render();
    await button(wrapper, '销售团队').trigger('click');
    await button(wrapper, '＋ 新建团队').trigger('click');
    expect(wrapper.findComponent(ElSelect).props('filterable')).toBe(true);
    const options = wrapper.findAllComponents(ElOption);
    expect(options).toHaveLength(1);
    expect(options[0]!.props('value')).toBe(employee(1).id);
    expect(options[0]!.props('label')).toBe('同名员工 · 业务部');
    expect(options.some(option => /EMP-/.test(String(option.props('label'))))).toBe(false);
  });
  it('组织管理员可以读取三栏，但授权和账号操作禁用', async () => {
    const auth = useAuthStore();
    auth.user = {
      ...auth.user!,
      username: 'organization-manager',
      is_superuser: false,
      effective_access: {
        active: true,
        is_superuser: false,
        roles: [],
        legacy_sources: [],
        version: 'org',
        actions: {
          'organizations.manage_organization': { scopes: ['MODULE'], sources: [{ type: 'ROLE', scope: 'MODULE' }] }
        }
      }
    };
    api.getCatalog.mockResolvedValue([
      {
        code: 'production.view',
        resource: '任务',
        resource_name: '任务',
        module: 'production_tasks',
        module_name: '生产',
        action: 'view',
        scopes: ['MODULE'],
        available: true
      }
    ]);
    const { wrapper } = await render();
    expect(wrapper.find('.access-department-layout').exists()).toBe(true);
    expect(wrapper.findAll('.access-tabs button').map(item => item.text())).toEqual(['角色与权限']);
    expect(api.getTeams).not.toHaveBeenCalled();
    expect(button(wrapper, '修改资料').attributes('disabled')).toBeDefined();
    expect(button(wrapper, '复制为新角色').attributes('disabled')).toBeDefined();
    expect(button(wrapper, '调整部门').attributes('disabled')).toBeUndefined();
    wrapper
      .findAllComponents(ElSelect)
      .find(item => item.props('ariaLabel') === '业务分区')!
      .vm.$emit('update:modelValue', 'production-management');
    await flushPromises();
    expect(wrapper.get('[aria-label="本模块全选"]').attributes('disabled')).toBeDefined();
    expect(wrapper.get('[aria-label="任务本行全选"]').attributes('disabled')).toBeDefined();
  });
  it('下级部门紧跟在上级后面往里缩，点上级连下级的角色一起列', async () => {
    const unit = (id: string, code: string, name: string, parent: string | null) => ({
      id,
      unit_code: code,
      unit_name: name,
      parent_id: parent,
      status: 'ACTIVE',
      sort_order: 0,
      etag: id
    });
    api.getDepartments.mockResolvedValue([
      unit('root', 'HAIQU', '海趣', null),
      unit('sub', 'SUB', '仓储部', 'production'),
      unit('business', 'DEPT_BUSINESS', '业务部', 'root'),
      unit('production', 'DEPT_PRODUCTION', '生产部', 'root')
    ]);
    api.getRoles.mockResolvedValue([{ ...role, department_id: 'sub' }]);
    const { wrapper } = await render();
    const items = wrapper.findAll('.access-department-list .role-item');
    expect(items.map(item => item.text())).toEqual(['全部部门1', '业务部0', '生产部1', '仓储部1', '未分类0']);
    expect(items[3].attributes('style')).toContain('28px');
    const roles = () => wrapper.get('.access-role-list:not(.access-department-list)').text();
    await items[2].trigger('click');
    expect(roles()).toContain('测试角色');
    await items[1].trigger('click');
    expect(roles()).toContain('此部门暂无角色');
  });
  it('部门筛选显示空部门和未分类，切换不产生写请求', async () => {
    const { wrapper } = await render();
    await wrapper
      .findAll('.access-department-list button')
      .find(b => b.text().includes('技术支持'))!
      .trigger('click');
    expect(wrapper.get('.access-role-list:not(.access-department-list)').text()).toContain('此部门暂无角色');
    expect(wrapper.find('.access-editor').exists()).toBe(false);
    await wrapper
      .findAll('.access-department-list button')
      .find(b => b.text().includes('未分类'))!
      .trigger('click');
    expect(wrapper.get('.access-editor').text()).toContain('测试角色');
    expect(api.setRoleDepartment).not.toHaveBeenCalled();
    expect(wrapper.findAll('.access-tabs button').map(b => b.text())).toEqual(['角色与权限', '销售团队', '授权记录']);
  });
  it('调整角色部门使用角色版本，保留授权内容并定位到新部门', async () => {
    api.setRoleDepartment.mockResolvedValue({ ...role, department_id: 'department-production', etag: 'role-v2' });
    const { wrapper } = await render();
    await button(wrapper, '调整部门').trigger('click');
    wrapper
      .findAllComponents(ElSelect)
      .find(select => select.props('ariaLabel') === '所属部门')!
      .vm.$emit('update:modelValue', 'department-production');
    await flushPromises();
    api.getRoles.mockResolvedValue([{ ...role, department_id: 'department-production', etag: 'role-v2' }]);
    await button(wrapper, '确认保存').trigger('click');
    await flushPromises();
    expect(api.setRoleDepartment).toHaveBeenCalledExactlyOnceWith(
      expect.objectContaining({ id: role.id, etag: 'role-v1', grants: [] }),
      'department-production'
    );
    expect(wrapper.get('.access-department-list .current').text()).toContain('生产部');
  });
  it('普通入口仍默认角色页，不自动弹窗或保存', async () => {
    const { wrapper } = await render();
    expect(wrapper.get('.access-tabs .active').text()).toBe('角色与权限');
    expect(wrapper.find('[role="dialog"]').exists()).toBe(false);
    expect(api.assignRoles).not.toHaveBeenCalled();
  });
  it('旧权限员工链接转到行政员工页，不默认选择员工', async () => {
    const { wrapper, router } = await render();
    await router.push({ path: '/settings/access', query: { tab: 'employees' } });
    await flushPromises();
    expect(router.currentRoute.value.path).toBe('/employees');
    expect(wrapper.find('.access-tabs').exists()).toBe(false);
    expect(currentPage(wrapper)).toBe('1');
    expect(wrapper.find('[role="dialog"]').exists()).toBe(false);
  });
  it('等列表完成后按ID定位第三页同名员工，保留原ETag，不自动保存', async () => {
    api.getRoles.mockResolvedValue([{ ...role, department_id: 'department-production' }]);
    let resolveEmployees!: (employees: AccessEmployee[]) => void;
    api.getEmployees.mockImplementationOnce(
      () =>
        new Promise(resolve => {
          resolveEmployees = resolve;
        })
    );
    const { wrapper, router } = await render({ tab: 'employees', employee_id: target.id });
    expect(wrapper.find('[role="dialog"]').exists()).toBe(false);
    resolveEmployees(Array.from({ length: 101 }, (_, index) => employee(101 - index)));
    await flushPromises();
    expect(wrapper.find('.access-tabs').exists()).toBe(false);
    expect(currentPage(wrapper)).toBe('3');
    expect(employeeIds(wrapper)[0]).toBe(target.id);
    expect(wrapper.get('[role="dialog"]').text()).toContain('分配员工角色');
    expect(router.currentRoute.value.query).toEqual({ tab: 'employees' });
    expect(api.assignRoles).not.toHaveBeenCalled();
    await wrapper.get('[role="dialog"] input[type="checkbox"]').setValue(true);
    await button(wrapper, '确认保存').trigger('click');
    await flushPromises();
    expect(api.assignRoles).toHaveBeenCalledExactlyOnceWith(
      expect.objectContaining({ id: target.id, etag: target.etag }),
      [role.id]
    );
    expect(wrapper.find('[role="dialog"]').exists()).toBe(false);
    expect(api.getEmployees).toHaveBeenCalledTimes(2);
  });
  it('同路由新目标清除旧搜索和账号筛选并重新定位，关闭或刷新不再自动弹窗', async () => {
    const { wrapper, router } = await render({ tab: 'employees' });
    await wrapper.get('[aria-label="搜索员工"]').setValue('不会匹配');
    await wrapper.get('[aria-label="搜索员工"]').trigger('keyup.enter');
    wrapper
      .findAllComponents(ElSelect)
      .find(c => c.props('ariaLabel') === '账号状态')!
      .vm.$emit('update:modelValue', 'none');
    await flushPromises();
    await router.push({ query: { tab: 'employees', employee_id: target.id } });
    await flushPromises();
    expect((wrapper.get('[aria-label="搜索员工"]').element as HTMLInputElement).value).toBe('');
    expect(
      wrapper
        .findAllComponents(ElSelect)
        .find(c => c.props('ariaLabel') === '账号状态')!
        .props('modelValue')
    ).toBe('all');
    expect(currentPage(wrapper)).toBe('3');
    await button(wrapper, '取消').trigger('click');
    expect(wrapper.find('[role="dialog"]').exists()).toBe(false);
    const consumedQuery = { ...router.currentRoute.value.query };
    wrapper.unmount();
    wrappers.splice(wrappers.indexOf(wrapper), 1);
    const refreshed = await render(consumedQuery);
    expect(refreshed.wrapper.find('.access-tabs').exists()).toBe(false);
    expect(refreshed.wrapper.find('[role="dialog"]').exists()).toBe(false);
    await refreshed.router.push({ query: { tab: 'employees', employee_id: employee(51).id } });
    await flushPromises();
    expect(currentPage(refreshed.wrapper)).toBe('2');
    expect(refreshed.wrapper.get('[role="dialog"]').text()).toContain('员工：员工51');
  });
  it('已打开页面收到新目标时重新读取员工，读取失败不消费目标或误报不存在', async () => {
    api.getEmployees.mockResolvedValueOnce([employee(1)]);
    const { wrapper, router } = await render({ tab: 'employees' });
    api.getEmployees.mockRejectedValueOnce(new Error('offline'));
    await router.push({ query: { tab: 'employees', employee_id: target.id } });
    await flushPromises();
    expect(api.getEmployees).toHaveBeenCalledTimes(2);
    expect(wrapper.get('[role="alert"]').text()).toContain('暂时无法加载权限管理');
    expect(router.currentRoute.value.query.employee_id).toBe(target.id);
    expect(ElMessage.warning).not.toHaveBeenCalled();
    expect(wrapper.find('[role="dialog"]').exists()).toBe(false);
    await button(wrapper, '重新加载').trigger('click');
    await flushPromises();
    expect(currentPage(wrapper)).toBe('3');
    expect(wrapper.get('[role="dialog"]').text()).toContain('分配员工角色');
    expect(router.currentRoute.value.query.employee_id).toBeUndefined();
  });
  it('同路由目标的新读取先完成时，旧读取不能覆盖目标员工或关闭窗口', async () => {
    let finishOld!: (rows: AccessEmployee[]) => void;
    let finishNew!: (rows: AccessEmployee[]) => void;
    api.getEmployees
      .mockImplementationOnce(
        () =>
          new Promise(resolve => {
            finishOld = resolve;
          })
      )
      .mockImplementationOnce(
        () =>
          new Promise(resolve => {
            finishNew = resolve;
          })
      );
    const { wrapper, router } = await render({ tab: 'employees' });
    await router.push({ query: { tab: 'employees', employee_id: target.id } });
    await flushPromises();
    finishNew(Array.from({ length: 101 }, (_, index) => employee(index + 1)));
    await flushPromises();
    expect(currentPage(wrapper)).toBe('3');
    finishOld([employee(1)]);
    await flushPromises();
    expect(employeeIds(wrapper)[0]).toBe(target.id);
    expect(wrapper.get('[role="dialog"]').text()).toContain('分配员工角色');
    expect(api.assignRoles).not.toHaveBeenCalled();
  });
  it('从同名员工A切到B时立即关闭A窗口，B加载期间不能误保存A', async () => {
    api.getRoles.mockResolvedValue([{ ...role, department_id: 'department-production' }]);
    const { wrapper, router } = await render({ tab: 'employees', employee_id: employee(1).id });
    expect(wrapper.get('[role="dialog"]').text()).toContain('员工：同名员工');
    await wrapper.get('[role="dialog"] input[type="checkbox"]').setValue(true);
    let finishEmployees!: (rows: AccessEmployee[]) => void;
    api.getEmployees.mockImplementationOnce(
      () =>
        new Promise(resolve => {
          finishEmployees = resolve;
        })
    );
    await router.push({ query: { tab: 'employees', employee_id: target.id } });
    await flushPromises();
    expect(wrapper.find('[role="dialog"]').exists()).toBe(false);
    expect(button(wrapper, '确认保存')).toBeUndefined();
    expect(api.assignRoles).not.toHaveBeenCalled();
    finishEmployees(Array.from({ length: 101 }, (_, index) => employee(index + 1)));
    await flushPromises();
    expect(currentPage(wrapper)).toBe('3');
    expect((wrapper.get('[role="dialog"] input[type="checkbox"]').element as HTMLInputElement).checked).toBe(false);
    await wrapper.get('[role="dialog"] input[type="checkbox"]').setValue(true);
    await button(wrapper, '确认保存').trigger('click');
    await flushPromises();
    expect(api.assignRoles).toHaveBeenCalledExactlyOnceWith(
      expect.objectContaining({ id: target.id, etag: target.etag }),
      [role.id]
    );
  });
  it.each(['bad-id', '', [target.id, employee(1).id], null].map(value => [value]))(
    '无效员工ID明确提示且不打开分配窗口：%j',
    async employeeId => {
      const { wrapper, router } = await render({ tab: 'employees', employee_id: employeeId });
      expect(wrapper.find('.access-tabs').exists()).toBe(false);
      expect(ElMessage.warning).toHaveBeenCalledWith('员工定位参数无效，请从员工管理重新进入。');
      expect(wrapper.find('[role="dialog"]').exists()).toBe(false);
      expect(router.currentRoute.value.query).toEqual({ tab: 'employees' });
      expect(api.assignRoles).not.toHaveBeenCalled();
    }
  );
  it('目标员工不存在时保留真实列表并明确提示，不以同名替代', async () => {
    api.getEmployees.mockResolvedValueOnce([employee(1)]);
    const { wrapper } = await render({ tab: 'employees', employee_id: target.id });
    expect(employeeIds(wrapper)[0]).toBe(employee(1).id);
    expect(ElMessage.warning).toHaveBeenCalledWith('未找到该员工，可能已归档或记录已变化，请核对员工与账号列表。');
    expect(wrapper.find('[role="dialog"]').exists()).toBe(false);
  });
  it('非在职目标可定位但不能绕过原分配限制', async () => {
    api.getEmployees.mockResolvedValueOnce([{ ...target, status: 'INACTIVE' }]);
    const { wrapper } = await render({ tab: 'employees', employee_id: target.id });
    expect(ElMessage.warning).toHaveBeenCalledWith('该员工当前非在职状态，不能分配角色。');
    expect(wrapper.find('[role="dialog"]').exists()).toBe(false);
    expect(button(wrapper, '分配角色').attributes('disabled')).toBeDefined();
  });
  it('无管理权限时不读取员工或打开目标弹窗', async () => {
    useAuthStore().user!.is_superuser = false;
    const { wrapper } = await render({ tab: 'employees', employee_id: target.id });
    expect(wrapper.text()).toContain('无权限管理权限');
    expect(api.getEmployees).not.toHaveBeenCalled();
    expect(api.assignRoles).not.toHaveBeenCalled();
    expect(wrapper.find('[role="dialog"]').exists()).toBe(false);
  });
});

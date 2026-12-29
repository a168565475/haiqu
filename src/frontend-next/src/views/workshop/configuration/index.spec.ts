import { flushPromises, mount } from '@vue/test-utils';
import type { VueWrapper } from '@vue/test-utils';
import ElementPlus from 'element-plus';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import EmployeeRoster from '../employee-roster/index.vue';
import OperationSchemes from '../operation-schemes/index.vue';
import WorkshopConfiguration from './index.vue';

const routerState = vi.hoisted(() => ({ route: { query: {} as Record<string, string> }, push: vi.fn() }));
const auth = vi.hoisted(() => ({ user: { is_superuser: true }, hasPermission: vi.fn() }));
vi.mock('vue-router', () => ({
  useRoute: () => routerState.route,
  useRouter: () => ({ push: routerState.push })
}));
vi.mock('@/stores/auth', () => ({ useAuthStore: () => auth }));

let wrapper: VueWrapper;
function open(query: Record<string, string> = {}) {
  routerState.route.query = query;
  wrapper = mount(WorkshopConfiguration, {
    attachTo: document.body,
    global: {
      plugins: [ElementPlus],
      stubs: { WorkshopConfigManager: true, EmployeeRoster: true, OperationSchemes: true }
    }
  });
}
const entries = () => wrapper.findAll('[data-testid^="workshop-entry-"]').map(item => item.attributes('data-testid'));
const managerKind = () => {
  if (wrapper.findComponent(EmployeeRoster).exists()) return 'employees';
  if (wrapper.findComponent(OperationSchemes).exists()) return 'operations';
  return wrapper.getComponent({ name: 'WorkshopConfigManager' }).props('kind');
};
function allow(...permissions: string[]) {
  auth.user.is_superuser = false;
  auth.hasPermission.mockImplementation((permission: string) => permissions.includes(permission));
}

beforeEach(() => {
  auth.user.is_superuser = true;
  auth.hasPermission.mockReset();
  routerState.push.mockReset();
});
afterEach(() => wrapper.unmount());

describe('生产车间配置入口', () => {
  it('提供三个入口并把当前入口写入查询参数', async () => {
    open({ from: 'menu' });
    expect(wrapper.get('h1').text()).toBe('生产配置');
    expect(entries()).toEqual(['workshop-entry-employees', 'workshop-entry-crafts', 'workshop-entry-operations']);
    expect(managerKind()).toBe('employees');
    expect(wrapper.text()).toContain('管理各车间的员工名单、岗位与主管');
    expect(wrapper.text()).toContain('也可直接添加不用企业微信的人');
    expect(wrapper.text()).not.toContain('81 人');
    expect(wrapper.text()).not.toContain('车间信息');
    expect(wrapper.text()).not.toContain('导入 Excel');
    await wrapper.get('input[value="crafts"]').setValue(true);
    await wrapper.get('input[value="operations"]').setValue(true);
    expect(routerState.push).toHaveBeenNthCalledWith(1, { query: { from: 'menu', panel: 'crafts' } });
    expect(routerState.push).toHaveBeenNthCalledWith(2, { query: { from: 'menu', panel: 'operations' } });
  });

  it.each(['employees', 'crafts', 'operations'])('旧链接 ?panel=%s 直接打开对应配置', panel => {
    open({ panel });
    expect(managerKind()).toBe(panel);
  });

  it('车间账号能进入员工和工序管理，工艺配置链接也不会打开', () => {
    allow('workshop_config.view_workshopemployee', 'workshop_config.view_craft', 'workshop_config.view_operation');
    open({ panel: 'crafts' });
    expect(entries()).toEqual(['workshop-entry-employees', 'workshop-entry-operations']);
    expect(managerKind()).toBe('employees');
    expect(wrapper.text()).toContain('添加、移除本车间员工，设置岗位。');
    expect(wrapper.text()).not.toContain('行政生产部');
    expect(wrapper.text()).not.toContain('配置说明');
  });

  it('没有任何配置权限时不加载配置表', async () => {
    allow();
    open({ panel: 'employees' });
    await flushPromises();
    expect(entries()).toEqual([]);
    expect(wrapper.findComponent({ name: 'WorkshopConfigManager' }).exists()).toBe(false);
    expect(wrapper.text()).toContain('当前账号没有可维护的配置。');
  });
});

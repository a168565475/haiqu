import { RouterLinkStub, enableAutoUnmount, flushPromises, mount } from '@vue/test-utils';
import { createMemoryHistory, createRouter } from 'vue-router';
import { createPinia } from 'pinia';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { workbenchRoutes } from '@/router/modules/workbench';
import { useAuthStore } from '@/stores/auth';
import RoleWorkbench from './index.vue';

const api = vi.hoisted(() => ({ card: vi.fn(), records: vi.fn() }));
vi.mock('@/api/wecomWorkbench', () => ({ getRoleCard: api.card, getRoleCardRecords: api.records }));
enableAutoUnmount(afterEach);

async function render(roleCode: string, department: string, metric?: string) {
  const pinia = createPinia();
  useAuthStore(pinia).applyAuthResponse({
    authenticated: true,
    user: {
      id: 1,
      username: 'demo',
      display_name: '测试员工',
      is_superuser: false,
      employee: {
        id: 'e1',
        employee_code: 'E1',
        display_name: '测试员工',
        status: 'ACTIVE',
        primary_department_code: department
      },
      permissions: [],
      data_scope: 'SELF',
      effective_access: { roles: [{ code: roleCode, name: roleCode }] }
    }
  } as never);
  const router = createRouter({
    history: createMemoryHistory(),
    routes: workbenchRoutes.filter(route => route.name === 'role-workbench-webview')
  });
  await router.push('/wecom/workbench');
  const page = mount(RoleWorkbench, {
    props: { metric },
    global: { plugins: [pinia, router], stubs: { RouterLink: RouterLinkStub } }
  });
  await vi.waitFor(() => expect(page.find('[role=status]').exists()).toBe(false));
  await flushPromises();
  return page;
}

beforeEach(() => {
  vi.resetAllMocks();
  localStorage.clear();
});

describe('企业微信岗位待办', () => {
  it('按岗位显示三项数字，没有权限的不显示；点数字进清单', async () => {
    api.card.mockResolvedValue({ counts: [2, null, 0] });
    const page = await render('PURCHASING', 'DEPT_PURCHASE');
    expect(page.get('h1').text()).toBe('采购待办');
    expect(page.findAll('.metrics a').map(item => item.text().replace(/\s/g, ''))).toEqual([
      '2待采购物料',
      '0逾期未到齐'
    ]);
    expect(page.get('.metrics a').attributes('href')).toBe('/wecom/workbench/shortage');
  });

  it('清单逐页读取，车间主管只查自己车间', async () => {
    api.records.mockResolvedValue({ rows: [{ title: 'SC-1', detail: '折叠椅' }], total: 21, hasNext: true });
    const page = await render('SEWING_DIRECTOR', 'DEPT_PRODUCTION', 'late');
    expect(api.records).toHaveBeenLastCalledWith('director', 'late', 1, expect.any(AbortSignal), 'SEWING');
    expect(page.get('li').text()).toContain('折叠椅');
    await page.findAll('nav button')[1].trigger('click');
    await flushPromises();
    expect(api.records).toHaveBeenLastCalledWith('director', 'late', 2, expect.any(AbortSignal), 'SEWING');
  });

  it('当前岗位没有的指标不发请求；车间工人的今日派工能直接去报工', async () => {
    const wrong = await render('PURCHASING', 'DEPT_PURCHASE', 'assignments').catch(() => null);
    expect(wrong?.get('[role=alert]').text()).toContain('当前岗位没有这项待办。');
    expect(api.records).not.toHaveBeenCalled();
    api.records.mockResolvedValue({ rows: [], total: 0, hasNext: false });
    const page = await render('WORKER', 'DEPT_PRODUCTION', 'assignments');
    expect(page.text()).toContain('暂无记录');
    expect(page.get('a[href="/m/attendance/punch"]').text()).toContain('去打卡报工');
  });
});

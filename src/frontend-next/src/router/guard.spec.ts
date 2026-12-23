import { createMemoryHistory, createRouter } from 'vue-router';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { createRouteGuard } from './guard';
import { businessRoutes, routes } from './routes';

const auth = vi.hoisted(() => ({
  initialized: true,
  authenticationVerified: true,
  isAuthenticated: true,
  waitingForRole: false,
  identityGeneration: 1,
  accountSwitch: null as { can_return: boolean } | null,
  user: null,
  isWorkshopDirector: false,
  hasPermission: () => false,
  hasAnyPermission: () => false,
  ensureAuthentication: vi.fn(),
  initialize: vi.fn()
}));
const pages = vi.hoisted(() => ({ allowed: new Set<unknown>() }));
const legacy = vi.hoisted(() => ({ open: vi.fn() }));
vi.mock('@/stores/auth', () => ({ useAuthStore: () => auth }));
vi.mock('./pageAccess', () => ({
  canOpenPage: (name: unknown) => pages.allowed.has(name),
  hasWorkshopOnlyPlanAccess: () => false
}));
vi.mock('./legacy', () => ({ openLegacyPage: legacy.open }));
vi.mock('./wecomGuard', () => ({ startWeComLoginIfNeeded: () => false, wecomRouteRedirect: () => undefined }));
vi.mock('@/composables/useRouteIdentityBoundary', () => ({
  approveRouteIdentity: vi.fn(),
  hasStaleRouteIdentity: () => false,
  isCleanIdentityLanding: () => false
}));

const blank = { render: () => null };
async function visit(first: string, second?: string) {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: routes.map(route => ({ ...route, component: blank }) as (typeof routes)[number])
  });
  createRouteGuard(router);
  await router.push(first);
  if (second) await router.push(second);
  return router.currentRoute.value;
}

beforeEach(() => {
  vi.clearAllMocks();
  auth.ensureAuthentication.mockResolvedValue(undefined);
  auth.initialize.mockResolvedValue(undefined);
  Object.assign(auth, { isAuthenticated: true, waitingForRole: false, identityGeneration: 1, accountSwitch: null });
  pages.allowed = new Set(['home', ...businessRoutes.map(route => route.name)]);
});

describe('路由守卫', () => {
  it('未登录时去登录页并记住原地址', async () => {
    auth.isAuthenticated = false;
    const route = await visit('/customers?q=1');
    expect([route.name, route.query.redirect]).toEqual(['login', '/customers?q=1']);
  });

  it('登录状态无法核验时不放行', async () => {
    auth.isAuthenticated = false;
    auth.ensureAuthentication.mockRejectedValue(new Error('offline'));
    expect((await visit('/customers')).name).toBe('login');
  });

  it('未迁移页面跳回旧前端并留在原页', async () => {
    const route = await visit('/customers', '/customers/abc');
    expect(route.name).toBe('customers');
    expect(legacy.open.mock.calls[0][0].fullPath).toBe('/customers/abc');
  });

  it('没有页面权限不能直接输入地址进入', async () => {
    pages.allowed = new Set(['home', 'customers']);
    expect((await visit('/customers', '/production-tasks')).name).toBe('home');
  });

  it('身份变化后不带原单据地址继续', async () => {
    auth.ensureAuthentication.mockResolvedValueOnce(undefined).mockImplementationOnce(async () => {
      auth.identityGeneration = 2;
      auth.isAuthenticated = false;
    });
    const route = await visit('/customers', '/production-tasks?search=1');
    expect([route.name, route.query]).toEqual(['login', {}]);
  });

  it('等待分配角色的账号只能停在等待页', async () => {
    auth.waitingForRole = true;
    auth.ensureAuthentication.mockRejectedValue(new Error('waiting'));
    expect((await visit('/customers')).name).toBe('waiting-role');
  });
});

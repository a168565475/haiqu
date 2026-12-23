import { createMemoryHistory, createRouter } from 'vue-router';
import { createPinia, setActivePinia } from 'pinia';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { useAuthStore } from '@/stores/auth';
import { createRouteGuard } from './guard';
import { routes } from './routes';

vi.mock('./legacy', () => ({ openLegacyPage: vi.fn() }));

const recipient = '12345678-1234-1234-1234-123456789abc';

function login(permissions: string[], roles: string[] = [], superuser = false) {
  useAuthStore().applyAuthResponse({
    authenticated: true,
    user: {
      id: 1,
      username: 'entry-test',
      display_name: '入口测试',
      is_superuser: superuser,
      employee: { id: 'e1', employee_code: 'E001', display_name: '入口测试', status: 'ACTIVE' },
      permissions,
      data_scope: 'ALL',
      effective_access: {
        active: true,
        is_superuser: superuser,
        roles: roles.map(code => ({ id: code, code, name: code })),
        actions: {},
        legacy_sources: [],
        version: '1'
      }
    }
  });
}

async function visit(path: string) {
  const blank = { render: () => null };
  const router = createRouter({
    history: createMemoryHistory(),
    routes: routes.map(route => (route.redirect ? route : { ...route, component: blank }) as (typeof routes)[number])
  });
  createRouteGuard(router);
  await router.push(path);
  return router.currentRoute.value;
}

beforeEach(() => setActivePinia(createPinia()));

describe('首页按岗位和权限分流', () => {
  it.each([
    ['/', ['production_tasks.view_productiontask'], 'production-overview'],
    ['/workbench/manager', ['production_tasks.view_productiontask'], 'production-overview'],
    ['/workbench/sales', ['inventory.view_finishedgoodsreceipt'], 'workshop-workbench'],
    ['/', ['production_tasks.view_productiontask', 'workshop_reporting.view_workreport'], 'production-overview'],
    ['/', ['procurement.view_purchaseorder'], 'purchase-workbench'],
    ['/', ['procurement.manage_packagingpurchase'], 'home'],
    ['/workbench/purchase', ['procurement.manage_packagingpurchase'], 'home'],
    ['/workbench/merchandiser', [], 'home'],
    ['/workbench/sewing-outsourcing', ['outsourcing.view_outsourcingorder'], 'sewing-outsourcing-workbench'],
    ['/', ['customers.view_customeraccount'], 'home']
  ])('%s 按权限 %j 进入 %s', async (path, permissions, target) => {
    login(permissions);
    expect((await visit(path)).name).toBe(target);
  });

  it.each([
    [['METAL_DIRECTOR'], false, 'workshop-workbench'],
    [['WAREHOUSE_KEEPER'], false, 'warehouse-workbench'],
    [['METAL_DIRECTOR'], true, 'workshop-workbench'],
    [['OUTSOURCING'], false, 'sewing-outsourcing-workbench'],
    [['PMC'], false, 'production-overview'],
    [['MERCHANDISER'], false, 'merchandiser-workbench'],
    [['MERCHANDISER', 'METAL_DIRECTOR'], false, 'workshop-workbench'],
    [['OUTSOURCING'], true, 'production-overview']
  ])('岗位 %j（超管 %s）进入 %s，只保留收件编号', async (roles, superuser, target) => {
    login(
      [
        'outsourcing.view_outsourcingorder',
        'production_tasks.view_productiontask',
        'production_scheduling.view_productionschedule'
      ],
      roles,
      superuser
    );
    const route = await visit(`/?notification=${recipient}&unexpected=ignored`);
    expect([route.name, route.query]).toEqual([target, { notification: recipient }]);
  });
});

it.each([
  ['outbounds', 'finished-goods-outbounds'],
  ['records', 'finished-goods-inbound-records']
])('成品库存旧链接 tab=%s 进入 %s，保留来源筛选', async (tab, name) => {
  login(['inventory.view_finishedgoodsreceipt', 'inventory.view_finishedgoodsoutbound']);
  const route = await visit(`/inventory/finished-goods?production_task_id=task-1&tab=${tab}`);
  expect([route.name, route.query]).toEqual([name, { production_task_id: 'task-1' }]);
});

it('半成品直接入库的标题按车间类别显示', async () => {
  login([], [], true);
  const route = await visit('/inventory/semi-finished/direct?plan_category=SEWING');
  expect(route.meta.headerTitle).toBe('仓库管理 / 车间入库 / 车缝直接入库');
});

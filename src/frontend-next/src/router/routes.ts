import type { RouteRecordRaw } from 'vue-router';
import AccountSwitchTransitionView from '@/views/auth/AccountSwitchTransitionView.vue';
import { legacyRoutes } from './legacy-routes';
import { administrationRoutes } from './modules/administration';
import { assistantRoutes } from './modules/assistant';
import { boardsRoutes } from './modules/boards';
import { bomRoutes } from './modules/boms';
import { businessPurchasingRoutes } from './modules/business-purchasing';
import { customerRoutes } from './modules/customers';
import { financeRoutes } from './modules/finance';
import { inventoryRoutes } from './modules/inventory';
import { outreachRoutes } from './modules/outreach';
import { procurementRoutes } from './modules/procurement';
import { productionRoutes } from './modules/production';
import { productsRoutes } from './modules/products';
import { settingsRoutes } from './modules/settings';
import { outsourcingRoutes } from './modules/outsourcing';
import { workbenchRoutes } from './modules/workbench';
import { workshopRoutes } from './modules/workshop';

const authRoutes: RouteRecordRaw[] = [
  { path: '/login', name: 'login', component: () => import('@/views/login/index.vue') },
  {
    path: '/auth/account-switch-transition',
    name: 'account-switch-transition',
    component: AccountSwitchTransitionView
  },
  { path: '/auth/waiting-role', name: 'waiting-role', component: () => import('@/views/auth/WaitingRoleView.vue') },
  { path: '/auth/wecom-error', name: 'wecom-error', component: () => import('@/views/auth/WeComErrorView.vue') }
];

/** 已迁移的业务页面。迁移新页面只需在 modules 里登记，同名旧路由自动失效 */
export const businessRoutes: RouteRecordRaw[] = [
  ...customerRoutes,
  ...productionRoutes,
  ...bomRoutes,
  ...procurementRoutes,
  ...businessPurchasingRoutes,
  ...workshopRoutes,
  ...outsourcingRoutes,
  ...workbenchRoutes,
  ...outreachRoutes,
  ...productsRoutes,
  ...inventoryRoutes,
  ...financeRoutes,
  ...administrationRoutes,
  ...boardsRoutes,
  ...assistantRoutes,
  ...settingsRoutes
];

const migratedNames = new Set([...authRoutes, ...businessRoutes].map(route => route.name));

// 守卫会在进入前跳走，组件永远不会渲染
const LegacyPage = { render: () => null };

const legacyRecords: RouteRecordRaw[] = legacyRoutes
  .filter(route => !migratedNames.has(route.name))
  .map(route => ({ ...route, component: LegacyPage, meta: { ...route.meta, legacy: true } }));

export const routes: RouteRecordRaw[] = [
  ...authRoutes,
  ...businessRoutes,
  ...legacyRecords,
  { path: '/:pathMatch(.*)*', name: 'not-found', component: LegacyPage, meta: { legacy: true } }
];

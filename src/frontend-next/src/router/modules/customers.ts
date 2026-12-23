import type { RouteRecordRaw } from 'vue-router';

export const customerRoutes: RouteRecordRaw[] = [
  {
    path: '/customers',
    name: 'customers',
    component: () => import('@/views/customers/list/index.vue'),
    meta: {
      requiresAuth: true,
      layout: 'erp',
      activeMenu: 'customers',
      headerTitle: '客户管理',
      breadcrumbs: [{ label: '客户管理' }, { label: '客户列表' }],
      queryState: true
    }
  }
];

import type { RouteRecordRaw } from 'vue-router';

export const bomRoutes: RouteRecordRaw[] = [
  {
    path: '/boms',
    name: 'boms',
    component: () => import('@/views/boms/list/index.vue'),
    meta: {
      requiresAuth: true,
      layout: 'erp',
      activeMenu: 'boms',
      headerTitle: '生产管理 / BOM 管理',
      breadcrumbs: [{ label: '生产管理' }, { label: 'BOM 管理' }],
      queryState: true
    }
  },
  {
    path: '/boms/new',
    name: 'bom-create',
    component: () => import('@/views/boms/create/index.vue'),
    meta: {
      requiresAuth: true,
      layout: 'erp',
      activeMenu: 'boms',
      headerTitle: '生产管理 / BOM 管理',
      breadcrumbs: [{ label: '生产管理' }, { label: 'BOM 管理', to: '/boms' }, { label: '新建 BOM' }]
    }
  },
  {
    path: '/boms/:bomId/preview',
    name: 'bom-preview',
    component: () => import('@/views/boms/preview/index.vue'),
    meta: {
      requiresAuth: true,
      layout: 'erp',
      activeMenu: 'boms',
      headerTitle: '生产管理 / BOM 管理',
      breadcrumbs: [{ label: '生产管理' }, { label: 'BOM 管理', to: '/boms' }, { label: 'BOM 预览' }]
    }
  },
  {
    path: '/boms/:bomId/edit',
    name: 'bom-edit',
    component: () => import('@/views/boms/edit/index.vue'),
    meta: {
      requiresAuth: true,
      layout: 'erp',
      activeMenu: 'boms',
      headerTitle: '生产管理 / BOM 管理',
      breadcrumbs: [{ label: '生产管理' }, { label: 'BOM 管理', to: '/boms' }, { label: '编辑 BOM' }]
    }
  }
];

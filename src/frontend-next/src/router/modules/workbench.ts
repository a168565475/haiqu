import type { RouteRecordRaw } from 'vue-router';

export const workbenchRoutes: RouteRecordRaw[] = [
  {
    path: '/',
    name: 'home',
    component: () => import('@/views/workbench/landing/index.vue'),
    meta: {
      requiresAuth: true,
      layout: 'erp',
      activeMenu: 'workbench',
      headerTitle: '工作台'
    }
  },
  {
    path: '/workbench/manager',
    name: 'manager-workbench',
    redirect: { name: 'home' }
  },
  {
    path: '/workbench/sales',
    name: 'sales-workbench',
    redirect: { name: 'home' }
  },
  {
    path: '/workbench/production',
    name: 'production-workbench',
    component: () => import('@/views/workbench/production/index.vue'),
    props: { role: 'owner' },
    meta: {
      requiresAuth: true,
      layout: 'erp',
      activeMenu: 'production-workbench',
      headerTitle: '生产负责人工作台'
    }
  },
  {
    path: '/workbench/production-overview',
    name: 'production-overview',
    component: () => import('@/views/workbench/production/index.vue'),
    props: { role: 'executive' },
    meta: {
      requiresAuth: true,
      layout: 'erp',
      activeMenu: 'production-overview',
      headerTitle: '生产总览'
    }
  },
  {
    path: '/workbench/workshop',
    name: 'workshop-workbench',
    component: () => import('@/views/workbench/workshop/index.vue'),
    props: { role: 'workshop' },
    meta: {
      requiresAuth: true,
      layout: 'erp',
      activeMenu: 'workshop-workbench',
      headerTitle: '车间主管工作台'
    }
  },
  {
    path: '/workbench/purchase',
    name: 'purchase-workbench',
    component: () => import('@/views/workbench/purchase/index.vue'),
    meta: {
      requiresAuth: true,
      layout: 'erp',
      activeMenu: 'purchase-workbench',
      headerTitle: '采购工作台'
    }
  },
  {
    path: '/workbench/sewing-outsourcing',
    name: 'sewing-outsourcing-workbench',
    component: () => import('@/views/workbench/sewing/index.vue'),
    meta: {
      requiresAuth: true,
      layout: 'erp',
      activeMenu: 'sewing-outsourcing-workbench',
      headerTitle: '车缝外协工作台'
    }
  },
  {
    path: '/workbench/merchandiser',
    name: 'merchandiser-workbench',
    component: () => import('@/views/workbench/merchandiser/index.vue'),
    meta: {
      requiresAuth: true,
      layout: 'erp',
      activeMenu: 'merchandiser-workbench',
      headerTitle: '跟单工作台'
    }
  },
  {
    path: '/workbench/warehouse',
    name: 'warehouse-workbench',
    component: () => import('@/views/workbench/warehouse/index.vue'),
    meta: {
      requiresAuth: true,
      layout: 'erp',
      activeMenu: 'warehouse-workbench',
      headerTitle: '仓库工作台'
    }
  },
  {
    path: '/wecom/workbench/:metric([A-Za-z_]+)?',
    name: 'role-workbench-webview',
    component: () => import('@/views/workbench/wecom-role/index.vue'),
    props: true,
    meta: { requiresAuth: true }
  },
  {
    path: '/wecom/workbench/warehouse/:queue(purchase|issue|inbound|dispatch|returns)?',
    name: 'warehouse-webview',
    component: () => import('@/views/workbench/wecom-warehouse/index.vue'),
    props: true,
    meta: { requiresAuth: true }
  },
  {
    path: '/my-todos',
    name: 'my-todos',
    component: () => import('@/views/my-todos/index.vue'),
    meta: { requiresAuth: true, layout: 'erp', headerTitle: '我的待办', breadcrumbs: [{ label: '我的待办' }] }
  },
  {
    path: '/factory-work',
    name: 'factory-work',
    component: () => import('@/views/factory-work/list/index.vue'),
    meta: { requiresAuth: true, layout: 'erp', headerTitle: '我的工作', breadcrumbs: [{ label: '我的工作' }] }
  },
  {
    path: '/factory-work/:id',
    name: 'factory-work-detail',
    component: () => import('@/views/factory-work/detail/index.vue'),
    meta: {
      requiresAuth: true,
      layout: 'erp',
      headerTitle: '工作详情',
      breadcrumbs: [{ label: '我的工作', to: '/factory-work' }, { label: '工作详情' }]
    }
  }
];

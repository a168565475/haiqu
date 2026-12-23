import type { RouteRecordRaw } from 'vue-router';

export const productsRoutes: RouteRecordRaw[] = [
  // 旧的“产品信息”“原料信息”页面已删除，旧地址转到现在的页面
  { path: '/products', redirect: '/product-catalog' },
  { path: '/raw-materials', redirect: '/material-catalog' },
  {
    path: '/material-catalog',
    name: 'material-catalog',
    component: () => import('@/views/products/material-catalog/index.vue'),
    meta: {
      requiresAuth: true,
      layout: 'erp',
      activeMenu: 'material-catalog',
      headerTitle: '产品管理',
      breadcrumbs: [{ label: '产品管理' }, { label: '原料管理' }]
    }
  },
  {
    path: '/product-catalog',
    name: 'product-catalog',
    component: () => import('@/views/products/product-catalog/index.vue'),
    meta: {
      requiresAuth: true,
      layout: 'erp',
      activeMenu: 'product-catalog',
      headerTitle: '产品管理',
      breadcrumbs: [{ label: '产品管理' }],
      queryState: true
    }
  }
];

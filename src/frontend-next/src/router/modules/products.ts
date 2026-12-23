import type { RouteRecordRaw } from 'vue-router';

export const productsRoutes: RouteRecordRaw[] = [
  {
    path: '/products',
    name: 'products',
    component: () => import('@/views/products/product-list/index.vue'),
    meta: {
      requiresAuth: true,
      layout: 'erp',
      activeMenu: 'products',
      headerTitle: '产品管理',
      breadcrumbs: [{ label: '产品管理' }, { label: '产品信息' }],
      queryState: true
    }
  },
  {
    path: '/raw-materials',
    name: 'raw-materials',
    component: () => import('@/views/products/raw-material-list/index.vue'),
    meta: {
      requiresAuth: true,
      layout: 'erp',
      activeMenu: 'raw-materials',
      headerTitle: '产品管理',
      breadcrumbs: [{ label: '产品管理' }, { label: '原料信息' }],
      queryState: true
    }
  },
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
      breadcrumbs: [{ label: '产品管理' }]
    }
  }
];

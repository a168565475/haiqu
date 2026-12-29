import type { RouteMeta, RouteRecordRaw } from 'vue-router';

const root = { label: '采购' };
const orders = { label: '购销订单', to: '/business-purchasing/orders' };

function meta(activeMenu: string, ...crumbs: NonNullable<RouteMeta['breadcrumbs']>): RouteMeta {
  return { requiresAuth: true, layout: 'erp', activeMenu, headerTitle: '采购', breadcrumbs: [root, ...crumbs] };
}

export const businessPurchasingRoutes: RouteRecordRaw[] = [
  {
    path: '/business-purchasing/workbench',
    name: 'biz-workbench',
    component: () => import('@/views/business-purchasing/workbench/index.vue'),
    meta: meta('biz-workbench', { label: '采购工作台' })
  },
  {
    path: '/business-purchasing/orders',
    name: 'biz-orders',
    component: () => import('@/views/business-purchasing/order-list/index.vue'),
    meta: { ...meta('biz-orders', { label: '购销订单' }), queryState: true }
  },
  {
    path: '/business-purchasing/orders/new',
    name: 'biz-order-create',
    component: () => import('@/views/business-purchasing/order-edit/index.vue'),
    meta: meta('biz-orders', orders, { label: '新建' })
  },
  {
    // 和空白新建各占一个页签，互不顶掉
    path: '/business-purchasing/orders/copy/:sourceId',
    name: 'biz-order-copy-create',
    component: () => import('@/views/business-purchasing/order-edit/index.vue'),
    meta: meta('biz-orders', orders, { label: '新建' })
  },
  {
    path: '/business-purchasing/orders/:orderId',
    name: 'biz-order-detail',
    component: () => import('@/views/business-purchasing/order-detail/index.vue'),
    meta: meta('biz-orders', orders, { label: '详情' })
  },
  {
    path: '/business-purchasing/orders/:orderId/edit',
    name: 'biz-order-edit',
    component: () => import('@/views/business-purchasing/order-edit/index.vue'),
    meta: meta('biz-orders', orders, { label: '编辑' })
  },
  {
    path: '/business-purchasing/samples',
    name: 'biz-samples',
    component: () => import('@/views/business-purchasing/sample-list/index.vue'),
    meta: { ...meta('biz-samples', { label: '样品单' }), queryState: true }
  },
  {
    path: '/business-purchasing/payments',
    name: 'biz-payments',
    component: () => import('@/views/business-purchasing/payment-list/index.vue'),
    meta: { ...meta('biz-payments', { label: '付款' }), queryState: true }
  },
  {
    path: '/business-purchasing/suppliers',
    name: 'biz-suppliers',
    component: () => import('@/views/business-purchasing/supplier-list/index.vue'),
    meta: { ...meta('biz-suppliers', { label: '供应商' }), queryState: true }
  },
  {
    path: '/business-purchasing/settings',
    name: 'biz-settings',
    component: () => import('@/views/business-purchasing/settings/index.vue'),
    meta: meta('biz-settings', { label: '采购设置' })
  }
];

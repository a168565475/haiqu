import type { RouteRecordRaw } from 'vue-router';

export const financeRoutes: RouteRecordRaw[] = [
  {
    path: '/finance/accounts',
    name: 'finance-accounts',
    component: () => import('@/views/finance/accounts/index.vue'),
    meta: {
      requiresAuth: true,
      layout: 'erp',
      activeMenu: 'finance-accounts',
      headerTitle: '财务管理',
      breadcrumbs: [{ label: '财务管理' }, { label: '公司账户信息' }],
      queryState: true
    }
  },
  {
    path: '/finance/subjects',
    name: 'finance-subjects',
    component: () => import('@/views/finance/subjects/index.vue'),
    meta: {
      requiresAuth: true,
      layout: 'erp',
      activeMenu: 'finance-subjects',
      headerTitle: '财务管理',
      breadcrumbs: [{ label: '财务管理' }, { label: '会计科目' }],
      queryState: true
    }
  },
  {
    path: '/finance/statements',
    name: 'finance-statements',
    component: () => import('@/views/finance/statements/index.vue'),
    meta: {
      requiresAuth: true,
      layout: 'erp',
      activeMenu: 'finance-statements',
      headerTitle: '财务管理',
      breadcrumbs: [{ label: '财务管理' }, { label: '应收对账单' }],
      queryState: true
    }
  },
  {
    path: '/finance/receipts',
    name: 'finance-receipts',
    component: () => import('@/views/finance/receipts/index.vue'),
    meta: {
      requiresAuth: true,
      layout: 'erp',
      activeMenu: 'finance-receipts',
      headerTitle: '财务管理',
      breadcrumbs: [{ label: '财务管理' }, { label: '收款确认' }],
      queryState: true
    }
  },
  {
    path: '/finance/purchase-payables',
    name: 'finance-purchase-payables',
    component: () => import('@/views/finance/purchase-payables/index.vue'),
    meta: {
      requiresAuth: true,
      layout: 'erp',
      activeMenu: 'finance-purchase-payables',
      headerTitle: '财务管理',
      breadcrumbs: [{ label: '财务管理' }, { label: '采购应付' }],
      queryState: true
    }
  },
  {
    path: '/finance/outsource-payables',
    name: 'finance-outsource-payables',
    component: () => import('@/views/finance/outsource-payables/index.vue'),
    meta: {
      requiresAuth: true,
      layout: 'erp',
      activeMenu: 'finance-outsource-payables',
      headerTitle: '财务管理',
      breadcrumbs: [{ label: '财务管理' }, { label: '外发应付' }],
      queryState: true
    }
  },
  {
    path: '/finance/supplier-ledger',
    name: 'finance-supplier-ledger',
    component: () => import('@/views/finance/supplier-ledger/index.vue'),
    meta: {
      requiresAuth: true,
      layout: 'erp',
      activeMenu: 'finance-supplier-ledger',
      headerTitle: '财务管理',
      breadcrumbs: [{ label: '财务管理' }, { label: '供应商往来明细' }],
      queryState: true
    }
  },
  {
    path: '/finance/supplier-payments',
    name: 'finance-supplier-payments',
    component: () => import('@/views/finance/supplier-payments/index.vue'),
    meta: {
      requiresAuth: true,
      layout: 'erp',
      activeMenu: 'finance-supplier-payments',
      headerTitle: '财务管理',
      breadcrumbs: [{ label: '财务管理' }, { label: '供应商付款' }],
      queryState: true
    }
  },
  {
    path: '/finance/approval-print',
    name: 'finance-approval-print',
    component: () => import('@/views/finance/approval-print/index.vue'),
    meta: {
      requiresAuth: true,
      layout: 'erp',
      activeMenu: 'finance-approval-print',
      headerTitle: '财务管理',
      breadcrumbs: [{ label: '财务管理' }, { label: '审批单打印' }]
    }
  }
];

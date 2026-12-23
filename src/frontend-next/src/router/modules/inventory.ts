import type { RouteRecordRaw } from 'vue-router';

export const inventoryRoutes: RouteRecordRaw[] = [
  {
    path: '/purchase-inbound',
    name: 'purchase-inbounds',
    component: () => import('@/views/inventory/purchase-inbound-list/index.vue'),
    meta: {
      requiresAuth: true,
      layout: 'erp',
      activeMenu: 'purchase-inbounds',
      headerTitle: '仓库管理 / 采购入库',
      breadcrumbs: [{ label: '仓库管理' }, { label: '采购入库' }]
    }
  },
  {
    path: '/purchase-inbound/records',
    name: 'purchase-receipt-records',
    component: () => import('@/views/inventory/purchase-receipt-records/index.vue'),
    meta: {
      requiresAuth: true,
      layout: 'erp',
      activeMenu: 'purchase-receipt-records',
      headerTitle: '仓库管理 / 品质检验',
      breadcrumbs: [{ label: '仓库管理' }, { label: '品质检验' }]
    }
  },
  {
    path: '/purchase-inbound/order/:purchaseOrderId',
    name: 'material-purchase-inbound',
    component: () => import('@/views/inventory/purchase-inbound-form/index.vue'),
    meta: {
      requiresAuth: true,
      layout: 'erp',
      activeMenu: 'purchase-inbounds',
      headerTitle: '仓库管理 / 采购入库 / 仓库收货',
      breadcrumbs: [{ label: '仓库管理' }, { label: '采购入库', to: '/purchase-inbound' }, { label: '仓库收货' }]
    }
  },
  {
    path: '/purchase-inbound/direct/:taskId',
    name: 'material-purchase-direct-inbound',
    component: () => import('@/views/inventory/purchase-inbound-form/index.vue'),
    meta: {
      requiresAuth: true,
      layout: 'erp',
      activeMenu: 'purchase-inbounds',
      headerTitle: '仓库管理 / 采购入库 / 直接入库',
      breadcrumbs: [{ label: '仓库管理' }, { label: '采购入库', to: '/purchase-inbound' }, { label: '直接入库' }]
    }
  },
  {
    path: '/purchase-inbound/:id/details',
    name: 'purchase-inbound-detail',
    component: () => import('@/views/procurement/order-detail/index.vue'),
    meta: {
      requiresAuth: true,
      layout: 'erp',
      activeMenu: 'purchase-inbounds',
      headerTitle: '仓库管理 / 采购入库 / 查看明细',
      breadcrumbs: [{ label: '仓库管理' }, { label: '采购入库', to: '/purchase-inbound' }, { label: '查看明细' }]
    }
  },
  {
    path: '/purchase-inbound/quality',
    name: 'material-quality-confirmation',
    component: () => import('@/views/inventory/quality-confirmation/index.vue'),
    meta: {
      requiresAuth: true,
      layout: 'erp',
      activeMenu: 'purchase-inbounds',
      headerTitle: '仓库管理 / 采购入库 / 品质确认',
      breadcrumbs: [{ label: '仓库管理' }, { label: '采购入库', to: '/purchase-inbound' }, { label: '品质确认' }]
    }
  },
  {
    path: '/purchase-returns',
    name: 'purchase-returns',
    component: () => import('@/views/inventory/purchase-return-list/index.vue'),
    meta: {
      requiresAuth: true,
      layout: 'erp',
      activeMenu: 'purchase-returns',
      headerTitle: '仓库管理 / 退货明细',
      breadcrumbs: [{ label: '仓库管理' }, { label: '退货明细' }],
      queryState: true
    }
  },
  {
    path: '/inventory/materials/inbound',
    name: 'manual-material-inbound',
    redirect: { name: 'material-transfers' },
    meta: {
      requiresAuth: true,
      layout: 'erp',
      activeMenu: 'material-transfers',
      headerTitle: '仓库管理 / 材料收发',
      breadcrumbs: [{ label: '仓库管理' }, { label: '材料收发' }]
    }
  },
  {
    path: '/inventory/material-transfers',
    name: 'material-transfers',
    component: () => import('@/views/inventory/material-transfer/index.vue'),
    meta: {
      requiresAuth: true,
      layout: 'erp',
      activeMenu: 'material-transfers',
      headerTitle: '仓库管理 / 材料收发',
      breadcrumbs: [{ label: '仓库管理' }, { label: '材料收发' }]
    }
  },
  {
    path: '/inventory/material-inbounds',
    name: 'material-inbound-details',
    redirect: { name: 'material-inbound-records' },
    meta: {
      requiresAuth: true,
      layout: 'erp',
      activeMenu: 'material-inbound-records',
      headerTitle: '仓库管理 / 收发记录',
      breadcrumbs: [{ label: '仓库管理' }, { label: '收发记录' }]
    }
  },
  {
    path: '/inventory/material-transfer-records',
    name: 'material-inbound-records',
    component: () => import('@/views/inventory/material-transfer-records/index.vue'),
    meta: {
      requiresAuth: true,
      layout: 'erp',
      activeMenu: 'material-inbound-records',
      headerTitle: '仓库管理 / 收发记录',
      breadcrumbs: [{ label: '仓库管理' }, { label: '收发记录' }]
    }
  },
  {
    path: '/inventory/materials',
    name: 'material-inventory',
    component: () => import('@/views/inventory/material-list/index.vue'),
    meta: {
      requiresAuth: true,
      queryState: true,
      layout: 'erp',
      activeMenu: 'material-inventory',
      headerTitle: '仓库管理 / 材料汇总',
      breadcrumbs: [{ label: '仓库管理' }, { label: '材料汇总' }]
    }
  },
  {
    path: '/inventory/materials/:stockItemId',
    name: 'material-inventory-detail',
    component: () => import('@/views/inventory/material-detail/index.vue'),
    meta: {
      requiresAuth: true,
      layout: 'erp',
      activeMenu: 'material-inventory',
      headerTitle: '仓库管理 / 材料汇总 / 订单追溯',
      breadcrumbs: [{ label: '仓库管理' }, { label: '材料汇总', to: '/inventory/materials' }, { label: '订单追溯' }]
    }
  },
  {
    path: '/inventory/materials/inbounds',
    name: 'material-receipt-records',
    component: () => import('@/views/inventory/stock-records/index.vue'),
    props: { direction: 'IN' },
    meta: {
      requiresAuth: true,
      queryState: true,
      layout: 'erp',
      activeMenu: 'material-receipt-records',
      headerTitle: '仓库管理 / 材料入库记录',
      breadcrumbs: [{ label: '仓库管理' }, { label: '材料入库记录' }]
    }
  },
  {
    path: '/inventory/materials/outbounds',
    name: 'material-outbound-records',
    component: () => import('@/views/inventory/stock-records/index.vue'),
    props: { direction: 'OUT' },
    meta: {
      requiresAuth: true,
      queryState: true,
      layout: 'erp',
      activeMenu: 'material-outbound-records',
      headerTitle: '仓库管理 / 材料出库记录',
      breadcrumbs: [{ label: '仓库管理' }, { label: '材料出库记录' }]
    }
  },
  {
    path: '/inventory/consumables',
    name: 'consumable-management',
    component: () => import('@/views/inventory/consumables/index.vue'),
    meta: {
      requiresAuth: true,
      layout: 'erp',
      activeMenu: 'consumable-management',
      headerTitle: '仓库管理 / 耗材管理',
      breadcrumbs: [{ label: '仓库管理' }, { label: '耗材管理' }]
    }
  },
  {
    path: '/inventory/material-returns',
    name: 'material-returns',
    component: () => import('@/views/inventory/material-return-list/index.vue'),
    meta: {
      requiresAuth: true,
      queryState: true,
      layout: 'erp',
      activeMenu: 'material-returns',
      headerTitle: '仓库管理 / 登记退料',
      breadcrumbs: [{ label: '仓库管理' }, { label: '登记退料' }]
    }
  },
  {
    path: '/inventory/material-returns/new',
    name: 'material-return-new',
    component: () => import('@/views/inventory/material-return-form/index.vue'),
    meta: {
      requiresAuth: true,
      layout: 'erp',
      activeMenu: 'material-returns',
      headerTitle: '仓库管理 / 登记退料',
      breadcrumbs: [
        { label: '仓库管理' },
        { label: '退料记录', to: '/inventory/material-returns' },
        { label: '登记退料' }
      ]
    }
  },
  {
    path: '/inventory/semi-finished/receive',
    name: 'internal-semi-receipt',
    component: () => import('@/views/inventory/semi-receipt-form/index.vue'),
    meta: {
      requiresAuth: true,
      layout: 'erp',
      activeMenu: 'material-inventory',
      headerTitle: '生产车间 / 作业计划 / 半成品入库',
      breadcrumbs: [
        { label: '生产车间' },
        { label: '作业计划', to: '/workshop/plans/metalworking' },
        { label: '半成品入库' }
      ]
    }
  },
  {
    path: '/inventory/semi-finished/direct',
    name: 'direct-semi-receipt',
    component: () => import('@/views/inventory/semi-receipt-form/index.vue'),
    meta: { requiresAuth: true, layout: 'erp', activeMenu: 'semi-receipt-records' }
  },
  {
    path: '/inventory/semi-finished/outbounds',
    name: 'semi-outbound-records',
    component: () => import('@/views/inventory/semi-records/index.vue'),
    meta: {
      requiresAuth: true,
      queryState: true,
      layout: 'erp',
      activeMenu: 'material-inventory',
      headerTitle: '仓库管理 / 半成品出库记录',
      breadcrumbs: [{ label: '仓库管理' }, { label: '半成品出库记录' }]
    }
  },
  {
    path: '/inventory/semi-finished/receipts',
    name: 'semi-receipt-records',
    component: () => import('@/views/inventory/semi-records/index.vue'),
    meta: {
      requiresAuth: true,
      queryState: true,
      layout: 'erp',
      activeMenu: 'semi-receipt-records',
      headerTitle: '仓库管理 / 车间入库',
      breadcrumbs: [{ label: '仓库管理' }, { label: '车间入库' }]
    }
  },
  {
    path: '/inventory/finished-goods',
    name: 'finished-goods-inventory',
    component: () => import('@/views/inventory/finished-list/index.vue'),
    meta: {
      requiresAuth: true,
      queryState: true,
      layout: 'erp',
      activeMenu: 'finished-goods-inventory',
      headerTitle: '仓库管理 / 成品汇总',
      breadcrumbs: [{ label: '仓库管理' }, { label: '成品汇总' }]
    }
  },
  {
    path: '/inventory/finished-goods/outbound/new',
    name: 'finished-goods-outbound-new',
    component: () => import('@/views/inventory/finished-outbound-form/index.vue'),
    meta: {
      requiresAuth: true,
      layout: 'erp',
      activeMenu: 'finished-goods-inventory',
      headerTitle: '仓库管理 / 成品汇总 / 新建出库',
      breadcrumbs: [
        { label: '仓库管理' },
        { label: '成品汇总', to: '/inventory/finished-goods' },
        { label: '新建出库' }
      ]
    }
  },
  {
    path: '/inventory/finished-goods/inbounds',
    name: 'finished-goods-inbound-records',
    component: () => import('@/views/inventory/finished-inbound-records/index.vue'),
    props: { warehouseStatus: 'CONFIRMED' },
    meta: {
      requiresAuth: true,
      queryState: true,
      layout: 'erp',
      activeMenu: 'finished-goods-inbound-records',
      headerTitle: '仓库管理 / 成品入库记录',
      breadcrumbs: [{ label: '仓库管理' }, { label: '成品入库记录' }]
    }
  },
  {
    path: '/inventory/finished-goods/outbounds',
    name: 'finished-goods-outbounds',
    component: () => import('@/views/inventory/finished-outbound-list/index.vue'),
    meta: {
      requiresAuth: true,
      queryState: true,
      layout: 'erp',
      activeMenu: 'finished-goods-outbounds',
      headerTitle: '仓库管理 / 成品出库记录',
      breadcrumbs: [{ label: '仓库管理' }, { label: '成品出库记录' }]
    }
  },
  {
    path: '/inventory/finished-goods/outbounds/:outboundId',
    name: 'finished-goods-outbound-detail',
    component: () => import('@/views/inventory/finished-outbound-detail/index.vue'),
    meta: {
      requiresAuth: true,
      layout: 'erp',
      activeMenu: 'finished-goods-outbounds',
      headerTitle: '仓库管理 / 成品出库记录 / 出货单详情',
      breadcrumbs: [
        { label: '仓库管理' },
        { label: '成品出库记录', to: '/inventory/finished-goods/outbounds' },
        { label: '出货单详情' }
      ]
    }
  },
  {
    path: '/warehouse/outsourcing',
    name: 'warehouse-outsourcing',
    component: () => import('@/views/outsourcing/order-list/index.vue'),
    meta: {
      requiresAuth: true,
      queryState: true,
      layout: 'erp',
      activeMenu: 'warehouse-outsourcing',
      outsourcingWorkspace: 'warehouse',
      headerTitle: '仓库 / 委外管理',
      breadcrumbs: [{ label: '仓库' }, { label: '委外管理' }]
    }
  },
  {
    path: '/warehouse/outsourcing/tube/:id',
    name: 'warehouse-outsourcing-tube-detail',
    component: () => import('@/views/outsourcing/order-detail/index.vue'),
    meta: {
      requiresAuth: true,
      layout: 'erp',
      activeMenu: 'warehouse-outsourcing',
      outsourcingWorkspace: 'warehouse',
      headerTitle: '仓库 / 委外管理 / 外发单',
      breadcrumbs: [{ label: '仓库' }, { label: '委外管理', to: '/warehouse/outsourcing' }, { label: '外发单' }]
    }
  }
];

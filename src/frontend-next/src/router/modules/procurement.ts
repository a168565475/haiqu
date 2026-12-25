import type { RouteLocationNormalized, RouteMeta, RouteRecordRaw } from 'vue-router';
import { createClientUuid } from '@/utils/clientUuid';

const orders = { label: '采购单', to: '/purchase-orders' };
const samples = { label: '打样采购', to: '/purchase-orders?view=orders' };
const packaging = { label: '包材采购', to: '/packaging-purchases' };

function pageMeta(activeMenu: string, title: string, ...crumbs: NonNullable<RouteMeta['breadcrumbs']>): RouteMeta {
  return {
    requiresAuth: true,
    layout: 'erp',
    activeMenu,
    headerTitle: `采购管理 / ${title}`,
    breadcrumbs: [{ label: '采购管理' }, ...crumbs]
  };
}

const listMeta = (activeMenu: string, title: string): RouteMeta => ({
  ...pageMeta(activeMenu, title, { label: title }),
  queryState: true
});

const uuidPattern = /^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$/i;
const hasSession = (to: RouteLocationNormalized) =>
  typeof to.query.batch_session_id === 'string' && uuidPattern.test(to.query.batch_session_id);

const orderList = () => import('@/views/procurement/order-list/index.vue');
const groupDetail = () => import('@/views/procurement/group-detail/index.vue');
const packagingForm = () => import('@/views/procurement/packaging-form/index.vue');
const orderForm = () => import('@/views/procurement/order-form/index.vue');
const tracking = () => import('@/views/procurement/purchase-tracking/index.vue');

export const procurementRoutes: RouteRecordRaw[] = [
  {
    path: '/purchase-orders',
    name: 'purchase-orders',
    component: orderList,
    meta: listMeta('purchase-orders', '采购单')
  },
  {
    path: '/purchase-orders/tasks/:taskId',
    name: 'purchase-task-order',
    component: () => import('@/views/procurement/task-order/index.vue'),
    meta: pageMeta('purchase-orders', '采购单', orders, { label: '采购单' })
  },
  {
    path: '/packaging-purchases',
    name: 'packaging-purchases',
    component: orderList,
    meta: listMeta('packaging-purchases', '包材采购')
  },
  {
    path: '/packaging-purchases/new',
    name: 'packaging-purchase-create',
    component: packagingForm,
    meta: pageMeta('packaging-purchases', '填写包材采购', packaging, { label: '填写采购' })
  },
  {
    path: '/packaging-purchases/batch',
    name: 'packaging-purchase-batch',
    component: packagingForm,
    // 每次填写有自己的会话号，刷新后还能接着填
    beforeEnter: to => {
      if (hasSession(to)) return true;
      if (!to.query.group_ids) return { name: 'packaging-purchase-create' };
      return { name: 'packaging-purchase-batch', query: { ...to.query, batch_session_id: createClientUuid() } };
    },
    meta: pageMeta('packaging-purchases', '填写包材采购', packaging, { label: '填写采购' })
  },
  {
    path: '/packaging-purchases/:id',
    name: 'packaging-purchase-detail',
    component: groupDetail,
    meta: pageMeta('packaging-purchases', '包材采购详情', packaging, { label: '详情' })
  },
  {
    path: '/purchase-plans',
    name: 'purchase-plans',
    component: () => import('@/views/procurement/purchase-plans/index.vue'),
    meta: listMeta('purchase-plans', '采购计划表')
  },
  {
    path: '/purchase-tracking',
    name: 'purchase-tracking',
    component: tracking,
    meta: { ...pageMeta('purchase-tracking', '采购跟踪', { label: '采购跟踪' }), queryState: true }
  },
  {
    path: '/purchase-alerts',
    name: 'purchase-alerts',
    component: tracking,
    meta: listMeta('purchase-alerts', '采购提醒')
  },
  {
    path: '/purchase-return-records',
    name: 'purchase-return-records',
    component: () => import('@/views/procurement/purchase-returns/index.vue'),
    meta: listMeta('purchase-return-records', '退货记录')
  },
  // 旧链接（消息、跟踪、收藏）里只有采购单内部编号，查到任务单后转过去
  {
    path: '/purchase-groups/:id',
    name: 'purchase-group-detail',
    component: () => import('@/views/procurement/task-order/group-redirect.vue'),
    meta: pageMeta('purchase-orders', '采购单', orders, { label: '采购单' })
  },
  {
    path: '/purchase-groups/:id/batches/new',
    name: 'purchase-batch-create',
    redirect: to => ({ name: 'purchase-group-detail', params: { id: to.params.id }, query: to.query })
  },
  {
    path: '/purchase-orders/new',
    name: 'purchase-order-create',
    component: orderForm,
    // 生产任务单不用新建采购单，直接打开
    beforeEnter: to => {
      const { production_task_id: taskId, assistant_draft: draft } = to.query;
      if (typeof taskId !== 'string' || !uuidPattern.test(taskId)) return true;
      return { name: 'purchase-task-order', params: { taskId }, query: draft ? { assistant_draft: draft } : {} };
    },
    meta: pageMeta('purchase-orders', '打样采购 / 新建', orders, samples, { label: '新建' })
  },
  {
    path: '/purchase-orders/new/details',
    name: 'purchase-order-create-details',
    component: orderForm,
    meta: pageMeta('purchase-orders', '打样采购', orders, samples, { label: '填写明细' })
  },
  {
    path: '/purchase-orders/:id/details',
    name: 'purchase-order-detail',
    component: () => import('@/views/procurement/order-detail/index.vue'),
    meta: pageMeta('purchase-orders', '采购单 / 到货明细', orders, { label: '到货明细' })
  },
  {
    path: '/purchase-orders/:id/confirm',
    name: 'purchase-order-confirm',
    component: () => import('@/views/procurement/order-confirm/index.vue'),
    meta: pageMeta('purchase-orders', '打样采购', orders, samples, { label: '确认' })
  },
  {
    path: '/purchase-orders/:id/templates',
    name: 'purchase-sheet-template-select',
    redirect: to => ({ name: 'supplier-purchase-sheets', query: { purchase_order_id: String(to.params.id) } })
  },
  {
    path: '/supplier-purchase-sheets',
    name: 'supplier-purchase-sheets',
    component: () => import('@/views/procurement/sheet-list/index.vue'),
    meta: { ...pageMeta('purchase-orders', '供应商采购表', orders, { label: '供应商采购表' }), queryState: true }
  },
  {
    path: '/supplier-purchase-sheets/:id',
    name: 'supplier-purchase-sheet-editor',
    component: () => import('@/views/procurement/sheet-editor/index.vue'),
    meta: pageMeta(
      'purchase-orders',
      '供应商采购表',
      orders,
      { label: '供应商采购表', to: '/supplier-purchase-sheets' },
      { label: '编辑' }
    )
  },
  {
    path: '/purchase-contract-templates',
    name: 'purchase-contract-templates',
    component: () => import('@/views/procurement/contract-templates/index.vue'),
    meta: { ...pageMeta('purchase-orders', '采购合同模板', { label: '采购合同模板' }), queryState: true }
  },
  {
    path: '/suppliers',
    name: 'suppliers',
    component: () => import('@/views/procurement/supplier-list/index.vue'),
    meta: listMeta('suppliers', '供应商')
  },
  { path: '/suppliers/new', name: 'supplier-create', redirect: { name: 'suppliers', query: { create: '1' } } },
  {
    path: '/suppliers/:supplierId/edit',
    name: 'supplier-edit',
    redirect: to => ({ name: 'suppliers', query: { edit: String(to.params.supplierId) } })
  }
];

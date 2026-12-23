import type { RouteRecordRaw } from 'vue-router';

export const outsourcingRoutes: RouteRecordRaw[] = [
  {
    path: '/workshop/outsourcing',
    name: 'workshop-outsourcing',
    component: () => import('@/views/outsourcing/order-list/index.vue'),
    meta: {
      requiresAuth: true,
      queryState: true,
      layout: 'erp',
      activeMenu: 'workshop-outsourcing',
      headerTitle: '生产车间 / 委外加工',
      breadcrumbs: [{ label: '生产车间' }, { label: '委外加工' }]
    }
  },
  // 旧地址，保留跳转
  { path: '/workshop/outsourcing/new', redirect: { name: 'workshop-outsourcing' } },
  { path: '/workshop/outsourcing/metal-processing', redirect: { name: 'workshop-outsourcing' } },
  { path: '/workshop/cut-piece-printing', redirect: { name: 'workshop-outsourcing' } },
  {
    path: '/workshop/outsourcing/tube/new',
    name: 'workshop-outsourcing-tube-new',
    component: () => import('@/views/outsourcing/order-form/index.vue'),
    meta: {
      requiresAuth: true,
      layout: 'erp',
      activeMenu: 'workshop-outsourcing',
      headerTitle: '生产车间 / 委外加工 / 新建外发单',
      breadcrumbs: [{ label: '生产车间' }, { label: '委外加工', to: '/workshop/outsourcing' }, { label: '新建外发单' }]
    }
  },
  {
    path: '/workshop/outsourcing/screen-printing/new',
    alias: '/workshop/cut-piece-printing/new',
    name: 'cut-piece-printing-new',
    component: () => import('@/views/outsourcing/order-form/index.vue'),
    meta: {
      requiresAuth: true,
      layout: 'erp',
      activeMenu: 'workshop-outsourcing',
      headerTitle: '生产车间 / 委外加工 / 新建丝印外发单',
      breadcrumbs: [{ label: '委外加工', to: '/workshop/outsourcing' }, { label: '新建丝印外发单' }]
    }
  },
  {
    path: '/workshop/outsourcing/screen-printing/:id',
    alias: '/workshop/cut-piece-printing/:id',
    name: 'cut-piece-printing-detail',
    component: () => import('@/views/outsourcing/order-detail/index.vue'),
    props: { printTracking: true },
    meta: {
      requiresAuth: true,
      layout: 'erp',
      activeMenu: 'workshop-outsourcing',
      headerTitle: '生产车间 / 委外加工 / 丝印外发单',
      breadcrumbs: [{ label: '委外加工', to: '/workshop/outsourcing' }, { label: '丝印外发单' }]
    }
  },
  {
    path: '/workshop/outsourcing/tube/:id',
    name: 'workshop-outsourcing-tube-detail',
    component: () => import('@/views/outsourcing/order-detail/index.vue'),
    meta: {
      requiresAuth: true,
      layout: 'erp',
      activeMenu: 'workshop-outsourcing',
      headerTitle: '生产车间 / 委外加工 / 外发单',
      breadcrumbs: [{ label: '生产车间' }, { label: '委外加工', to: '/workshop/outsourcing' }, { label: '外发单' }]
    }
  },
  {
    path: '/workshop/metal-processing',
    name: 'workshop-metal-processing',
    component: () => import('@/views/outsourcing/metal-processing/index.vue'),
    beforeEnter: to =>
      ['issue_id', 'production_task_id'].some(key => typeof to.query[key] === 'string' && to.query[key]) || {
        name: 'workshop-metalworking-plan'
      },
    meta: {
      requiresAuth: true,
      layout: 'erp',
      activeMenu: 'workshop-internal-plan',
      headerTitle: '生产车间 / 金工完成登记',
      breadcrumbs: [{ label: '金工计划', to: '/workshop/plans/metalworking' }, { label: '金工完成登记' }]
    }
  },
  {
    path: '/workshop/outsourcing/factories',
    name: 'workshop-outsourcing-factories',
    component: () => import('@/views/outsourcing/factory-list/index.vue'),
    meta: {
      requiresAuth: true,
      queryState: true,
      layout: 'erp',
      activeMenu: 'workshop-outsourcing',
      headerTitle: '生产车间 / 委外加工 / 加工厂管理',
      breadcrumbs: [{ label: '生产车间' }, { label: '委外加工' }, { label: '加工厂管理' }]
    }
  },
  {
    path: '/workshop/outsourcing/factories/:factoryId',
    name: 'workshop-outsourcing-factory-detail',
    component: () => import('@/views/outsourcing/factory-detail/index.vue'),
    meta: {
      requiresAuth: true,
      layout: 'erp',
      activeMenu: 'workshop-outsourcing',
      headerTitle: '生产车间 / 委外加工 / 加工厂详情',
      breadcrumbs: [{ label: '生产车间' }, { label: '委外加工' }, { label: '加工厂详情' }]
    }
  }
];

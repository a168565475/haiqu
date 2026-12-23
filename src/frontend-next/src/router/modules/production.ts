import type { RouteRecordRaw } from 'vue-router';

export const productionRoutes: RouteRecordRaw[] = [
  {
    path: '/production-tasks',
    name: 'production-tasks',
    component: () => import('@/views/production/task-list/index.vue'),
    meta: {
      requiresAuth: true,
      layout: 'erp',
      activeMenu: 'production-tasks',
      headerTitle: '生产管理 / 生产订单',
      breadcrumbs: [{ label: '生产管理' }, { label: '生产订单' }],
      queryState: true
    }
  },
  {
    path: '/production-tasks/new',
    name: 'production-task-create',
    component: () => import('@/views/production/task-create/index.vue'),
    meta: {
      requiresAuth: true,
      layout: 'erp',
      activeMenu: 'production-tasks',
      headerTitle: '生产管理 / 生产订单',
      breadcrumbs: [{ label: '生产管理' }, { label: '生产订单', to: '/production-tasks' }, { label: '新增生产任务单' }]
    }
  },
  {
    path: '/production-tasks/new/manual',
    name: 'production-task-manual-create',
    component: () => import('@/views/production/task-create/index.vue'),
    meta: {
      requiresAuth: true,
      layout: 'erp',
      activeMenu: 'production-tasks',
      headerTitle: '生产管理 / 生产任务单',
      breadcrumbs: [
        { label: '生产管理' },
        { label: '生产任务单', to: '/production-tasks' },
        { label: '手动创建生产任务单' }
      ]
    }
  },
  {
    path: '/production-tasks/:taskId/edit',
    name: 'production-task-edit',
    component: () => import('@/views/production/task-edit/index.vue'),
    meta: {
      requiresAuth: true,
      layout: 'erp',
      activeMenu: 'production-tasks',
      headerTitle: '生产管理 / 生产订单',
      breadcrumbs: [{ label: '生产管理' }, { label: '生产订单', to: '/production-tasks' }, { label: '编辑生产任务单' }]
    }
  },
  {
    path: '/production-tasks/:taskId',
    name: 'production-task-detail',
    component: () => import('@/views/production/task-detail/index.vue'),
    meta: {
      requiresAuth: true,
      layout: 'erp',
      activeMenu: 'production-tasks',
      headerTitle: '生产管理 / 生产订单',
      breadcrumbs: [{ label: '生产管理' }, { label: '生产订单', to: '/production-tasks' }, { label: '生产任务单详情' }]
    }
  }
];

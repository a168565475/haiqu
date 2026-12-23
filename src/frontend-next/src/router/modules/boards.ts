import type { RouteRecordRaw } from 'vue-router';

export const boardsRoutes: RouteRecordRaw[] = [
  {
    path: '/boards/production-line',
    name: 'production-line-board',
    component: () => import('@/views/boards/production-line/index.vue'),
    meta: { requiresAuth: true }
  },
  {
    path: '/boards/warehouse',
    name: 'warehouse-board',
    component: () => import('@/views/boards/warehouse/index.vue'),
    meta: { requiresAuth: true }
  },
  {
    path: '/boards/production-progress',
    name: 'production-progress-board',
    component: () => import('@/views/boards/production-progress/index.vue'),
    meta: { requiresAuth: true }
  },
  {
    path: '/boards/production',
    name: 'production-board',
    component: () => import('@/views/boards/production/index.vue'),
    meta: { requiresAuth: true }
  }
];

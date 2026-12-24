import type { RouteRecordRaw } from 'vue-router';

export const assistantRoutes: RouteRecordRaw[] = [
  {
    path: '/assistant/mine',
    name: 'assistant-mine',
    component: () => import('@/views/assistant/mine/index.vue'),
    meta: {
      requiresAuth: true,
      layout: 'erp',
      headerTitle: '我的智能体',
      breadcrumbs: [{ label: '我的智能体' }]
    }
  }
];

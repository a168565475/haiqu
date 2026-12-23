import type { RouteRecordRaw } from 'vue-router';

export const outreachRoutes: RouteRecordRaw[] = [
  {
    path: '/outreach/workbench',
    name: 'outreach-workbench',
    component: () => import('@/views/outreach/workbench/index.vue'),
    meta: { requiresAuth: true, layout: 'erp', activeMenu: 'outreach-workbench', headerTitle: '今日工作台' }
  },
  {
    path: '/outreach/companies',
    name: 'outreach-companies',
    component: () => import('@/views/outreach/company-list/index.vue'),
    meta: {
      requiresAuth: true,
      layout: 'erp',
      activeMenu: 'outreach-companies',
      headerTitle: '客户列表',
      queryState: true
    }
  },
  {
    path: '/outreach/outbound',
    name: 'outreach-outbound',
    component: () => import('@/views/outreach/outbound-list/index.vue'),
    meta: {
      requiresAuth: true,
      layout: 'erp',
      activeMenu: 'outreach-outbound',
      headerTitle: '发送记录',
      queryState: true
    }
  },
  {
    path: '/outreach/suppressions',
    name: 'outreach-suppressions',
    component: () => import('@/views/outreach/suppression-list/index.vue'),
    meta: {
      requiresAuth: true,
      layout: 'erp',
      activeMenu: 'outreach-suppressions',
      headerTitle: '禁止发送名单',
      queryState: true
    }
  },
  {
    path: '/outreach/sequences',
    name: 'outreach-sequences',
    component: () => import('@/views/outreach/sequence-list/index.vue'),
    meta: {
      requiresAuth: true,
      layout: 'erp',
      activeMenu: 'outreach-sequences',
      headerTitle: '开发信审核',
      queryState: true
    }
  },
  {
    path: '/outreach/sequences/:id',
    name: 'outreach-sequence-review',
    component: () => import('@/views/outreach/sequence-review/index.vue'),
    meta: { requiresAuth: true, layout: 'erp', activeMenu: 'outreach-sequences', headerTitle: '审核开发信' }
  },
  {
    path: '/outreach/inbound',
    name: 'outreach-inbound',
    component: () => import('@/views/outreach/inbound-list/index.vue'),
    meta: {
      requiresAuth: true,
      layout: 'erp',
      activeMenu: 'outreach-inbound',
      headerTitle: '收到的邮件',
      queryState: true
    }
  },
  {
    path: '/outreach/templates',
    name: 'outreach-templates',
    component: () => import('@/views/outreach/template-list/index.vue'),
    meta: {
      requiresAuth: true,
      layout: 'erp',
      activeMenu: 'outreach-templates',
      headerTitle: '开发信模板',
      queryState: true
    }
  },
  {
    path: '/outreach/templates/:id',
    name: 'outreach-template-editor',
    component: () => import('@/views/outreach/template-editor/index.vue'),
    meta: { requiresAuth: true, layout: 'erp', activeMenu: 'outreach-templates', headerTitle: '编辑开发信模板' }
  },
  {
    path: '/outreach/send-settings',
    name: 'outreach-send-settings',
    component: () => import('@/views/outreach/send-settings/index.vue'),
    meta: { requiresAuth: true, layout: 'erp', activeMenu: 'outreach-send-settings', headerTitle: '发信设置' }
  },
  {
    path: '/outreach/search',
    name: 'outreach-search',
    component: () => import('@/views/outreach/search/index.vue'),
    meta: {
      requiresAuth: true,
      layout: 'erp',
      activeMenu: 'outreach-search',
      headerTitle: '全球猎手',
      queryState: true
    }
  },
  {
    path: '/outreach/assistant',
    name: 'outreach-assistant',
    component: () => import('@/views/outreach/assistant/index.vue'),
    meta: {
      requiresAuth: true,
      layout: 'erp',
      activeMenu: 'outreach-assistant',
      headerTitle: '业务助手',
      queryState: true
    }
  },
  {
    path: '/outreach/ai-settings',
    name: 'outreach-ai-settings',
    component: () => import('@/views/outreach/ai-settings/index.vue'),
    meta: { requiresAuth: true, layout: 'erp', activeMenu: 'outreach-ai-settings', headerTitle: 'AI 模型设置' }
  }
];

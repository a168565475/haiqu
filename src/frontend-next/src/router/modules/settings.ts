import type { RouteRecordRaw } from 'vue-router';

export const settingsRoutes: RouteRecordRaw[] = [
  {
    path: '/settings',
    name: 'system-settings',
    component: () => import('@/views/settings/home/index.vue'),
    meta: {
      requiresAuth: true,
      layout: 'erp',
      activeMenu: 'settings',
      headerTitle: '系统配置',
      breadcrumbs: [{ label: '系统配置' }]
    }
  },
  {
    path: '/settings/wecom',
    name: 'wecom-settings',
    component: () => import('@/views/settings/wecom/index.vue'),
    meta: {
      requiresAuth: true,
      layout: 'erp',
      activeMenu: 'settings',
      headerTitle: '系统配置 / 企业微信管理',
      breadcrumbs: [{ label: '系统配置', to: '/settings' }, { label: '企业微信管理' }]
    }
  },
  {
    path: '/settings/notifications',
    name: 'notification-rules',
    component: () => import('@/views/settings/notifications/index.vue'),
    meta: {
      requiresAuth: true,
      layout: 'erp',
      activeMenu: 'settings',
      headerTitle: '系统配置 / 通知规则',
      breadcrumbs: [{ label: '系统配置', to: '/settings' }, { label: '通知规则' }]
    }
  },
  {
    path: '/settings/email-accounts',
    name: 'email-account-settings',
    component: () => import('@/views/settings/email-accounts/index.vue'),
    meta: {
      requiresAuth: true,
      layout: 'erp',
      activeMenu: 'settings',
      headerTitle: '系统配置',
      breadcrumbs: [{ label: '系统配置' }, { label: '邮件账户' }]
    }
  },
  {
    path: '/settings/ai-models',
    name: 'settings-ai-models',
    component: () => import('@/views/settings/ai-models/index.vue'),
    meta: {
      requiresAuth: true,
      layout: 'erp',
      activeMenu: 'settings',
      headerTitle: '系统配置 / AI 模型',
      breadcrumbs: [{ label: '系统配置', to: '/settings' }, { label: 'AI 模型' }]
    }
  },
  {
    path: '/settings/assistant',
    name: 'settings-assistant',
    component: () => import('@/views/settings/assistant/index.vue'),
    meta: {
      requiresAuth: true,
      layout: 'erp',
      activeMenu: 'settings',
      headerTitle: '系统配置 / 企业智能体',
      breadcrumbs: [{ label: '系统配置', to: '/settings' }, { label: '企业智能体' }]
    }
  },
  {
    path: '/settings/reference-data',
    name: 'reference-data-settings',
    component: () => import('@/views/settings/reference-data/index.vue'),
    meta: {
      requiresAuth: true,
      layout: 'erp',
      activeMenu: 'settings',
      headerTitle: '系统配置',
      breadcrumbs: [{ label: '系统配置' }, { label: '字典与业务参数' }]
    }
  },
  {
    path: '/settings/theme',
    name: 'theme-settings',
    component: () => import('@/views/settings/theme/index.vue'),
    meta: {
      requiresAuth: true,
      layout: 'erp',
      activeMenu: 'settings',
      headerTitle: '系统设置',
      breadcrumbs: [{ label: '系统设置' }, { label: '界面主题' }]
    }
  },
  {
    path: '/settings/access',
    name: 'access-management',
    component: () => import('@/views/settings/access/index.vue'),
    meta: {
      requiresAuth: true,
      layout: 'erp',
      activeMenu: 'settings',
      headerTitle: '系统配置 / 权限管理',
      breadcrumbs: [{ label: '系统配置', to: '/settings' }, { label: '权限管理' }],
      fitViewport: true
    }
  },
  {
    path: '/settings/master-data',
    name: 'master-data-center',
    component: () => import('@/views/settings/master-data/index.vue'),
    meta: {
      requiresAuth: true,
      layout: 'erp',
      activeMenu: 'settings',
      headerTitle: '系统配置',
      breadcrumbs: [{ label: '系统配置' }, { label: '基础资料中心' }]
    }
  },
  {
    path: '/settings/production-data',
    name: 'production-data',
    component: () => import('@/views/settings/production-data/index.vue'),
    meta: {
      requiresAuth: true,
      layout: 'erp',
      activeMenu: 'settings',
      headerTitle: '系统配置',
      breadcrumbs: [{ label: '系统配置' }, { label: '生产维护' }]
    }
  },
  {
    path: '/settings/inquiry-handling-time',
    name: 'inquiry-handling-settings',
    component: () => import('@/views/settings/inquiry-handling/index.vue'),
    meta: {
      requiresAuth: true,
      layout: 'erp',
      activeMenu: 'settings',
      headerTitle: '系统设置 / 询盘处理时限',
      breadcrumbs: [{ label: '系统设置', to: '/settings' }, { label: '询盘处理时限' }]
    }
  },
  {
    path: '/settings/number-rules',
    name: 'number-rules',
    component: () => import('@/views/settings/number-rules/index.vue'),
    meta: {
      requiresAuth: true,
      layout: 'erp',
      activeMenu: 'settings',
      headerTitle: '系统配置',
      breadcrumbs: [{ label: '系统配置' }, { label: '编号规则' }]
    }
  }
];

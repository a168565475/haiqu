import type { RouteRecordRaw } from 'vue-router';

export const administrationRoutes: RouteRecordRaw[] = [
  {
    path: '/employees',
    name: 'employee-list',
    component: () => import('@/views/employees/list/index.vue'),
    meta: {
      requiresAuth: true,
      layout: 'erp',
      activeMenu: 'employee-list',
      headerTitle: '行政 / 员工管理',
      breadcrumbs: [{ label: '行政' }, { label: '员工管理' }]
    }
  },
  {
    path: '/attendance/workbench',
    name: 'attendance-workbench',
    component: () => import('@/views/attendance/workbench/index.vue'),
    meta: {
      requiresAuth: true,
      layout: 'erp',
      activeMenu: 'attendance-workbench',
      headerTitle: '行政 / 考勤月表',
      breadcrumbs: [{ label: '行政' }, { label: '考勤月表' }]
    }
  },
  {
    path: '/payroll/profiles',
    name: 'payroll-profiles',
    component: () => import('@/views/attendance/payroll-profiles/index.vue'),
    meta: {
      requiresAuth: true,
      layout: 'erp',
      activeMenu: 'payroll-profiles',
      headerTitle: '行政 / 薪资档案',
      breadcrumbs: [{ label: '行政' }, { label: '薪资档案' }]
    }
  },
  {
    path: '/payroll',
    name: 'factory-payroll',
    component: () => import('@/views/attendance/payroll/index.vue'),
    meta: {
      requiresAuth: true,
      layout: 'erp',
      activeMenu: 'factory-payroll',
      headerTitle: '行政 / 工资管理',
      breadcrumbs: [{ label: '行政' }, { label: '工资管理' }]
    }
  },
  {
    path: '/work-journals',
    name: 'work-journals',
    component: () => import('@/views/journals/list/index.vue'),
    meta: {
      requiresAuth: true,
      layout: 'erp',
      activeMenu: 'work-journals',
      headerTitle: '行政 / 工作日志',
      breadcrumbs: [{ label: '行政' }, { label: '工作日志' }]
    }
  }
];

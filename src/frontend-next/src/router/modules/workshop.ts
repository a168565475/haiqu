import type { RouteRecordRaw } from 'vue-router';

export const workshopRoutes: RouteRecordRaw[] = [
  {
    path: '/workshop/scheduling',
    name: 'workshop-scheduling',
    component: () => import('@/views/workshop/scheduling-list/index.vue'),
    meta: {
      requiresAuth: true,
      queryState: true,
      layout: 'erp',
      activeMenu: 'workshop-scheduling',
      headerTitle: '生产车间 / 计划排产',
      breadcrumbs: [{ label: '生产车间' }, { label: '计划排产' }]
    }
  },
  {
    path: '/workshop/scheduling/new',
    name: 'workshop-scheduling-new',
    component: () => import('@/views/workshop/scheduling-form/index.vue'),
    meta: {
      requiresAuth: true,
      layout: 'erp',
      activeMenu: 'workshop-scheduling',
      headerTitle: '生产车间 / 新增排产',
      breadcrumbs: [{ label: '生产车间' }, { label: '计划排产' }, { label: '新增排产' }]
    }
  },
  {
    path: '/workshop/scheduling/:scheduleId/edit',
    name: 'workshop-scheduling-edit',
    component: () => import('@/views/workshop/scheduling-form/index.vue'),
    meta: {
      requiresAuth: true,
      layout: 'erp',
      activeMenu: 'workshop-scheduling',
      headerTitle: '生产车间 / 编辑排产',
      breadcrumbs: [{ label: '生产车间' }, { label: '计划排产' }, { label: '编辑排产' }]
    }
  },
  {
    path: '/workshop/scheduling/:scheduleId',
    name: 'workshop-scheduling-detail',
    component: () => import('@/views/workshop/scheduling-detail/index.vue'),
    meta: {
      requiresAuth: true,
      layout: 'erp',
      activeMenu: 'workshop-scheduling',
      headerTitle: '生产车间 / 排产详情',
      breadcrumbs: [{ label: '生产车间' }, { label: '计划排产' }, { label: '排产详情' }]
    }
  },
  {
    path: '/workshop/plans/metalworking',
    name: 'workshop-metalworking-plan',
    component: () => import('@/views/workshop/plan-list/index.vue'),
    meta: {
      requiresAuth: true,
      queryState: true,
      layout: 'erp',
      activeMenu: 'workshop-internal-plan',
      headerTitle: '生产车间 / 作业计划',
      breadcrumbs: [{ label: '生产车间' }, { label: '作业计划' }]
    }
  },
  {
    path: '/workshop/plans/cutting',
    name: 'workshop-cutting-plan',
    component: () => import('@/views/workshop/plan-list/index.vue'),
    meta: {
      requiresAuth: true,
      queryState: true,
      layout: 'erp',
      activeMenu: 'workshop-internal-plan',
      headerTitle: '生产车间 / 作业计划',
      breadcrumbs: [{ label: '生产车间' }, { label: '作业计划' }]
    }
  },
  {
    path: '/workshop/plans/sewing',
    name: 'workshop-sewing-plan',
    component: () => import('@/views/workshop/plan-list/index.vue'),
    meta: {
      requiresAuth: true,
      queryState: true,
      layout: 'erp',
      activeMenu: 'workshop-internal-plan',
      headerTitle: '生产车间 / 作业计划',
      breadcrumbs: [{ label: '生产车间' }, { label: '作业计划' }]
    }
  },
  {
    path: '/workshop/plans/assembly',
    name: 'workshop-assembly-plan',
    component: () => import('@/views/workshop/plan-list/index.vue'),
    meta: {
      requiresAuth: true,
      queryState: true,
      layout: 'erp',
      activeMenu: 'workshop-internal-plan',
      headerTitle: '生产车间 / 作业计划',
      breadcrumbs: [{ label: '生产车间' }, { label: '作业计划' }]
    }
  },
  {
    path: '/inventory/finished-goods/receive',
    name: 'assembly-finished-receipt',
    redirect: to => ({ name: 'workshop-assembly-plan', query: { receipt_plan_id: to.query.schedule_product_id } })
  },
  {
    path: '/workshop/material-tracking',
    name: 'workshop-material-tracking',
    component: () => import('@/views/workshop/material-tracking/index.vue'),
    meta: {
      requiresAuth: true,
      queryState: true,
      layout: 'erp',
      activeMenu: 'workshop-material-tracking',
      headerTitle: '车间 / 材料跟踪',
      breadcrumbs: [{ label: '车间' }, { label: '材料跟踪' }]
    }
  },
  {
    path: '/workshop/configuration',
    name: 'workshop-configuration',
    component: () => import('@/views/workshop/configuration/index.vue'),
    meta: {
      requiresAuth: true,
      layout: 'erp',
      activeMenu: 'workshop-configuration',
      queryState: true,
      headerTitle: '生产车间 / 生产配置',
      breadcrumbs: [{ label: '生产车间' }, { label: '生产配置' }]
    }
  },
  {
    path: '/workshop/daily-report',
    name: 'workshop-daily-report',
    component: () => import('@/views/workshop/daily-report/index.vue'),
    meta: {
      requiresAuth: true,
      queryState: true,
      layout: 'erp',
      activeMenu: 'workshop-daily-report',
      headerTitle: '车间 / 车间日报',
      breadcrumbs: [{ label: '车间' }, { label: '车间日报' }]
    }
  },
  {
    path: '/workshop/outsourcing-movements',
    name: 'workshop-outsourcing-movements',
    component: () => import('@/views/workshop/outsourcing-movements/index.vue'),
    meta: {
      requiresAuth: true,
      queryState: true,
      layout: 'erp',
      activeMenu: 'workshop-outsourcing-movements',
      headerTitle: '车间 / 外协收发',
      breadcrumbs: [{ label: '车间' }, { label: '外协收发' }]
    }
  },
  {
    path: '/workshop/powder-coating',
    name: 'workshop-powder-coating',
    component: () => import('@/views/workshop/powder-coating/index.vue'),
    meta: {
      requiresAuth: true,
      queryState: true,
      layout: 'erp',
      activeMenu: 'workshop-powder-coating',
      headerTitle: '车间 / 喷塑收发',
      breadcrumbs: [{ label: '车间' }, { label: '喷塑收发' }]
    }
  },
  {
    path: '/workshop/sewing-tracking',
    name: 'workshop-sewing-tracking',
    component: () => import('@/views/workshop/sewing-tracking/index.vue'),
    meta: {
      requiresAuth: true,
      queryState: true,
      layout: 'erp',
      activeMenu: 'workshop-sewing-tracking',
      headerTitle: '车间 / 布面跟踪单',
      breadcrumbs: [{ label: '车间' }, { label: '布面跟踪单' }]
    }
  },
  {
    path: '/workshop/wage-schemes',
    name: 'wage-schemes',
    component: () => import('@/views/workshop/wage-list/index.vue'),
    meta: {
      requiresAuth: true,
      queryState: true,
      layout: 'erp',
      activeMenu: 'wage-schemes',
      headerTitle: '生产车间 / 工价方案',
      breadcrumbs: [{ label: '生产车间' }, { label: '工价方案' }]
    }
  },
  {
    path: '/workshop/wage-schemes/new',
    name: 'wage-scheme-new',
    component: () => import('@/views/workshop/wage-form/index.vue'),
    meta: {
      requiresAuth: true,
      layout: 'erp',
      activeMenu: 'wage-schemes',
      headerTitle: '生产车间 / 工价方案 / 新增工价方案',
      breadcrumbs: [
        { label: '生产车间' },
        { label: '工价方案', to: '/workshop/wage-schemes' },
        { label: '新增工价方案' }
      ]
    }
  },
  {
    path: '/workshop/wage-schemes/:schemeId/change',
    name: 'wage-scheme-change',
    component: () => import('@/views/workshop/wage-form/index.vue'),
    meta: {
      requiresAuth: true,
      layout: 'erp',
      activeMenu: 'wage-schemes',
      headerTitle: '生产车间 / 工价方案 / 变更工价方案',
      breadcrumbs: [
        { label: '生产车间' },
        { label: '工价方案', to: '/workshop/wage-schemes' },
        { label: '变更工价方案' }
      ]
    }
  },
  {
    path: '/workshop/wage-schemes/:schemeId',
    name: 'wage-scheme-detail',
    component: () => import('@/views/workshop/wage-detail/index.vue'),
    meta: {
      requiresAuth: true,
      layout: 'erp',
      activeMenu: 'wage-schemes',
      headerTitle: '生产车间 / 工价方案 / 详情',
      breadcrumbs: [{ label: '生产车间' }, { label: '工价方案', to: '/workshop/wage-schemes' }, { label: '详情' }]
    }
  },
  {
    // 企业微信的审批通知直接打开这一页，手机上也能用，所以不带菜单
    path: '/workshop/wage-approval/:schemeId',
    name: 'wage-approval',
    component: () => import('@/views/workshop/wage-approval/index.vue'),
    meta: { requiresAuth: true }
  },
  {
    path: '/workshop/work-reports',
    name: 'work-report-days',
    component: () => import('@/views/workshop/report-list/index.vue'),
    meta: {
      requiresAuth: true,
      queryState: true,
      layout: 'erp',
      activeMenu: 'work-report-days',
      headerTitle: '生产车间 / 报工记录',
      breadcrumbs: [{ label: '生产车间' }, { label: '报工记录' }]
    }
  },
  {
    path: '/workshop/work-reports/new',
    name: 'work-report-new',
    component: () => import('@/views/workshop/report-form/index.vue'),
    meta: {
      requiresAuth: true,
      layout: 'erp',
      activeMenu: 'work-report-days',
      headerTitle: '生产车间 / 报工记录 / 新增',
      breadcrumbs: [{ label: '生产车间' }, { label: '报工记录', to: '/workshop/work-reports' }, { label: '新增' }]
    }
  },
  {
    path: '/workshop/work-reports/:reportId/edit',
    name: 'work-report-edit',
    component: () => import('@/views/workshop/report-form/index.vue'),
    meta: {
      requiresAuth: true,
      layout: 'erp',
      activeMenu: 'work-report-days',
      headerTitle: '生产车间 / 报工记录 / 编辑',
      breadcrumbs: [{ label: '生产车间' }, { label: '报工记录', to: '/workshop/work-reports' }, { label: '编辑' }]
    }
  },
  {
    path: '/workshop/work-reports/days/:productionDate',
    name: 'work-report-day-detail',
    component: () => import('@/views/workshop/report-day/index.vue'),
    meta: {
      requiresAuth: true,
      layout: 'erp',
      activeMenu: 'work-report-days',
      headerTitle: '生产车间 / 报工记录 / 日期明细',
      breadcrumbs: [{ label: '生产车间' }, { label: '报工记录', to: '/workshop/work-reports' }, { label: '日期明细' }]
    }
  },
  {
    path: '/workshop/material-issues',
    name: 'material-issues',
    component: () => import('@/views/workshop/issue-list/index.vue'),
    meta: {
      requiresAuth: true,
      queryState: true,
      layout: 'erp',
      activeMenu: 'material-issues',
      headerTitle: '仓库管理 / 车间领料',
      breadcrumbs: [{ label: '仓库管理' }, { label: '车间领料' }]
    }
  },
  {
    path: '/workshop/material-issues/new',
    name: 'material-issue-new',
    component: () => import('@/views/workshop/issue-form/index.vue'),
    meta: {
      requiresAuth: true,
      layout: 'erp',
      activeMenu: 'material-issues',
      headerTitle: '仓库管理 / 车间领料 / 新增',
      breadcrumbs: [{ label: '仓库管理' }, { label: '车间领料', to: '/workshop/material-issues' }, { label: '新增' }]
    }
  },
  {
    path: '/workshop/material-issues/direct',
    name: 'material-issue-direct-new',
    component: () => import('@/views/workshop/issue-form/index.vue'),
    meta: {
      requiresAuth: true,
      layout: 'erp',
      activeMenu: 'material-issues',
      headerTitle: '仓库管理 / 车间领料 / 直接领料',
      breadcrumbs: [
        { label: '仓库管理' },
        { label: '车间领料', to: '/workshop/material-issues' },
        { label: '直接领料' }
      ]
    }
  },
  {
    path: '/workshop/material-issues/:issueId/edit',
    name: 'material-issue-edit',
    component: () => import('@/views/workshop/issue-form/index.vue'),
    meta: {
      requiresAuth: true,
      layout: 'erp',
      activeMenu: 'material-issues',
      headerTitle: '仓库管理 / 车间领料 / 修改',
      breadcrumbs: [{ label: '仓库管理' }, { label: '车间领料', to: '/workshop/material-issues' }, { label: '修改' }]
    }
  },
  {
    path: '/workshop/material-issues/:issueId',
    name: 'material-issue-detail',
    component: () => import('@/views/workshop/issue-detail/index.vue'),
    meta: {
      requiresAuth: true,
      layout: 'erp',
      activeMenu: 'material-issues',
      headerTitle: '仓库管理 / 车间领料 / 领料单详情',
      breadcrumbs: [
        { label: '仓库管理' },
        { label: '车间领料', to: '/workshop/material-issues' },
        { label: '领料单详情' }
      ]
    }
  },
  {
    path: '/workshop/receipts/semi-finished',
    name: 'workshop-semi-receipt-records',
    component: () => import('@/views/workshop/semi-receipts/index.vue'),
    meta: {
      requiresAuth: true,
      queryState: true,
      layout: 'erp',
      activeMenu: 'workshop-semi-receipt-records',
      headerTitle: '车间 / 半成品入库记录',
      breadcrumbs: [{ label: '车间' }, { label: '半成品入库记录' }]
    }
  },
  {
    path: '/workshop/receipts/finished',
    name: 'workshop-finished-receipt-records',
    component: () => import('@/views/workshop/finished-receipts/index.vue'),
    meta: {
      requiresAuth: true,
      queryState: true,
      layout: 'erp',
      activeMenu: 'workshop-finished-receipt-records',
      headerTitle: '车间 / 成品入库记录',
      breadcrumbs: [{ label: '车间' }, { label: '成品入库记录' }]
    }
  }
];

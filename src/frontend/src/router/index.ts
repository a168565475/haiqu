import { createRouter, createWebHistory } from 'vue-router'
import { isAxiosError } from 'axios'
import { ElMessage } from 'element-plus'
import { resolveSafeRedirect } from './loginRedirect'
import { startWeComLoginIfNeeded, wecomRouteRedirect } from './wecomGuard'
import { canOpenPage, hasWorkshopOnlyPlanAccess } from './pageAccess'

import { useAuthStore } from '@/stores/auth'
import { createClientUuid } from '@/utils/clientUuid'
import { directReceiptTitle, internalReceiptTitle } from '@/utils/internalReceipt'
import { usePurchaseBatchDraft } from '@/views/procurement/purchaseBatchDraft'
import { approveRouteIdentity, hasStaleRouteIdentity, isCleanIdentityLanding } from '@/composables/useRouteIdentityBoundary'
import LoginView from '@/views/LoginView.vue'

const WorkbenchLandingView = () => import('@/views/workbench/WorkbenchLandingView.vue')
const NotFoundView = () => import('@/views/NotFoundView.vue')
const PurchaseReturnListView = () => import('@/views/procurement/PurchaseReturnListView.vue')
const CustomerListView = () => import('@/views/customers/CustomerListView.vue')
const CustomerDetailView = () => import('@/views/customers/CustomerDetailView.vue')
const CustomerCreateView = () => import('@/views/customers/CustomerCreateView.vue')
const CustomerEditView = () => import('@/views/customers/CustomerEditView.vue')
const CustomerDuplicateCenterView = () => import('@/views/customers/CustomerDuplicateCenterView.vue')
const ContactListView = () => import('@/views/contacts/ContactListView.vue')
const InquiryListView = () => import('@/views/inquiries/InquiryListView.vue')
const InquiryEditorView = () => import('@/views/inquiries/InquiryEditorView.vue')
const InquiryDetailView = () => import('@/views/inquiries/InquiryDetailView.vue')
const SampleListView = () => import('@/views/samples/SampleListView.vue')
const SampleDetailView = () => import('@/views/samples/SampleDetailView.vue')
const SampleApplicationCreateView = () => import('@/views/samples/SampleApplicationCreateView.vue')
const SampleDirectorReviewView = () => import('@/views/samples/SampleDirectorReviewView.vue')
const SampleMaterialDetailView = () => import('@/views/samples/SampleMaterialDetailView.vue')
const SampleWarehouseReviewView = () => import('@/views/samples/SampleWarehouseReviewView.vue')
const SampleMaterialIssueView = () => import('@/views/samples/SampleMaterialIssueView.vue')
const SampleFeeView = () => import('@/views/samples/SampleFeeView.vue')
const SampleFulfillmentView = () => import('@/views/samples/SampleFulfillmentView.vue')
const SampleInventoryView = () => import('@/views/samples/SampleInventoryView.vue')
const SampleInventoryReceiptDetailView = () => import('@/views/samples/SampleInventoryReceiptDetailView.vue')
const SampleOutboundView = () => import('@/views/samples/SampleOutboundView.vue')
const SampleOutboundDetailView = () => import('@/views/samples/SampleOutboundDetailView.vue')
const SampleLoanView = () => import('@/views/samples/SampleLoanView.vue')
const SampleLoanDetailView = () => import('@/views/samples/SampleLoanDetailView.vue')
const BomListView = () => import('@/views/boms/BomListView.vue')
const BomCreateView = () => import('@/views/boms/BomCreateView.vue')
const BomEditorView = () => import('@/views/boms/BomEditorView.vue')
const BomPreviewView = () => import('@/views/boms/BomPreviewView.vue')
const ProductionTaskListView = () => import('@/views/production/ProductionTaskListView.vue')
const ProductionTaskCreateView = () => import('@/views/production/ProductionTaskCreateView.vue')
const ProductionTaskDetailView = () => import('@/views/production/ProductionTaskDetailView.vue')
const ProductionTaskEditView = () => import('@/views/production/ProductionTaskEditView.vue')
const QuotationListView = () => import('@/views/quotations/QuotationListView.vue')
const QuotationEditorView = () => import('@/views/quotations/QuotationEditorView.vue')
const QuotationPackagingView = () => import('@/views/quotations/QuotationPackagingView.vue')
const QuotationPreviewView = () => import('@/views/quotations/QuotationPreviewView.vue')
const QuotationVersionDiffView = () => import('@/views/quotations/QuotationVersionDiffView.vue')
const QuotationPriceHistoryView = () => import('@/views/quotations/QuotationPriceHistoryView.vue')
const SalesOrderListView = () => import('@/views/salesOrders/SalesOrderListView.vue')
const SalesOrderEditorView = () => import('@/views/salesOrders/SalesOrderEditorView.vue')
const SalesOrderDetailView = () => import('@/views/salesOrders/SalesOrderDetailView.vue')
const TaskCenterView = () => import('@/views/tasks/TaskCenterView.vue')
const TaskDetailView = () => import('@/views/tasks/TaskDetailView.vue')
const ComplaintListView = () => import('@/views/complaints/ComplaintListView.vue')
const LeadCompanyListView = () => import('@/views/outreach/LeadCompanyListView.vue')
const SuppressionListView = () => import('@/views/outreach/SuppressionListView.vue')
const OutboundMessageListView = () => import('@/views/outreach/OutboundMessageListView.vue')
const SendSettingsView = () => import('@/views/outreach/SendSettingsView.vue')
const AiSettingsView = () => import('@/views/outreach/AiSettingsView.vue')
const SearchView = () => import('@/views/outreach/SearchView.vue')
const AssistantView = () => import('@/views/outreach/AssistantView.vue')
const WorkbenchView = () => import('@/views/outreach/WorkbenchView.vue')
const SequenceListView = () => import('@/views/outreach/SequenceListView.vue')
const InboundListView = () => import('@/views/outreach/InboundListView.vue')
const SequenceReviewView = () => import('@/views/outreach/SequenceReviewView.vue')
const TemplateListView = () => import('@/views/outreach/TemplateListView.vue')
const TemplateEditorView = () => import('@/views/outreach/TemplateEditorView.vue')
const ComplaintDetailView = () => import('@/views/complaints/ComplaintDetailView.vue')
const ReferenceDataSettingsView = () => import('@/views/settings/ReferenceDataSettingsView.vue')
const AccessManagementView = () => import('@/views/settings/AccessManagementView.vue')
const MasterDataCenterView = () => import('@/views/settings/MasterDataCenterView.vue')
const NumberRulesView = () => import('@/views/settings/NumberRulesView.vue')
const InquiryHandlingSettingsView = () => import('@/views/settings/InquiryHandlingSettingsView.vue')
const EmailAccountSettingsView = () => import('@/views/settings/EmailAccountSettingsView.vue')
const ProductionDataView = () => import('@/views/settings/ProductionDataView.vue')
const ThemeSettingsView = () => import('@/views/settings/ThemeSettingsView.vue')
const ProductInformationView = () => import('@/views/products/ProductInformationView.vue')
const RawMaterialInformationView = () => import('@/views/products/RawMaterialInformationView.vue')
const RawMaterialManagementView = () => import('@/views/products/RawMaterialManagementView.vue')
const ProductManagementView = () => import('@/views/products/ProductManagementView.vue')
const SupplierListView = () => import('@/views/procurement/SupplierListView.vue')
const PurchaseOrderListView = () => import('@/views/procurement/PurchaseOrderListView.vue')
const PurchaseTrackingView = () => import('@/views/procurement/PurchaseTrackingView.vue')
const PurchaseOrderFormView = () => import('@/views/procurement/PurchaseOrderFormView.vue')
const PackagingPurchaseFormView = () => import('@/views/procurement/PackagingPurchaseFormView.vue')
const PurchaseOrderConfirmView = () => import('@/views/procurement/PurchaseOrderConfirmView.vue')
const PurchaseOrderDetailView = () => import('@/views/procurement/PurchaseOrderDetailView.vue')
const PurchaseGroupDetailView = () => import('@/views/procurement/PurchaseGroupDetailView.vue')
const SupplierPurchaseSheetListView = () => import('@/views/procurement/SupplierPurchaseSheetListView.vue')
const SupplierPurchaseSheetEditorView = () => import('@/views/procurement/SupplierPurchaseSheetEditorView.vue')
const PurchaseContractTemplateListView = () => import('@/views/procurement/PurchaseContractTemplateListView.vue')
const FinishedGoodsInventoryView = () => import('@/views/inventory/FinishedGoodsInventoryView.vue')
const FinishedGoodsOutboundFormView = () => import('@/views/inventory/FinishedGoodsOutboundFormView.vue')
const FinishedGoodsOutboundDetailView = () => import('@/views/inventory/FinishedGoodsOutboundDetailView.vue')
const MaterialInventoryView = () => import('@/views/inventory/MaterialInventoryView.vue')
const MaterialInventoryDetailView = () => import('@/views/inventory/MaterialInventoryDetailView.vue')
const MaterialPurchaseInboundView = () => import('@/views/inventory/MaterialPurchaseInboundView.vue')
const MaterialQualityConfirmationView = () => import('@/views/inventory/MaterialQualityConfirmationView.vue')
const MaterialInboundDetailView = () => import('@/views/inventory/MaterialInboundDetailView.vue')
const MaterialTransferRecordsView = () => import('@/views/inventory/MaterialTransferRecordsView.vue')
const PurchaseInboundListView = () => import('@/views/procurement/PurchaseInboundListView.vue')
const WorkshopConfigurationView = () => import('@/views/workshop/WorkshopConfigurationView.vue')
const ProductionSchedulingDetailView = () => import('@/views/workshop/ProductionSchedulingDetailView.vue')
const ProductionSchedulingFormView = () => import('@/views/workshop/ProductionSchedulingFormView.vue')
const ProductionSchedulingListView = () => import('@/views/workshop/ProductionSchedulingListView.vue')
const MaterialTrackingView = () => import('@/views/workshop/MaterialTrackingView.vue')
const WorkshopPlanListView = () => import('@/views/workshop/WorkshopPlanListView.vue')
const MaterialIssueListView = () => import('@/views/workshop/material-issues/MaterialIssueListView.vue')
const MaterialIssueFormView = () => import('@/views/workshop/material-issues/MaterialIssueFormView.vue')
const MaterialIssueDetailView = () => import('@/views/workshop/material-issues/MaterialIssueDetailView.vue')
const WageSchemeListView = () => import('@/views/workshop/wage-schemes/WageSchemeListView.vue')
const WageSchemeFormView = () => import('@/views/workshop/wage-schemes/WageSchemeFormView.vue')
const WageSchemeDetailView = () => import('@/views/workshop/wage-schemes/WageSchemeDetailView.vue')
const WorkReportFormView = () => import('@/views/workshop/work-reports/WorkReportFormView.vue')
const WorkReportDayListView = () => import('@/views/workshop/work-reports/WorkReportDayListView.vue')
const WorkshopDailyReportView = () => import('@/views/workshop/WorkshopDailyReportView.vue')
const WorkReportDayDetailView = () => import('@/views/workshop/work-reports/WorkReportDayDetailView.vue')
const FactoryDetailView = () => import('@/views/outsourcing/FactoryDetailView.vue')
const FactoryListView = () => import('@/views/outsourcing/FactoryListView.vue')
const OutsourcingOrderDetailView = () => import('@/views/outsourcing/OutsourcingOrderDetailView.vue')
const OutsourcingOrderListView = () => import('@/views/outsourcing/OutsourcingOrderListView.vue')
const OutsourcingReworkDetailView = () => import('@/views/outsourcing/OutsourcingReworkDetailView.vue')

export const router = createRouter({
  history: createWebHistory(),
  routes: [
    {
      path: '/auth/account-switch-transition',
      name: 'account-switch-transition',
      component: () => import('@/views/auth/AccountSwitchTransitionView.vue'),
    },
    {
      path: '/auth/waiting-role',
      name: 'waiting-role',
      component: () => import('@/views/auth/WaitingRoleView.vue'),
      meta: { requiresAuth: true },
    },
    {
      path: '/auth/wecom-error',
      name: 'wecom-error',
      component: () => import('@/views/auth/WeComErrorView.vue'),
    },
    {
      path: '/settings/wecom',
      name: 'wecom-settings',
      component: () => import('@/views/settings/WeComSettingsView.vue'),
      meta: { requiresAuth: true, layout: 'erp', activeMenu: 'settings', headerTitle: '系统配置 / 企业微信管理', breadcrumbs: [{ label: '系统配置', to: '/settings' }, { label: '企业微信管理' }], pageWidth: 'fluid' },
    },
    {
      path: '/settings/notifications',
      name: 'notification-rules',
      component: () => import('@/views/settings/NotificationRulesView.vue'),
      meta: { requiresAuth: true, layout: 'erp', activeMenu: 'settings', headerTitle: '系统配置 / 通知规则', breadcrumbs: [{ label: '系统配置', to: '/settings' }, { label: '通知规则' }], pageWidth: 'fluid' },
    },
    {
      path: '/employees',
      name: 'employee-list',
      component: () => import('@/views/employees/EmployeeListView.vue'),
      meta: { requiresAuth: true, layout: 'erp', activeMenu: 'employee-list', headerTitle: '行政 / 员工管理', breadcrumbs: [{ label: '行政' }, { label: '员工管理' }], pageWidth: 'fluid' },
    },
    {
      path: '/attendance/workbench',
      name: 'attendance-workbench',
      component: () => import('@/views/attendance/AttendanceWorkbenchView.vue'),
      meta: { requiresAuth: true, layout: 'erp', activeMenu: 'attendance-workbench', headerTitle: '行政 / 考勤月表', breadcrumbs: [{ label: '行政' }, { label: '考勤月表' }], pageWidth: 'fluid' },
    },
    {
      path: '/payroll/profiles',
      name: 'payroll-profiles',
      component: () => import('@/views/employees/FactoryPayrollProfilePanel.vue'),
      meta: { requiresAuth: true, layout: 'erp', activeMenu: 'payroll-profiles', headerTitle: '行政 / 薪资档案', breadcrumbs: [{ label: '行政' }, { label: '薪资档案' }], pageWidth: 'fluid' },
    },
    {
      path: '/payroll',
      name: 'factory-payroll',
      component: () => import('@/views/attendance/FactoryPayrollView.vue'),
      meta: { requiresAuth: true, layout: 'erp', activeMenu: 'factory-payroll', headerTitle: '行政 / 工资管理', breadcrumbs: [{ label: '行政' }, { label: '工资管理' }], pageWidth: 'fluid' },
    },
    {
      path: '/work-journals',
      name: 'work-journals',
      component: () => import('@/views/journals/WorkJournalView.vue'),
      meta: { requiresAuth: true, layout: 'erp', activeMenu: 'work-journals', headerTitle: '行政 / 工作日志', breadcrumbs: [{ label: '行政' }, { label: '工作日志' }], pageWidth: 'fluid' },
    },
    {
      path: '/boards/production-line',
      name: 'production-line-board',
      component: () => import('@/views/boards/ProductionLineBoardView.vue'),
      meta: { requiresAuth: true },
    },
    {
      path: '/boards/warehouse',
      name: 'warehouse-board',
      component: () => import('@/views/boards/WarehouseBoardView.vue'),
      meta: { requiresAuth: true },
    },
    {
      path: '/boards/production-progress',
      name: 'production-progress-board',
      component: () => import('@/views/boards/ProductionProgressBoardView.vue'),
      meta: { requiresAuth: true },
    },
    {
      path: '/boards/production',
      name: 'production-board',
      component: () => import('@/views/boards/ProductionBoardView.vue'),
      meta: { requiresAuth: true },
    },
    {
      path: '/inventory/finished-goods/receive', name: 'assembly-finished-receipt',
      redirect: to => ({ name: 'workshop-assembly-plan', query: { receipt_plan_id: to.query.schedule_product_id } }),
    },
    {
      path: '/workshop/receipts/semi-finished', name: 'workshop-semi-receipt-records',
      component: () => import('@/views/inventory/SemiReceiptRecordsView.vue'),
      props: { readOnly: true },
      meta: { requiresAuth: true, layout: 'erp', activeMenu: 'workshop-semi-receipt-records', headerTitle: '车间 / 半成品入库记录', breadcrumbs: [{ label: '车间' }, { label: '半成品入库记录' }], pageWidth: 'fluid', flushPage: true },
    },
    {
      path: '/workshop/receipts/finished', name: 'workshop-finished-receipt-records',
      component: () => import('@/views/inventory/FinishedReceiptRecordsPanel.vue'),
      props: { readOnly: true },
      meta: { requiresAuth: true, layout: 'erp', activeMenu: 'workshop-finished-receipt-records', headerTitle: '车间 / 成品入库记录', breadcrumbs: [{ label: '车间' }, { label: '成品入库记录' }], pageWidth: 'fluid', flushPage: true },
    },
    {
      path: '/inventory/semi-finished/receive', name: 'internal-semi-receipt',
      component: () => import('@/views/inventory/InternalSemiReceiptEntryView.vue'),
      meta: { requiresAuth: true, layout: 'erp', activeMenu: 'material-inventory', headerTitle: '生产车间 / 作业计划 / 半成品入库', breadcrumbs: [{label:'生产车间'},{label:'作业计划',to:'/workshop/plans/metalworking'},{label:'半成品入库'}], pageWidth: 'fluid', flushPage: true },
    },
    {
      path: '/inventory/semi-finished/direct', name: 'direct-semi-receipt',
      component: () => import('@/views/inventory/InternalSemiReceiptEntryView.vue'),
      meta: { requiresAuth: true, layout: 'erp', activeMenu: 'semi-receipt-records', pageWidth: 'fluid', flushPage: true },
    },
    {
      path: '/inventory/semi-finished/outbounds', name: 'semi-outbound-records',
      component: () => import('@/views/inventory/SemiReceiptRecordsView.vue'),
      meta: { requiresAuth: true, layout: 'erp', activeMenu: 'material-inventory', headerTitle: '仓库管理 / 半成品出库记录', breadcrumbs: [{label:'仓库管理'},{label:'半成品出库记录'}], pageWidth: 'fluid', flushPage: true },
    },
    {
      path: '/inventory/semi-finished/receipts', name: 'semi-receipt-records',
      component: () => import('@/views/inventory/SemiReceiptRecordsView.vue'),
      meta: { requiresAuth: true, layout: 'erp', activeMenu: 'semi-receipt-records', headerTitle: '仓库管理 / 车间入库', breadcrumbs: [{label:'仓库管理'},{label:'车间入库'}], pageWidth: 'fluid', flushPage: true },
    },
    {
      path: '/inventory/semi-finished/tube-return', name: 'inventory-tube-return',
      redirect: to => {
        const { order_id: orderId, ...query } = to.query
        return typeof orderId === 'string' && orderId.trim()
          ? { name: 'warehouse-outsourcing-tube-return', params: { id: orderId }, query }
          : { name: 'warehouse-outsourcing' }
      },
    },
    {
      path: '/login',
      name: 'login',
      component: LoginView,
    },
    {
      path: '/',
      name: 'home',
      component: WorkbenchLandingView,
      meta: {
        requiresAuth: true,
        layout: 'erp',
        activeMenu: 'workbench',
        headerTitle: '工作台',
        pageWidth: 'fluid',
        flushPage: true,
      },
    },
    {
      path: '/workbench/manager',
      name: 'manager-workbench',
      redirect: { name: 'home' },
    },
    {
      path: '/workbench/sales',
      name: 'sales-workbench',
      redirect: { name: 'home' },
    },
    {
      path: '/workbench/production',
      name: 'production-workbench',
      component: () => import('@/views/workbench/production/ProductionDashboardView.vue'),
      props: { role: 'owner' },
      meta: {
        requiresAuth: true, layout: 'erp', activeMenu: 'production-workbench',
        headerTitle: '生产负责人工作台', pageWidth: 'fluid', flushPage: true,
      },
    },
    {
      path: '/workbench/production-overview',
      name: 'production-overview',
      component: () => import('@/views/workbench/production/ProductionDashboardView.vue'),
      props: { role: 'executive' },
      meta: {
        requiresAuth: true, layout: 'erp', activeMenu: 'production-overview',
        headerTitle: '生产总览', pageWidth: 'fluid', flushPage: true,
      },
    },
    {
      path: '/workbench/workshop',
      name: 'workshop-workbench',
      component: () => import('@/views/workbench/WorkshopWorkbenchEntry.vue'),
      props: { role: 'workshop' },
      meta: {
        requiresAuth: true, layout: 'erp', activeMenu: 'workshop-workbench',
        headerTitle: '车间主管工作台', pageWidth: 'fluid', flushPage: true,
      },
    },
    {
      path: '/workbench/purchase',
      name: 'purchase-workbench',
      component: () => import('@/views/workbench/PurchaseWorkbenchView.vue'),
      meta: {
        requiresAuth: true, layout: 'erp', activeMenu: 'purchase-workbench',
        headerTitle: '采购工作台', pageWidth: 'fluid', flushPage: true,
      },
    },
    {
      path: '/workbench/sewing-outsourcing',
      name: 'sewing-outsourcing-workbench',
      component: () => import('@/views/workbench/SewingOutsourcingWorkbench.vue'),
      meta: {
        requiresAuth: true, layout: 'erp', activeMenu: 'sewing-outsourcing-workbench',
        headerTitle: '车缝外协工作台', pageWidth: 'fluid', flushPage: true,
      },
    },
    {
      path: '/workbench/merchandiser',
      name: 'merchandiser-workbench',
      component: () => import('@/views/workbench/MerchandiserWorkbench.vue'),
      meta: {
        requiresAuth: true, layout: 'erp', activeMenu: 'merchandiser-workbench',
        headerTitle: '跟单工作台', pageWidth: 'fluid', flushPage: true,
      },
    },
    {
      path: '/workbench/warehouse',
      name: 'warehouse-workbench',
      component: () => import('@/views/workbench/WarehouseWorkbench.vue'),
      meta: {
        requiresAuth: true, layout: 'erp', activeMenu: 'warehouse-workbench',
        headerTitle: '仓库工作台', pageWidth: 'fluid', flushPage: true,
      },
    },
    {
      path: '/wecom/workbench/:metric([A-Za-z_]+)?',
      name: 'role-workbench-webview',
      component: () => import('@/views/workbench/RoleWorkbenchWebview.vue'),
      props: true,
      meta: { requiresAuth: true },
    },
    {
      path: '/wecom/workbench/warehouse/:queue(purchase|issue|inbound|dispatch|returns)?',
      name: 'warehouse-webview',
      component: () => import('@/views/workbench/WarehouseWebview.vue'),
      props: true,
      meta: { requiresAuth: true },
    },
    {
      path: '/customers',
      name: 'customers',
      component: CustomerListView,
      meta: {
        requiresAuth: true,
        layout: 'erp',
        activeMenu: 'customers',
        headerTitle: '客户管理',
        breadcrumbs: [{ label: '客户管理' }, { label: '客户列表' }],
        pageWidth: 'fluid',
      },
    },
    {
      path: '/customers/new',
      name: 'customer-create',
      component: CustomerCreateView,
      meta: {
        requiresAuth: true,
        layout: 'erp',
        activeMenu: 'customers',
        headerTitle: '客户管理',
        breadcrumbs: [{ label: '客户管理', to: '/customers' }, { label: '新建客户' }],
        pageWidth: 'fluid',
        flushPage: true,
      },
    },
    {
      path: '/customers/duplicates',
      name: 'customer-duplicates',
      component: CustomerDuplicateCenterView,
      meta: {
        requiresAuth: true,
        layout: 'erp',
        activeMenu: 'customers',
        headerTitle: '重复客户中心',
        breadcrumbs: [{ label: '客户管理', to: '/customers' }, { label: '重复客户中心' }],
        pageWidth: 'fluid',
      },
    },
    {
      path: '/customers/:customerId/inquiries',
      name: 'customer-inquiries',
      component: CustomerDetailView,
      meta: {
        requiresAuth: true, layout: 'erp', activeMenu: 'customers', headerTitle: '客户管理',
        breadcrumbs: [{ label: '客户管理', to: '/customers' }, { label: '客户详情' }, { label: '询盘' }], pageWidth: 'fluid', flushPage: true,
      },
    },
    {
      path: '/customers/:customerId/quotations',
      name: 'customer-quotations',
      component: CustomerDetailView,
      meta: {
        requiresAuth: true, layout: 'erp', activeMenu: 'customers', headerTitle: '客户管理',
        breadcrumbs: [{ label: '客户管理', to: '/customers' }, { label: '客户详情' }, { label: '报价' }], pageWidth: 'fluid', flushPage: true,
      },
    },
    {
      path: '/customers/:customerId/samples',
      name: 'customer-samples',
      component: CustomerDetailView,
      meta: {
        requiresAuth: true, layout: 'erp', activeMenu: 'customers', headerTitle: '客户管理',
        breadcrumbs: [{ label: '客户管理', to: '/customers' }, { label: '客户详情' }, { label: '样品' }], pageWidth: 'fluid', flushPage: true,
      },
    },
    {
      path: '/customers/:customerId/orders',
      name: 'customer-orders',
      component: CustomerDetailView,
      meta: {
        requiresAuth: true, layout: 'erp', activeMenu: 'customers', headerTitle: '客户管理',
        breadcrumbs: [{ label: '客户管理', to: '/customers' }, { label: '客户详情' }, { label: '订单' }], pageWidth: 'fluid', flushPage: true,
      },
    },
    {
      path: '/customers/:customerId',
      name: 'customer-detail',
      component: CustomerDetailView,
      meta: {
        requiresAuth: true, layout: 'erp', activeMenu: 'customers', headerTitle: '客户管理',
        breadcrumbs: [{ label: '客户管理', to: '/customers' }, { label: '客户详情' }], pageWidth: 'fluid', flushPage: true,
      },
    },
    {
      path: '/customers/:customerId/edit',
      name: 'customer-edit',
      component: CustomerEditView,
      meta: {
        requiresAuth: true, layout: 'erp', activeMenu: 'customers', headerTitle: '客户管理',
        breadcrumbs: [{ label: '客户管理', to: '/customers' }, { label: '编辑客户' }], pageWidth: 'fluid', flushPage: true,
      },
    },
    {
      path: '/contacts',
      name: 'contacts',
      component: ContactListView,
      meta: {
        requiresAuth: true,
        layout: 'erp',
        activeMenu: 'customers',
        headerTitle: '客户管理',
        breadcrumbs: [{ label: '客户管理', to: '/customers' }, { label: '联系人' }],
        pageWidth: 'fluid',
      },
    },
    {
      path: '/customers/:customerId/contacts',
      name: 'customer-contacts',
      redirect: to => ({ name: 'customer-detail', params: { customerId: to.params.customerId }, query: to.query, hash: '#customer-contacts' }),
      meta: {
        requiresAuth: true,
        layout: 'erp',
        activeMenu: 'customers',
        headerTitle: '客户管理',
        breadcrumbs: [{ label: '客户管理', to: '/customers' }, { label: '客户详情' }, { label: '联系人' }],
        pageWidth: 'fluid',
        flushPage: true,
      },
    },
    {
      path: '/customers/:customerId/timeline',
      name: 'customer-timeline',
      component: CustomerDetailView,
      meta: {
        requiresAuth: true, layout: 'erp', activeMenu: 'customers', headerTitle: '客户时间线',
        breadcrumbs: [{ label: '客户管理', to: '/customers' }, { label: '客户详情' }, { label: '时间轴' }], pageWidth: 'fluid', flushPage: true,
      },
    },
    {
      path: '/customers/:customerId/tasks',
      name: 'customer-tasks',
      component: CustomerDetailView,
      meta: {
        requiresAuth: true, layout: 'erp', activeMenu: 'customers', headerTitle: '客户任务',
        breadcrumbs: [{ label: '客户管理', to: '/customers' }, { label: '客户详情' }, { label: '任务' }],
        pageWidth: 'fluid', flushPage: true,
      },
    },
    {
      path: '/customers/:customerId/complaints',
      name: 'customer-complaints',
      component: CustomerDetailView,
      meta: {
        requiresAuth: true, layout: 'erp', activeMenu: 'customers', headerTitle: '客户客诉',
        breadcrumbs: [{ label: '客户管理', to: '/customers' }, { label: '客户详情' }, { label: '客诉' }],
        pageWidth: 'fluid', flushPage: true,
      },
    },
    {
      path: '/customers/:customerId/transfer',
      name: 'customer-transfer',
      component: CustomerDetailView,
      meta: {
        requiresAuth: true, layout: 'erp', activeMenu: 'customers', headerTitle: '客户转移',
        breadcrumbs: [{ label: '客户管理', to: '/customers' }, { label: '客户转移' }], pageWidth: 'fluid',
      },
    },
    {
      path: '/outreach/workbench',
      name: 'outreach-workbench',
      component: WorkbenchView,
      meta: { requiresAuth: true, layout: 'erp', activeMenu: 'outreach-workbench', headerTitle: '今日工作台', pageWidth: 'fluid' },
    },
    {
      path: '/outreach/companies',
      name: 'outreach-companies',
      component: LeadCompanyListView,
      meta: { requiresAuth: true, layout: 'erp', activeMenu: 'outreach-companies', headerTitle: '客户列表', pageWidth: 'fluid' },
    },
    {
      path: '/outreach/outbound',
      name: 'outreach-outbound',
      component: OutboundMessageListView,
      meta: { requiresAuth: true, layout: 'erp', activeMenu: 'outreach-outbound', headerTitle: '发送记录', pageWidth: 'fluid' },
    },
    {
      path: '/outreach/suppressions',
      name: 'outreach-suppressions',
      component: SuppressionListView,
      meta: { requiresAuth: true, layout: 'erp', activeMenu: 'outreach-suppressions', headerTitle: '禁止发送名单', pageWidth: 'fluid' },
    },
    {
      path: '/outreach/sequences',
      name: 'outreach-sequences',
      component: SequenceListView,
      meta: { requiresAuth: true, layout: 'erp', activeMenu: 'outreach-sequences', headerTitle: '开发信审核', pageWidth: 'fluid' },
    },
    {
      path: '/outreach/sequences/:id',
      name: 'outreach-sequence-review',
      component: SequenceReviewView,
      meta: { requiresAuth: true, layout: 'erp', activeMenu: 'outreach-sequences', headerTitle: '审核开发信', pageWidth: 'fluid' },
    },
    {
      path: '/outreach/inbound',
      name: 'outreach-inbound',
      component: InboundListView,
      meta: { requiresAuth: true, layout: 'erp', activeMenu: 'outreach-inbound', headerTitle: '收到的邮件', pageWidth: 'fluid' },
    },
    {
      path: '/outreach/templates',
      name: 'outreach-templates',
      component: TemplateListView,
      meta: { requiresAuth: true, layout: 'erp', activeMenu: 'outreach-templates', headerTitle: '开发信模板', pageWidth: 'fluid' },
    },
    {
      path: '/outreach/templates/:id',
      name: 'outreach-template-editor',
      component: TemplateEditorView,
      meta: { requiresAuth: true, layout: 'erp', activeMenu: 'outreach-templates', headerTitle: '编辑开发信模板', pageWidth: 'fluid' },
    },
    {
      path: '/outreach/send-settings',
      name: 'outreach-send-settings',
      component: SendSettingsView,
      meta: { requiresAuth: true, layout: 'erp', activeMenu: 'outreach-send-settings', headerTitle: '发信设置', pageWidth: 'fluid' },
    },
    {
      path: '/outreach/search',
      name: 'outreach-search',
      component: SearchView,
      meta: { requiresAuth: true, layout: 'erp', activeMenu: 'outreach-search', headerTitle: '全球猎手', pageWidth: 'fluid' },
    },
    {
      path: '/outreach/assistant',
      name: 'outreach-assistant',
      component: AssistantView,
      meta: { requiresAuth: true, layout: 'erp', activeMenu: 'outreach-assistant', headerTitle: '业务助手', pageWidth: 'fluid' },
    },
    {
      path: '/outreach/ai-settings',
      name: 'outreach-ai-settings',
      component: AiSettingsView,
      meta: { requiresAuth: true, layout: 'erp', activeMenu: 'outreach-ai-settings', headerTitle: 'AI 模型设置', pageWidth: 'fluid' },
    },
    {
      path: '/complaints',
      name: 'complaints',
      component: ComplaintListView,
      meta: {
        requiresAuth: true,
        layout: 'erp',
        activeMenu: 'complaints',
        headerTitle: '客诉管理',
        pageWidth: 'fluid',
      },
    },
    {
      path: '/complaints/:complaintId',
      name: 'complaint-detail',
      component: ComplaintDetailView,
      meta: {
        requiresAuth: true,
        layout: 'erp',
        activeMenu: 'complaints',
        headerTitle: '客诉详情',
        pageWidth: 'fluid',
      },
    },
    {
      path: '/inquiries',
      name: 'inquiries',
      component: InquiryListView,
      meta: {
        requiresAuth: true,
        layout: 'erp',
        activeMenu: 'inquiries',
        headerTitle: '询盘管理',
        breadcrumbs: [{ label: '客户管理' }, { label: '询盘管理' }],
        pageWidth: 'fluid',
      },
    },
    {
      path: '/inquiries/new',
      name: 'inquiry-create',
      component: InquiryEditorView,
      meta: {
        requiresAuth: true,
        layout: 'erp',
        activeMenu: 'inquiries',
        headerTitle: '新建询盘',
        flushPage: true,
        breadcrumbs: [{ label: '询盘管理', to: '/inquiries' }, { label: '新建询盘' }],
        pageWidth: 'fluid',
      },
    },
    {
      path: '/inquiries/:inquiryId/edit',
      name: 'inquiry-edit',
      component: InquiryEditorView,
      meta: {
        requiresAuth: true,
        layout: 'erp',
        activeMenu: 'inquiries',
        headerTitle: '编辑询盘',
        flushPage: true,
        breadcrumbs: [{ label: '询盘管理', to: '/inquiries' }, { label: '编辑询盘' }],
        pageWidth: 'fluid',
      },
    },
    {
      path: '/inquiries/:inquiryId',
      name: 'inquiry-detail',
      component: InquiryDetailView,
      meta: {
        requiresAuth: true,
        layout: 'erp',
        activeMenu: 'inquiries',
        headerTitle: '询盘详情',
        flushPage: true,
        breadcrumbs: [{ label: '询盘管理', to: '/inquiries' }, { label: '询盘详情' }],
        pageWidth: 'fluid',
      },
    },
    {
      path: '/quotations/price-history',
      name: 'quotation-price-history',
      component: QuotationPriceHistoryView,
      meta: {
        requiresAuth: true,
        layout: 'erp',
        activeMenu: 'quotations',
        headerTitle: '历史价格趋势',
        breadcrumbs: [{ label: '客户管理' }, { label: '报价管理', to: '/quotations' }, { label: '历史价格' }],
        pageWidth: 'fluid',
      },
    },
    {
      path: '/quotations/:quotationId/versions',
      name: 'quotation-versions',
      component: QuotationVersionDiffView,
      meta: {
        requiresAuth: true,
        layout: 'erp',
        activeMenu: 'quotations',
        headerTitle: '报价版本树与差异',
        breadcrumbs: [{ label: '报价管理', to: '/quotations' }, { label: '版本记录与差异比较' }],
        pageWidth: 'fluid',
      },
    },
    {
      path: '/quotations/:quotationId/preview',
      name: 'quotation-preview',
      component: QuotationPreviewView,
      meta: {
        requiresAuth: true,
        layout: 'erp',
        activeMenu: 'quotations',
        headerTitle: '报价管理',
        breadcrumbs: [{ label: '客户管理' }, { label: '报价管理', to: '/quotations' }, { label: '报价预览' }],
        pageWidth: 'fluid',
      },
    },
    {
      path: '/quotations/:quotationId/packaging/:lineId',
      name: 'quotation-packaging',
      component: QuotationPackagingView,
      meta: {
        requiresAuth: true,
        layout: 'erp',
        activeMenu: 'quotations',
        headerTitle: '报价管理',
        breadcrumbs: [{ label: '客户管理' }, { label: '报价管理', to: '/quotations' }, { label: '包装配置' }],
        pageWidth: 'fluid',
      },
    },
    {
      path: '/boms',
      name: 'boms',
      component: BomListView,
      meta: {
        requiresAuth: true,
        layout: 'erp',
        activeMenu: 'boms',
        headerTitle: '生产管理 / BOM 管理',
        breadcrumbs: [{ label: '生产管理' }, { label: 'BOM 管理' }],
        pageWidth: 'fluid',
        flushPage: true,
      },
    },
    {
      path: '/sales-orders',
      name: 'sales-orders',
      component: SalesOrderListView,
      meta: {
        requiresAuth: true,
        layout: 'erp',
        activeMenu: 'sales-orders',
        headerTitle: '销售管理 / 销售订单',
        breadcrumbs: [{ label: '销售管理' }, { label: '销售订单' }],
        pageWidth: 'fluid',
        flushPage: true,
      },
    },
    {
      path: '/sales-orders/new',
      name: 'sales-order-create',
      component: SalesOrderEditorView,
      meta: {
        requiresAuth: true, layout: 'erp', activeMenu: 'sales-orders', headerTitle: '销售管理 / 销售订单',
        breadcrumbs: [{ label: '销售管理' }, { label: '销售订单', to: '/sales-orders' }, { label: '新建' }], pageWidth: 'fluid', flushPage: true,
      },
    },
    {
      path: '/sales-orders/:orderId/edit',
      name: 'sales-order-edit',
      component: SalesOrderEditorView,
      meta: {
        requiresAuth: true, layout: 'erp', activeMenu: 'sales-orders', headerTitle: '销售管理 / 销售订单',
        breadcrumbs: [{ label: '销售管理' }, { label: '销售订单', to: '/sales-orders' }, { label: '编辑草稿' }], pageWidth: 'fluid', flushPage: true,
      },
    },
    {
      path: '/sales-orders/:orderId',
      name: 'sales-order-detail',
      component: SalesOrderDetailView,
      meta: {
        requiresAuth: true, layout: 'erp', activeMenu: 'sales-orders', headerTitle: '销售管理 / 销售订单',
        breadcrumbs: [{ label: '销售管理' }, { label: '销售订单', to: '/sales-orders' }, { label: '订单协同' }], pageWidth: 'fluid', flushPage: true,
      },
    },
    {
      path: '/boms/new',
      name: 'bom-create',
      component: BomCreateView,
      meta: {
        requiresAuth: true,
        layout: 'erp',
        activeMenu: 'boms',
        headerTitle: '生产管理 / BOM管理 / 新建BOM',
        breadcrumbs: [{ label: '生产管理' }, { label: 'BOM管理', to: '/boms' }, { label: '新建BOM' }],
        pageWidth: 'fluid',
        flushPage: true,
      },
    },
    {
      path: '/boms/:bomId/preview',
      name: 'bom-preview',
      component: BomPreviewView,
      meta: {
        requiresAuth: true,
        layout: 'erp',
        activeMenu: 'boms',
        headerTitle: '生产管理 / BOM 管理',
        breadcrumbs: [{ label: '生产管理' }, { label: 'BOM 管理', to: '/boms' }, { label: 'BOM 预览' }],
        pageWidth: 'fluid',
      },
    },
    {
      path: '/boms/:bomId/edit',
      name: 'bom-edit',
      component: BomEditorView,
      meta: {
        requiresAuth: true,
        layout: 'erp',
        activeMenu: 'boms',
        headerTitle: '生产管理 / BOM 管理',
        breadcrumbs: [{ label: '生产管理' }, { label: 'BOM 管理', to: '/boms' }, { label: '编辑 BOM' }],
        pageWidth: 'fluid',
        flushPage: true,
      },
    },
    {
      path: '/production-tasks',
      name: 'production-tasks',
      component: ProductionTaskListView,
      meta: {
        requiresAuth: true,
        layout: 'erp',
        activeMenu: 'production-tasks',
        headerTitle: '生产管理 / 生产订单',
        breadcrumbs: [{ label: '生产管理' }, { label: '生产订单' }],
        pageWidth: 'fluid',
        flushPage: true,
      },
    },
    {
      path: '/production-tasks/new',
      name: 'production-task-create',
      component: ProductionTaskCreateView,
      meta: {
        requiresAuth: true,
        layout: 'erp',
        activeMenu: 'production-tasks',
        headerTitle: '生产管理 / 生产订单',
        breadcrumbs: [{ label: '生产管理' }, { label: '生产订单', to: '/production-tasks' }, { label: '新增生产任务单' }],
        pageWidth: 'fluid',
        flushPage: true,
      },
    },
    {
      path: '/production-tasks/new/manual',
      name: 'production-task-manual-create',
      component: ProductionTaskCreateView,
      meta: {
        requiresAuth: true,
        layout: 'erp',
        activeMenu: 'production-tasks',
        headerTitle: '生产管理 / 生产任务单',
        breadcrumbs: [{ label: '生产管理' }, { label: '生产任务单', to: '/production-tasks' }, { label: '手动创建生产任务单' }],
        pageWidth: 'fluid',
        flushPage: true,
      },
    },
    {
      path: '/production-tasks/:taskId/edit',
      name: 'production-task-edit',
      component: ProductionTaskEditView,
      meta: {
        requiresAuth: true,
        layout: 'erp',
        activeMenu: 'production-tasks',
        headerTitle: '生产管理 / 生产订单',
        breadcrumbs: [{ label: '生产管理' }, { label: '生产订单', to: '/production-tasks' }, { label: '编辑生产任务单' }],
        pageWidth: 'fluid',
        flushPage: true,
      },
    },
    {
      path: '/production-tasks/:taskId',
      name: 'production-task-detail',
      component: ProductionTaskDetailView,
      meta: {
        requiresAuth: true,
        layout: 'erp',
        activeMenu: 'production-tasks',
        headerTitle: '生产管理 / 生产订单',
        breadcrumbs: [{ label: '生产管理' }, { label: '生产订单', to: '/production-tasks' }, { label: '生产任务单详情' }],
        pageWidth: 'fluid',
        flushPage: true,
      },
    },
    {
      path: '/samples',
      name: 'samples',
      component: SampleListView,
      meta: {
        requiresAuth: true,
        layout: 'erp',
        activeMenu: 'samples',
        headerTitle: '样品管理 / 打样申请',
        breadcrumbs: [{ label: '样品管理' }, { label: '打样申请' }],
        flushPage: true,
        pageWidth: 'fluid',
      },
    },
    {
      path: '/samples/request/new',
      name: 'sample-request-new',
      redirect: to => ({ name: 'sample-new', query: to.query }),
    },
    {
      path: '/samples/new',
      name: 'sample-new',
      component: SampleApplicationCreateView,
      meta: {
        requiresAuth: true,
        layout: 'erp',
        activeMenu: 'samples',
        headerTitle: '样品跟进 / 创建打样申请',
        breadcrumbs: [{ label: '样品跟进', to: '/samples' }, { label: '创建打样申请' }],
        pageWidth: 'fluid',
        flushPage: true,
      },
    },
    {
      path: '/samples/inventory',
      name: 'sample-inventory',
      component: SampleInventoryView,
      meta: {
        requiresAuth: true,
        layout: 'erp',
        activeMenu: 'sample-library',
        headerTitle: '样品管理',
        pageWidth: 'fluid',
      },
    },
    {
      path: '/samples/inventory/receipts/:receiptId',
      name: 'sample-inventory-receipt-detail',
      component: SampleInventoryReceiptDetailView,
      meta: {
        requiresAuth: true,
        layout: 'erp',
        activeMenu: 'sample-library',
        headerTitle: '样品管理',
        pageWidth: 'fluid',
      },
    },
    {
      path: '/samples/outbound',
      name: 'sample-outbound',
      component: SampleOutboundView,
      meta: {
        requiresAuth: true,
        layout: 'erp',
        activeMenu: 'sample-library',
        headerTitle: '样品管理',
        pageWidth: 'fluid',
      },
    },
    {
      path: '/samples/outbound/documents/:outboundId',
      name: 'sample-outbound-detail',
      component: SampleOutboundDetailView,
      meta: {
        requiresAuth: true,
        layout: 'erp',
        activeMenu: 'sample-library',
        headerTitle: '样品管理',
        pageWidth: 'fluid',
      },
    },
    {
      path: '/samples/loans',
      name: 'sample-loans',
      component: SampleLoanView,
      meta: {
        requiresAuth: true,
        layout: 'erp',
        activeMenu: 'sample-library',
        headerTitle: '样品管理',
        pageWidth: 'fluid',
      },
    },
    {
      path: '/samples/loans/documents/:loanId',
      name: 'sample-loan-detail',
      component: SampleLoanDetailView,
      meta: {
        requiresAuth: true,
        layout: 'erp',
        activeMenu: 'sample-library',
        headerTitle: '样品管理',
        pageWidth: 'fluid',
      },
    },
    {
      path: '/samples/:sampleId/warehouse-review',
      name: 'sample-warehouse-review',
      component: SampleWarehouseReviewView,
      meta: {
        requiresAuth: true, layout: 'erp', activeMenu: 'samples',
        headerTitle: '样品跟进 / 仓库核对材料',
        breadcrumbs: [{ label: '样品跟进', to: '/samples' }, { label: '仓库核对材料' }],
        pageWidth: 'fluid', flushPage: true,
      },
    },
    {
      path: '/samples/:sampleId/material-issue',
      name: 'sample-material-issue',
      component: SampleMaterialIssueView,
      meta: {
        requiresAuth: true, layout: 'erp', activeMenu: 'samples',
        headerTitle: '样品跟进 / 发起样品领料',
        breadcrumbs: [{ label: '样品跟进', to: '/samples' }, { label: '发起样品领料' }],
        pageWidth: 'fluid', flushPage: true,
      },
    },
    {
      path: '/samples/:sampleId/material-issue/confirm',
      name: 'sample-material-issue-confirm',
      component: SampleMaterialIssueView,
      meta: {
        requiresAuth: true, layout: 'erp', activeMenu: 'samples',
        headerTitle: '样品跟进 / 确认样品领料',
        breadcrumbs: [{ label: '样品跟进', to: '/samples' }, { label: '确认样品领料' }],
        pageWidth: 'fluid', flushPage: true,
      },
    },
    {
      path: '/samples/:sampleId/materials/detail',
      name: 'sample-material-detail',
      component: SampleMaterialDetailView,
      meta: {
        requiresAuth: true, layout: 'erp', activeMenu: 'samples',
        headerTitle: '样品跟进 / 用料需求详情',
        breadcrumbs: [{ label: '样品跟进', to: '/samples' }, { label: '用料需求详情' }],
        pageWidth: 'fluid', flushPage: true,
      },
    },
    {
      path: '/samples/:sampleId/materials',
      name: 'sample-materials',
      redirect: to => ({ name: 'sample-edit', params: to.params, query: { ...to.query, tab: 'materials' } }),
      meta: {
        requiresAuth: true, layout: 'erp', activeMenu: 'samples',
        headerTitle: '样品跟进 / 填写材料需求',
        breadcrumbs: [{ label: '样品跟进', to: '/samples' }, { label: '填写材料需求' }],
        pageWidth: 'fluid', flushPage: true,
      },
    },
    {
      path: '/samples/:sampleId/director-review',
      name: 'sample-director-review',
      component: SampleDirectorReviewView,
      meta: {
        requiresAuth: true, layout: 'erp', activeMenu: 'samples',
        headerTitle: '样品跟进 / 厂长确认打样申请',
        breadcrumbs: [{ label: '样品跟进', to: '/samples' }, { label: '厂长确认打样申请' }],
        pageWidth: 'fluid', flushPage: true,
      },
    },
    {
      path: '/samples/:sampleId/edit',
      name: 'sample-edit',
      component: () => import('@/views/samples/SampleEditorView.vue'),
      meta: {
        requiresAuth: true, layout: 'erp', activeMenu: 'samples', headerTitle: '样品跟进 / 编辑打样需求',
        breadcrumbs: [{ label: '样品跟进', to: '/samples' }, { label: '编辑打样需求' }],
        pageWidth: 'fluid', flushPage: true,
      },
    },
    {
      path: '/samples/:sampleId',
      name: 'sample-detail',
      component: SampleDetailView,
      meta: {
        requiresAuth: true,
        layout: 'erp',
        activeMenu: 'samples',
        headerTitle: '样品流程',
        breadcrumbs: [{ label: '样品跟进', to: '/samples' }, { label: '打样申请详情' }],
        pageWidth: 'fluid',
        flushPage: true,
      },
    },
    {
      path: '/samples/:sampleId/fees',
      name: 'sample-fees',
      component: SampleFeeView,
      meta: {
        requiresAuth: true,
        layout: 'erp',
        activeMenu: 'samples',
        headerTitle: '样品费用处理',
        pageWidth: 'fluid',
      },
    },
    {
      path: '/samples/:sampleId/fulfillment',
      name: 'sample-fulfillment',
      component: SampleFulfillmentView,
      meta: {
        requiresAuth: true,
        layout: 'erp',
        activeMenu: 'samples',
        headerTitle: '样品管理',
        pageWidth: 'fluid',
      },
    },
    {
      path: '/quotations',
      name: 'quotations',
      component: QuotationListView,
      meta: {
        requiresAuth: true,
        layout: 'erp',
        activeMenu: 'quotations',
        headerTitle: '报价管理',
        breadcrumbs: [{ label: '客户管理' }, { label: '报价管理' }],
        pageWidth: 'fluid',
      },
    },
    {
      path: '/quotations/:quotationId/edit',
      name: 'quotation-edit',
      component: QuotationEditorView,
      meta: {
        requiresAuth: true,
        layout: 'erp',
        activeMenu: 'quotations',
        headerTitle: '报价管理',
        breadcrumbs: [{ label: '客户管理' }, { label: '报价管理', to: '/quotations' }, { label: '编辑报价' }],
        pageWidth: 'fluid',
      },
    },
    {
      path: '/factory-work',
      name: 'factory-work',
      component: () => import('@/views/tasks/FactoryWorkListView.vue'),
      meta: { requiresAuth: true, layout: 'erp', headerTitle: '我的工作', breadcrumbs: [{ label: '我的工作' }], pageWidth: 'fluid' },
    },
    {
      path: '/factory-work/:id',
      name: 'factory-work-detail',
      component: () => import('@/views/tasks/FactoryWorkDetailView.vue'),
      meta: { requiresAuth: true, layout: 'erp', headerTitle: '工作详情', breadcrumbs: [{ label: '我的工作', to: '/factory-work' }, { label: '工作详情' }], pageWidth: 'fluid' },
    },
    {
      path: '/tasks',
      name: 'tasks',
      component: TaskCenterView,
      meta: {
        requiresAuth: true,
        layout: 'erp',
        activeMenu: 'tasks',
        headerTitle: '任务中心',
        breadcrumbs: [{ label: '任务中心' }],
        pageWidth: 'fluid',
      },
    },
    {
      path: '/tasks/:taskId',
      name: 'task-detail',
      component: TaskDetailView,
      meta: {
        requiresAuth: true,
        layout: 'erp',
        activeMenu: 'tasks',
        headerTitle: '任务详情',
        breadcrumbs: [{ label: '任务中心', to: '/tasks' }, { label: '任务详情' }],
        pageWidth: 'fluid',
      },
    },
    {
      path: '/products',
      name: 'products',
      component: ProductInformationView,
      meta: {
        requiresAuth: true,
        layout: 'erp',
        activeMenu: 'products',
        headerTitle: '产品管理',
        breadcrumbs: [{ label: '产品管理' }, { label: '产品信息' }],
        pageWidth: 'fluid',
      },
    },
    {
      path: '/raw-materials',
      name: 'raw-materials',
      component: RawMaterialInformationView,
      meta: {
        requiresAuth: true,
        layout: 'erp',
        activeMenu: 'raw-materials',
        headerTitle: '产品管理',
        breadcrumbs: [{ label: '产品管理' }, { label: '原料信息' }],
        pageWidth: 'fluid',
      },
    },
    {
      path: '/material-catalog',
      name: 'material-catalog',
      component: RawMaterialManagementView,
      meta: {
        requiresAuth: true,
        layout: 'erp',
        activeMenu: 'material-catalog',
        headerTitle: '产品管理',
        breadcrumbs: [{ label: '产品管理' }, { label: '原料管理' }],
        pageWidth: 'fluid',
      },
    },
    {
      path: '/product-catalog',
      name: 'product-catalog',
      component: ProductManagementView,
      meta: {
        requiresAuth: true,
        layout: 'erp',
        activeMenu: 'product-catalog',
        headerTitle: '产品管理',
        breadcrumbs: [{ label: '产品管理' }],
        pageWidth: 'fluid',
      },
    },
    {
      path: '/workshop/configuration',
      name: 'workshop-configuration',
      component: WorkshopConfigurationView,
      meta: {
        requiresAuth: true,
        layout: 'erp',
        activeMenu: 'workshop-configuration',
        headerTitle: '生产车间 / 生产配置',
        breadcrumbs: [{ label: '生产车间' }, { label: '生产配置' }],
        pageWidth: 'fluid',
        flushPage: true,
      },
    },
    {
      path: '/workshop/material-tracking',
      name: 'workshop-material-tracking',
      component: MaterialTrackingView,
      meta: {
        requiresAuth: true, layout: 'erp', activeMenu: 'workshop-material-tracking',
        headerTitle: '车间 / 材料跟踪', breadcrumbs: [{ label: '车间' }, { label: '材料跟踪' }],
        pageWidth: 'fluid', flushPage: true,
      },
    },
    {
      path: '/workshop/scheduling',
      name: 'workshop-scheduling',
      component: ProductionSchedulingListView,
      meta: {
        requiresAuth: true,
        layout: 'erp',
        activeMenu: 'workshop-scheduling',
        headerTitle: '生产车间 / 计划排产',
        planTitle: '计划排产',
        breadcrumbs: [{ label: '生产车间' }, { label: '计划排产' }],
        pageWidth: 'fluid',
        flushPage: true,
      },
    },
    {
      path: '/workshop/plans/metalworking',
      name: 'workshop-metalworking-plan',
      component: WorkshopPlanListView,
      meta: {
        requiresAuth: true,
        layout: 'erp',
        activeMenu: 'workshop-internal-plan',
        headerTitle: '生产车间 / 作业计划',
        planTitle: '作业计划',
        breadcrumbs: [{ label: '生产车间' }, { label: '作业计划' }],
        pageWidth: 'fluid',
        flushPage: true,
      },
    },
    {
      path: '/workshop/plans/cutting',
      name: 'workshop-cutting-plan',
      component: WorkshopPlanListView,
      meta: {
        requiresAuth: true,
        layout: 'erp',
        activeMenu: 'workshop-internal-plan',
        headerTitle: '生产车间 / 作业计划',
        planTitle: '作业计划',
        breadcrumbs: [{ label: '生产车间' }, { label: '作业计划' }],
        pageWidth: 'fluid',
        flushPage: true,
      },
    },
    {
      path: '/workshop/plans/sewing',
      name: 'workshop-sewing-plan',
      component: WorkshopPlanListView,
      meta: {
        requiresAuth: true,
        layout: 'erp',
        activeMenu: 'workshop-internal-plan',
        headerTitle: '生产车间 / 作业计划',
        planTitle: '作业计划',
        breadcrumbs: [{ label: '生产车间' }, { label: '作业计划' }],
        pageWidth: 'fluid',
        flushPage: true,
      },
    },
    {
      path: '/workshop/plans/assembly',
      name: 'workshop-assembly-plan',
      component: WorkshopPlanListView,
      meta: {
        requiresAuth: true,
        layout: 'erp',
        activeMenu: 'workshop-internal-plan',
        headerTitle: '生产车间 / 作业计划',
        planTitle: '作业计划',
        breadcrumbs: [{ label: '生产车间' }, { label: '作业计划' }],
        pageWidth: 'fluid',
        flushPage: true,
      },
    },
    {
      path: '/workshop/wage-schemes',
      name: 'wage-schemes',
      component: WageSchemeListView,
      meta: { requiresAuth: true, layout: 'erp', activeMenu: 'wage-schemes', headerTitle: '生产车间 / 工价方案', breadcrumbs: [{ label: '生产车间' }, { label: '工价方案' }], pageWidth: 'fluid', flushPage: true },
    },
    {
      path: '/workshop/wage-schemes/new',
      name: 'wage-scheme-new',
      component: WageSchemeFormView,
      meta: { requiresAuth: true, layout: 'erp', activeMenu: 'wage-schemes', headerTitle: '生产车间 / 工价方案 / 新增工价方案', breadcrumbs: [{ label: '生产车间' }, { label: '工价方案', to: '/workshop/wage-schemes' }, { label: '新增工价方案' }], pageWidth: 'fluid', flushPage: true },
    },
    {
      path: '/workshop/wage-schemes/:schemeId/change',
      name: 'wage-scheme-change',
      component: WageSchemeFormView,
      meta: { requiresAuth: true, layout: 'erp', activeMenu: 'wage-schemes', headerTitle: '生产车间 / 工价方案 / 变更工价方案', breadcrumbs: [{ label: '生产车间' }, { label: '工价方案', to: '/workshop/wage-schemes' }, { label: '变更工价方案' }], pageWidth: 'fluid', flushPage: true },
    },
    {
      path: '/workshop/wage-schemes/:schemeId',
      name: 'wage-scheme-detail',
      component: WageSchemeDetailView,
      meta: { requiresAuth: true, layout: 'erp', activeMenu: 'wage-schemes', headerTitle: '生产车间 / 工价方案 / 详情', breadcrumbs: [{ label: '生产车间' }, { label: '工价方案', to: '/workshop/wage-schemes' }, { label: '详情' }], pageWidth: 'fluid', flushPage: true },
    },
    {
      path: '/workshop/daily-report',
      name: 'workshop-daily-report',
      component: WorkshopDailyReportView,
      meta: {
        requiresAuth: true, layout: 'erp', activeMenu: 'workshop-daily-report',
        headerTitle: '车间 / 车间日报', breadcrumbs: [{ label: '车间' }, { label: '车间日报' }],
        pageWidth: 'fluid', flushPage: true,
      },
    },
    {
      path: '/workshop/work-reports',
      name: 'work-report-days',
      component: WorkReportDayListView,
      meta: { requiresAuth: true, layout: 'erp', activeMenu: 'work-report-days', headerTitle: '生产车间 / 报工记录', breadcrumbs: [{ label: '生产车间' }, { label: '报工记录' }], pageWidth: 'fluid', flushPage: true },
    },
    {
      path: '/workshop/work-reports/new',
      name: 'work-report-new',
      component: WorkReportFormView,
      meta: { requiresAuth: true, layout: 'erp', activeMenu: 'work-report-days', headerTitle: '生产车间 / 报工记录 / 新增', breadcrumbs: [{ label: '生产车间' }, { label: '报工记录', to: '/workshop/work-reports' }, { label: '新增' }], pageWidth: 'fluid', flushPage: true },
    },
    {
      path: '/workshop/work-reports/:reportId/edit',
      name: 'work-report-edit',
      component: WorkReportFormView,
      meta: { requiresAuth: true, layout: 'erp', activeMenu: 'work-report-days', headerTitle: '生产车间 / 报工记录 / 编辑', breadcrumbs: [{ label: '生产车间' }, { label: '报工记录', to: '/workshop/work-reports' }, { label: '编辑' }], pageWidth: 'fluid', flushPage: true },
    },
    {
      path: '/workshop/work-reports/days/:productionDate',
      name: 'work-report-day-detail',
      component: WorkReportDayDetailView,
      meta: { requiresAuth: true, layout: 'erp', activeMenu: 'work-report-days', headerTitle: '生产车间 / 报工记录 / 日期明细', breadcrumbs: [{ label: '生产车间' }, { label: '报工记录', to: '/workshop/work-reports' }, { label: '日期明细' }], pageWidth: 'fluid', flushPage: true },
    },
    {
      path: '/inventory/material-returns',
      name: 'material-returns',
      component: () => import('@/views/inventory/material-returns/MaterialReturnListView.vue'),
      meta: { requiresAuth: true, layout: 'erp', activeMenu: 'material-returns', headerTitle: '仓库管理 / 登记退料', breadcrumbs: [{ label: '仓库管理' }, { label: '登记退料' }], pageWidth: 'fluid', flushPage: true },
    },
    {
      path: '/inventory/material-returns/new',
      name: 'material-return-new',
      component: () => import('@/views/inventory/material-returns/MaterialReturnFormView.vue'),
      meta: { requiresAuth: true, layout: 'erp', activeMenu: 'material-returns', headerTitle: '仓库管理 / 登记退料', breadcrumbs: [{ label: '仓库管理' }, { label: '退料记录', to: '/inventory/material-returns' }, { label: '登记退料' }], pageWidth: 'fluid', flushPage: true },
    },
    {
      path: '/workshop/material-issues',
      name: 'material-issues',
      component: MaterialIssueListView,
      meta: {
        requiresAuth: true, layout: 'erp', activeMenu: 'material-issues',
        headerTitle: '仓库管理 / 车间领料', breadcrumbs: [{ label: '仓库管理' }, { label: '车间领料' }],
        pageWidth: 'fluid', flushPage: true,
      },
    },
    {
      path: '/workshop/material-issues/new',
      name: 'material-issue-new',
      component: MaterialIssueFormView,
      meta: {
        requiresAuth: true, layout: 'erp', activeMenu: 'material-issues',
        headerTitle: '仓库管理 / 车间领料 / 新增', breadcrumbs: [{ label: '仓库管理' }, { label: '车间领料', to: '/workshop/material-issues' }, { label: '新增' }],
        pageWidth: 'fluid', flushPage: true,
      },
    },
    {
      path: '/workshop/material-issues/direct',
      name: 'material-issue-direct-new',
      component: MaterialIssueFormView,
      meta: {
        requiresAuth: true, layout: 'erp', activeMenu: 'material-issues',
        headerTitle: '仓库管理 / 车间领料 / 直接领料', breadcrumbs: [{ label: '仓库管理' }, { label: '车间领料', to: '/workshop/material-issues' }, { label: '直接领料' }],
        pageWidth: 'fluid', flushPage: true,
      },
    },
    {
      path: '/workshop/material-issues/:issueId/edit',
      name: 'material-issue-edit',
      component: MaterialIssueFormView,
      meta: {
        requiresAuth: true, layout: 'erp', activeMenu: 'material-issues',
        headerTitle: '仓库管理 / 车间领料 / 修改', breadcrumbs: [{ label: '仓库管理' }, { label: '车间领料', to: '/workshop/material-issues' }, { label: '修改' }],
        pageWidth: 'fluid', flushPage: true,
      },
    },
    {
      path: '/workshop/material-issues/:issueId',
      name: 'material-issue-detail',
      component: MaterialIssueDetailView,
      meta: {
        requiresAuth: true, layout: 'erp', activeMenu: 'material-issues',
        headerTitle: '仓库管理 / 车间领料 / 领料单详情', breadcrumbs: [{ label: '仓库管理' }, { label: '车间领料', to: '/workshop/material-issues' }, { label: '领料单详情' }],
        pageWidth: 'fluid', flushPage: true,
      },
    },
    {
      path: '/inventory/finished-goods',
      name: 'finished-goods-inventory',
      component: FinishedGoodsInventoryView,
      meta: {
        requiresAuth: true,
        layout: 'erp',
        activeMenu: 'finished-goods-inventory',
        headerTitle: '仓库管理 / 成品汇总',
        breadcrumbs: [{ label: '仓库管理' }, { label: '成品汇总' }],
        pageWidth: 'fluid',
        flushPage: true,
      },
    },
    {
      path: '/inventory/finished-goods/outbound/new',
      name: 'finished-goods-outbound-new',
      component: FinishedGoodsOutboundFormView,
      meta: { requiresAuth: true, layout: 'erp', activeMenu: 'finished-goods-inventory', headerTitle: '仓库管理 / 成品汇总 / 新建出库', breadcrumbs: [{ label: '仓库管理' }, { label: '成品汇总', to: '/inventory/finished-goods' }, { label: '新建出库' }], pageWidth: 'fluid', flushPage: true },
    },
    {
      path: '/inventory/finished-goods/inbounds',
      name: 'finished-goods-inbound-records',
      component: () => import('@/views/inventory/FinishedReceiptRecordsPanel.vue'),
      props: { warehouseStatus: 'CONFIRMED' },
      meta: { requiresAuth: true, layout: 'erp', activeMenu: 'finished-goods-inbound-records', headerTitle: '仓库管理 / 成品入库记录', breadcrumbs: [{ label: '仓库管理' }, { label: '成品入库记录' }], pageWidth: 'fluid', flushPage: true },
    },
    {
      path: '/inventory/finished-goods/outbounds',
      name: 'finished-goods-outbounds',
      component: () => import('@/views/inventory/FinishedGoodsOutboundListView.vue'),
      meta: { requiresAuth: true, layout: 'erp', activeMenu: 'finished-goods-outbounds', headerTitle: '仓库管理 / 成品出库记录', breadcrumbs: [{ label: '仓库管理' }, { label: '成品出库记录' }], pageWidth: 'fluid', flushPage: true },
    },
    {
      path: '/inventory/finished-goods/outbounds/:outboundId',
      name: 'finished-goods-outbound-detail',
      component: FinishedGoodsOutboundDetailView,
      meta: { requiresAuth: true, layout: 'erp', activeMenu: 'finished-goods-outbounds', headerTitle: '仓库管理 / 成品出库记录 / 出货单详情', breadcrumbs: [{ label: '仓库管理' }, { label: '成品出库记录', to: '/inventory/finished-goods/outbounds' }, { label: '出货单详情' }], pageWidth: 'fluid', flushPage: true },
    },
    {
      path: '/inventory/materials',
      name: 'material-inventory',
      component: MaterialInventoryView,
      meta: {
        requiresAuth: true,
        layout: 'erp',
        activeMenu: 'material-inventory',
        headerTitle: '仓库管理 / 材料汇总',
        breadcrumbs: [{ label: '仓库管理' }, { label: '材料汇总' }],
        pageWidth: 'fluid',
        flushPage: true,
      },
    },
    {
      path: '/purchase-inbound',
      name: 'purchase-inbounds',
      component: PurchaseInboundListView,
      meta: {
        requiresAuth: true,
        layout: 'erp',
        activeMenu: 'purchase-inbounds',
        headerTitle: '仓库管理 / 采购入库',
        breadcrumbs: [{ label: '仓库管理' }, { label: '采购入库' }],
        pageWidth: 'fluid',
        flushPage: true,
      },
    },
    {
      path: '/purchase-inbound/records',
      name: 'purchase-receipt-records',
      component: () => import('@/views/inventory/PurchaseReceiptRecordsView.vue'),
      meta: {
        requiresAuth: true,
        layout: 'erp',
        activeMenu: 'purchase-receipt-records',
        headerTitle: '仓库管理 / 品质检验',
        breadcrumbs: [{ label: '仓库管理' }, { label: '品质检验' }],
        pageWidth: 'fluid',
        flushPage: true,
      },
    },
    {
      path: '/inventory/consumables',
      name: 'consumable-management',
      component: () => import('@/views/inventory/ConsumableManagementView.vue'),
      meta: { requiresAuth: true, layout: 'erp', activeMenu: 'consumable-management', headerTitle: '仓库管理 / 耗材管理', breadcrumbs: [{ label: '仓库管理' }, { label: '耗材管理' }], pageWidth: 'fluid', flushPage: true },
    },
    {
      path: '/inventory/materials/inbounds',
      name: 'material-receipt-records',
      component: () => import('@/views/inventory/MaterialStockRecordsView.vue'),
      props: { direction: 'IN' },
      meta: { requiresAuth: true, layout: 'erp', activeMenu: 'material-receipt-records', headerTitle: '仓库管理 / 材料入库记录', breadcrumbs: [{ label: '仓库管理' }, { label: '材料入库记录' }], pageWidth: 'fluid', flushPage: true },
    },
    {
      path: '/inventory/materials/outbounds',
      name: 'material-outbound-records',
      component: () => import('@/views/inventory/MaterialStockRecordsView.vue'),
      props: { direction: 'OUT' },
      meta: { requiresAuth: true, layout: 'erp', activeMenu: 'material-outbound-records', headerTitle: '仓库管理 / 材料出库记录', breadcrumbs: [{ label: '仓库管理' }, { label: '材料出库记录' }], pageWidth: 'fluid', flushPage: true },
    },
    {
      path: '/inventory/materials/:stockItemId',
      name: 'material-inventory-detail',
      component: MaterialInventoryDetailView,
      meta: {
        requiresAuth: true, layout: 'erp', activeMenu: 'material-inventory',
        headerTitle: '仓库管理 / 材料汇总 / 订单追溯', breadcrumbs: [{ label: '仓库管理' }, { label: '材料汇总', to: '/inventory/materials' }, { label: '订单追溯' }],
        pageWidth: 'fluid', flushPage: true,
      },
    },
    {
      path: '/warehouse/outsourcing',
      name: 'warehouse-outsourcing',
      component: OutsourcingOrderListView,
      meta: {
        requiresAuth: true, layout: 'erp', activeMenu: 'warehouse-outsourcing', outsourcingWorkspace: 'warehouse',
        headerTitle: '仓库 / 委外管理', breadcrumbs: [{ label: '仓库' }, { label: '委外管理' }],
        pageWidth: 'fluid', flushPage: true,
      },
    },
    {
      path: '/warehouse/outsourcing/tube/:id', name: 'warehouse-outsourcing-tube-detail',
      component: () => import('@/views/outsourcing/TubeOutsourcingDetailView.vue'),
      meta: {
        requiresAuth: true, layout: 'erp', activeMenu: 'warehouse-outsourcing', outsourcingWorkspace: 'warehouse',
        headerTitle: '仓库 / 委外管理 / 外发单',
        breadcrumbs: [{ label: '仓库' }, { label: '委外管理', to: '/warehouse/outsourcing' }, { label: '外发单' }],
        pageWidth: 'fluid', flushPage: true,
      },
    },
    {
      path: '/warehouse/outsourcing/tube/:id/return', name: 'warehouse-outsourcing-tube-return',
      component: () => import('@/views/inventory/TubeCoatingReceiptView.vue'),
      meta: {
        requiresAuth: true, layout: 'erp', activeMenu: 'warehouse-outsourcing', outsourcingWorkspace: 'warehouse',
        headerTitle: '仓库 / 委外管理 / 外发回货入库',
        breadcrumbs: [{ label: '仓库' }, { label: '委外管理', to: '/warehouse/outsourcing' }, { label: '外发回货入库' }],
        pageWidth: 'fluid', flushPage: true,
      },
    },
    {
      path: '/warehouse/outsourcing/rework/:orderId', name: 'warehouse-outsourcing-rework-detail',
      component: OutsourcingReworkDetailView,
      meta: {
        requiresAuth: true, layout: 'erp', activeMenu: 'warehouse-outsourcing', outsourcingWorkspace: 'warehouse',
        headerTitle: '仓库 / 委外管理 / 外发单详情',
        breadcrumbs: [{ label: '仓库' }, { label: '委外管理', to: '/warehouse/outsourcing' }, { label: '外发单详情' }],
        pageWidth: 'fluid', flushPage: true,
      },
    },
    {
      path: '/warehouse/outsourcing/:orderId', name: 'warehouse-outsourcing-detail',
      component: OutsourcingOrderDetailView,
      meta: {
        requiresAuth: true, layout: 'erp', activeMenu: 'warehouse-outsourcing', outsourcingWorkspace: 'warehouse',
        headerTitle: '仓库 / 委外管理 / 外发单详情',
        breadcrumbs: [{ label: '仓库' }, { label: '委外管理', to: '/warehouse/outsourcing' }, { label: '外发单详情' }],
        pageWidth: 'fluid', flushPage: true,
      },
    },
    {
      path: '/workshop/outsourcing',
      name: 'workshop-outsourcing',
      component: OutsourcingOrderListView,
      meta: {
        requiresAuth: true,
        layout: 'erp',
        activeMenu: 'workshop-outsourcing',
        headerTitle: '生产车间 / 委外加工',
        breadcrumbs: [{ label: '生产车间' }, { label: '委外加工' }],
        pageWidth: 'fluid',
        flushPage: true,
      },
    },
    {
      path: '/workshop/outsourcing-movements',
      name: 'workshop-outsourcing-movements',
      component: () => import('@/views/workshop/OutsourcingMovementsView.vue'),
      meta: {
        requiresAuth: true, layout: 'erp', activeMenu: 'workshop-outsourcing-movements',
        headerTitle: '车间 / 外协收发', breadcrumbs: [{ label: '车间' }, { label: '外协收发' }],
        pageWidth: 'fluid', flushPage: true,
      },
    },
    {
      path: '/workshop/powder-coating',
      name: 'workshop-powder-coating',
      component: () => import('@/views/workshop/PowderCoatingMovementsView.vue'),
      meta: {
        requiresAuth: true, layout: 'erp', activeMenu: 'workshop-powder-coating',
        headerTitle: '车间 / 喷塑收发', breadcrumbs: [{ label: '车间' }, { label: '喷塑收发' }],
        pageWidth: 'fluid', flushPage: true,
      },
    },
    {
      path: '/workshop/sewing-tracking',
      name: 'workshop-sewing-tracking',
      component: () => import('@/views/workshop/SewingTrackingView.vue'),
      meta: {
        requiresAuth: true, layout: 'erp', activeMenu: 'workshop-sewing-tracking',
        headerTitle: '车间 / 布面跟踪单', breadcrumbs: [{ label: '车间' }, { label: '布面跟踪单' }],
        pageWidth: 'fluid', flushPage: true,
      },
    },
    {
      path: '/workshop/outsourcing/tube/new',
      name: 'workshop-outsourcing-tube-new',
      component: () => import('@/views/outsourcing/TubeOutsourcingFormView.vue'),
      meta: {
        requiresAuth: true, layout: 'erp', activeMenu: 'workshop-outsourcing',
        headerTitle: '生产车间 / 委外加工 / 新建外发单',
        breadcrumbs: [{ label: '生产车间' }, { label: '委外加工', to: '/workshop/outsourcing' }, { label: '新建外发单' }],
        pageWidth: 'fluid', flushPage: true,
      },
    },
    {
      path: '/workshop/cut-piece-printing',
      redirect: { name: 'workshop-outsourcing' },
    },
    {
      path: '/workshop/outsourcing/screen-printing/new', alias: '/workshop/cut-piece-printing/new', name: 'cut-piece-printing-new',
      component: () => import('@/views/outsourcing/TubeOutsourcingFormView.vue'),
      meta: { requiresAuth: true, layout: 'erp', activeMenu: 'workshop-outsourcing', headerTitle: '生产车间 / 委外加工 / 新建丝印外发单',
        breadcrumbs: [{ label: '委外加工', to: '/workshop/outsourcing' }, { label: '新建丝印外发单' }], pageWidth: 'fluid', flushPage: true },
    },
    {
      path: '/workshop/outsourcing/screen-printing/:id', alias: '/workshop/cut-piece-printing/:id', name: 'cut-piece-printing-detail',
      component: () => import('@/views/outsourcing/TubeOutsourcingDetailView.vue'),
      props: { printTracking: true },
      meta: { requiresAuth: true, layout: 'erp', activeMenu: 'workshop-outsourcing', headerTitle: '生产车间 / 委外加工 / 丝印外发单',
        breadcrumbs: [{ label: '委外加工', to: '/workshop/outsourcing' }, { label: '丝印外发单' }], pageWidth: 'fluid', flushPage: true },
    },
    {
      path: '/workshop/outsourcing/tube/:id',
      name: 'workshop-outsourcing-tube-detail',
      component: () => import('@/views/outsourcing/TubeOutsourcingDetailView.vue'),
      meta: {
        requiresAuth: true, layout: 'erp', activeMenu: 'workshop-outsourcing',
        headerTitle: '生产车间 / 委外加工 / 外发单',
        breadcrumbs: [{ label: '生产车间' }, { label: '委外加工', to: '/workshop/outsourcing' }, { label: '外发单' }],
        pageWidth: 'fluid', flushPage: true,
      },
    },
    {
      path: '/workshop/outsourcing/tube/:id/return', name: 'workshop-outsourcing-tube-return',
      redirect: to => ({ name: 'warehouse-outsourcing-tube-return', params: { id: to.params.id }, query: to.query }),
    },
    {
      path: '/workshop/outsourcing/new',
      redirect: { name: 'workshop-outsourcing' },
    },
    {
      path: '/workshop/metal-processing', name: 'workshop-metal-processing',
      component: () => import('@/views/outsourcing/MetalProcessingP4View.vue'),
      beforeEnter: to => ['issue_id', 'production_task_id'].some(key => typeof to.query[key] === 'string' && to.query[key]) || { name: 'workshop-metalworking-plan' },
      meta: { requiresAuth: true, layout: 'erp', activeMenu: 'workshop-metalworking-plan', headerTitle: '生产车间 / 金工完成登记',
        breadcrumbs: [{ label: '金工计划', to: '/workshop/plans/metalworking' }, { label: '金工完成登记' }], pageWidth: 'fluid', flushPage: true },
    },
    {
      path: '/workshop/outsourcing/metal-processing',
      redirect: { name: 'workshop-outsourcing' },
    },
    {
      path: '/workshop/outsourcing/rework/:orderId',
      name: 'workshop-outsourcing-rework-detail',
      component: OutsourcingReworkDetailView,
      meta: {
        requiresAuth: true,
        layout: 'erp',
        activeMenu: 'workshop-outsourcing',
        headerTitle: '生产车间 / 委外加工 / 外发单详情',
        breadcrumbs: [{ label: '生产车间' }, { label: '委外加工', to: '/workshop/outsourcing' }, { label: '外发单详情' }],
        pageWidth: 'fluid',
        flushPage: true,
      },
    },
    {
      path: '/workshop/outsourcing/:orderId',
      name: 'workshop-outsourcing-detail',
      component: OutsourcingOrderDetailView,
      meta: {
        requiresAuth: true,
        layout: 'erp',
        activeMenu: 'workshop-outsourcing',
        headerTitle: '生产车间 / 委外加工 / 外发单详情',
        breadcrumbs: [{ label: '生产车间' }, { label: '委外加工', to: '/workshop/outsourcing' }, { label: '外发单详情' }],
        pageWidth: 'fluid',
        flushPage: true,
      },
    },
    {
      path: '/workshop/outsourcing/factories',
      name: 'workshop-outsourcing-factories',
      component: FactoryListView,
      meta: {
        requiresAuth: true,
        layout: 'erp',
        activeMenu: 'workshop-outsourcing',
        headerTitle: '生产车间 / 委外加工 / 加工厂管理',
        breadcrumbs: [{ label: '生产车间' }, { label: '委外加工' }, { label: '加工厂管理' }],
        pageWidth: 'fluid',
        flushPage: true,
      },
    },
    {
      path: '/workshop/outsourcing/factories/:factoryId',
      name: 'workshop-outsourcing-factory-detail',
      component: FactoryDetailView,
      meta: {
        requiresAuth: true,
        layout: 'erp',
        activeMenu: 'workshop-outsourcing',
        headerTitle: '生产车间 / 委外加工 / 加工厂详情',
        breadcrumbs: [{ label: '生产车间' }, { label: '委外加工' }, { label: '加工厂详情' }],
        pageWidth: 'fluid',
        flushPage: true,
      },
    },
    {
      path: '/workshop/scheduling/new',
      name: 'workshop-scheduling-new',
      component: ProductionSchedulingFormView,
      meta: {
        requiresAuth: true,
        layout: 'erp',
        activeMenu: 'workshop-scheduling',
        headerTitle: '生产车间 / 新增排产',
        breadcrumbs: [{ label: '生产车间' }, { label: '计划排产' }, { label: '新增排产' }],
        pageWidth: 'fluid',
        flushPage: true,
      },
    },
    {
      path: '/workshop/scheduling/:scheduleId/edit',
      name: 'workshop-scheduling-edit',
      component: ProductionSchedulingFormView,
      meta: {
        requiresAuth: true,
        layout: 'erp',
        activeMenu: 'workshop-scheduling',
        headerTitle: '生产车间 / 编辑排产',
        breadcrumbs: [{ label: '生产车间' }, { label: '计划排产' }, { label: '编辑排产' }],
        pageWidth: 'fluid',
        flushPage: true,
      },
    },
    {
      path: '/workshop/scheduling/:scheduleId',
      name: 'workshop-scheduling-detail',
      component: ProductionSchedulingDetailView,
      meta: {
        requiresAuth: true,
        layout: 'erp',
        activeMenu: 'workshop-scheduling',
        headerTitle: '生产车间 / 排产详情',
        breadcrumbs: [{ label: '生产车间' }, { label: '计划排产' }, { label: '排产详情' }],
        pageWidth: 'fluid',
        flushPage: true,
      },
    },
    {
      path: '/purchase-inbound/order/:purchaseOrderId',
      name: 'material-purchase-inbound',
      component: MaterialPurchaseInboundView,
      meta: {
        requiresAuth: true,
        layout: 'erp',
        activeMenu: 'purchase-inbounds',
        headerTitle: '仓库管理 / 采购入库 / 仓库收货',
        breadcrumbs: [{ label: '仓库管理' }, { label: '采购入库', to: '/purchase-inbound' }, { label: '仓库收货' }],
        pageWidth: 'fluid',
        flushPage: true,
      },
    },
    {
      path: '/purchase-inbound/direct/:taskId',
      name: 'material-purchase-direct-inbound',
      component: MaterialPurchaseInboundView,
      meta: {
        requiresAuth: true,
        layout: 'erp',
        activeMenu: 'purchase-inbounds',
        headerTitle: '仓库管理 / 采购入库 / 直接入库',
        breadcrumbs: [{ label: '仓库管理' }, { label: '采购入库', to: '/purchase-inbound' }, { label: '直接入库' }],
        pageWidth: 'fluid',
        flushPage: true,
      },
    },
    {
      path: '/purchase-inbound/quality',
      name: 'material-quality-confirmation',
      component: MaterialQualityConfirmationView,
      meta: {
        requiresAuth: true,
        layout: 'erp',
        activeMenu: 'purchase-inbounds',
        headerTitle: '仓库管理 / 采购入库 / 品质确认',
        breadcrumbs: [{ label: '仓库管理' }, { label: '采购入库', to: '/purchase-inbound' }, { label: '品质确认' }],
        pageWidth: 'fluid',
        flushPage: true,
      },
    },
    {
      path: '/purchase-returns',
      name: 'purchase-returns',
      component: PurchaseReturnListView,
      meta: {
        requiresAuth: true,
        layout: 'erp',
        activeMenu: 'purchase-returns',
        headerTitle: '仓库管理 / 退货明细',
        breadcrumbs: [{ label: '仓库管理' }, { label: '退货明细' }],
        pageWidth: 'fluid',
        flushPage: true,
      },
    },
    {
      path: '/purchase-return-records',
      name: 'purchase-return-records',
      component: PurchaseReturnListView,
      meta: {
        requiresAuth: true,
        layout: 'erp',
        activeMenu: 'purchase-return-records',
        headerTitle: '采购管理 / 退货记录',
        breadcrumbs: [{ label: '采购管理' }, { label: '退货记录' }],
        pageWidth: 'fluid',
        flushPage: true,
      },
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
        breadcrumbs: [{ label: '仓库管理' }, { label: '材料收发' }],
        pageWidth: 'fluid',
        flushPage: true,
      },
    },
    {
      path: '/inventory/material-transfers',
      name: 'material-transfers',
      component: MaterialInboundDetailView,
      meta: {
        requiresAuth: true,
        layout: 'erp',
        activeMenu: 'material-transfers',
        headerTitle: '仓库管理 / 材料收发',
        breadcrumbs: [{ label: '仓库管理' }, { label: '材料收发' }],
        pageWidth: 'fluid',
        flushPage: true,
      },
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
        breadcrumbs: [{ label: '仓库管理' }, { label: '收发记录' }],
        pageWidth: 'fluid',
        flushPage: true,
      },
    },
    {
      path: '/inventory/material-transfer-records',
      name: 'material-inbound-records',
      component: MaterialTransferRecordsView,
      meta: {
        requiresAuth: true,
        layout: 'erp',
        activeMenu: 'material-inbound-records',
        headerTitle: '仓库管理 / 收发记录',
        breadcrumbs: [{ label: '仓库管理' }, { label: '收发记录' }],
        pageWidth: 'fluid',
        flushPage: true,
      },
    },
    {
      path: '/purchase-orders',
      name: 'purchase-orders',
      component: PurchaseOrderListView,
      meta: {
        requiresAuth: true,
        layout: 'erp',
        activeMenu: 'purchase-orders',
        headerTitle: '采购管理 / 采购需求',
        breadcrumbs: [{ label: '采购管理' }, { label: '采购需求' }],
        pageWidth: 'fluid',
        flushPage: true,
      },
    },
    {
      path: '/packaging-purchases',
      name: 'packaging-purchases',
      component: PurchaseOrderListView,
      meta: {
        requiresAuth: true, layout: 'erp', activeMenu: 'packaging-purchases',
        headerTitle: '采购管理 / 包材采购',
        breadcrumbs: [{ label: '采购管理' }, { label: '包材采购' }],
        pageWidth: 'fluid', flushPage: true,
      },
    },
    {
      path: '/packaging-purchases/new',
      name: 'packaging-purchase-create',
      component: PackagingPurchaseFormView,
      meta: {
        requiresAuth: true, layout: 'erp', activeMenu: 'packaging-purchases',
        headerTitle: '采购管理 / 填写包材采购',
        breadcrumbs: [{ label: '采购管理' }, { label: '包材采购', to: '/packaging-purchases' }, { label: '填写采购' }],
        pageWidth: 'fluid', flushPage: true,
      },
    },
    {
      path: '/packaging-purchases/batch',
      name: 'packaging-purchase-batch',
      component: PackagingPurchaseFormView,
      beforeEnter: to => {
        if (typeof to.query.batch_session_id === 'string' && /^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$/i.test(to.query.batch_session_id)) return
        if (!to.query.group_ids) return { name: 'packaging-purchase-create' }
        return { name: 'packaging-purchase-batch', query: { ...to.query, batch_session_id: createClientUuid() } }
      },
      meta: {
        requiresAuth: true, layout: 'erp', activeMenu: 'packaging-purchases',
        headerTitle: '采购管理 / 填写包材采购',
        breadcrumbs: [{ label: '采购管理' }, { label: '包材采购', to: '/packaging-purchases' }, { label: '填写采购' }],
        pageWidth: 'fluid', flushPage: true,
      },
    },
    {
      path: '/packaging-purchases/:id',
      name: 'packaging-purchase-detail',
      component: PurchaseGroupDetailView,
      meta: {
        requiresAuth: true, layout: 'erp', activeMenu: 'packaging-purchases',
        headerTitle: '采购管理 / 包材采购详情',
        breadcrumbs: [{ label: '采购管理' }, { label: '包材采购', to: '/packaging-purchases' }, { label: '详情' }],
        pageWidth: 'fluid', flushPage: true,
      },
    },
    {
      path: '/purchase-plans',
      name: 'purchase-plans',
      component: () => import('@/views/procurement/PurchasePlansView.vue'),
      meta: {
        requiresAuth: true, layout: 'erp', activeMenu: 'purchase-plans',
        headerTitle: '采购管理 / 采购计划表',
        breadcrumbs: [{ label: '采购管理' }, { label: '采购计划表' }],
        pageWidth: 'fluid', flushPage: true,
      },
    },
    {
      path: '/purchase-tracking',
      name: 'purchase-tracking',
      component: PurchaseTrackingView,
      meta: {
        requiresAuth: true, layout: 'erp', activeMenu: 'purchase-tracking',
        headerTitle: '采购管理 / 采购跟踪',
        breadcrumbs: [{ label: '采购管理' }, { label: '采购需求', to: '/purchase-orders?view=groups' }, { label: '采购跟踪' }],
        pageWidth: 'fluid', flushPage: true,
      },
    },
    {
      path: '/purchase-alerts',
      name: 'purchase-alerts',
      component: PurchaseTrackingView,
      meta: {
        requiresAuth: true, layout: 'erp', activeMenu: 'purchase-alerts',
        headerTitle: '采购管理 / 采购提醒',
        breadcrumbs: [{ label: '采购管理' }, { label: '采购提醒' }],
        pageWidth: 'fluid', flushPage: true,
      },
    },
    {
      path: '/purchase-groups/:id',
      name: 'purchase-group-detail',
      component: PurchaseGroupDetailView,
      meta: {
        requiresAuth: true, layout: 'erp', activeMenu: 'purchase-orders',
        headerTitle: '采购管理 / 采购需求',
        breadcrumbs: [{ label: '采购管理' }, { label: '采购需求', to: '/purchase-orders?view=groups' }, { label: '采购需求详情' }],
        pageWidth: 'fluid', flushPage: true,
      },
    },
    {
      path: '/purchase-groups/:groupId/batches/new',
      name: 'purchase-batch-create',
      component: PurchaseOrderFormView,
      beforeEnter: (to) => {
        const sessionId = to.query.batch_session_id
        if (typeof sessionId === 'string' && /^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$/i.test(sessionId)) return
        const draft = usePurchaseBatchDraft(() => String(to.params.groupId)).read()[0]
        return { name: 'purchase-batch-create', params: to.params, query: { ...to.query, batch_session_id: draft?.sessionId ?? createClientUuid() } }
      },
      meta: {
        requiresAuth: true, layout: 'erp', activeMenu: 'purchase-orders',
        headerTitle: '采购管理 / 新增采购批次',
        breadcrumbs: [{ label: '采购管理' }, { label: '采购需求', to: '/purchase-orders?view=groups' }, { label: '新增采购批次' }],
        pageWidth: 'fluid', flushPage: true,
      },
    },
    {
      path: '/purchase-orders/new',
      name: 'purchase-order-create',
      component: PurchaseOrderFormView,
      meta: {
        requiresAuth: true,
        layout: 'erp',
        activeMenu: 'purchase-orders',
        headerTitle: '采购管理 / 采购需求 / 新建',
        breadcrumbs: [{ label: '采购管理' }, { label: '采购需求', to: '/purchase-orders' }, { label: '新建' }],
        pageWidth: 'fluid',
        flushPage: true,
      },
    },
    {
      path: '/purchase-orders/new/details',
      name: 'purchase-order-create-details',
      component: PurchaseOrderFormView,
      meta: {
        requiresAuth: true,
        layout: 'erp',
        activeMenu: 'purchase-orders',
        headerTitle: '采购管理 / 采购订单',
        breadcrumbs: [{ label: '采购管理' }, { label: '采购需求', to: '/purchase-orders' }, { label: '填写明细' }],
        pageWidth: 'fluid',
        flushPage: true,
      },
    },
    {
      path: '/purchase-orders/:id/details',
      name: 'purchase-order-detail',
      component: PurchaseOrderDetailView,
      meta: {
        requiresAuth: true, layout: 'erp', activeMenu: 'purchase-orders',
        headerTitle: '采购管理 / 采购订单 / 查看明细',
        breadcrumbs: [{ label: '采购管理' }, { label: '采购需求', to: '/purchase-orders' }, { label: '查看明细' }],
        pageWidth: 'fluid', flushPage: true,
      },
    },
    {
      path: '/purchase-inbound/:id/details',
      name: 'purchase-inbound-detail',
      component: PurchaseOrderDetailView,
      meta: {
        requiresAuth: true, layout: 'erp', activeMenu: 'purchase-inbounds',
        headerTitle: '仓库管理 / 采购入库 / 查看明细',
        breadcrumbs: [{ label: '仓库管理' }, { label: '采购入库', to: '/purchase-inbound' }, { label: '查看明细' }],
        pageWidth: 'fluid', flushPage: true,
      },
    },
    {
      path: '/purchase-orders/:id/confirm',
      name: 'purchase-order-confirm',
      component: PurchaseOrderConfirmView,
      meta: {
        requiresAuth: true,
        layout: 'erp',
        activeMenu: 'purchase-orders',
        headerTitle: '采购管理 / 采购订单',
        breadcrumbs: [{ label: '采购管理' }, { label: '采购需求', to: '/purchase-orders' }, { label: '确认' }],
        pageWidth: 'fluid',
        flushPage: true,
      },
    },
    {
      path: '/purchase-orders/:id/templates',
      name: 'purchase-sheet-template-select',
      redirect: to => ({ name: 'supplier-purchase-sheets', query: { purchase_order_id: String(to.params.id) } }),
      meta: {
        requiresAuth: true,
        layout: 'erp',
        activeMenu: 'purchase-orders',
        headerTitle: '采购管理 / 采购订单',
        breadcrumbs: [{ label: '采购管理' }, { label: '采购需求', to: '/purchase-orders' }, { label: '选择模板' }],
        pageWidth: 'fluid',
        flushPage: true,
      },
    },
    {
      path: '/supplier-purchase-sheets',
      name: 'supplier-purchase-sheets',
      component: SupplierPurchaseSheetListView,
      meta: {
        requiresAuth: true,
        layout: 'erp',
          activeMenu: 'purchase-orders',
        headerTitle: '采购管理 / 供应商采购表',
        breadcrumbs: [{ label: '采购管理' }, { label: '采购需求', to: '/purchase-orders' }, { label: '供应商采购表' }],
        pageWidth: 'fluid',
        flushPage: true,
      },
    },
    {
      path: '/supplier-purchase-sheets/:id',
      name: 'supplier-purchase-sheet-editor',
      component: SupplierPurchaseSheetEditorView,
      meta: {
        requiresAuth: true,
        layout: 'erp',
          activeMenu: 'purchase-orders',
        headerTitle: '采购管理 / 供应商采购表',
        breadcrumbs: [{ label: '采购管理' }, { label: '采购需求', to: '/purchase-orders' }, { label: '供应商采购表', to: '/supplier-purchase-sheets' }, { label: '编辑' }],
        pageWidth: 'fluid',
        flushPage: true,
      },
    },
    {
      path: '/purchase-contract-templates',
      name: 'purchase-contract-templates',
      component: PurchaseContractTemplateListView,
      meta: {
        requiresAuth: true,
        layout: 'erp',
        activeMenu: 'purchase-orders',
        headerTitle: '采购管理 / 采购合同模板',
        breadcrumbs: [{ label: '采购管理' }, { label: '采购合同模板' }],
        pageWidth: 'fluid',
        flushPage: true,
      },
    },
    {
      path: '/suppliers',
      name: 'suppliers',
      component: SupplierListView,
      meta: {
        requiresAuth: true,
        layout: 'erp',
        activeMenu: 'suppliers',
        headerTitle: '采购管理 / 供应商',
        breadcrumbs: [{ label: '采购管理' }, { label: '供应商' }],
        pageWidth: 'fluid',
        flushPage: true,
      },
    },
    {
      path: '/suppliers/new',
      name: 'supplier-create',
      redirect: { name: 'suppliers', query: { create: '1' } },
      meta: {
        requiresAuth: true,
        layout: 'erp',
        activeMenu: 'suppliers',
        headerTitle: '采购管理 / 供应商 / 新建供应商',
        breadcrumbs: [{ label: '采购管理' }, { label: '供应商', to: '/suppliers' }, { label: '新建供应商' }],
        pageWidth: 'fluid',
        flushPage: true,
      },
    },
    {
      path: '/suppliers/:supplierId/edit',
      name: 'supplier-edit',
      redirect: to => ({ name: 'suppliers', query: { edit: String(to.params.supplierId) } }),
      meta: {
        requiresAuth: true,
        layout: 'erp',
        activeMenu: 'suppliers',
        headerTitle: '采购管理 / 供应商 / 编辑供应商',
        breadcrumbs: [{ label: '采购管理' }, { label: '供应商', to: '/suppliers' }, { label: '编辑供应商' }],
        pageWidth: 'fluid',
        flushPage: true,
      },
    },
    {
      path: '/settings',
      name: 'system-settings',
      component: () => import('@/views/settings/SystemSettingsView.vue'),
      meta: { requiresAuth: true, layout: 'erp', activeMenu: 'settings', headerTitle: '系统配置', breadcrumbs: [{ label: '系统配置' }], pageWidth: 'fluid' },
    },
    {
      path: '/settings/workshop-training',
      name: 'workshop-training-data',
      component: () => import('@/views/settings/WorkshopTrainingDataView.vue'),
      meta: { requiresAuth: true, layout: 'erp', activeMenu: 'settings', headerTitle: '系统配置 / 车间练习数据',
        breadcrumbs: [{ label: '系统配置', to: '/settings' }, { label: '车间练习数据' }], pageWidth: 'fluid', fitViewport: true },
    },
    {
      path: '/settings/email-accounts',
      name: 'email-account-settings',
      component: EmailAccountSettingsView,
      meta: {
        requiresAuth: true,
        layout: 'erp',
        activeMenu: 'settings',
        headerTitle: '系统配置',
        breadcrumbs: [{ label: '系统配置' }, { label: '邮件账户' }],
        pageWidth: 'fluid',
      },
    },
    {
      path: '/settings/reference-data',
      name: 'reference-data-settings',
      component: ReferenceDataSettingsView,
      meta: {
        requiresAuth: true,
        layout: 'erp',
        activeMenu: 'settings',
        headerTitle: '系统配置',
        breadcrumbs: [{ label: '系统配置' }, { label: '字典与业务参数' }],
        pageWidth: 'fluid',
      },
    },
    {
      path: '/settings/theme',
      name: 'theme-settings',
      component: ThemeSettingsView,
      meta: {
        requiresAuth: true,
        layout: 'erp',
        activeMenu: 'settings',
        headerTitle: '系统设置',
        breadcrumbs: [{ label: '系统设置' }, { label: '界面主题' }],
        pageWidth: 'fluid',
      },
    },
    {
      path: '/settings/access',
      name: 'access-management',
      component: AccessManagementView,
      meta: { requiresAuth: true, layout: 'erp', activeMenu: 'settings', headerTitle: '系统配置 / 权限管理', breadcrumbs: [{label:'系统配置',to:'/settings'},{label:'权限管理'}], pageWidth:'fluid', fitViewport:true },
    },
    {
      path: '/settings/master-data',
      name: 'master-data-center',
      component: MasterDataCenterView,
      meta: {
        requiresAuth: true,
        layout: 'erp',
        activeMenu: 'settings',
        headerTitle: '系统配置',
        breadcrumbs: [{ label: '系统配置' }, { label: '基础资料中心' }],
        pageWidth: 'fluid',
      },
    },
    {
      path: '/settings/production-data',
      name: 'production-data',
      component: ProductionDataView,
      meta: {
        requiresAuth: true,
        layout: 'erp',
        activeMenu: 'settings',
        headerTitle: '系统配置',
        breadcrumbs: [{ label: '系统配置' }, { label: '生产维护' }],
        pageWidth: 'fluid',
      },
    },
    {
      path: '/settings/inquiry-handling-time',
      name: 'inquiry-handling-settings',
      component: InquiryHandlingSettingsView,
      meta: { requiresAuth: true, layout: 'erp', activeMenu: 'settings', headerTitle: '系统设置 / 询盘处理时限', breadcrumbs: [{label:'系统设置',to:'/settings'},{label:'询盘处理时限'}], pageWidth:'fluid' },
    },
    {
      path: '/finance/accounts',
      name: 'finance-accounts',
      component: () => import('@/views/finance/FinanceAccountsView.vue'),
      meta: {
        requiresAuth: true, layout: 'erp', activeMenu: 'finance-accounts', headerTitle: '财务管理',
        breadcrumbs: [{ label: '财务管理' }, { label: '公司账户信息' }], pageWidth: 'fluid',
      },
    },
    {
      path: '/finance/subjects',
      name: 'finance-subjects',
      component: () => import('@/views/finance/FinanceSubjectsView.vue'),
      meta: {
        requiresAuth: true, layout: 'erp', activeMenu: 'finance-subjects', headerTitle: '财务管理',
        breadcrumbs: [{ label: '财务管理' }, { label: '会计科目' }], pageWidth: 'fluid',
      },
    },
    {
      path: '/finance/statements',
      name: 'finance-statements',
      component: () => import('@/views/finance/FinanceStatementsView.vue'),
      meta: {
        requiresAuth: true, layout: 'erp', activeMenu: 'finance-statements', headerTitle: '财务管理',
        breadcrumbs: [{ label: '财务管理' }, { label: '应收对账单' }], pageWidth: 'fluid',
      },
    },
    {
      path: '/finance/purchase-payables',
      name: 'finance-purchase-payables',
      component: () => import('@/views/finance/FinancePurchasePayablesView.vue'),
      meta: {
        requiresAuth: true, layout: 'erp', activeMenu: 'finance-purchase-payables', headerTitle: '财务管理',
        breadcrumbs: [{ label: '财务管理' }, { label: '采购应付' }], pageWidth: 'fluid',
      },
    },
    {
      path: '/finance/outsource-payables',
      name: 'finance-outsource-payables',
      component: () => import('@/views/finance/FinanceOutsourcePayablesView.vue'),
      meta: {
        requiresAuth: true, layout: 'erp', activeMenu: 'finance-outsource-payables', headerTitle: '财务管理',
        breadcrumbs: [{ label: '财务管理' }, { label: '外发应付' }], pageWidth: 'fluid',
      },
    },
    {
      path: '/finance/supplier-ledger',
      name: 'finance-supplier-ledger',
      component: () => import('@/views/finance/FinanceSupplierLedgerView.vue'),
      meta: {
        requiresAuth: true, layout: 'erp', activeMenu: 'finance-supplier-ledger', headerTitle: '财务管理',
        breadcrumbs: [{ label: '财务管理' }, { label: '供应商往来明细' }], pageWidth: 'fluid',
      },
    },
    {
      path: '/finance/supplier-payments',
      name: 'finance-supplier-payments',
      component: () => import('@/views/finance/FinanceSupplierPaymentsView.vue'),
      meta: {
        requiresAuth: true, layout: 'erp', activeMenu: 'finance-supplier-payments', headerTitle: '财务管理',
        breadcrumbs: [{ label: '财务管理' }, { label: '供应商付款' }], pageWidth: 'fluid',
      },
    },
    {
      path: '/finance/receipts',
      name: 'finance-receipts',
      component: () => import('@/views/finance/FinanceReceiptsView.vue'),
      meta: {
        requiresAuth: true, layout: 'erp', activeMenu: 'finance-receipts', headerTitle: '财务管理',
        breadcrumbs: [{ label: '财务管理' }, { label: '收款确认' }], pageWidth: 'fluid',
      },
    },
    {
      path: '/settings/number-rules',
      name: 'number-rules',
      component: NumberRulesView,
      meta: {
        requiresAuth: true,
        layout: 'erp',
        activeMenu: 'settings',
        headerTitle: '系统配置',
        breadcrumbs: [{ label: '系统配置' }, { label: '编号规则' }],
        pageWidth: 'fluid',
      },
    },
    {
      path: '/:pathMatch(.*)*',
      name: 'not-found',
      component: NotFoundView,
      meta: {
        requiresAuth: true,
        layout: 'erp',
        headerTitle: '页面不存在',
        breadcrumbs: [{ label: '工作台', to: '/' }, { label: '页面不存在' }],
        pageWidth: 'contained',
      },
    },
  ],
})

router.beforeEach(async (to, from) => {
  // 唯一公开静态过渡页不读业务数据、不自动 /me/OAuth；旧页的 beforeRouteLeave 已先执行。
  // 身份写必须等待这里的正常导航完成，其他业务路由的认证守卫完全不变。
  if (to.name === 'account-switch-transition') return true
  if (to.name === 'direct-semi-receipt') {
    const title = directReceiptTitle(to.query.plan_category)
    to.meta.headerTitle = `仓库管理 / 车间入库 / ${title}`
    to.meta.breadcrumbs = [{ label: '仓库管理' }, { label: '车间入库', to: '/inventory/semi-finished/receipts' }, { label: title }]
  }
  if (to.name === 'internal-semi-receipt') {
    to.meta.activeMenu = to.query.plan_category === 'METAL' ? 'workshop-internal-plan' : 'material-inventory'
    const category = to.query.plan_category
    if (category === 'CUTTING' || category === 'SEWING') {
      const title = internalReceiptTitle(category)
      to.meta.headerTitle = `生产车间 / 作业计划 / ${title}`
      to.meta.breadcrumbs = [{ label: '生产车间' }, { label: '作业计划', to: `/workshop/plans/${category.toLowerCase()}` }, { label: title }]
    }
  }
  const authStore = useAuthStore()
  const wasInitialized = authStore.initialized
  const identityGeneration = authStore.identityGeneration

  try {
    if (to.meta.requiresAuth) await authStore.ensureAuthentication()
    else await authStore.initialize()
  } catch (error) {
    if (authStore.isAuthenticated && authStore.waitingForRole) {
      return to.name === 'waiting-role' || to.name === 'wecom-error' ? true : { name: 'waiting-role' }
    }
    if ((to.name === 'warehouse-webview' || to.name === 'role-workbench-webview') && !from.matched.length && isAxiosError(error)
      && (!error.response || error.response.status >= 500)) return false
    if (to.meta.requiresAuth) {
      if (authStore.isAuthenticated) {
        ElMessage.error('暂时无法验证登录状态，请稍后重试。')
        if (from.matched.length) return false
      }
      return { name: 'login', query: { redirect: to.fullPath } }
    }
    return true
  }

  // A fresh /me may observe a switch made in another tab. Neither the old target nor
  // the currently mounted object's URL belongs to that newly applied identity.
  // Leave guards run before this guard and can await a confirmation across a switch.
  // An old protected source cannot transfer that intent; clean recovery must still pass
  // (including redirects to the same home), and ordinary login deep-links stay intact.
  const staleSource = from.meta.requiresAuth && hasStaleRouteIdentity(from, authStore)
    && !isCleanIdentityLanding(to)
  if (wasInitialized && (identityGeneration !== authStore.identityGeneration || staleSource)) {
    return { name: !authStore.isAuthenticated ? 'login' : authStore.waitingForRole ? 'waiting-role' : 'home',
      params: {}, query: {}, hash: '', replace: true }
  }

  // An anonymous employee session can still hold the independent administrator proof.
  // Do not let automatic WeCom OAuth replace that explicit return/login choice.
  if (!authStore.isAuthenticated && authStore.accountSwitch?.can_return && to.meta.requiresAuth) {
    return { name: 'login', params: {}, query: {}, hash: '', replace: true }
  }

  const loginTarget = to.name === 'login' ? resolveSafeRedirect(to.query.redirect) : ''
  const knowledgeLogin = loginTarget.startsWith('/kb/')
  const nextPath = knowledgeLogin && !authStore.accountSwitch?.can_return ? loginTarget : to.fullPath
  if (startWeComLoginIfNeeded(to.name, to.meta.requiresAuth === true, authStore.isAuthenticated, nextPath)) {
    if (to.name === 'warehouse-webview' || to.name === 'role-workbench-webview') document.getElementById('warehouse-start')?.dispatchEvent(new Event('warehouse-login'))
    return false
  }

  const wecomRedirect = wecomRouteRedirect(to.name, authStore.isAuthenticated, authStore.waitingForRole)
  if (wecomRedirect) return wecomRedirect

  if (to.name === 'login' && authStore.isAuthenticated && authStore.authenticationVerified) {
    if (knowledgeLogin) {
      window.location.replace(loginTarget)
      return false
    }
    return { name: 'home' }
  }

  if (to.meta.requiresAuth && !authStore.isAuthenticated) {
    return { name: 'login', query: { redirect: to.fullPath } }
  }

  if (to.name === 'finished-goods-inventory' && (to.query.tab === 'records' || to.query.tab === 'outbounds')) {
    const { tab, ...query } = to.query
    return { name: tab === 'records' ? 'finished-goods-inbound-records' : 'finished-goods-outbounds', query, replace: true }
  }
  if (hasWorkshopOnlyPlanAccess(authStore) && !authStore.hasPermission('inventory.receive_material')) {
    const workshopRecords = to.name === 'semi-receipt-records' ? 'workshop-semi-receipt-records'
      : to.name === 'finished-goods-inventory' || to.name === 'finished-goods-inbound-records' ? 'workshop-finished-receipt-records' : ''
    if (workshopRecords && canOpenPage(workshopRecords, authStore)) {
      return { name: workshopRecords, query: to.query, replace: true }
    }
  }
  if (to.meta.requiresAuth && !canOpenPage(to.name, authStore)) {
    ElMessage.warning('当前岗位没有此页面的访问权限。')
    return { name: 'home', query: {}, hash: '', replace: true }
  }

  if (to.name === 'home') {
    const notificationQuery = to.query.notification === undefined ? {} : { notification: to.query.notification }
    const user = authStore.user
    if (user?.effective_access?.roles.some(role => role.code === 'WAREHOUSE_KEEPER')) {
      return { name: 'warehouse-workbench', query: notificationQuery }
    }
    if (authStore.isWorkshopDirector && canOpenPage('workshop-workbench', authStore)) {
      return { name: 'workshop-workbench', query: notificationQuery }
    }
    if (!user?.is_superuser && user?.effective_access?.roles.some(role => role.code === 'OUTSOURCING')
      && canOpenPage('sewing-outsourcing-workbench', authStore)) {
      return { name: 'sewing-outsourcing-workbench', query: notificationQuery }
    }
    if (!user?.is_superuser && canOpenPage('merchandiser-workbench', authStore)) {
      return { name: 'merchandiser-workbench', query: notificationQuery }
    }
    if (authStore.hasPermission('production_tasks.view_productiontask')) {
      return { name: 'production-overview', query: notificationQuery }
    }
    if (authStore.user?.is_superuser || authStore.hasAnyPermission([
      'production_scheduling.view_productionschedule',
      'workshop_reporting.view_workreport',
      'inventory.view_finishedgoodsreceipt',
    ])) {
      return { name: 'workshop-workbench', query: notificationQuery }
    }
    if (authStore.hasPermission('procurement.view_purchaseorder')) {
      return { name: 'purchase-workbench', query: notificationQuery }
    }
  }

  approveRouteIdentity(to, authStore)
  return true
})

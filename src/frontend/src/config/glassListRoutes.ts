// 仅独立列表接入公共骨架；详情、编辑和内嵌列表保留各自布局。
export const glassListRouteNames = [
  'material-returns',
  'finance-accounts',
  'finance-subjects',
  'finance-statements',
  'finance-purchase-payables',
  'finance-receipts',
  'inquiries', 'quotations', 'sales-orders', 'tasks',
  'contacts', 'complaints', 'samples', 'sample-inventory', 'sample-outbound', 'sample-loans',
  'products', 'raw-materials', 'product-catalog', 'material-catalog', 'boms',
  'suppliers', 'purchase-orders', 'purchase-tracking', 'purchase-alerts', 'purchase-inbounds', 'purchase-receipt-records', 'purchase-returns', 'purchase-return-records', 'supplier-purchase-sheets', 'purchase-contract-templates',
  'workshop-outsourcing', 'workshop-outsourcing-factories', 'warehouse-outsourcing',
  'production-tasks', 'workshop-scheduling', 'workshop-metalworking-plan', 'workshop-cutting-plan', 'workshop-sewing-plan', 'workshop-assembly-plan',
  'material-issues', 'wage-schemes', 'work-report-days', 'finished-goods-inventory', 'finished-goods-inbound-records', 'finished-goods-outbounds', 'material-inventory', 'material-receipt-records', 'material-outbound-records', 'material-inbound-details', 'material-inbound-records', 'semi-receipt-records',
  'workshop-semi-receipt-records', 'workshop-finished-receipt-records',
  'consumable-management',
  'email-account-settings', 'number-rules', 'master-data-center', 'reference-data-settings', 'production-data', 'employee-list', 'wecom-attendance', 'work-journals',
] as const

export interface MenuItem {
  key: string
  label: string
  to?: { name: string; query?: Record<string, string> }
  openInNewTab?: boolean
  permission?: string
  anyPermissions?: string[]
  allPermissions?: string[]
  available?: boolean
  section?: string
  children?: MenuItem[]
}

function menuSection(section: string, items: MenuItem[]): MenuItem[] {
  return items.map(item => ({ ...item, section }))
}

export const qualitySourcePermissions = {
  PURCHASE: ['inventory.receive_material', 'inventory.quality_confirm_material', 'inventory.view_material_receipt'],
  OUTSOURCING: ['outsourcing.view_outsourcingqualityreceipt', 'outsourcing.confirm_outsourcingqualityreceipt'],
}

export const sidebarMenuItems: MenuItem[] = [
  {
    key: 'workbench', label: '工作台',
    children: [
      { key: 'production-workbench', label: '生产负责人工作台', to: { name: 'production-workbench' }, permission: 'production_tasks.view_productiontask' },
      { key: 'production-overview', label: '生产总览', to: { name: 'production-overview' }, permission: 'production_tasks.view_productiontask' },
      { key: 'workshop-workbench', label: '车间主管工作台', to: { name: 'workshop-workbench' }, anyPermissions: ['production_scheduling.view_productionschedule', 'workshop_reporting.view_workreport', 'inventory.view_finishedgoodsreceipt'] },
      { key: 'purchase-workbench', label: '采购工作台', to: { name: 'purchase-workbench' }, permission: 'procurement.view_purchaseorder' },
      { key: 'sewing-outsourcing-workbench', label: '车缝外协工作台', to: { name: 'sewing-outsourcing-workbench' }, permission: 'outsourcing.view_outsourcingorder' },
      { key: 'merchandiser-workbench', label: '跟单工作台', to: { name: 'merchandiser-workbench' }, permission: 'production_tasks.view_productiontask' },
      { key: 'warehouse-workbench', label: '仓库工作台', to: { name: 'warehouse-workbench' } },
    ],
  },
  {
    key: 'outreach-management',
    label: '获客',
    children: [
      ...menuSection('工作台', [
        { key: 'outreach-workbench', label: '今日工作台', to: { name: 'outreach-workbench' }, permission: 'outreach.view_leadcompany' },
        { key: 'outreach-assistant', label: '业务助手', to: { name: 'outreach-assistant' }, permission: 'outreach.view_assistantthread' },
      ]),
      ...menuSection('找客户', [
        { key: 'outreach-search', label: '全球猎手', to: { name: 'outreach-search' }, permission: 'outreach.view_searchsettings' },
        { key: 'outreach-companies', label: '客户列表', to: { name: 'outreach-companies' }, permission: 'outreach.view_leadcompany' },
      ]),
      ...menuSection('开发信', [
        { key: 'outreach-sequences', label: '开发信审核', to: { name: 'outreach-sequences' }, permission: 'outreach.view_sequence' },
        { key: 'outreach-templates', label: '开发信模板', to: { name: 'outreach-templates' }, permission: 'outreach.view_templateset' },
      ]),
      ...menuSection('邮件', [
        { key: 'outreach-outbound', label: '发送记录', to: { name: 'outreach-outbound' }, permission: 'mailer.view_outboundmessage' },
        { key: 'outreach-inbound', label: '收到的邮件', to: { name: 'outreach-inbound' }, permission: 'outreach.view_inboundlink' },
        { key: 'outreach-suppressions', label: '禁止发送名单', to: { name: 'outreach-suppressions' }, permission: 'mailer.view_suppression' },
      ]),
      ...menuSection('设置', [
        { key: 'outreach-send-settings', label: '发信设置', to: { name: 'outreach-send-settings' }, permission: 'mailer.view_sendsettings' },
        { key: 'outreach-ai-settings', label: '回信和分级', to: { name: 'outreach-ai-settings' }, permission: 'ai_gateway.view_aisettings' },
      ]),
    ],
  },
  {
    key: 'business-purchasing-management',
    label: '采购',
    children: [
      { key: 'biz-workbench', label: '采购工作台', to: { name: 'biz-workbench' }, anyPermissions: ['business_purchasing.view_bizorder', 'business_purchasing.pay_bizpayment'] },
      { key: 'biz-orders', label: '购销订单', to: { name: 'biz-orders' }, permission: 'business_purchasing.view_bizorder' },
      { key: 'biz-samples', label: '样品单', to: { name: 'biz-samples' }, permission: 'business_purchasing.view_bizorder' },
      { key: 'biz-payments', label: '付款', to: { name: 'biz-payments' }, anyPermissions: ['business_purchasing.view_bizorder', 'business_purchasing.pay_bizpayment'] },
      { key: 'biz-suppliers', label: '供应商', to: { name: 'biz-suppliers' }, permission: 'business_purchasing.view_bizsupplier' },
      { key: 'biz-settings', label: '采购设置', to: { name: 'biz-settings' }, permission: 'business_purchasing.manage_bizsettings' },
    ],
  },
  {
    key: 'customer-management',
    label: '客户',
    children: [
      { key: 'customers', label: '客户列表', to: { name: 'customers' }, permission: 'customers.view_customeraccount' },
      { key: 'complaints', label: '客诉管理', to: { name: 'complaints' }, permission: 'customers.view_customercomplaint' },
      { key: 'inquiries', label: '询盘管理', to: { name: 'inquiries' }, permission: 'inquiries.view_inquiry' },
      { key: 'quotations', label: '报价管理', to: { name: 'quotations' }, permission: 'quotations.view_quotation' },
      { key: 'sales-orders', label: '销售订单', to: { name: 'sales-orders' }, permission: 'sales_orders.view_salesorder' },
      { key: 'tasks', label: '任务中心', to: { name: 'tasks' }, permission: 'workflow.view_businesstask' },
      { key: 'analytics', label: '分析中心', permission: 'customers.view_customeraccount' },
    ],
  },
  {
    key: 'sample-management',
    label: '样品',
    children: [
      { key: 'samples', label: '打样申请', to: { name: 'samples' }, permission: 'samples.view_samplerequest' },
      { key: 'sample-library', label: '样品库', to: { name: 'sample-inventory' }, permission: 'samples.view_sampleinventoryline' },
    ],
  },
  {
    key: 'product-management',
    label: '产品',
    children: [
      { key: 'product-catalog', label: '产品管理', to: { name: 'product-catalog' }, permission: 'product_catalog.view_productcatalog' },
      { key: 'material-catalog', label: '原料管理', to: { name: 'material-catalog' }, permission: 'material_catalog.view_materialcatalog' },
    ],
  },
  {
    key: 'production-management',
    label: '生产',
    children: [
      { key: 'production-tasks', label: '生产订单', to: { name: 'production-tasks' }, permission: 'production_tasks.view_productiontask' },
      { key: 'boms', label: 'BOM 管理', to: { name: 'boms' }, permission: 'boms.view_bom' },
    ],
  },
  {
    key: 'procurement-management',
    label: '采购',
    children: [
      { key: 'purchase-orders', label: '采购单', to: { name: 'purchase-orders' }, permission: 'procurement.view_purchaseorder' },
      { key: 'suppliers', label: '供应商', to: { name: 'suppliers' }, permission: 'procurement.view_supplier' },
      { key: 'packaging-purchases', label: '包材采购', to: { name: 'packaging-purchases' }, permission: 'procurement.manage_packagingpurchase' },
      { key: 'purchase-plans', label: '采购计划表', to: { name: 'purchase-plans' }, permission: 'procurement.view_purchaseorder' },
      { key: 'purchase-tracking', label: '采购跟踪', to: { name: 'purchase-tracking' }, anyPermissions: ['procurement.view_purchaseorder', 'procurement.manage_packagingpurchase'] },
      { key: 'purchase-alerts', label: '采购提醒', to: { name: 'purchase-alerts' }, anyPermissions: ['procurement.view_purchaseorder', 'procurement.manage_packagingpurchase'] },
      { key: 'purchase-return-records', label: '退货记录', to: { name: 'purchase-return-records' }, anyPermissions: ['access_control.confirm_purchasereturn', 'procurement.submit_purchaseorder', 'procurement.view_purchaseorder', 'procurement.manage_packagingpurchase'] },
    ],
  },
  {
    key: 'workshop-management',
    label: '车间',
    children: [
      ...menuSection('计划与配置', [
        { key: 'workshop-scheduling', label: '计划排产', to: { name: 'workshop-scheduling' }, permission: 'production_scheduling.view_productionschedule' },
        { key: 'workshop-internal-plan', label: '作业计划', to: { name: 'workshop-metalworking-plan' }, permission: 'production_scheduling.view_productionschedule' },
        { key: 'workshop-material-tracking', label: '材料跟踪', to: { name: 'workshop-material-tracking' }, permission: 'production_scheduling.view_productionschedule' },
        { key: 'workshop-configuration', label: '生产配置', to: { name: 'workshop-configuration' }, anyPermissions: ['workshop_config.view_workshop', 'workshop_config.view_workshopemployee', 'workshop_config.view_operation'] },
      ]),
      ...menuSection('委外跟进', [
        { key: 'workshop-outsourcing', label: '委外加工', to: { name: 'workshop-outsourcing' }, anyPermissions: ['outsourcing.view_outsourcingorder', 'outsourcing.manage_cutpieceprinting'] },
        { key: 'workshop-powder-coating', label: '喷塑收发', to: { name: 'workshop-powder-coating' }, anyPermissions: ['outsourcing.view_outsourcingorder', 'material_issues.view_metalprocessingsource'] },
        { key: 'workshop-outsourcing-movements', label: '外协收发', to: { name: 'workshop-outsourcing-movements' }, anyPermissions: ['outsourcing.view_outsourcingorder', 'outsourcing.manage_cutpieceprinting', 'outsourcing.confirm_dispatch_outsourcingorder', 'outsourcing.confirm_return_outsourcingorder'] },
        { key: 'workshop-sewing-tracking', label: '布面跟踪单', to: { name: 'workshop-sewing-tracking' }, anyPermissions: ['outsourcing.view_outsourcingorder', 'outsourcing.manage_cutpieceprinting'] },
      ]),
      ...menuSection('报工与工价', [
        { key: 'work-report-days', label: '报工记录', to: { name: 'work-report-days' }, allPermissions: ['workshop_reporting.view_workreport'] },
        { key: 'workshop-daily-report', label: '车间日报', to: { name: 'workshop-daily-report' }, anyPermissions: ['material_issues.view_metalprocessingsource', 'workshop_reporting.view_workreport'] },
        { key: 'wage-schemes', label: '工价方案', to: { name: 'wage-schemes' }, permission: 'workshop_reporting.view_wagescheme' },
      ]),
      ...menuSection('交仓记录', [
        { key: 'workshop-semi-receipt-records', label: '半成品入库记录', to: { name: 'workshop-semi-receipt-records' }, allPermissions: ['production_scheduling.view_productionschedule', 'inventory.view_internalsemifinishedreceipt'] },
        { key: 'workshop-finished-receipt-records', label: '成品入库记录', to: { name: 'workshop-finished-receipt-records' }, allPermissions: ['production_scheduling.view_productionschedule', 'inventory.view_finishedgoodsreceipt'] },
      ]),
    ],
  },
  {
    key: 'warehouse-management',
    label: '仓库',
    children: [
      ...menuSection('成品', [
        { key: 'finished-goods-inventory', label: '成品汇总', to: { name: 'finished-goods-inventory' }, permission: 'inventory.view_finishedgoodsreceipt' },
        { key: 'finished-goods-inbound-records', label: '成品入库记录', to: { name: 'finished-goods-inbound-records' }, permission: 'inventory.view_finishedgoodsreceipt' },
        { key: 'finished-goods-outbounds', label: '成品出库记录', to: { name: 'finished-goods-outbounds' }, permission: 'inventory.view_finishedgoodsoutbound' },
      ]),
      ...menuSection('材料', [
        { key: 'material-inventory', label: '材料汇总', to: { name: 'material-inventory' }, permission: 'inventory.view_materialinbound' },
        { key: 'material-receipt-records', label: '材料入库记录', to: { name: 'material-receipt-records' }, anyPermissions: ['inventory.receive_material', 'inventory.quality_confirm_material', 'inventory.view_material_receipt'] },
        { key: 'material-outbound-records', label: '材料出库记录', to: { name: 'material-outbound-records' }, permission: 'inventory.view_material_receipt' },
        { key: 'material-transfers', label: '材料收发', to: { name: 'material-transfers' }, permission: 'inventory.receive_material' },
        { key: 'consumable-management', label: '耗材管理', to: { name: 'consumable-management' }, permission: 'inventory.view_consumable' },
      ]),
      ...menuSection('采购收货', [
        { key: 'purchase-inbounds', label: '采购入库', to: { name: 'purchase-inbounds' }, anyPermissions: ['inventory.receive_material', 'inventory.quality_confirm_material'] },
        { key: 'purchase-receipt-records', label: '品质检验', to: { name: 'purchase-receipt-records' }, anyPermissions: [...qualitySourcePermissions.PURCHASE, ...qualitySourcePermissions.OUTSOURCING] },
        { key: 'purchase-returns', label: '退货明细', to: { name: 'purchase-returns' }, anyPermissions: ['inventory.receive_material', 'inventory.quality_confirm_material'] },
      ]),
      ...menuSection('车间与委外', [
        { key: 'material-issues', label: '车间领料', to: { name: 'material-issues' }, permission: 'material_issues.view_materialissue' },
        { key: 'material-returns', label: '登记退料', to: { name: 'material-returns' }, permission: 'material_issues.review_materialissue' },
        { key: 'semi-receipt-records', label: '车间入库', to: { name: 'semi-receipt-records' }, permission: 'inventory.view_internalsemifinishedreceipt' },
        { key: 'warehouse-outsourcing', label: '委外管理', to: { name: 'warehouse-outsourcing' }, anyPermissions: ['outsourcing.confirm_dispatch_outsourcingorder', 'outsourcing.confirm_return_outsourcingorder'] },
      ]),
    ],
  },
  {
    key: 'finance-management',
    label: '财务',
    children: [
      ...menuSection('基础资料', [
        { key: 'finance-accounts', label: '公司账户信息', to: { name: 'finance-accounts' }, permission: 'finance.view_financeaccount' },
        { key: 'finance-subjects', label: '会计科目', to: { name: 'finance-subjects' }, permission: 'finance.view_accountingsubject' },
      ]),
      ...menuSection('应收与收款', [
        { key: 'finance-statements', label: '应收对账单', to: { name: 'finance-statements' }, permission: 'finance.view_receivablestatement' },
        { key: 'finance-receipts', label: '收款确认', to: { name: 'finance-receipts' }, permission: 'finance.view_receipt' },
      ]),
      ...menuSection('应付与付款', [
        { key: 'finance-purchase-payables', label: '采购应付', to: { name: 'finance-purchase-payables' }, permission: 'finance.view_purchasepayable' },
        { key: 'finance-outsource-payables', label: '外发应付', to: { name: 'finance-outsource-payables' }, permission: 'finance.view_outsourcepayable' },
        { key: 'finance-supplier-ledger', label: '供应商往来明细', to: { name: 'finance-supplier-ledger', query: { view: 'monthly' } }, permission: 'finance.view_supplierledger' },
        { key: 'finance-supplier-payments', label: '供应商付款', to: { name: 'finance-supplier-payments' }, permission: 'finance.view_supplierpayment' },
        { key: 'finance-approval-print', label: '审批单打印', to: { name: 'finance-approval-print' }, permission: 'wecom.print_approval' },
      ]),
    ],
  },
  {
    key: 'employee-management',
    label: '行政',
    children: [
      { key: 'employee-list', label: '员工管理', to: { name: 'employee-list' } },
      { key: 'attendance-workbench', label: '考勤月表', to: { name: 'attendance-workbench' }, permission: 'attendance.view_attendance' },
      { key: 'payroll-profiles', label: '薪资档案', to: { name: 'payroll-profiles' }, permission: 'attendance.view_payroll' },
      { key: 'factory-payroll', label: '工资管理', to: { name: 'factory-payroll' }, permission: 'attendance.view_payroll' },
      { key: 'work-journals', label: '工作日志', to: { name: 'work-journals' }, permission: 'wecom.view_workjournal' },
    ],
  },
  {
    key: 'boards',
    label: '看板',
    children: [
      { key: 'production-line-board', label: '产线大屏', to: { name: 'production-line-board' }, openInNewTab: true },
      { key: 'warehouse-board', label: '仓库大屏', to: { name: 'warehouse-board' }, openInNewTab: true },
      { key: 'production-progress-board', label: '生产进度看板', to: { name: 'production-progress-board' }, openInNewTab: true },
      { key: 'production-board', label: '生产大屏', to: { name: 'production-board' }, openInNewTab: true },
    ],
  },
]

export const settingsMenu = { key: 'settings', label: '配置' }

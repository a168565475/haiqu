import type { PurchaseTrackingRiskCode, PurchaseTrackingTab } from '@/types/purchaseTracking';

export const riskOptions: Record<PurchaseTrackingTab, Array<{ value: PurchaseTrackingRiskCode; label: string }>> = {
  arrival: [
    { value: 'NEAR_DUE', label: '临近交期' },
    { value: 'DUE_TODAY', label: '今天到期' },
    { value: 'OVERDUE', label: '已逾期' },
    { value: 'DELIVERY_UNKNOWN', label: '交期待核对' },
    { value: 'ARRIVAL_UNKNOWN', label: '到货数据待核对' },
    { value: 'CLASSIFICATION_UNKNOWN', label: '分类待核对' },
    { value: 'RETURN_PENDING', label: '退货待处理' },
    { value: 'ENDED', label: '已结束 / 历史' }
  ],
  coverage: [
    { value: 'PURCHASE_OVERDUE', label: '超过最晚采购日' },
    { value: 'PURCHASE_DUE_TODAY', label: '今天须采购' },
    { value: 'BOM_PURCHASE_TIMEOUT', label: 'BOM确认后采购超时' },
    { value: 'PURCHASE_UPCOMING', label: '未到最晚采购日' },
    { value: 'BOM_CONFIRMATION_UNKNOWN', label: 'BOM确认时间待核对' },
    { value: 'SCHEDULE_DATE_UNKNOWN', label: '排产入库日待核对' },
    { value: 'ORDER_DELIVERY_UNKNOWN', label: '订单交期待核对' },
    { value: 'PURCHASE_RULE_UNKNOWN', label: '规则待设置' },
    { value: 'SCHEDULED_UNPURCHASED', label: '已排产未采购' },
    { value: 'SCHEDULED_SHORT', label: '已排产未买足' },
    { value: 'PENDING_PURCHASE', label: '普通待采购' },
    { value: 'DEMAND_UNKNOWN', label: '需求待核对' },
    { value: 'DEMAND_CHANGED', label: '需求变化待核对' }
  ]
};

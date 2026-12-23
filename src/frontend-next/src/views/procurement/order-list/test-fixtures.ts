import type { PurchaseGroup } from '@/types/purchaseGroup';

/** 两项材料、尚未建批次的采购需求；两项都差一点达标，用来检查进度不会显示成 100% */
export function groupFixture(overrides: Partial<PurchaseGroup> = {}): PurchaseGroup {
  return {
    id: 'group-1',
    group_number: 'CGZD-1',
    production_task_id: 'task-1',
    production_task_number_snapshot: 'SC-1',
    sales_order_number_snapshot: 'XS-1',
    customer_name_snapshot: '测试客户',
    batches: [],
    product: {
      product_line_id: 'product-1',
      product_name: '订单产品',
      specification: '180×80',
      material: '铝合金',
      color_card: '色卡A',
      color_name: '深蓝',
      color_code: 'B12',
      order_quantity: '240.0000',
      order_unit: '套'
    },
    order_delivery_date: '2026-11-20',
    progress: {
      status: 'PURCHASING',
      satisfied_line_count: 0,
      line_count: 2,
      lines: [1, 2].map(number => ({
        id: `group-line-${number}`,
        progress_percent: '100.0000',
        is_satisfied: false,
        source_snapshot: { product_name_snapshot: '材料行里的产品名', material_snapshot: '材料材质' }
      }))
    },
    deletion: { can_delete: true, blocked_reason: '' },
    ...overrides
  } as unknown as PurchaseGroup;
}

import type { PurchaseGroupProgressLine } from '@/types/purchaseGroup';
import type { PurchaseOrderSourceLine, PurchaseSetPricing } from '@/types/purchaseOrder';

/** 表格里的一行：来源资料加上采购员填写的内容 */
export interface PurchaseLineDraft extends PurchaseOrderSourceLine {
  batch_source?: PurchaseGroupProgressLine;
  material_color?: string;
  set_pricing?: PurchaseSetPricing | null;
  purchase_group_line_id?: string;
  supplier_id: string | null;
  delivery_date: string;
  actual_bar_count: string;
  actual_purchase_quantity: string;
  unit_price: string;
}

export interface FinalReview {
  /** 按供应商合计 */
  suppliers: Array<{ id: string; name: string; count: number; amount: string }>;
  error: string;
}

export type GridTerm = 'supplier_id' | 'delivery_date';

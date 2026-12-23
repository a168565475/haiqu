import type {
  PurchaseBatchInput,
  PurchaseBatchPageConfirmationInput,
  PurchaseGroupProgressLine
} from '@/types/purchaseGroup';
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

/** 已发出但还没有明确结果的分供应商保存，重试时原样再发 */
export interface PendingSupplierBatch {
  groupId: string;
  groupEtag: string;
  supplierName: string;
  payload: PurchaseBatchInput;
}

export interface SupplierBatchReview {
  groupId: string;
  groupEtag: string;
  supplierName: string;
  lines: PurchaseLineDraft[];
  error: string;
}

export interface FinalBatchReview {
  /** 空表示打样单等不分批次的采购：先建单，再确认 */
  groupId: string;
  etag: string;
  payload: PurchaseBatchPageConfirmationInput;
  /** 本页填写的明细，按供应商合计 */
  additionalSummary: Array<{ supplierId: string; supplier: string; count: number; amount: string }>;
  /** 没填数量或单价、这次不买的明细数 */
  skippedCount: number;
  error: string;
  /** 没收到确认结果时不能关闭或改内容，只能原样重试 */
  uncertain: boolean;
}

export type GridTerm = 'supplier_id' | 'delivery_date';

import type { BomChangeRecord } from './bomChange';
import type { PurchaseGroupProgressLine } from './purchaseGroup';
import type { PurchaseSetPricing } from './purchaseOrder';
import type { PageMeta } from './referenceData';

/** 一样没买、买了一部分、买完或标为已采购 */
export type TaskOrderStatus = 'PENDING' | 'PURCHASING' | 'DONE';
/** OPEN：还没下完单的，等于待采购加采购中，和菜单角标同一批 */
export type TaskOrderFilter = TaskOrderStatus | 'OPEN';
/** 采购说这行有问题的原因 */
export type PurchaseProblemReason = 'QUANTITY' | 'SPECIFICATION' | 'MATERIAL' | 'OTHER';
export type PurchaseSkipReason = 'IN_STOCK' | 'SUPPLIED' | 'BOUGHT_OFFLINE' | 'OTHER';

/** 采购单列表的一行：一张生产任务单 */
export interface TaskOrderRow {
  production_task_id: string;
  task_number: string;
  order_number: string;
  delivery_date: string | null;
  products: {
    product_name: string;
    specification: string;
    color_name: string;
    material: string;
    quantity: string;
    unit_name: string;
  }[];
  status: TaskOrderStatus;
  progress_percent: number;
  ordered_offline: boolean;
}

export interface TaskOrderList {
  data: TaskOrderRow[];
  meta: PageMeta & { open_count: number };
}

/** 已保存的填写内容，填到哪存到哪 */
export interface TaskOrderTerms {
  supplier_id?: string;
  delivery_date?: string;
  actual_purchase_quantity?: string;
  actual_bar_count?: number;
  unit_price?: string;
  set_pricing?: PurchaseSetPricing;
  /** 已经买够又要再买一些 */
  extra?: boolean;
}

export interface TaskOrderLastPurchase {
  supplier_id: string;
  supplier_name: string;
  unit_price: string | null;
  ordered_on: string;
  same_specification: boolean;
}

export interface TaskOrderLine extends PurchaseGroupProgressLine {
  terms: TaskOrderTerms;
  skip_reason: PurchaseSkipReason | '';
  problem_reason: PurchaseProblemReason | '';
  /** 原因加采购写的一句话 */
  problem_text: string;
  is_ordered: boolean;
  blocked_reason: string;
  last_purchase: TaskOrderLastPurchase | null;
}

export interface TaskOrderSupplier {
  purchase_order_id: string;
  order_number: string;
  supplier_id: string | null;
  supplier_name: string;
  line_count: number;
  total_amount: string | null;
  ordered_at: string;
  delivery_date: string | null;
  waiting_line_count: number;
  sheet_id: string | null;
  sheet_status: '' | 'DRAFT' | 'PUBLISHED';
}

export interface TaskOrderProblem {
  bom_id: string;
  bom_line_id: string;
  section_title: string;
  line_number: number;
  name: string;
  product_name: string;
  reason: string;
}

export interface TaskOrderProduct {
  product_line_id: string;
  product_name: string;
  specification: string;
  color_name: string;
  material: string;
  quantity: string;
  unit_name: string;
  bom_id: string | null;
  blocked_reason: string;
}

export interface TaskOrderPage {
  production_task_id: string;
  task_number: string;
  order_number: string;
  delivery_date: string | null;
  group_id: string | null;
  group_number: string;
  closed: '' | 'OFFLINE' | 'COMPLETED';
  can_order: boolean;
  bom_confirmed_at: string | null;
  products: TaskOrderProduct[];
  lines: TaskOrderLine[];
  problem_lines: TaskOrderProblem[];
  /** 这张任务的 BOM 确认后又改过几次，新的在前；不含包材 */
  bom_changes: BomChangeRecord[];
  suppliers: TaskOrderSupplier[];
  placed_order_id?: string;
}

export interface VersionedTaskOrder {
  data: TaskOrderPage;
  etag: string;
}

export interface TaskOrderLineInput {
  id: string;
  supplier_id: string | null;
  delivery_date: string | null;
  actual_purchase_quantity: string | null;
  actual_bar_count: number | null;
  unit_price: string | null;
  set_pricing: PurchaseSetPricing | null;
  extra: boolean;
}

export interface TaskOrderPlaceInput {
  request_id: string;
  currency_id: string;
  lines: TaskOrderLineInput[];
  line_ids: string[];
  publish: boolean;
}

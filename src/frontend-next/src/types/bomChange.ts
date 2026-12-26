/** 已确认的 BOM 改了哪一处 */
export interface BomChange {
  kind: 'ORDER_QUANTITY' | 'ADDED' | 'REMOVED' | 'REPLACED' | 'PURCHASE' | 'USAGE';
  component: string;
  bom_line_id: string;
  section: string;
  name: string;
  /** 品名加规格、颜色；换料、新增、删除时只有品名，全称在改前改后里 */
  material: string;
  packaging: boolean;
  before: string;
  after: string;
  /** 只有采购页有：已经下单的数量和 BOM 差多少 */
  note?: string;
}

/** 一次带改动的再确认 */
export interface BomChangeRecord {
  id: string;
  bom_id: string;
  product_line_id: string;
  product_name: string;
  confirmed_at: string;
  recorded_at: string;
  employee_name: string;
  reason: string;
  changes: BomChange[];
  /** 只有采购页有：上次点“知道了”以后才改的 */
  is_new?: boolean;
}

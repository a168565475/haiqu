/** 采购标了“有问题”、还没解决的一行 */
export interface BomPurchaseFlag {
  bom_line_id: string;
  /** “五金件第 3 行「铆钉」：采购说用量不对。少算了两颗（张三）” */
  message: string;
}

/** 采购实际和 BOM 不一样的一行，不带供应商和单价 */
export interface BomPurchaseResult {
  bom_line_id: string;
  section: string;
  name: string;
  specification: string;
  color: string;
  required: string;
  ordered: string;
  result: string;
}

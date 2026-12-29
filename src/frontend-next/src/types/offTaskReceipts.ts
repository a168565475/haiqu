/** 不在生产任务单里的成品（旧系统的单）入库 */
export interface OffTaskProduct {
  id: string;
  name: string;
  pinyin: string;
  product_code: string;
  item_number: string;
  specification: string;
  unit_id: string | null;
  colors: string[];
}

export interface OffTaskOptions {
  products: OffTaskProduct[];
  units: { id: string; unit_name: string }[];
}

export interface OffTaskLine {
  order_number: string;
  product_catalog_id: string | null;
  product_name: string;
  specification: string;
  actual_color: string;
  unit_id: string;
  received_quantity: number;
  quantity_per_box: number | null;
  location_id: string;
}

export interface OffTaskPayload {
  request_id: string;
  receipt_date: string;
  lines: OffTaskLine[];
}

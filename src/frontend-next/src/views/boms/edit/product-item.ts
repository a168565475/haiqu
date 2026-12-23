import type { BomDetail } from '@/types/bom';
import type { InquiryItem } from '@/types/inquiry';

const text = (value: string | null | undefined) => value || '';
const idOrNull = (value: string | null | undefined) => value || null;

/** 用 BOM 里保存的产品信息填好核对窗口 */
export function productItem(bom: BomDetail | null): InquiryItem {
  const saved = bom ?? ({} as Partial<BomDetail>);
  const snapshot = saved.product_selection_snapshot;
  return {
    product_id: idOrNull(saved.product_master_id),
    product_catalog_id: idOrNull(saved.product_catalog_id),
    product_selection_snapshot: snapshot && Object.keys(snapshot).length ? snapshot : null,
    product_category_id: idOrNull(saved.product_category_id),
    product_category_name: text(saved.product_category_snapshot),
    product_unit_id: idOrNull(saved.product_unit_id),
    product_color_id: idOrNull(saved.product_color_id),
    product_description: text(saved.product_name_snapshot),
    specification: text(saved.specification_snapshot),
    color: text(saved.product_color_snapshot),
    material: text(saved.material_snapshot),
    unit_code: text(saved.product_unit_code_snapshot) || text(saved.product_unit_name),
    unit_name: text(saved.product_unit_name),
    quantity: saved.order_quantity || '0',
    target_unit_price: null,
    target_currency_code: '',
    expected_date: null,
    product_match_status: saved.product_catalog_id || saved.product_master_id ? 'MATCHED' : 'PENDING',
    notes: '',
    product_number_snapshot: text(saved.product_number_snapshot),
    product_code_snapshot: text(saved.product_code_snapshot),
    item_number_snapshot: text(saved.item_number_snapshot)
  };
}

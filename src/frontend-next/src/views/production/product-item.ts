import type { InquiryItem } from '@/types/inquiry';

/** 产品资料窗口的空白内容 */
export const emptyItem = (): InquiryItem => ({
  product_id: null,
  product_category_id: null,
  product_unit_id: null,
  product_color_id: null,
  product_description: '',
  specification: '',
  color: '',
  material: '',
  quantity: '1',
  unit_code: '',
  target_unit_price: '',
  target_currency_code: 'CNY',
  expected_date: null,
  product_match_status: 'PENDING',
  notes: ''
});

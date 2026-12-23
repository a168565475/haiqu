import type { MaterialIssueProduct, MaterialRequirement } from '@/types/materialIssue';

/** 虚构的领料样例，领料表单和领料单详情的用例共用 */
export const semi: MaterialRequirement = {
  stock_mode: 'PUBLIC_V2',
  requirement_id: 'receiving-bom-line',
  stock_item_id: 'pool-1',
  line_type: 'SEMI',
  section_code: 'SEMI',
  material_number: 'SEMI-1',
  material_name: '前脚管',
  material: '铁',
  specification: '20mm',
  color: '黑色',
  unit: '支',
  required_quantity: '100',
  internal_issued_quantity: '20',
  outsourcing_issued_quantity: '0',
  pending_issue_quantity: '10',
  order_remaining: '70',
  available_stock: '200',
  max_issue_quantity: '70',
  bom_version: 1,
  validation_errors: [],
  completed_craft: '喷塑',
  warehouse_zone: '半成品仓 / 一楼'
};
export const product: MaterialIssueProduct = {
  id: 'product-1',
  product_number: 'P001',
  product_name: '折叠椅',
  specification: '',
  color: '黑色',
  quantity: '100',
  unit: '套',
  image_file_id: null
};
export const carton: MaterialRequirement = {
  ...semi,
  line_type: 'RAW',
  section_code: 'PACKAGING',
  material_name: '外箱',
  specification: '30 × 40',
  requirement_id: 'actual-carton',
  stock_item_id: 'carton-stock',
  unit: '个',
  conversion_snapshot: { kind: 'CATALOG', integer_required: true }
};
export const metalPipe: MaterialRequirement = {
  ...semi,
  requirement_id: 'pipe',
  line_type: 'RAW',
  section_code: 'PROFILE',
  material_name: '方管',
  unit: '支',
  required_quantity: '60',
  internal_issued_quantity: '6',
  pending_issue_quantity: '6',
  order_remaining: '48',
  available_stock: '54',
  max_issue_quantity: '48',
  conversion_snapshot: { kind: 'PIPE', pieces_per_bar: 6, raw_bar_length_m: '3.05', cutting_length_mm: 500 }
};
export function detail(stockMode: 'PUBLIC_V2' | null = 'PUBLIC_V2') {
  return {
    id: 'issue-1',
    stock_mode: stockMode || undefined,
    issue_number: '领料-001',
    status: 'DRAFT',
    status_display: '草稿',
    production_task: { id: 'task-1', task_number: '生产001', customer_name: '客户' },
    product,
    workshop: { id: 'workshop-1', name: '装配车间' },
    recipient: { id: 'recipient-1', name: '领料人' },
    issue_at: '2026-09-28T09:00:00+08:00',
    remark: '',
    line_count: 1,
    created_by: { id: 'employee-1', name: '制单人' },
    audit_events: [],
    lines: [
      { ...semi, stock_mode: stockMode || undefined, id: 'line-1', requested_quantity: '5', issued_quantity: null }
    ]
  };
}

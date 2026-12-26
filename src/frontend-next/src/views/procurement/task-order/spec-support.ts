import type { BomChangeRecord } from '@/types/bomChange';
import type { TaskOrderLine, TaskOrderPage } from '@/types/taskOrder';

/** 采购单页面用例的数据：两行五金，第一行以前买过 */
export function lineFixture(number: number, changes: Partial<TaskOrderLine> = {}): TaskOrderLine {
  return {
    id: `line-${number}`,
    line_number: number,
    source_bom_line_id_snapshot: `bom-line-${number}`,
    product_line_id_snapshot: 'product-1',
    required_quantity: '100.0000',
    source_unit_text: '个',
    purchased_quantity: '0.0000',
    remaining_purchase_quantity: '100.0000',
    accepted_quantity: '0.0000',
    progress_percent: '0.0000',
    is_satisfied: false,
    compatibility_issues: [],
    source_snapshot: {
      section_type_snapshot: 'ACCESSORY',
      section_title_snapshot: '五金类',
      category_snapshot: '五金',
      material_snapshot: '',
      part_name_snapshot: `螺丝${number}`,
      specification_snapshot: 'M6',
      raw_material_snapshot: '',
      material_attributes_snapshot: {},
      source_unit_text: '个',
      quantity_parse_status: 'READY',
      calculation_snapshot: {},
      source_contributions: [
        {
          bom_id: 'bom-1',
          bom_line_id: `bom-line-${number}`,
          product_line_id: 'product-1',
          product_name: '折叠椅',
          product_color: '黑',
          required_quantity: '100.0000',
          source_unit_text: '个'
        }
      ]
    },
    terms: {},
    skip_reason: '',
    problem_reason: '',
    problem_text: '',
    is_ordered: false,
    blocked_reason: '',
    last_purchase: null,
    ...changes
  } as unknown as TaskOrderLine;
}

export const lastPurchase = {
  supplier_id: 'supplier-1',
  supplier_name: '甲五金厂',
  unit_price: '0.0300',
  ordered_on: '2026-12-03',
  same_specification: true
};

export function pageFixture(changes: Partial<TaskOrderPage> = {}): TaskOrderPage {
  return {
    production_task_id: 'task-1',
    task_number: 'RW-2601',
    order_number: 'XS-1',
    delivery_date: '2027-01-20',
    group_id: 'group-1',
    group_number: 'CGZD-1',
    closed: '',
    can_order: true,
    bom_confirmed_at: '2026-12-23T08:00:00+08:00',
    products: [
      {
        product_line_id: 'product-1',
        product_name: '折叠椅',
        specification: '50*50*90',
        color_name: '黑',
        material: '铁',
        quantity: '1200.0000',
        unit_name: '把',
        bom_id: 'bom-1',
        blocked_reason: ''
      }
    ],
    lines: [lineFixture(1, { last_purchase: lastPurchase }), lineFixture(2)],
    problem_lines: [],
    bom_changes: [],
    suppliers: [],
    ...changes
  };
}

export function bomChangeFixture(changes: Partial<BomChangeRecord> = {}): BomChangeRecord {
  return {
    id: 'change-1',
    bom_id: 'bom-1',
    product_line_id: 'product-1',
    product_name: '折叠椅 黑',
    confirmed_at: '2026-12-27T09:00:00+08:00',
    recorded_at: '2026-12-27T09:00:00.123456+08:00',
    employee_name: '张工',
    reason: '客户改结构',
    changes: [
      {
        kind: 'USAGE',
        component: 'c1',
        bom_line_id: 'bom-line-1',
        section: '五金件',
        name: '螺丝1',
        material: '螺丝1 M6',
        packaging: false,
        before: '每件 2 个',
        after: '每件 3 个',
        note: '100 个，还差 50 个'
      }
    ],
    is_new: true,
    ...changes
  };
}

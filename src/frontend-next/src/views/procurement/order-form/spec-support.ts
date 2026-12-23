import { proxyRefs } from 'vue';
import type { ShallowUnwrapRef } from 'vue';
import { flushPromises, mount } from '@vue/test-utils';
import type { ComponentMountingOptions, VueWrapper } from '@vue/test-utils';
import ElementPlus from 'element-plus';
import type { PurchaseGroup } from '@/types/purchaseGroup';
import type { OrderForm } from './use-order-form';
import OrderFormPage from './index.vue';

/** 用例共用：打开采购填写页，并取到页面里的状态和方法 */
export type FormPage = ShallowUnwrapRef<OrderForm>;

interface MountOptions {
  attachTo?: HTMLElement;
  stubs?: Record<string, unknown>;
  config?: NonNullable<ComponentMountingOptions<unknown>['global']>['config'];
}

export async function mountForm({ attachTo, stubs = { ElDatePicker: true }, config }: MountOptions = {}) {
  const wrapper: VueWrapper = mount(OrderFormPage, {
    attachTo,
    global: { plugins: [ElementPlus], stubs: stubs as Record<string, boolean>, config }
  });
  await flushPromises();
  const { page } = wrapper.vm as unknown as { page: OrderForm };
  return { wrapper, page: proxyRefs(page) };
}

/** 底部固定栏里的主按钮：第一步是“下一步”，填写时是“确认采购” */
export function nextButton(wrapper: VueWrapper) {
  const button = wrapper.findAll('footer button').find(item => /^(下一步|确认采购)/.test(item.text()));
  if (!button) throw new Error('底部没有主按钮');
  return button;
}

export const groupFixture = (): PurchaseGroup => ({
  id: 'group-1',
  group_number: 'CGZD-1',
  production_task_id: 'task-1',
  product_line_id_snapshot: 'product-1',
  source_bom_id_snapshot: 'bom-1',
  production_task_number_snapshot: 'SC-1',
  sales_order_number_snapshot: 'XS-1',
  customer_name_snapshot: '测试客户',
  source_revision: 'source-v1',
  compatibility_issues: [],
  created_at: '',
  updated_at: '',
  batches: [],
  product: {
    product_line_id: 'product-1',
    product_name: '订单产品',
    specification: '180×80',
    material: '铝合金',
    color_card: '色卡A',
    color_name: '深蓝',
    color_code: 'B12',
    order_quantity: '240.0000',
    order_unit: '套'
  },
  order_delivery_date: '2026-11-20',
  progress: {
    status: 'PURCHASING',
    satisfied_line_count: 0,
    line_count: 2,
    lines: [1, 2].map(number => ({
      id: `group-line-${number}`,
      line_number: number,
      source_bom_line_id_snapshot: `line-${number}`,
      product_line_id_snapshot: 'product-1',
      required_quantity: '100.0000',
      source_unit_text: '个',
      purchased_quantity: '150.0000',
      accepted_quantity: '99.9999',
      in_progress_quantity: '50.0001',
      in_progress_bar_count: null,
      progress_percent: '100.0000',
      is_satisfied: false,
      compatibility_issues: [],
      source_snapshot: {
        bom_id: 'bom-1',
        bom_line_id: `line-${number}`,
        source_bom_line_id_snapshot: `line-${number}`,
        product_line_id_snapshot: 'product-1',
        bom_number_snapshot: 'BOM-1',
        product_number_snapshot: 'P-1',
        product_code_snapshot: 'P-1',
        product_name_snapshot: '产品',
        product_specification_snapshot: '',
        section_type_snapshot: 'ACCESSORY',
        section_title_snapshot: '辅料',
        category_snapshot: '辅料',
        material_snapshot: '辅料',
        part_name_snapshot: `材料${number}`,
        specification_snapshot: '规格',
        raw_material_snapshot: `YL-${number}`,
        material_attributes_snapshot: {},
        required_quantity: '100',
        source_quantity_field: 'quantity',
        source_quantity_text: '100',
        source_unit_text: '个',
        quantity_parse_status: 'READY',
        calculation_snapshot: {}
      }
    }))
  }
});
export const options = () => ({
  production_tasks: [],
  suppliers: [{ id: 'supplier-1', supplier_number: 'S1', supplier_name: '供应商', supplier_categories: ['AUXILIARY'] }],
  currencies: [{ id: 'cny', code: 'CNY', name: '人民币', symbol: '¥' }],
  default_currency_id: 'cny'
});
export const purchase = () => ({
  id: 'batch-1',
  order_number: 'CGDD-1',
  status: 'DRAFT',
  purchase_group_id: 'group-1',
  batch_number: 1,
  batch_type: 'NORMAL',
  currency_code: 'CNY',
  lines: [],
  product_summary: [],
  supplier_summary: [],
  inbounds: [],
  returns: [],
  completion: {},
  created_at: ''
});

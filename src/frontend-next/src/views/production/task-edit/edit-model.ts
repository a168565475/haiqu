import { isAxiosError } from 'axios';
import { multiplyAmount4 } from '@/utils/salesCny';
import type { InquiryItem } from '@/types/inquiry';
import type {
  ProductionTask,
  ProductionTaskOptions,
  ProductionTaskProduct,
  ProductionTaskProductInput
} from '@/types/productionTask';
import { emptyItem } from '../product-item';

export interface EditableProduct {
  id: string;
  productName: string;
  productCode: string;
  specification: string;
  colorLabel: string;
  quantity: string;
  originalQuantity: string;
  unitName: string;
  /** 产品来自销售订单：只能调数量 */
  sourceLocked: boolean;
  unitPriceCny: string;
  lineAmountCny: string;
  payload: ProductionTaskProductInput;
  /** 打开页面时的内容；新加的产品为空 */
  originalPayload: string;
  maxQuantity?: number | null;
  deletionReason: string;
  isCny: boolean;
}

export type TaxRate = 3 | 5 | 7 | null;

export const newForm = () => ({
  task_number: '',
  salesperson_id: '',
  order_date: '',
  includes_tax: false,
  tax_rate: null as TaxRate,
  order_tolerance_percent: '0',
  is_repeat_order: false,
  preproduction_sample_required: false,
  delivery_method: 'SINGLE' as 'SINGLE' | 'SPLIT',
  planned_start_date: '',
  planned_end_date: '',
  production_priority: 'NORMAL' as 'URGENT' | 'HIGH' | 'NORMAL' | 'LOW',
  production_batch_number: '',
  delivery_date: '',
  follower_ids: [] as string[],
  special_requirements_html: ''
});
export type EditForm = ReturnType<typeof newForm>;

/** 逐个比较的普通字段。交期、跟单员、生产要求、产品另有比较规则 */
export const plainFields = {
  task_number: '生产任务单号',
  salesperson_id: '业务员',
  order_date: '下单日期',
  includes_tax: '含税',
  tax_rate: '税率',
  order_tolerance_percent: '订单误差',
  is_repeat_order: '返单',
  preproduction_sample_required: '产前样',
  delivery_method: '交货方式',
  planned_start_date: '计划开工',
  planned_end_date: '计划完工',
  production_priority: '优先级',
  production_batch_number: '生产批号'
} as const;
export type PlainField = keyof typeof plainFields;

/** 来自销售订单时由订单决定、这里不能改的字段 */
export const orderOwnedFields: PlainField[] = ['salesperson_id', 'order_date', 'preproduction_sample_required'];
/** 只能改这几项时属于“仅调整计划”，保存后不改变任务状态 */
export const planFields = ['planned_start_date', 'planned_end_date', 'production_priority', 'follower_ids'];

export const copy = <Value>(value: Value): Value => JSON.parse(JSON.stringify(value)) as Value;

export function productPayload(row: ProductionTaskProduct, quantity: string): ProductionTaskProductInput {
  return {
    client_key: row.id,
    product_id: row.product_id,
    product_catalog_id: row.product_catalog_id || null,
    product_selection: null,
    product_color_id: row.product_color_id ?? null,
    product_category_id: row.product_category_id ?? null,
    color_code: row.color_code,
    quantity,
    unit_id: row.unit_id,
    currency_id: row.currency_id,
    unit_price: row.unit_price,
    exchange_rate: row.exchange_rate,
    exchange_rate_record_id: row.exchange_rate_record_id,
    customer_product_name: row.customer_product_name || row.product_name,
    customer_specification: row.customer_specification || row.specification,
    customer_color: row.customer_color ?? row.color_name,
    material: row.material || '',
    special_requirements: row.special_requirements || '',
    packaging_method: row.packaging_method || '',
    retained_image_ids: (row.images || []).map(item => item.id),
    details: row.details.map(detail => ({
      client_key: detail.id,
      template_key: detail.template_key,
      detail_type: detail.detail_type,
      category_label: detail.category_label,
      is_selected: detail.is_selected,
      description: detail.description
    }))
  };
}

/** 人民币单价和金额统一成四位小数的字符串，避免数字和文字比较时误判为已修改 */
export function normalizeAmounts(row: ProductionTaskProduct): ProductionTaskProduct {
  const unitPrice = multiplyAmount4(row.local_unit_price, 1);
  const lineAmount = multiplyAmount4(row.local_total_amount, 1);
  if (unitPrice === null || lineAmount === null) {
    throw new Error('产品人民币金额无效，请重新加载或联系管理员。');
  }
  return { ...row, local_unit_price: unitPrice, local_total_amount: lineAmount };
}

export function toEditable(row: ProductionTaskProduct, task: ProductionTask): EditableProduct {
  const quantity = String(row.quantity);
  const payload = productPayload(row, quantity);
  return {
    id: row.id,
    productName: row.customer_product_name || row.product_name,
    productCode: row.item_number || '',
    specification: row.specification_display || row.customer_specification || row.specification,
    colorLabel: [row.customer_color || row.color_name, row.color_code].filter(Boolean).join(' / ') || '未设置颜色',
    quantity,
    originalQuantity: quantity,
    unitName: row.product_selection_snapshot?.unit_name || row.unit_name || row.unit_code,
    sourceLocked: Boolean(row.source_delivery_batch_line_id || task.sales_order_id),
    unitPriceCny: row.local_unit_price,
    lineAmountCny: row.local_total_amount,
    isCny: row.currency_code === 'CNY',
    payload,
    originalPayload: JSON.stringify(payload),
    maxQuantity: row.max_production_quantity,
    deletionReason: row.deletion_blocked_reason || ''
  };
}

export function toForm(task: ProductionTask): EditForm {
  return {
    task_number: task.task_number,
    salesperson_id: task.salesperson?.id || '',
    order_date: task.order_date,
    includes_tax: task.includes_tax ?? false,
    tax_rate: task.tax_rate ?? null,
    order_tolerance_percent: task.order_tolerance_percent || '0',
    is_repeat_order: task.is_repeat_order ?? false,
    preproduction_sample_required: task.preproduction_sample_required ?? false,
    delivery_method: task.delivery_method,
    planned_start_date: task.planned_start_date || '',
    planned_end_date: task.planned_end_date || '',
    production_priority: task.production_priority || 'NORMAL',
    production_batch_number: task.production_batch_number || '',
    delivery_date: task.delivery_date,
    follower_ids: task.followers.map(item => item.id),
    special_requirements_html: task.special_requirements_html || ''
  };
}

function unitCode(
  row: EditableProduct,
  saved: ProductionTaskProduct | undefined,
  options: ProductionTaskOptions | null
) {
  const { product_selection: selection, unit_id: unitId } = row.payload;
  const unit = options?.units.find(item => item.id === unitId);
  return selection?.draft?.unit_name || saved?.unit_code || unit?.unit_code || row.unitName;
}

/** 产品资料窗口需要的初始内容 */
export function toEditorItem(
  row: EditableProduct | undefined,
  task: ProductionTask,
  options: ProductionTaskOptions | null
): InquiryItem {
  if (!row) return emptyItem();
  const { payload } = row;
  const saved = task.products.find(product => product.id === row.id);
  const catalogProduct = options?.products.find(product => product.id === payload.product_id);
  return {
    ...emptyItem(),
    id: row.id,
    product_id: payload.product_id,
    product_catalog_id: payload.product_catalog_id || null,
    product_selection: payload.product_selection || null,
    product_selection_snapshot: saved?.product_selection_snapshot || null,
    product_category_id: payload.product_category_id,
    product_unit_id: payload.unit_id,
    product_color_id: payload.product_color_id,
    product_image_id: payload.retained_image_ids[0] || null,
    product_description: row.productName,
    item_number_snapshot: row.productCode,
    specification: row.specification,
    color: payload.customer_color || '',
    material: payload.material || '',
    quantity: row.quantity,
    unit_code: unitCode(row, saved, options),
    target_unit_price: row.unitPriceCny,
    notes: payload.special_requirements,
    product_number_snapshot: catalogProduct?.product_number || saved?.product_number || ''
  };
}

const parse = (html: string) => new DOMParser().parseFromString(html, 'text/html').body;

/** 编辑器清空后会留下空段落，按没有内容处理 */
export function normalizedRequirementsHtml(value: string): string {
  const html = value.trim();
  if (!html) return '';
  const body = parse(html);
  const text = (body.textContent || '').replace(/[\u00A0\u200B\uFEFF]/g, '').trim();
  return text || body.querySelector('img, video, audio, iframe, hr, input, table') ? html : '';
}

/** 旧数据可能是纯文字，编辑器打开时会自动包一层段落，这不算修改 */
export function sameRequirementsHtml(currentValue: string, originalValue: string): boolean {
  const current = normalizedRequirementsHtml(currentValue);
  const original = normalizedRequirementsHtml(originalValue);
  if (current === original) return true;
  if (!original || parse(original).childElementCount > 0) return false;
  const body = parse(current);
  const paragraph = body.firstElementChild;
  return (
    body.childNodes.length === 1 &&
    paragraph?.tagName === 'P' &&
    paragraph.attributes.length === 0 &&
    paragraph.childNodes.length === 1 &&
    paragraph.firstChild?.nodeType === Node.TEXT_NODE &&
    paragraph.textContent === original
  );
}

/** 后端要求先选 BOM 处理方式时，会返回一次性确认码 */
export function bomConfirmationToken(error: unknown) {
  if (!isAxiosError(error) || error.response?.status !== 409) return '';
  const data = error.response.data as { error?: { code?: string; meta?: { confirmation_token?: string } } };
  return data.error?.code === 'BOM_SYNC_CONFIRMATION_REQUIRED' ? data.error.meta?.confirmation_token || '' : '';
}

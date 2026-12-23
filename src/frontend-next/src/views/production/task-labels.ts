import type { ProductionTaskProduct } from '@/types/productionTask';

export const priorityLabels = { URGENT: '紧急', HIGH: '高', NORMAL: '普通', LOW: '低' } as const;
export const priorityOptions = Object.entries(priorityLabels).map(([value, label]) => ({ value, label }));
export const deliveryMethodLabels = { SINGLE: '一次交货', SPLIT: '分批交货' } as const;
export const taxRates = [3, 5, 7] as const;

export const productTitle = (product: ProductionTaskProduct) =>
  product.customer_product_name || product.product_name || '未命名产品';
export const productColor = (product: ProductionTaskProduct) =>
  product.customer_color || product.color_name || product.color_code || '';
export const productSpecification = (product: ProductionTaskProduct) =>
  product.specification_display || product.customer_specification || product.specification || '';
export const productUnit = (product: ProductionTaskProduct) => product.unit_name || product.unit_code || '单位未知';

/** 富文本转成一段纯文字 */
export function plainText(html: string | null | undefined) {
  if (!html) return '';
  const { body } = new DOMParser().parseFromString(html, 'text/html');
  return (body.textContent || '').replace(/\s+/g, ' ').trim();
}

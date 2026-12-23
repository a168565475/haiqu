import { importImageUrl } from '@/api/productionTaskImports';
import { importedBoolean, importedText } from '@/utils/productionTaskImport';
import type { ProductEntryDraft } from '@/types/productCatalog';
import type { ProductionTaskDetailInput } from '@/types/productionTask';
import type { ImportPayload, ProductionTaskImport } from '@/types/productionTaskImport';
import { copy } from '../task-edit/edit-model';
import { emptyItem } from '../product-item';
import type { ManualProduct, Plan } from './create-model';

export interface ImportedForm {
  taskNumberSuffix: string;
  plan: Partial<Plan>;
  products: ManualProduct[];
}

const withoutPrefix = (taskNumber: string) => taskNumber.replace(/^HT/, '');

/** 上次核对后保存过的内容，原样恢复 */
function fromReview(record: ProductionTaskImport, stored: ImportPayload): ImportedForm {
  return {
    taskNumberSuffix: withoutPrefix(stored.task_number),
    plan: {
      followerIds: [...stored.follower_ids],
      deliveryDate: stored.delivery_date,
      salespersonId: stored.salesperson_id,
      orderDate: stored.order_date,
      preproductionSample: stored.preproduction_sample_required,
      includesTax: stored.includes_tax,
      taxRate: stored.tax_rate as Plan['taxRate'],
      tolerance: stored.order_tolerance_percent,
      isRepeat: stored.is_repeat_order,
      deliveryMethod: stored.delivery_method,
      plannedStartDate: stored.planned_start_date || '',
      plannedEndDate: stored.planned_end_date || '',
      productionPriority: stored.production_priority || 'NORMAL',
      productionBatchNumber: stored.production_batch_number || ''
    },
    products: stored.products.map(row => {
      const imageId = record.review.selected_images?.[row.client_key];
      return {
        key: row.client_key,
        details: row.details,
        file: null,
        preview: imageId ? importImageUrl(record.id, imageId) : '',
        packagingMethod: row.packaging_method,
        item: {
          ...emptyItem(),
          product_id: row.product_id,
          product_catalog_id: row.product_catalog_id,
          product_selection: row.product_selection,
          product_category_id: row.product_category_id,
          product_color_id: row.product_color_id,
          product_unit_id: row.unit_id,
          product_description: row.customer_product_name || '',
          specification: row.customer_specification || '',
          color: row.customer_color || '',
          material: row.material || '',
          quantity: row.quantity,
          target_unit_price: row.unit_price,
          notes: row.special_requirements
        }
      };
    })
  };
}

type ExtractedProduct = NonNullable<ProductionTaskImport['extraction']['products']>[number];

function extractedProduct(
  product: ExtractedProduct,
  record: ProductionTaskImport,
  details: ProductionTaskDetailInput[]
): ManualProduct {
  const field = product.fields;
  const units = record.matching.products?.[product.line_key]?.units || [];
  // 只有唯一匹配时才自动选单位，有歧义留给人选
  const unit = units.length === 1 ? units[0] : null;
  const draft: ProductEntryDraft = {
    category_id: null,
    category_name: '',
    name_id: null,
    name: importedText(field.product_name),
    item_number: '',
    specification: importedText(field.specification),
    product_code: '',
    unit_id: unit?.id || null,
    unit_name: unit?.name || importedText(field.unit_text),
    color_id: null,
    color_name: importedText(field.color),
    material: importedText(field.material),
    sources: {
      category_name: 'typed',
      name: 'typed',
      item_number: 'typed',
      specification: 'typed',
      product_code: 'typed',
      unit_name: unit ? 'selected' : 'typed',
      color_name: 'typed',
      material: 'typed'
    }
  };
  return {
    key: product.line_key,
    file: null,
    preview: '',
    details,
    packagingMethod: importedText(field.packaging_requirements),
    item: {
      ...emptyItem(),
      product_description: draft.name,
      specification: draft.specification,
      color: draft.color_name,
      material: draft.material,
      quantity: importedText(field.quantity),
      target_unit_price: importedText(field.unit_price_cny),
      product_unit_id: unit?.id || null,
      product_selection: { draft },
      notes: importedText(field.production_requirements)
    }
  };
}

const onlyId = (rows?: Array<{ id: string }>) => (rows?.length === 1 ? rows[0].id : '');

/** 首次导入，按识别结果预填 */
function fromExtraction(record: ProductionTaskImport, newDetails: () => ProductionTaskDetailInput[]): ImportedForm {
  const fields = record.extraction.fields || {};
  const taxRate = importedText(fields.tax_rate);
  const followerId = onlyId(record.matching.followers);
  return {
    taskNumberSuffix: withoutPrefix(importedText(fields.task_number_suggestion)),
    plan: {
      orderDate: importedText(fields.order_date),
      deliveryDate: importedText(fields.delivery_date),
      salespersonId: onlyId(record.matching.salespersons),
      followerIds: followerId ? [followerId] : [],
      includesTax: importedBoolean(fields.includes_tax),
      taxRate: (taxRate ? Number(taxRate) : null) as Plan['taxRate'],
      tolerance: importedText(fields.order_tolerance_percent),
      isRepeat: importedBoolean(fields.is_repeat_order),
      preproductionSample: importedBoolean(fields.preproduction_sample_required),
      deliveryMethod: (importedText(fields.delivery_method) || 'SINGLE') as Plan['deliveryMethod']
    },
    products: (record.extraction.products || []).map(product => extractedProduct(product, record, newDetails()))
  };
}

export function importedForm(record: ProductionTaskImport, newDetails: () => ProductionTaskDetailInput[]) {
  return record.review.payload ? fromReview(record, copy(record.review.payload)) : fromExtraction(record, newDetails);
}

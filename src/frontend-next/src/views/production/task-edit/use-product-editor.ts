import { computed, onBeforeUnmount, ref } from 'vue';
import type { Ref } from 'vue';
import { ElMessage } from 'element-plus';
import { productionTaskBusinessFileUrl } from '@/api/productionTasks';
import { createClientUuid } from '@/utils/clientUuid';
import type { InquiryItem } from '@/types/inquiry';
import type { ProductionTask, ProductionTaskOptions, ProductionTaskProductInput } from '@/types/productionTask';
import { emptyItem } from '../product-item';
import { copy, toEditorItem } from './edit-model';
import type { EditableProduct } from './edit-model';

export interface ProductConfirmation {
  item: InquiryItem;
  imageChanged: boolean;
  imageFile: File | null;
  removeImage: boolean;
}

interface Context {
  task: Ref<ProductionTask | null>;
  options: Ref<ProductionTaskOptions | null>;
  products: Ref<EditableProduct[]>;
  /** 产品能否增删和修改资料 */
  editable: () => boolean;
}

const IMAGE_TYPES = ['image/jpeg', 'image/png', 'image/webp'];
const MAX_IMAGE_BYTES = 10 * 1024 * 1024;

function itemProblem(item: InquiryItem) {
  const price = String(item.target_unit_price ?? '').trim();
  if (!/^[1-9]\d*$/.test(String(item.quantity))) return '生产数量必须是大于0的整数。';
  if (!price || !Number.isFinite(Number(price)) || Number(price) < 0) return '请填写正确的人民币单价。';
  return '';
}

/** 产品资料窗口确认的内容中，直接对应提交字段的部分 */
const itemPayload = (item: InquiryItem) => ({
  product_id: item.product_id || null,
  product_catalog_id: item.product_catalog_id || null,
  product_selection: item.product_selection || null,
  product_category_id: item.product_category_id || null,
  product_color_id: item.product_color_id || null,
  customer_product_name: item.product_description,
  customer_specification: item.specification,
  customer_color: item.color,
  material: item.material,
  quantity: String(item.quantity),
  unit_price: String(item.target_unit_price),
  exchange_rate: '1.00000000',
  special_requirements: item.notes
});

const confirmedRow = (
  old: EditableProduct | undefined,
  item: InquiryItem,
  payload: ProductionTaskProductInput
): Omit<EditableProduct, 'unitName'> => ({
  id: payload.client_key,
  productName: item.product_description,
  productCode: item.item_number_snapshot || '',
  specification: item.specification,
  colorLabel: item.color,
  quantity: payload.quantity,
  originalQuantity: old?.originalQuantity || '',
  sourceLocked: false,
  unitPriceCny: payload.unit_price,
  lineAmountCny: old?.lineAmountCny || '',
  isCny: true,
  payload,
  originalPayload: old?.originalPayload || '',
  deletionReason: old?.deletionReason || ''
});

/** 产品资料窗口：新增、修改、移除产品，以及待上传的图片 */
export function useProductEditor({ task, options, products, editable }: Context) {
  const productFiles = ref<Record<string, File[]>>({});
  const detailFiles = ref<Record<string, File | null>>({});
  const productPreviews = ref<Record<string, string>>({});

  const editorVisible = ref(false);
  const editingId = ref('');
  const editorItem = ref<InquiryItem>(emptyItem());
  const editorDetails = ref<ProductionTaskProductInput['details']>([]);
  const editorDetailFiles = ref<Record<string, File | null>>({});
  const editingProduct = computed(() => products.value.find(row => row.id === editingId.value));

  function forgetPreview(id: string) {
    if (productPreviews.value[id]) URL.revokeObjectURL(productPreviews.value[id]);
    Reflect.deleteProperty(productPreviews.value, id);
  }
  onBeforeUnmount(() => Object.keys(productPreviews.value).forEach(forgetPreview));

  function imageUrl(row: EditableProduct) {
    const saved = row.payload.retained_image_ids[0];
    if (productPreviews.value[row.id]) return productPreviews.value[row.id];
    return saved && task.value ? productionTaskBusinessFileUrl(task.value.id, saved) : '';
  }

  const templateDetails = () =>
    (options.value?.detail_template || []).map(detail => ({
      client_key: createClientUuid(),
      template_key: detail.key,
      detail_type: detail.type,
      category_label: detail.category,
      is_selected: false,
      description: ''
    }));

  function editProduct(row?: EditableProduct) {
    if (!task.value || !editable()) return;
    if (row && !row.isCny) {
      ElMessage.warning('历史外币产品保留冻结价格，仅支持调整数量和要求。');
      return;
    }
    editingId.value = row?.id || '';
    editorDetails.value = row ? copy(row.payload.details) : templateDetails();
    editorDetailFiles.value = { ...detailFiles.value };
    editorItem.value = toEditorItem(row, task.value, options.value);
    editorVisible.value = true;
  }

  function setMainImage(id: string, file: File | null) {
    productFiles.value[id] = file ? [file] : [];
    forgetPreview(id);
    if (file) productPreviews.value[id] = URL.createObjectURL(file);
  }

  /** 单位、币种齐全才能确认；手工录入的单位以填写的名称为准 */
  function resolveUnit(item: InquiryItem) {
    const draft = item.product_selection?.draft;
    const unit = options.value?.units.find(row =>
      item.product_unit_id ? row.id === item.product_unit_id : row.unit_code === item.unit_code
    );
    const name = draft?.unit_name.trim() || unit?.unit_name || '';
    return name ? { id: (draft ? draft.unit_id : unit?.id) || null, name } : null;
  }

  /** 已有待上传主图时，只替换待上传文件，不能再次移除保留的附图 */
  function retainedImages(old: EditableProduct | undefined, imageChanged: boolean) {
    const retained = old?.payload.retained_image_ids || [];
    const replacesSaved = imageChanged && old && !productFiles.value[old.id]?.length;
    return replacesSaved ? retained.slice(1) : [...retained];
  }

  const colorCode = (id?: string | null) => options.value?.colors.find(row => row.id === id)?.color_code || '';

  function confirmProduct({ item, imageChanged, imageFile }: ProductConfirmation) {
    const unit = resolveUnit(item);
    const currency = options.value?.currencies.find(row => row.code === 'CNY');
    const problem = unit && currency ? itemProblem(item) : '请选择或填写单位，并检查人民币币种。';
    if (problem || !unit || !currency) {
      ElMessage.warning(problem);
      return;
    }
    const old = editingProduct.value;
    const id = old?.id || createClientUuid();
    const product = options.value?.products.find(row => row.id === item.product_id);
    const payload: ProductionTaskProductInput = {
      packaging_method: '',
      ...old?.payload,
      ...(imageChanged ? { replace_primary_image: Boolean(old && imageFile) } : {}),
      ...itemPayload(item),
      client_key: id,
      color_code: colorCode(item.product_color_id),
      unit_id: unit.id,
      currency_id: currency.id,
      retained_image_ids: retainedImages(old, imageChanged),
      details: copy(editorDetails.value)
    };
    const row: EditableProduct = { ...confirmedRow(old, item, payload), unitName: unit.name };
    row.productCode ||= product?.item_number || '';
    if (old) products.value.splice(products.value.indexOf(old), 1, row);
    else products.value.push(row);
    if (imageChanged) setMainImage(id, imageFile);
    Object.assign(detailFiles.value, editorDetailFiles.value);
    editorVisible.value = false;
  }

  function removeProduct(row: EditableProduct) {
    if (!editable() || row.deletionReason) return;
    products.value = products.value.filter(item => item.id !== row.id);
    row.payload.details.forEach(detail => Reflect.deleteProperty(detailFiles.value, detail.client_key));
    Reflect.deleteProperty(productFiles.value, row.id);
    forgetPreview(row.id);
  }

  function chooseDetailImage(key: string, event: Event) {
    const file = (event.target as HTMLInputElement).files?.[0];
    if (!file) return;
    if (!IMAGE_TYPES.includes(file.type) || file.size > MAX_IMAGE_BYTES) {
      ElMessage.warning('明细图片需为 JPG、PNG 或 WebP，且不超过10 MB。');
      return;
    }
    editorDetailFiles.value[key] = file;
  }

  return {
    productFiles,
    detailFiles,
    productPreviews,
    editorVisible,
    editingId,
    editorItem,
    editorDetails,
    editorDetailFiles,
    editingProduct,
    imageUrl,
    editProduct,
    confirmProduct,
    removeProduct,
    chooseDetailImage
  };
}

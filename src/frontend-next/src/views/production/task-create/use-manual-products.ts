import { computed, onBeforeUnmount, ref } from 'vue';
import type { Ref } from 'vue';
import { ElMessage } from 'element-plus';
import { createClientUuid } from '@/utils/clientUuid';
import { multiplyAmount4 } from '@/utils/salesCny';
import type { InquiryItem } from '@/types/inquiry';
import type { ProductCategoryOption, ProductionUnitOption } from '@/types/product';
import type { ColorOption, ProductionTaskDetailInput, ProductionTaskOptions } from '@/types/productionTask';
import { emptyItem } from '../product-item';
import { joinText, revokePreview, sumByUnit } from './create-model';
import type { ManualProduct, ProductSummary, Requirement } from './create-model';
import { manualProductsProblem } from './create-validation';

export interface ManualConfirmation {
  item: InquiryItem;
  imageChanged: boolean;
  imageFile: File | null;
  removeImage: boolean;
}

interface Context {
  options: Ref<ProductionTaskOptions | null>;
  /** 正在使用导入文件：产品行由文件决定，只能改不能加 */
  importActive: Ref<boolean>;
  /** 换掉导入图片时，要同步清掉导入记录里选中的图 */
  clearImportedImage: (key: string) => void;
}

/** 手动录入的产品 */
export function useManualProducts({ options, importActive, clearImportedImage }: Context) {
  const categories = ref<ProductCategoryOption[]>([]);
  const catalogUnits = ref<ProductionUnitOption[]>([]);
  const catalogColors = ref<ColorOption[]>([]);
  const catalogError = ref('');

  const manualProducts = ref<ManualProduct[]>([]);
  const editorVisible = ref(true);
  /** 每次打开都换一个 key，让录入区重新初始化 */
  const editorRevision = ref(0);
  const editingKey = ref('');
  const editorItem = ref<InquiryItem>(emptyItem());

  function loadCatalog() {
    categories.value = options.value?.categories || [];
    catalogUnits.value = options.value?.units || [];
    catalogColors.value = options.value?.colors || [];
    catalogError.value = options.value?.categories ? '' : '生产建单产品分类未加载，请刷新后重试。';
  }

  function editManual(row?: ManualProduct) {
    editingKey.value = row?.key || '';
    editorItem.value = row ? { ...row.item } : emptyItem();
    editorRevision.value += 1;
    editorVisible.value = true;
  }

  const newDetail = (key = '', type = '', category = ''): ProductionTaskDetailInput => ({
    client_key: createClientUuid(),
    template_key: key,
    detail_type: type,
    category_label: category,
    is_selected: false,
    description: ''
  });
  function newManualDetails() {
    const template = options.value?.detail_template || [];
    return template.length ? template.map(item => newDetail(item.key, item.type, item.category)) : [newDetail()];
  }

  /** 没换图时：本地图继续用，导入图保留原链接 */
  function nextPreview(value: ManualConfirmation, file: File | null, old?: ManualProduct) {
    if (file) return URL.createObjectURL(file);
    const keepsImported = importActive.value && !value.imageChanged && !value.removeImage;
    return keepsImported ? old?.preview || '' : '';
  }

  const matchedUnit = (item: InquiryItem) =>
    catalogUnits.value.find(row =>
      item.product_unit_id ? row.id === item.product_unit_id : row.unit_code === item.unit_code
    );
  function confirmProblem(item: InquiryItem) {
    if (importActive.value && !editingKey.value) return '请编辑已导入的产品行；其他产品请另建手工草稿。';
    if (!matchedUnit(item) && !item.product_selection?.draft?.unit_name.trim()) return '请选择或填写单位。';
    return /^[1-9]\d*$/.test(String(item.quantity)) ? '' : '生产数量必须是大于0的整数。';
  }

  function confirmManual(value: ManualConfirmation) {
    const { item } = value;
    const problem = confirmProblem(item);
    if (problem) {
      ElMessage.warning(problem);
      return;
    }
    const old = manualProducts.value.find(row => row.key === editingKey.value);
    if (old && importActive.value && (value.imageChanged || value.removeImage)) clearImportedImage(old.key);
    const file = value.imageChanged ? value.imageFile : old?.file || null;
    revokePreview(old);
    const draft = item.product_selection?.draft;
    const unitId = draft ? draft.unit_id : matchedUnit(item)?.id;
    const row: ManualProduct = {
      key: old?.key || createClientUuid(),
      details: old?.details || newManualDetails(),
      packagingMethod: old?.packagingMethod || '',
      item: { ...item, product_unit_id: unitId || null, target_currency_code: 'CNY' },
      file,
      preview: nextPreview(value, file, old)
    };
    if (old) manualProducts.value.splice(manualProducts.value.indexOf(old), 1, row);
    else manualProducts.value.push(row);
    editManual();
  }

  function removeManual(index: number) {
    revokePreview(manualProducts.value[index]);
    manualProducts.value.splice(index, 1);
  }

  function clearManual() {
    manualProducts.value.forEach(revokePreview);
    manualProducts.value = [];
  }
  onBeforeUnmount(() => manualProducts.value.forEach(revokePreview));

  function manualUnitName(item: InquiryItem) {
    const typed = item.product_selection?.draft?.unit_name || item.product_selection_snapshot?.unit_name;
    const unit = catalogUnits.value.find(row => row.id === item.product_unit_id);
    return typed || unit?.unit_name || item.unit_code || '';
  }
  const manualSummary = computed(() =>
    sumByUnit(
      manualProducts.value.map(({ item }) => ({ unit: manualUnitName(item), amount: Number(item.quantity || 0) }))
    )
  );

  const manualAmount = ({ item }: ManualProduct) => multiplyAmount4(item.quantity, item.target_unit_price);
  const manualDescription = ({ item }: ManualProduct) => joinText(item.color, item.specification, item.material);
  const manualSummaries = computed<ProductSummary[]>(() =>
    manualProducts.value.map(row => ({
      key: row.key,
      name: row.item.product_description,
      description: manualDescription(row),
      quantity: `${row.item.quantity} ${manualUnitName(row.item)}`,
      amount: manualAmount(row),
      packaging: row.packagingMethod,
      production: row.item.notes
    }))
  );
  function setManualRequirement(key: string, requirement: Requirement, value: string) {
    const row = manualProducts.value.find(item => item.key === key);
    if (!row) return;
    if (requirement === 'packaging') row.packagingMethod = value;
    else row.item.notes = value;
  }

  function manualProblem() {
    if (!manualProducts.value.length) return '请先录入至少一条产品。';
    const hasCny = Boolean(options.value?.currencies.some(row => row.code === 'CNY'));
    return manualProductsProblem(manualProducts.value, hasCny, importActive.value);
  }

  return {
    categories,
    catalogUnits,
    catalogColors,
    catalogError,
    manualProducts,
    editorVisible,
    editorRevision,
    editingKey,
    editorItem,
    loadCatalog,
    editManual,
    newManualDetails,
    confirmManual,
    removeManual,
    clearManual,
    manualUnitName,
    manualAmount,
    manualDescription,
    manualSummaries,
    setManualRequirement,
    manualSummary,
    manualProblem
  };
}

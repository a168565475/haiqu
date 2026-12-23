import { computed, ref } from 'vue';
import { ElMessage } from 'element-plus';
import {
  clearProductColorImage,
  createProductionDataRecord,
  fetchProductionDataRecord,
  updateProductionDataRecord,
  uploadProductColorImage
} from '@/api/productionData';
import type { ProductColor, ProductionDataRecord } from '@/types/productionData';
import { fieldErrorMessage, responseStatus } from '@/views/products/shared/field-error';
import { emptyRecordForm, itemTypeOptions, recordCategories, recordPayload, validateRecord } from './record-fields';
import type { ChoiceSource, RecordForm } from './record-fields';
import { useColorImage } from './use-color-image';
import type { ProductionNav } from './use-production-nav';
import type { ProductionRecords } from './use-production-records';

const unitSuffix = (unit?: string | null) => (unit ? `（${unit}）` : '（单位待维护）');

/** 新增、编辑一条资料 */
export function useRecordEditor(nav: ProductionNav, list: ProductionRecords) {
  const { selectedCategory, selectedKey } = nav;
  const dialogVisible = ref(false);
  const saving = ref(false);
  const saveError = ref('');
  const editingId = ref('');
  const form = ref<RecordForm>({ description: '' });
  const sortOrder = ref(0);
  const image = useColorImage();
  let currentEtag = '';

  const dialogTitle = computed(() => `${editingId.value ? '编辑' : '新增'}${selectedCategory.value?.title ?? ''}`);
  const fields = computed(() => recordCategories[selectedKey.value]?.fields ?? []);

  const choices = computed<Record<ChoiceSource, { value: string; label: string }[]>>(() => ({
    itemTypes: itemTypeOptions,
    productCategories: list.productCategories.value.map(item => ({
      value: item.id,
      label: `${item.category_name}（${item.item_type_label}）`
    })),
    accessoryNames: list.accessoryProductNames.value.map(item => ({
      value: item.id,
      label: `${item.product_name}${unitSuffix(item.unit_name)}`
    }))
  }));

  async function loadChoices() {
    const sources = fields.value.map(field => field.choices);
    if (sources.includes('productCategories')) await list.loadCategoryChoices();
    if (sources.includes('accessoryNames')) await list.loadAccessoryNameChoices();
  }

  function resetForm(id: string, etag: string) {
    editingId.value = id;
    currentEtag = etag;
    saveError.value = '';
    form.value = emptyRecordForm(selectedKey.value);
    sortOrder.value = 0;
    image.resetImage();
  }

  async function openCreate() {
    resetForm('', '');
    try {
      await loadChoices();
      dialogVisible.value = true;
    } catch (error) {
      ElMessage.error(fieldErrorMessage(error, '可选资料加载失败，请稍后重试。'));
    }
  }

  async function openEdit(row: ProductionDataRecord) {
    const category = selectedCategory.value;
    if (!category) return;
    try {
      const response = await fetchProductionDataRecord(category.resource, row.id);
      resetForm(row.id, response.etag);
      const data = response.data as unknown as Record<string, string | null | undefined>;
      Object.keys(form.value).forEach(key => {
        form.value[key] = data[key] ?? form.value[key];
      });
      sortOrder.value = response.data.sort_order ?? 0;
      if (selectedKey.value === 'color') image.resetImage((response.data as ProductColor).image_url || '');
      await loadChoices();
      dialogVisible.value = true;
    } catch (error) {
      ElMessage.error(fieldErrorMessage(error, '记录详情加载失败。'));
    }
  }

  async function submitRecord() {
    const { resource } = selectedCategory.value!;
    const payload = recordPayload(selectedKey.value, form.value, sortOrder.value);
    if (editingId.value) return updateProductionDataRecord(resource, editingId.value, payload, currentEtag);
    return createProductionDataRecord(resource, payload);
  }

  /** 资料已保存但图片没传上去时返回提示，窗口留着重传 */
  async function submitImage(id: string, etag: string) {
    if (selectedKey.value !== 'color') return '';
    let version = etag;
    if (image.clearExistingImage.value && editingId.value) {
      version = (await clearProductColorImage(id, etag)).etag;
    }
    if (!image.selectedImageFile.value) return '';
    try {
      await uploadProductColorImage(id, image.selectedImageFile.value, version);
      return '';
    } catch (error) {
      editingId.value = id;
      currentEtag = version;
      return fieldErrorMessage(error, '资料已保存，但图片上传失败，请修正后重试。');
    }
  }

  async function saveRecord() {
    if (saving.value) return;
    saveError.value = validateRecord(selectedKey.value, form.value, sortOrder.value);
    if (saveError.value) return;
    saving.value = true;
    const message = editingId.value ? '保存成功' : '新增成功';
    try {
      const saved = await submitRecord();
      saveError.value = await submitImage(saved.data.id, saved.etag);
      if (saveError.value) {
        await Promise.all([list.loadSummary(), list.loadRecords()]);
        return;
      }
      ElMessage.success(message);
      dialogVisible.value = false;
      await list.reload();
    } catch (error) {
      saveError.value =
        responseStatus(error) === 412
          ? '记录已被其他用户修改，请关闭窗口后重新打开。'
          : fieldErrorMessage(error, '保存失败，请检查填写内容。');
    } finally {
      saving.value = false;
    }
  }

  return {
    ...image,
    dialogVisible,
    dialogTitle,
    saving,
    saveError,
    editingId,
    form,
    sortOrder,
    fields,
    choices,
    openCreate,
    openEdit,
    saveRecord
  };
}

export type RecordEditor = ReturnType<typeof useRecordEditor>;

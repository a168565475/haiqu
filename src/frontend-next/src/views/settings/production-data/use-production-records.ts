import { computed, onBeforeUnmount, reactive, ref, watch } from 'vue';
import { ElMessage } from 'element-plus';
import {
  changeProductionDataStatus,
  fetchAllAccessoryProductNames,
  fetchAllProductCategories,
  fetchProductionDataList,
  fetchProductionDataRecord,
  fetchProductionDataSummary
} from '@/api/productionData';
import { useAuthStore } from '@/stores/auth';
import type {
  AccessoryProductName,
  ProductCategory,
  ProductItemType,
  ProductionDataRecord,
  ProductionDataSummary
} from '@/types/productionData';
import type { ReferenceStatus } from '@/types/referenceData';
import { fieldErrorMessage } from '@/views/products/shared/field-error';
import { askReason } from '../shared/ask-reason';
import type { CategoryDefinition } from './production-groups';
import type { ProductionNav } from './use-production-nav';

const emptyFilters = () => ({
  keyword: '',
  status: '' as ReferenceStatus | '',
  itemType: '' as ProductItemType | '',
  category: '',
  productName: '',
  image: '' as '' | 'true' | 'false'
});

/** 各类资料的列表、筛选、数量和停用启用 */
export function useProductionRecords(nav: ProductionNav) {
  const auth = useAuthStore();
  const { can, selectedCategory, selectedKey, selectedGroupKey } = nav;

  const summary = ref<ProductionDataSummary>({ category_counts: {} });
  const records = ref<ProductionDataRecord[]>([]);
  const loading = ref(false);
  const loadError = ref('');
  const filters = reactive(emptyFilters());
  const page = ref(1);
  const pageSize = ref(50);
  const total = ref(0);
  const productCategories = ref<ProductCategory[]>([]);
  const accessoryProductNames = ref<AccessoryProductName[]>([]);
  const pendingActions = ref(0);
  let recordsRequestId = 0;

  const canDo = (action: 'add' | 'change') =>
    selectedCategory.value !== undefined && can(`reference_data.${action}_${selectedCategory.value.permissionModel}`);
  const canAddSelected = computed(() => canDo('add'));
  const canChangeSelected = computed(() => canDo('change'));

  function canChangeStatus(row: { status: string }) {
    if (!auth.user?.module_access_enabled) return canChangeSelected.value;
    const action = row.status === 'ACTIVE' ? 'deactivate' : 'activate';
    return can(`access_control.${action}_reference_${selectedCategory.value?.permissionModel}`);
  }

  async function loadSummary() {
    summary.value = await fetchProductionDataSummary();
  }

  async function loadCategoryChoices() {
    if (can('reference_data.view_productcategory')) productCategories.value = await fetchAllProductCategories();
  }

  async function loadAccessoryNameChoices() {
    if (can('reference_data.view_accessoryproductname')) {
      accessoryProductNames.value = await fetchAllAccessoryProductNames();
    }
  }

  function listQuery(key: string) {
    const byProductName = ['accessory-specification', 'accessory-color'].includes(key);
    return {
      page: page.value,
      page_size: pageSize.value,
      q: filters.keyword.trim() || undefined,
      status: filters.status || '',
      item_type: key === 'category' ? filters.itemType || '' : undefined,
      category_id: key === 'item' ? filters.category || undefined : undefined,
      product_name_id: byProductName ? filters.productName || undefined : undefined,
      has_image: key === 'color' && filters.image ? filters.image === 'true' : undefined
    } as const;
  }

  async function loadRecords() {
    recordsRequestId += 1;
    const requestId = recordsRequestId;
    const category = selectedCategory.value;
    loadError.value = '';
    loading.value = Boolean(category);
    if (!category) return;
    try {
      const response = await fetchProductionDataList(category.resource, listQuery(selectedKey.value));
      if (requestId !== recordsRequestId) return;
      records.value = response.data;
      total.value = response.meta.total;
    } catch (error) {
      if (requestId !== recordsRequestId) return;
      records.value = [];
      total.value = 0;
      loadError.value = fieldErrorMessage(error, '生产资料加载失败，请稍后重试。');
    } finally {
      if (requestId === recordsRequestId) loading.value = false;
    }
  }

  const reload = () => Promise.all([loadSummary(), loadRecords(), loadCategoryChoices(), loadAccessoryNameChoices()]);

  async function reloadAll() {
    try {
      await reload();
    } catch (error) {
      ElMessage.error(fieldErrorMessage(error, '生产资料刷新失败。'));
    }
  }

  function runSearch() {
    page.value = 1;
    return loadRecords();
  }

  function resetFilters() {
    Object.assign(filters, emptyFilters());
    return runSearch();
  }

  function changePage(value: number) {
    page.value = value;
    return loadRecords();
  }

  function changePageSize(value: number) {
    pageSize.value = value;
    return runSearch();
  }

  async function submitStatus(category: CategoryDefinition, row: ProductionDataRecord) {
    const deactivating = row.status === 'ACTIVE';
    const label = deactivating ? '停用' : '启用';
    pendingActions.value += 1;
    try {
      const detail = await fetchProductionDataRecord(category.resource, row.id);
      const reason = await askReason({
        message: `请输入${label}原因`,
        title: `${label}${category.title}`,
        confirmText: `确认${label}`
      });
      if (!reason) return;
      const action = deactivating ? 'deactivate' : 'activate';
      await changeProductionDataStatus(category.resource, row.id, action, detail.etag, reason);
      ElMessage.success(`${label}成功`);
      await reload();
    } catch (error) {
      ElMessage.error(fieldErrorMessage(error, `${label}失败。`));
    } finally {
      pendingActions.value -= 1;
    }
  }

  async function changeStatus(row: ProductionDataRecord) {
    if (selectedCategory.value) await submitStatus(selectedCategory.value, row);
  }

  watch([selectedGroupKey, selectedKey], () => {
    records.value = [];
    total.value = 0;
    return resetFilters();
  });
  onBeforeUnmount(() => {
    recordsRequestId += 1;
  });

  return {
    summary,
    records,
    loading,
    loadError,
    filters,
    page,
    pageSize,
    total,
    productCategories,
    accessoryProductNames,
    pendingActions,
    canAddSelected,
    canChangeSelected,
    canChangeStatus,
    loadSummary,
    loadRecords,
    loadCategoryChoices,
    loadAccessoryNameChoices,
    reload,
    reloadAll,
    runSearch,
    resetFilters,
    changePage,
    changePageSize,
    changeStatus
  };
}

export type ProductionRecords = ReturnType<typeof useProductionRecords>;

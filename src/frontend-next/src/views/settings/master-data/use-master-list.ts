import { computed, onBeforeUnmount, onMounted, ref } from 'vue';
import { ElMessage } from 'element-plus';
import { isAxiosError } from 'axios';
import { fetchAllMasterDataRecords, fetchMasterDataSummary } from '@/api/referenceData';
import { apiErrorMessage } from '@/utils/api-error';
import type { MasterDataRecord, MasterDataSummary, ReferenceStatus } from '@/types/referenceData';
import { useAuthStore } from '@/stores/auth';
import { downloadJson } from '../shared/download-json';
import { categories, countryContinent } from './master-columns';
import type { MasterCategory } from './master-columns';

export function useMasterList() {
  const auth = useAuthStore();
  const can = (permission: string) => auth.user?.is_superuser === true || auth.hasPermission(permission);
  const canDo = (category: MasterCategory, action: 'view' | 'add' | 'change') =>
    can(`reference_data.${action}_${category.permissionModel}`);

  const selectedKey = ref(categories[0].key);
  const selectedCategory = computed(() => categories.find(item => item.key === selectedKey.value) ?? categories[0]);
  const canViewPage = computed(() => categories.some(item => canDo(item, 'view')));
  const canViewSelected = computed(() => canDo(selectedCategory.value, 'view'));
  const canAddSelected = computed(() => canDo(selectedCategory.value, 'add'));
  const canChangeSelected = computed(() => canDo(selectedCategory.value, 'change'));
  const isExchangeRate = computed(() => selectedKey.value === 'exchangeRate');

  const summary = ref<MasterDataSummary>({
    category_counts: {},
    standard_source_count: 5,
    standard_sources: ['ISO 3166', 'ISO 4217', 'UN/CEFACT Rec.20', 'ICC 2020', 'UN/LOCODE'],
    base_currency: null,
    config_version: null
  });
  const records = ref<MasterDataRecord[]>([]);
  const recordsLoading = ref(false);
  const summaryLoading = ref(false);
  const loading = computed(() => recordsLoading.value || summaryLoading.value);
  const loadError = ref('');
  const permissionDenied = ref(false);
  const keyword = ref('');
  const statusFilter = ref<ReferenceStatus | ''>('');
  const sourceFilter = ref('');
  const continentFilter = ref('');
  let recordsRequest = 0;
  let summaryRequest = 0;

  const visibleRecords = computed(() =>
    selectedKey.value === 'country' && continentFilter.value
      ? records.value.filter(row => countryContinent(row) === continentFilter.value)
      : records.value
  );
  const continentOptions = computed(() =>
    [...new Set(records.value.map(countryContinent))].sort((left, right) => left.localeCompare(right, 'zh-CN'))
  );
  const categoryItems = computed(() =>
    categories.map(item => ({
      key: item.key,
      label: item.label,
      count: summary.value.category_counts[item.countKey] ?? 0
    }))
  );

  const fetchRecords = () =>
    fetchAllMasterDataRecords(selectedCategory.value.resource, {
      q: keyword.value.trim() || undefined,
      status: statusFilter.value || undefined,
      source: sourceFilter.value || undefined
    });

  function showLoadError(error: unknown, fallback: string) {
    if (isAxiosError(error) && error.response?.status === 403) permissionDenied.value = true;
    else loadError.value = apiErrorMessage(error, { fallback });
  }

  async function loadSummary() {
    summaryRequest += 1;
    const request = summaryRequest;
    summaryLoading.value = true;
    try {
      const result = await fetchMasterDataSummary();
      if (request === summaryRequest) summary.value = result;
    } finally {
      if (request === summaryRequest) summaryLoading.value = false;
    }
  }

  async function loadRecords() {
    recordsRequest += 1;
    const request = recordsRequest;
    records.value = [];
    loadError.value = '';
    permissionDenied.value = !canViewSelected.value;
    recordsLoading.value = canViewSelected.value;
    if (!canViewSelected.value) return;
    try {
      const result = await fetchRecords();
      if (request === recordsRequest) records.value = result;
    } catch (error) {
      if (request === recordsRequest) showLoadError(error, '基础资料加载失败，请检查网络后重试。');
    } finally {
      if (request === recordsRequest) recordsLoading.value = false;
    }
  }

  async function loadPage() {
    if (!canViewPage.value) return;
    const recordsPromise = loadRecords();
    const request = recordsRequest;
    try {
      await Promise.all([loadSummary(), recordsPromise]);
    } catch (error) {
      // 汇总失败属于发起时的列表，不能覆盖用户刚切换的分类或筛选
      if (request === recordsRequest) showLoadError(error, '基础资料中心加载失败，请稍后重试。');
    }
  }

  function resetFilters() {
    keyword.value = '';
    statusFilter.value = '';
    sourceFilter.value = '';
    continentFilter.value = '';
    return loadRecords();
  }

  function selectCategory(key: string) {
    selectedKey.value = key;
    return resetFilters();
  }

  async function exportRecords() {
    if (!canViewSelected.value) return;
    const { key, resource } = selectedCategory.value;
    try {
      const content = {
        exported_at: new Date().toISOString(),
        config_version: summary.value.config_version,
        category: key,
        data: await fetchRecords()
      };
      downloadJson(content, `master-data-${resource}.json`);
      ElMessage.success('当前分类已导出');
    } catch (error) {
      ElMessage.error(apiErrorMessage(error, { fallback: '导出失败' }));
    }
  }

  onMounted(() => {
    selectedKey.value = categories.find(item => canDo(item, 'view'))?.key ?? categories[0].key;
    return loadPage();
  });
  onBeforeUnmount(() => {
    recordsRequest += 1;
    summaryRequest += 1;
    recordsLoading.value = false;
    summaryLoading.value = false;
  });

  return {
    can,
    canViewPage,
    canViewSelected,
    canAddSelected,
    canChangeSelected,
    isExchangeRate,
    selectedKey,
    selectedCategory,
    categoryItems,
    summary,
    records,
    visibleRecords,
    loading,
    loadError,
    permissionDenied,
    keyword,
    statusFilter,
    sourceFilter,
    continentFilter,
    continentOptions,
    loadRecords,
    resetFilters,
    selectCategory,
    exportRecords,
    reload: () => Promise.all([loadSummary(), loadRecords()])
  };
}

export type MasterList = ReturnType<typeof useMasterList>;

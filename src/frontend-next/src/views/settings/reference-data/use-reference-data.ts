import { computed, onMounted, ref } from 'vue';
import { ElMessage } from 'element-plus';
import { isAxiosError } from 'axios';
import * as api from '@/api/referenceData';
import { apiErrorMessage } from '@/utils/api-error';
import type {
  ConfigRelease,
  DictionaryType,
  ReferenceDataSummary,
  ReferenceStatus,
  SystemParameter
} from '@/types/referenceData';
import { useAuthStore } from '@/stores/auth';
import { downloadJson } from '../shared/download-json';
import { categories, permissions, sectionPermissions } from './reference-text';
import type { ReferenceSection } from './reference-text';

export function useReferenceData(section: ReferenceSection) {
  const auth = useAuthStore();
  const loading = ref(false);
  const loadError = ref('');
  const permissionDenied = ref(false);
  const dictionaryTypes = ref<DictionaryType[]>([]);
  const systemParameters = ref<SystemParameter[]>([]);
  const configReleases = ref<ConfigRelease[]>([]);
  const summary = ref<ReferenceDataSummary>({
    active_dictionary_items: 0,
    active_system_parameters: 0,
    pending_changes: 0,
    config_version: null
  });
  const selectedCategoryKey = ref(categories[0].key);
  const keyword = ref('');
  const statusFilter = ref<ReferenceStatus | ''>('');

  const can = (permission: string) => auth.user?.is_superuser === true || auth.hasPermission(permission);
  const canViewPage = computed(() => sectionPermissions[section].some(can) && !permissionDenied.value);
  const canPublish = computed(() => summary.value.pending_changes > 0 && can(permissions.publishRelease));
  const latestRelease = computed(() => configReleases.value[0] ?? null);
  const selectedCategory = computed(
    () => categories.find(item => item.key === selectedCategoryKey.value) ?? categories[0]
  );
  const visibleDictionaryTypes = computed(() => {
    const query = keyword.value.trim().toLocaleLowerCase();
    return dictionaryTypes.value.filter(item => {
      const inCategory = selectedCategory.value.groups.includes(item.group_code);
      const matchesStatus = !statusFilter.value || item.status === statusFilter.value;
      const texts = [item.code, item.chinese_name, item.english_name];
      return inCategory && matchesStatus && texts.some(text => text.toLocaleLowerCase().includes(query));
    });
  });
  const categoryItems = computed(() =>
    categories.map(category => ({
      key: category.key,
      label: category.label,
      count: dictionaryTypes.value.filter(item => category.groups.includes(item.group_code)).length
    }))
  );

  function resetFilters() {
    keyword.value = '';
    statusFilter.value = '';
  }

  async function loadTypes() {
    if (!can(permissions.viewType)) return;
    const [types, latest] = await Promise.all([api.fetchDictionaryTypes(), api.fetchReferenceDataSummary()]);
    dictionaryTypes.value = types.data;
    summary.value = latest;
  }

  async function loadParameters() {
    if (can(permissions.viewParameter)) systemParameters.value = (await api.fetchSystemParameters()).data;
  }

  async function loadReleases() {
    if (can(permissions.viewRelease)) configReleases.value = (await api.fetchConfigReleases()).data;
  }

  async function loadPage() {
    if (!canViewPage.value) return;
    loading.value = true;
    loadError.value = '';
    try {
      await Promise.all([loadTypes(), loadParameters(), loadReleases()]);
    } catch (error) {
      if (isAxiosError(error) && error.response?.status === 403) permissionDenied.value = true;
      else loadError.value = apiErrorMessage(error, { fallback: '配置数据加载失败，请检查网络后重试。' });
    } finally {
      loading.value = false;
    }
  }

  async function exportConfiguration() {
    try {
      const items = can(permissions.viewItem) ? (await api.fetchDictionaryItems({ page_size: 100 })).data : [];
      const content = {
        exported_at: new Date().toISOString(),
        config_version: summary.value.config_version,
        dictionary_types: dictionaryTypes.value,
        dictionary_items: items,
        system_parameters: systemParameters.value
      };
      downloadJson(content, `reference-data-v${summary.value.config_version ?? 0}.json`);
      ElMessage.success('配置已导出');
    } catch (error) {
      ElMessage.error(apiErrorMessage(error, { fallback: '配置导出失败' }));
    }
  }

  onMounted(loadPage);

  return {
    can,
    canViewPage,
    canPublish,
    loading,
    loadError,
    dictionaryTypes,
    systemParameters,
    latestRelease,
    summary,
    selectedCategoryKey,
    selectedCategory,
    categoryItems,
    keyword,
    statusFilter,
    visibleDictionaryTypes,
    resetFilters,
    loadPage,
    exportConfiguration
  };
}

export type ReferenceData = ReturnType<typeof useReferenceData>;

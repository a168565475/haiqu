import { computed, ref } from 'vue';
import { ElMessage } from 'element-plus';
import { fetchPublicMaterialFields } from '@/api/materialCatalog';
import { useAuthStore } from '@/stores/auth';
import type { PublicMaterialFields } from '@/types/materialCatalog';
import { fieldErrorMessage } from '@/views/products/shared/field-error';
import { allCategories, canViewCategory, groupItems, maintenanceGroups } from './production-groups';

/** 上方分组和左侧设置项；换到别处之前由 canClose 确认 */
export function useProductionNav(canClose: () => Promise<boolean>) {
  const auth = useAuthStore();
  const can = (permission: string) => auth.user?.is_superuser === true || auth.hasPermission(permission);

  const publicDefinitions = ref<PublicMaterialFields>({ categories: [], spray_fields: [] });
  const publicDefinitionsLoading = ref(false);
  const publicDefinitionsError = ref('');
  const selectedGroupKey = ref(maintenanceGroups[0].key);
  const selectedKey = ref('category');
  const changingView = ref(false);

  const canViewAnyCategory = computed(() => allCategories.some(category => canViewCategory(can, category)));
  const canViewPage = computed(() => canViewAnyCategory.value || can('material_catalog.view_materialcatalog'));
  const groups = computed(() =>
    maintenanceGroups.map(group => ({ group, items: groupItems(group, publicDefinitions.value, can) }))
  );
  const selectedEntry = computed(
    () => groups.value.find(entry => entry.group.key === selectedGroupKey.value) ?? groups.value[0]
  );
  const selectedGroup = computed(() => selectedEntry.value.group);
  const visibleItems = computed(() => selectedEntry.value.items);
  const selectedItem = computed(() => visibleItems.value.find(item => item.key === selectedKey.value));
  const selectedCategory = computed(() =>
    selectedItem.value?.kind === 'existing' ? selectedItem.value.category : undefined
  );

  async function loadPublicDefinitions() {
    if (publicDefinitionsLoading.value) return;
    publicDefinitionsLoading.value = true;
    publicDefinitionsError.value = '';
    try {
      publicDefinitions.value = await fetchPublicMaterialFields();
    } catch (error) {
      publicDefinitionsError.value = fieldErrorMessage(error, '原料属性导航加载失败，请重试。');
    } finally {
      publicDefinitionsLoading.value = false;
    }
  }

  function openGroup(key: string) {
    selectedGroupKey.value = key;
    selectedKey.value = visibleItems.value[0]?.key ?? '';
  }

  async function changeView(change: () => void) {
    if (changingView.value) return;
    changingView.value = true;
    try {
      if (await canClose()) change();
    } finally {
      changingView.value = false;
    }
  }

  async function selectGroup(key: string) {
    if (selectedGroupKey.value !== key) await changeView(() => openGroup(key));
  }

  async function selectCategory(key: string) {
    if (selectedKey.value === key) return;
    await changeView(() => {
      selectedKey.value = key;
    });
  }

  async function selectRelatedCategory(resource: string) {
    const item = visibleItems.value.find(row => row.kind === 'existing' && row.category.resource === resource);
    if (item) await selectCategory(item.key);
    else ElMessage.warning('当前账号没有此配置的查看权限。');
  }

  /** 首次打开停在第一个有权限的分组 */
  function openFirstGroup() {
    const first = groups.value.find(entry => entry.items.length > 0);
    openGroup(first?.group.key ?? selectedGroupKey.value);
  }

  return {
    can,
    canViewPage,
    canViewAnyCategory,
    publicDefinitionsLoading,
    publicDefinitionsError,
    groups,
    selectedGroupKey,
    selectedGroup,
    selectedKey,
    selectedItem,
    selectedCategory,
    visibleItems,
    changingView,
    loadPublicDefinitions,
    selectGroup,
    selectCategory,
    selectRelatedCategory,
    openFirstGroup
  };
}

export type ProductionNav = ReturnType<typeof useProductionNav>;

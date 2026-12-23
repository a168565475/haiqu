import { computed, onBeforeUnmount, onMounted, ref } from 'vue';
import { fetchProductCatalogNames, fetchProductCatalogOptions, productCatalogError } from '@/api/productCatalog';
import type { ProductEditor } from './use-product-editor';

/** 左侧主品类、搜索和品名清单；换品名前先问右侧未保存的修改 */
export function useProductNames(editor: ProductEditor) {
  const { options, category, names, selected, newName, canView, canAdd, canLeave, resetDetail, loadEditor } = editor;
  /** 拒绝切换主品类时重建下拉框，让它显示回原来的主品类 */
  const categoryControlKey = ref(0);
  const search = ref('');
  const optionsLoading = ref(false);
  const namesLoading = ref(false);
  const optionsError = ref('');
  const namesError = ref('');
  const categoryOptions = computed(() =>
    (options.value?.categories ?? []).map(item => ({ value: item.id, label: item.name, count: item.name_count }))
  );
  const nameItems = computed(() =>
    names.value.map(item => ({ id: item.id, name: item.name, count: item.product_count }))
  );
  let namesSequence = 0;
  let initSequence = 0;
  let searchTimer: ReturnType<typeof setTimeout> | undefined;
  let appliedSearch = '';

  function cancelSearch() {
    clearTimeout(searchTimer);
    searchTimer = undefined;
  }

  /** 搜索框改回当前清单对应的关键词 */
  function restoreSearch() {
    search.value = appliedSearch;
  }

  function clearSearch() {
    search.value = '';
    appliedSearch = '';
  }

  async function loadNames(preferredId?: string) {
    namesSequence += 1;
    const request = namesSequence;
    resetDetail();
    names.value = [];
    namesError.value = '';
    namesLoading.value = Boolean(category.value);
    if (!category.value) return;
    try {
      const result = await fetchProductCatalogNames({ category_id: category.value, q: appliedSearch });
      if (request !== namesSequence) return;
      names.value = result;
      const first = result.find(item => item.id === preferredId) ?? result[0];
      if (first) await loadEditor(first);
    } catch (error) {
      if (request === namesSequence) namesError.value = productCatalogError(error);
    } finally {
      if (request === namesSequence) namesLoading.value = false;
    }
  }

  async function initialize() {
    if (!canView.value) return;
    initSequence += 1;
    const request = initSequence;
    optionsLoading.value = true;
    optionsError.value = '';
    try {
      const result = await fetchProductCatalogOptions();
      if (request !== initSequence) return;
      options.value = result;
      category.value = result.categories[0]?.id ?? '';
      if (category.value) await loadNames();
    } catch (error) {
      if (request === initSequence) optionsError.value = productCatalogError(error);
    } finally {
      if (request === initSequence) optionsLoading.value = false;
    }
  }

  async function changeCategory(value: string) {
    cancelSearch();
    if (value === category.value) return;
    if (!(await canLeave())) {
      categoryControlKey.value += 1;
      return;
    }
    category.value = value;
    clearSearch();
    await loadNames();
  }

  async function selectName(id: string) {
    const item = names.value.find(row => row.id === id);
    if (!item || (!newName.value && selected.value?.id === id) || !(await canLeave())) return;
    cancelSearch();
    restoreSearch();
    resetDetail();
    await loadEditor(item);
  }

  async function applyCatalogFilters(reset = false) {
    cancelSearch();
    if (!(await canLeave())) {
      restoreSearch();
      return;
    }
    if (reset) search.value = '';
    appliedSearch = search.value;
    await loadNames();
  }

  function searchNames() {
    cancelSearch();
    searchTimer = setTimeout(applyCatalogFilters, 250);
  }

  async function reloadEditor() {
    cancelSearch();
    const item = selected.value;
    if (!item || !(await canLeave())) return;
    resetDetail();
    await loadEditor(item);
  }

  async function retryNames() {
    if (await canLeave()) await loadNames();
  }

  async function startName() {
    cancelSearch();
    if (!canAdd.value || !category.value || !(await canLeave())) return;
    await editor.openNewName();
  }

  onMounted(initialize);
  onBeforeUnmount(() => {
    initSequence += 1;
    namesSequence += 1;
    cancelSearch();
  });

  return {
    categoryControlKey,
    categoryOptions,
    nameItems,
    search,
    optionsLoading,
    namesLoading,
    optionsError,
    namesError,
    cancelSearch,
    restoreSearch,
    clearSearch,
    loadNames,
    initialize,
    changeCategory,
    selectName,
    applyCatalogFilters,
    searchNames,
    reloadEditor,
    retryNames,
    startName
  };
}

export type ProductNames = ReturnType<typeof useProductNames>;

import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue';
import { fetchMaterialCatalogOptions, fetchMaterialCatalogs, materialCatalogError } from '@/api/materialCatalog';
import type { MaterialCatalogSummary } from '@/types/materialCatalog';
import type { CatalogDetail } from './use-catalog-detail';

/** 左侧的类别、搜索和品名清单；切换前先问右侧未保存的修改 */
export function useCatalogList(props: { fixedCategory?: string }, detail: CatalogDetail) {
  const { definitions, navigationLocked, canLeave, resetDetail } = detail;
  const category = ref('');
  const search = ref('');
  const names = ref<MaterialCatalogSummary[]>([]);
  const page = ref(1);
  const totalPages = ref(0);
  const optionsLoading = ref(false);
  const listLoading = ref(false);
  const optionsError = ref('');
  const listError = ref('');
  const categoryOptions = computed(
    () => definitions.value?.categories.map(item => ({ value: item.key, label: item.label })) ?? []
  );
  const firstCategory = () => props.fixedCategory || definitions.value?.categories[0]?.key || '';
  let listSequence = 0;
  let optionsSequence = 0;
  let searchTimer: ReturnType<typeof setTimeout> | undefined;
  let appliedSearch = '';

  /** 还没执行的搜索作废，搜索框还原成当前清单对应的关键词 */
  function cancelPendingSearch() {
    clearTimeout(searchTimer);
    searchTimer = undefined;
    search.value = appliedSearch;
  }

  function syncName(item: MaterialCatalogSummary) {
    names.value = names.value.map(row => (row.id === item.id ? { ...row, ...item } : row));
  }

  async function openCatalog(id: string) {
    const result = await detail.readCatalog(id);
    if (result) syncName(result);
  }

  async function loadList(preserveSelection = false) {
    if (!category.value) return;
    listSequence += 1;
    const sequence = listSequence;
    listLoading.value = true;
    listError.value = '';
    if (!preserveSelection) resetDetail();
    try {
      const query = search.value.trim();
      const result = await fetchMaterialCatalogs({
        category: category.value,
        q: query,
        page: page.value,
        page_size: 50
      });
      if (sequence !== listSequence) return;
      appliedSearch = query;
      names.value = result.data;
      totalPages.value = result.meta.total_pages;
      listLoading.value = false;
      const first = preserveSelection ? undefined : result.data[0];
      if (first) await openCatalog(first.id);
    } catch (issue) {
      if (sequence !== listSequence) return;
      names.value = [];
      listError.value = materialCatalogError(issue);
    } finally {
      if (sequence === listSequence) listLoading.value = false;
    }
  }

  async function initialize() {
    if (!detail.canView.value || navigationLocked.value || !(await canLeave())) return;
    optionsSequence += 1;
    const sequence = optionsSequence;
    optionsLoading.value = true;
    optionsError.value = '';
    try {
      const result = await fetchMaterialCatalogOptions(true);
      if (sequence !== optionsSequence) return;
      definitions.value = result;
      category.value = firstCategory();
      await loadList();
    } catch (issue) {
      if (sequence === optionsSequence) optionsError.value = materialCatalogError(issue);
    } finally {
      if (sequence === optionsSequence) optionsLoading.value = false;
    }
  }

  async function selectCatalog(id: string, reload = false) {
    if (navigationLocked.value || listLoading.value || (!reload && id === detail.selectedId.value)) return;
    cancelPendingSearch();
    if (!(await canLeave())) return;
    if (!reload) resetDetail();
    await openCatalog(id);
  }

  async function changeCategory(nextCategory: string) {
    cancelPendingSearch();
    if (nextCategory === category.value || !(await canLeave())) return;
    category.value = nextCategory;
    search.value = '';
    page.value = 1;
    await loadList();
  }

  async function applyCatalogFilters() {
    if (navigationLocked.value || optionsLoading.value) return;
    clearTimeout(searchTimer);
    searchTimer = undefined;
    if (!(await canLeave())) {
      search.value = appliedSearch;
      return;
    }
    page.value = 1;
    await loadList();
  }

  async function resetCatalogFilters() {
    cancelPendingSearch();
    if (optionsLoading.value || !(await canLeave())) return;
    category.value = firstCategory();
    search.value = '';
    page.value = 1;
    await loadList();
  }

  function searchNames() {
    clearTimeout(searchTimer);
    searchTimer = setTimeout(applyCatalogFilters, 250);
  }

  async function changePage(nextPage: number) {
    if (listLoading.value) return;
    cancelPendingSearch();
    if (!(await canLeave())) return;
    page.value = nextPage;
    await loadList();
  }

  async function reloadList() {
    cancelPendingSearch();
    if (await canLeave()) await loadList();
  }

  watch(
    () => props.fixedCategory,
    nextCategory => {
      if (nextCategory && definitions.value && nextCategory !== category.value) changeCategory(nextCategory);
    }
  );
  onMounted(initialize);
  onBeforeUnmount(() => {
    listSequence += 1;
    optionsSequence += 1;
    clearTimeout(searchTimer);
  });

  return {
    category,
    categoryOptions,
    search,
    names,
    page,
    totalPages,
    optionsLoading,
    listLoading,
    optionsError,
    listError,
    initialize,
    loadList,
    syncName,
    selectCatalog,
    changeCategory,
    resetCatalogFilters,
    searchNames,
    applyCatalogFilters,
    cancelPendingSearch,
    changePage,
    reloadList
  };
}

export type CatalogList = ReturnType<typeof useCatalogList>;

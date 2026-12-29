import { computed, ref } from 'vue';
import { ElMessage } from 'element-plus';
import { fetchMaterialCatalogs, materialCatalogError, setMaterialPlaces } from '@/api/materialCatalog';
import type { MaterialCatalogSummary } from '@/types/materialCatalog';

const PAGE_SIZE = 100;

/** 一类原料的全部品名，按每页 100 条读完 */
async function fetchAll(category: string) {
  const query = { category, page_size: PAGE_SIZE };
  const first = await fetchMaterialCatalogs({ ...query, page: 1 });
  const rest = Array.from({ length: Math.max(0, first.meta.total_pages - 1) }, (_, index) =>
    fetchMaterialCatalogs({ ...query, page: index + 2 })
  );
  return [first, ...(await Promise.all(rest))].flatMap(result => result.data);
}

/** 一批品名一起设放在哪；设完留在窗口里接着设下一批 */
export function usePlaceBatch() {
  const visible = ref(false);
  const category = ref('');
  const loading = ref(false);
  const saving = ref(false);
  const error = ref('');
  const names = ref<MaterialCatalogSummary[]>([]);
  const search = ref('');
  const onlyMissing = ref(false);
  const selected = ref<MaterialCatalogSummary[]>([]);
  const place = ref('');
  /** 设过的品名；关窗口后，正开着的那个要重新读 */
  const changed = ref(new Set<string>());

  const rows = computed(() => {
    const text = search.value.trim();
    return names.value.filter(row => row.name.includes(text) && !(onlyMissing.value && row.place));
  });
  const ready = computed(() => Boolean(selected.value.length && place.value) && !loading.value && !saving.value);

  async function load() {
    loading.value = true;
    error.value = '';
    try {
      names.value = await fetchAll(category.value);
    } catch (issue) {
      names.value = [];
      error.value = materialCatalogError(issue);
    } finally {
      loading.value = false;
    }
  }

  function open(nextCategory: string) {
    category.value = nextCategory;
    search.value = '';
    onlyMissing.value = false;
    selected.value = [];
    place.value = '';
    names.value = [];
    changed.value = new Set();
    visible.value = true;
    return load();
  }

  async function submit(label: string) {
    if (!ready.value) return false;
    saving.value = true;
    error.value = '';
    try {
      const ids = selected.value.map(row => row.id);
      const count = await setMaterialPlaces(ids, place.value);
      ids.forEach(id => changed.value.add(id));
      names.value = names.value.map(row => (ids.includes(row.id) ? { ...row, place: label } : row));
      ElMessage.success(`${count} 样已设到${label}。`);
      return true;
    } catch (issue) {
      error.value = materialCatalogError(issue);
      return false;
    } finally {
      saving.value = false;
    }
  }

  return {
    visible,
    category,
    loading,
    saving,
    error,
    rows,
    search,
    onlyMissing,
    selected,
    place,
    changed,
    ready,
    load,
    open,
    submit
  };
}

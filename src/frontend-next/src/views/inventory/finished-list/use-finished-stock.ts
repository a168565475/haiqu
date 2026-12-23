import { computed, onBeforeUnmount, reactive, ref } from 'vue';
import { ElMessage } from 'element-plus';
import { fetchFinishedGoodsFilterOptions, fetchFinishedGoodsInventory } from '@/api/inventory';
import { apiErrorMessage } from '@/utils/api-error';
import type { MaterialReceivingOptions } from '@/types/inventory';
import type { StockRow, StockScope } from './stock-display';

const emptyFilters = () => ({ q: '', warehouse_id: '', zone_id: '' });

/**
 * 库存汇总的查询和勾选。筛选留在页面里，不写地址栏：
 * 同一地址下的“待确认入库”用的是同名参数，写进去两边会互相带错条件。
 */
export function useFinishedStock() {
  const rows = ref<StockRow[]>([]);
  const total = ref(0);
  const page = ref(1);
  const pageSize = ref(50);
  const loading = ref(false);
  const error = ref('');
  const draft = reactive(emptyFilters());
  const filters = reactive(emptyFilters());
  /** 当前结果对应的仓库和库区；查看库位、出库都按它取，不用还没查询的筛选 */
  const applied = ref<StockScope>({});
  const selectedRows = ref<StockRow[]>([]);
  const options = ref<MaterialReceivingOptions>({ warehouses: [], zones: [] });
  let latest = 0;

  const hasFilters = computed(() => Boolean(filters.q || filters.warehouse_id || filters.zone_id));
  const zones = computed(() =>
    options.value.zones.filter(zone => !draft.warehouse_id || zone.warehouse === draft.warehouse_id)
  );

  async function load() {
    latest += 1;
    const current = latest;
    loading.value = true;
    error.value = '';
    selectedRows.value = [];
    const scope = { warehouse_id: filters.warehouse_id || undefined, zone_id: filters.zone_id || undefined };
    try {
      const result = await fetchFinishedGoodsInventory({
        page_by: 'task',
        exclude_sample: true,
        page: page.value,
        page_size: pageSize.value,
        q: filters.q || undefined,
        ...scope
      });
      if (current !== latest) return;
      rows.value = result.results.map(row => ({ ...row, id: row.inventory_key }));
      total.value = result.count;
      applied.value = scope;
    } catch (cause) {
      if (current !== latest) return;
      rows.value = [];
      total.value = 0;
      error.value = apiErrorMessage(cause, { fallback: '成品库存加载失败，请重试。' });
    } finally {
      if (current === latest) loading.value = false;
    }
  }

  async function loadOptions() {
    try {
      options.value = await fetchFinishedGoodsFilterOptions();
    } catch (cause) {
      ElMessage.error(apiErrorMessage(cause, { fallback: '库存筛选选项加载失败，请刷新重试。' }));
    }
  }

  function search() {
    Object.assign(filters, {
      q: draft.q.trim(),
      warehouse_id: draft.warehouse_id || '',
      zone_id: draft.zone_id || ''
    });
    page.value = 1;
    return load();
  }

  function reset() {
    Object.assign(draft, emptyFilters());
    return search();
  }

  function changeWarehouse() {
    draft.zone_id = '';
    return search();
  }

  function changePage(value: number) {
    page.value = value;
    return load();
  }

  function changePageSize(value: number) {
    pageSize.value = value;
    page.value = 1;
    return load();
  }

  onBeforeUnmount(() => {
    latest += 1;
  });

  return {
    rows,
    total,
    page,
    pageSize,
    loading,
    error,
    draft,
    applied,
    selectedRows,
    options,
    hasFilters,
    zones,
    load,
    loadOptions,
    search,
    reset,
    changeWarehouse,
    changePage,
    changePageSize
  };
}

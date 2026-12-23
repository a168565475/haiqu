import { computed, ref, watch } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import { ElMessage } from 'element-plus';
import { fetchMaterialFilterOptions, fetchMaterialInventory } from '@/api/inventory';
import { useListPage } from '@/hooks/use-list-page';
import { apiErrorMessage } from '@/utils/api-error';
import type { MaterialFilterOptions, MaterialInventoryRow } from '@/types/inventory';

export type StockKind = 'RAW' | 'SEMI';
export type StockRow = MaterialInventoryRow & { id: string };

const DEFAULT_SECTION = 'TUBE';
const newFilters = () => ({ q: '', processing_status: '', warehouse_id: '', zone_id: '', bom_section: '' });
type Filters = ReturnType<typeof newFilters>;

export function useMaterialStock() {
  const route = useRoute();
  const router = useRouter();
  const options = ref<MaterialFilterOptions>({ warehouses: [], zones: [], sections: [] });
  const stockKind = computed<StockKind>(() => (route.query.stock_kind === 'SEMI' ? 'SEMI' : 'RAW'));

  const list = useListPage<StockRow, Filters>({
    filters: newFilters,
    ordering: '',
    async fetch({ filters, page, pageSize }) {
      const section = filters.bom_section || DEFAULT_SECTION;
      // 喷塑状态只对半成品管材有意义
      const coating = stockKind.value === 'SEMI' && section === DEFAULT_SECTION;
      const result = await fetchMaterialInventory({
        stock_kind: stockKind.value,
        page,
        page_size: pageSize,
        q: filters.q || undefined,
        bom_section: section,
        processing_status: (coating && filters.processing_status) || undefined,
        warehouse_id: filters.warehouse_id || undefined,
        zone_id: filters.zone_id || undefined
      });
      return {
        data: result.results.map(row => ({ ...row, id: row.inventory_key })),
        meta: { total: result.count, total_pages: Math.ceil(result.count / pageSize) }
      };
    },
    errorMessage: error => apiErrorMessage(error, { fallback: '材料库存加载失败。' }),
    refreshOnReturn: true
  });
  const { rows, total, draft, state } = list;

  const bomSections = computed(() => options.value.bom_sections?.[stockKind.value] ?? []);
  const activeSection = computed(() => state.filters.bom_section || DEFAULT_SECTION);
  const attributeFields = computed(
    () => bomSections.value.find(section => section.key === activeSection.value)?.fields ?? []
  );
  const warehousesForFilter = computed(() => {
    const type = stockKind.value === 'SEMI' ? 'SEMI_FINISHED' : 'MATERIAL';
    return options.value.warehouses.filter(item => !item.warehouse_type || item.warehouse_type === type);
  });
  const zonesForFilter = computed(() => {
    const allowed = new Set(warehousesForFilter.value.map(item => item.id));
    return options.value.zones.filter(
      item => allowed.has(item.warehouse) && (!draft.warehouse_id || item.warehouse === draft.warehouse_id)
    );
  });
  const hasFilters = computed(() => {
    const { q, processing_status: status, warehouse_id: warehouse, zone_id: zone } = state.filters;
    return Boolean(q || status || warehouse || zone);
  });

  /** 换分区或库存性质时先清掉旧数据，避免旧分区的行套上新分区的列 */
  function showSection(key: string) {
    draft.bom_section = key === DEFAULT_SECTION ? '' : key;
    draft.processing_status = '';
    rows.value = [];
    total.value = 0;
    return list.search();
  }
  function selectSection(key: string) {
    if (key !== activeSection.value) showSection(key);
  }

  function changeWarehouse() {
    draft.zone_id = '';
    return list.search();
  }

  /** 重置只清筛选条件，停留在当前分区 */
  function reset() {
    Object.assign(draft, newFilters(), { bom_section: state.filters.bom_section });
    return list.search();
  }

  function changeStockKind(kind: StockKind) {
    const query = { ...route.query };
    if (kind === 'SEMI') query.stock_kind = 'SEMI';
    else delete query.stock_kind;
    router.replace({ name: 'material-inventory', query });
  }

  // 必须同步执行：useListPage 也监听地址栏，等它先执行会把旧筛选写回新地址
  watch(
    stockKind,
    () => {
      draft.warehouse_id = '';
      draft.zone_id = '';
      showSection(bomSections.value[0]?.key ?? DEFAULT_SECTION);
    },
    { flush: 'sync' }
  );

  async function loadOptions() {
    try {
      options.value = await fetchMaterialFilterOptions();
    } catch (error) {
      ElMessage.error(apiErrorMessage(error, { fallback: '材料仓库配置加载失败。' }));
    }
  }

  return {
    ...list,
    hasFilters,
    reset,
    options,
    stockKind,
    bomSections,
    activeSection,
    attributeFields,
    warehousesForFilter,
    zonesForFilter,
    selectSection,
    changeWarehouse,
    changeStockKind,
    loadOptions
  };
}

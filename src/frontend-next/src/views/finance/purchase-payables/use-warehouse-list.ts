import { computed, onBeforeUnmount, ref, watch } from 'vue';
import { fetchPurchasePayableFilterOptions, fetchPurchasePayableLines } from '@/api/financePurchasePayables';
import { useListPage } from '@/hooks/use-list-page';
import type {
  PurchasePayableFilterOptions,
  PurchasePayableLineQuery,
  PurchasePayableListLine,
  PurchasePayableStatus
} from '@/types/financePurchasePayables';
import { requestMessage } from '../shared/request-error';

const DEFAULT_STATUS: PurchasePayableStatus = 'WAITING_PRICE';

/** 仓库收货形成的应付：状态、分区、供应商、入库日期筛选和各状态数量 */
export function useWarehouseList(enabled: () => boolean) {
  const statusCounts = ref<Partial<Record<PurchasePayableStatus, number>>>({});
  const suppliers = ref<PurchasePayableFilterOptions['suppliers']>([]);
  const materialSections = ref<PurchasePayableFilterOptions['material_sections']>([]);
  const optionsError = ref('');
  /** 勾选的行；重新查询后清空，避免带着看不见的行去核价 */
  const selected = ref<string[]>([]);
  let controller: AbortController | undefined;

  const list = useListPage<
    PurchasePayableListLine,
    Record<'q' | 'status' | 'supplier' | 'section' | 'from' | 'to', string>
  >({
    // 状态留空就是待核对，地址栏里不写默认状态
    filters: () => ({ q: '', status: '', supplier: '', section: '', from: '', to: '' }),
    ordering: '',
    errorMessage: error => requestMessage(error),
    refreshOnReturn: true,
    async fetch({ filters, page, pageSize }) {
      controller?.abort();
      selected.value = [];
      if (!enabled()) return { data: [], meta: { total: 0, total_pages: 0 } };
      const request = new AbortController();
      controller = request;
      const query: PurchasePayableLineQuery = {
        status: (filters.status || DEFAULT_STATUS) as PurchasePayableStatus,
        ...(filters.q ? { q: filters.q } : {}),
        ...(filters.supplier ? { supplier_id: filters.supplier } : {}),
        ...(filters.section
          ? { material_section: filters.section as PurchasePayableLineQuery['material_section'] }
          : {}),
        ...(filters.from ? { inbound_date_from: filters.from } : {}),
        ...(filters.to ? { inbound_date_to: filters.to } : {}),
        page,
        page_size: pageSize
      };
      try {
        const result = await fetchPurchasePayableLines(query, request.signal);
        if (controller === request) statusCounts.value = result.status_counts ?? {};
        return result;
      } catch (error) {
        if (controller === request) statusCounts.value = {};
        throw error;
      }
    }
  });
  const { draft, state } = list;

  const status = computed({
    get: () => (state.filters.status || DEFAULT_STATUS) as PurchasePayableStatus,
    set: value => {
      state.filters.status = value === DEFAULT_STATUS ? '' : value;
      draft.status = state.filters.status;
      list.changePage(1);
    }
  });
  const dates = computed<[string, string] | null>({
    get: (): [string, string] | null => (draft.from && draft.to ? [draft.from, draft.to] : null),
    set: (value: [string, string] | null) => {
      draft.from = value?.[0] ?? '';
      draft.to = value?.[1] ?? '';
    }
  });
  /** 除状态外还有没有别的条件 */
  const filtered = computed(() => {
    const { q, supplier, section, from, to } = state.filters;
    return Boolean(q || supplier || section || from || to);
  });

  function selectMaterialSection(section: string) {
    draft.section = section;
    state.filters.section = section;
    return list.changePage(1);
  }

  async function loadOptions() {
    optionsError.value = '';
    try {
      const options = await fetchPurchasePayableFilterOptions();
      suppliers.value = options.suppliers;
      materialSections.value = options.material_sections;
    } catch (error) {
      optionsError.value = requestMessage(error);
    }
  }

  watch(
    enabled,
    value => {
      if (!value) return;
      list.load();
      loadOptions();
    },
    { immediate: true }
  );
  onBeforeUnmount(() => controller?.abort());

  return {
    ...list,
    statusCounts,
    suppliers,
    materialSections,
    optionsError,
    selected,
    status,
    dates,
    filtered,
    selectMaterialSection,
    loadOptions
  };
}

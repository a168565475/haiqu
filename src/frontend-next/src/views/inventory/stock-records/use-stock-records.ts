import { computed, onBeforeUnmount, ref, watch } from 'vue';
import { fetchMaterialStockRecords } from '@/api/materialStockRecords';
import { useListPage } from '@/hooks/use-list-page';
import { workbenchErrorMessage } from '@/utils/workbench';
import type {
  MaterialStockRecord,
  MaterialStockRecordDirection,
  MaterialStockRecordSection
} from '@/types/materialStockRecords';

const DEFAULT_SECTION = 'TUBE';
const sectionNames: Partial<Record<MaterialStockRecordSection, string>> = {
  TUBE: '管材',
  FABRIC: '布面',
  HARDWARE: '五金',
  PLASTIC: '塑料件',
  AUXILIARY: '辅料',
  PACKAGING: '包材'
};
const newFilters = () => ({ task_number: '', q: '', dates: [] as string[], section: '' });
type Filters = ReturnType<typeof newFilters>;

/** 入库、出库两条路由共用；每次只看一个材料分区 */
export function useStockRecords(props: { direction: MaterialStockRecordDirection }) {
  const outgoing = computed(() => props.direction === 'OUT');
  const title = computed(() => (outgoing.value ? '材料出库记录' : '材料入库记录'));
  const showOther = ref(false);
  let request: AbortController | undefined;

  const list = useListPage<MaterialStockRecord, Filters>({
    filters: newFilters,
    ordering: '',
    async fetch({ filters, page, pageSize }) {
      request?.abort();
      request = new AbortController();
      const { signal } = request;
      const params = {
        direction: props.direction,
        section: (filters.section || DEFAULT_SECTION) as MaterialStockRecordSection,
        task_number: filters.task_number,
        q: filters.q,
        start_date: filters.dates[0],
        end_date: filters.dates[1],
        page,
        page_size: pageSize
      };
      const result = await fetchMaterialStockRecords(params, signal);
      if (!signal.aborted) showOther.value = result.show_other;
      return { data: result.data, meta: { total: result.total, total_pages: Math.ceil(result.total / pageSize) } };
    },
    errorMessage: error => workbenchErrorMessage(error, `查询${title.value}`)
  });
  const { rows, draft, state } = list;

  const section = computed(() => (state.filters.section || DEFAULT_SECTION) as MaterialStockRecordSection);
  const visibleSections = computed<Record<string, string>>(() =>
    showOther.value || section.value === 'OTHER' ? { ...sectionNames, OTHER: '其他材料' } : sectionNames
  );
  const hasFilters = computed(() => {
    const { task_number: task, q, dates } = state.filters;
    return Boolean(task || q || dates.length);
  });

  function selectSection(value: string) {
    if (value === section.value) return;
    rows.value = [];
    // 切换分区沿用已查询的条件，还没点查询的输入不生效
    state.filters.section = value === DEFAULT_SECTION ? '' : value;
    draft.section = state.filters.section;
    list.changePage(1);
  }

  /** 重置只清筛选条件，停留在当前分区 */
  function reset() {
    Object.assign(draft, newFilters(), { section: state.filters.section });
    return list.search();
  }

  watch(
    () => props.direction,
    () => {
      rows.value = [];
      state.filters.section = '';
      draft.section = '';
      list.changePage(1);
    }
  );
  onBeforeUnmount(() => request?.abort());

  return { ...list, outgoing, title, section, visibleSections, hasFilters, selectSection, reset };
}

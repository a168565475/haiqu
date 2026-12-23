import { computed, onBeforeUnmount, reactive, ref, watch } from 'vue';
import type { Ref } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import type { LocationQuery, LocationQueryRaw } from 'vue-router';
import { onPageReturn } from '@/composables/usePageActive';

type FilterValue = string | boolean | string[];
type FilterShape<Filters> = { [Key in keyof Filters]: FilterValue };

export interface ListState<Filters, Ordering extends string> {
  filters: Filters;
  page: number;
  pageSize: number;
  ordering: Ordering;
}

export interface ListResult<Row> {
  data: Row[];
  meta: { total: number; total_pages: number };
}

export interface ListPageOptions<Row, Filters, Ordering extends string> {
  /** 筛选项及其默认值；键名同时是地址栏参数名 */
  filters: () => Filters;
  ordering: Ordering;
  fetch: (state: ListState<Filters, Ordering>) => Promise<ListResult<Row>>;
  errorMessage: (error: unknown) => string;
  /** 从其他页签切回时重新读取当前页 */
  refreshOnReturn?: boolean;
}

export const PAGE_SIZES = [20, 50, 100];
const DEFAULT_PAGE_SIZE = 50;
const pagingKeys = ['page', 'page_size', 'ordering'];

/** 控件清空后可能给出 null 或 undefined，一律当作没有条件 */
function encode(value: FilterValue | null | undefined): string {
  if (value === null || value === undefined) return '';
  if (typeof value === 'boolean') return value ? '1' : '';
  return Array.isArray(value) ? value.join(',') : value.trim();
}

function decode<Value extends FilterValue>(text: string, initial: Value): Value {
  if (typeof initial === 'boolean') return (text === '1') as Value;
  if (Array.isArray(initial)) return (text ? text.split(',') : []) as unknown as Value;
  return text as Value;
}

function positiveInteger(text: unknown, fallback: number) {
  return typeof text === 'string' && /^[1-9]\d{0,5}$/.test(text) ? Number(text) : fallback;
}

/**
 * 列表页的查询、分页、排序、加载和地址栏同步。
 *
 * - draft 是筛选区正在填写的内容，点查询后才成为 applied；分页和导出只用 applied
 * - 连续查询时只采用最后一次的结果
 * - 筛选、页码、排序写在地址栏，刷新或转发链接后保留
 */
export function useListPage<Row, Filters extends FilterShape<Filters>, Ordering extends string = string>(
  options: ListPageOptions<Row, Filters, Ordering>
) {
  const route = useRoute();
  const router = useRouter();

  const rows = ref([]) as Ref<Row[]>;
  const total = ref(0);
  const loading = ref(false);
  const error = ref('');
  const draft = reactive(options.filters()) as Filters;
  const state = reactive({
    filters: options.filters(),
    page: 1,
    pageSize: DEFAULT_PAGE_SIZE,
    ordering: options.ordering
  }) as ListState<Filters, Ordering>;

  const filterKeys = Object.keys(options.filters()) as Array<keyof Filters & string>;
  const ownKeys = [...filterKeys, ...pagingKeys];

  let latest = 0;

  function toQuery(): LocationQueryRaw {
    const query: LocationQueryRaw = {};
    filterKeys.forEach(key => {
      const text = encode(state.filters[key]);
      if (text) query[key] = text;
    });
    if (state.page > 1) query.page = String(state.page);
    if (state.pageSize !== DEFAULT_PAGE_SIZE) query.page_size = String(state.pageSize);
    if (state.ordering !== options.ordering) query.ordering = state.ordering;
    return query;
  }

  function readQuery(query: LocationQuery) {
    const initial = options.filters();
    filterKeys.forEach(key => {
      const text = query[key];
      if (typeof text === 'string') initial[key] = decode(text, initial[key]);
    });
    const pageSize = positiveInteger(query.page_size, DEFAULT_PAGE_SIZE);
    Object.assign(state.filters, initial);
    Object.assign(draft, options.filters(), initial);
    state.page = positiveInteger(query.page, 1);
    state.pageSize = PAGE_SIZES.includes(pageSize) ? pageSize : DEFAULT_PAGE_SIZE;
    state.ordering = (typeof query.ordering === 'string' ? query.ordering : options.ordering) as Ordering;
  }

  function ownPart(query: LocationQuery | LocationQueryRaw) {
    return JSON.stringify(ownKeys.map(key => query[key] ?? ''));
  }

  function syncUrl() {
    // 本页在后台页签时，地址栏属于别的页面
    if (router.currentRoute.value.path !== route.path) return;
    const query = toQuery();
    if (ownPart(query) === ownPart(route.query)) return;
    const others = Object.fromEntries(Object.entries(route.query).filter(([key]) => !ownKeys.includes(key)));
    router.replace({ query: { ...others, ...query }, hash: route.hash });
  }

  async function load(): Promise<void> {
    latest += 1;
    const request = latest;
    loading.value = true;
    error.value = '';
    syncUrl();
    try {
      const result = await options.fetch(state);
      if (request !== latest) return;
      rows.value = result.data;
      total.value = result.meta.total;
      // 删除或筛选后当前页超出范围，退到最后一页
      if (result.meta.total_pages > 0 && state.page > result.meta.total_pages) {
        state.page = result.meta.total_pages;
        await load();
      }
    } catch (cause) {
      if (request !== latest) return;
      rows.value = [];
      total.value = 0;
      error.value = options.errorMessage(cause);
    } finally {
      if (request === latest) loading.value = false;
    }
  }

  function search() {
    const initial = options.filters();
    filterKeys.forEach(key => {
      state.filters[key] = decode(encode(draft[key]), initial[key]);
    });
    state.page = 1;
    return load();
  }

  function reset() {
    Object.assign(draft, options.filters());
    state.ordering = options.ordering;
    return search();
  }

  function changePage(page: number) {
    state.page = page;
    return load();
  }

  function changePageSize(size: number) {
    state.pageSize = size;
    state.page = 1;
    return load();
  }

  function changeOrdering(ordering?: Ordering) {
    state.ordering = ordering ?? options.ordering;
    state.page = 1;
    return load();
  }

  readQuery(route.query);

  // 从别处带着筛选条件打开同一列表时按新条件查询；不带条件（例如点菜单）则保留现有结果
  watch(
    () => route.query,
    query => {
      if (ownPart(query) === ownPart(toQuery())) return;
      if (ownKeys.some(key => query[key] !== undefined)) {
        readQuery(query);
        load();
      } else {
        syncUrl();
      }
    }
  );

  if (options.refreshOnReturn) onPageReturn(load);
  onBeforeUnmount(() => {
    latest += 1;
  });

  return {
    rows,
    total,
    loading,
    error,
    draft,
    state,
    hasFilters: computed(() => filterKeys.some(key => encode(state.filters[key]))),
    load,
    search,
    reset,
    changePage,
    changePageSize,
    changeOrdering
  };
}

import { computed, onBeforeUnmount, onMounted, reactive, ref, shallowRef, watch } from 'vue';
import { fetchProductionDashboard } from '@/api/productionDashboard';
import type {
  ProductionDashboardCategory,
  ProductionDashboardFocus,
  ProductionDashboardPayload,
  ProductionDashboardQuery,
  ProductionDashboardRole,
  ProductionDashboardStatus
} from '@/types/productionDashboard';
import { clockText, dateInShanghai, withRevokedSections } from './presentation';

const STALE_AFTER_MS = 300_000;

export type PageState = 'loading' | 'ready' | 'stale' | 'empty' | 'forbidden' | 'error';

export const isForbiddenError = (error: unknown) => {
  const status = (error as { response?: { status?: number } })?.response?.status;
  return status === 401 || status === 403;
};

/** 生产工作台主数据：筛选、重点切换、刷新失败保留上次快照、无权限立即清空 */
export function useDashboard(role: () => ProductionDashboardRole) {
  const data = shallowRef<ProductionDashboardPayload | null>(null);
  const loading = ref(false);
  const requestError = ref('');
  const forbidden = ref(false);
  const now = ref(Date.now());
  const form = reactive({
    q: '',
    days: 7 as 3 | 7,
    status: 'ALL' as ProductionDashboardStatus,
    production_date: dateInShanghai()
  });
  const category = ref<ProductionDashboardCategory>('METAL');
  const focus = ref<ProductionDashboardFocus>('ALL');
  /** 主数据整体清空过几次；日期明细窗口跟着关闭 */
  const resets = ref(0);
  let query: ProductionDashboardQuery = {};
  let controller: AbortController | undefined;
  let sequence = 0;
  let timer: ReturnType<typeof setInterval> | undefined;

  const stale = computed(() => {
    if (!data.value) return false;
    return Boolean(requestError.value) || now.value - Date.parse(data.value.generated_at) >= STALE_AFTER_MS;
  });
  const pageState = computed<PageState>(() => {
    const states = data.value ? Object.values(data.value.sections).map(section => section.state) : [];
    if (forbidden.value || (states.length && states.every(state => state === 'FORBIDDEN'))) return 'forbidden';
    if (!data.value) return !loading.value && requestError.value ? 'error' : 'loading';
    if (stale.value) return 'stale';
    return states.every(state => state === 'EMPTY') ? 'empty' : 'ready';
  });
  const updated = computed(() => (data.value ? clockText(data.value.generated_at) : ''));

  /** 作废进行中的请求，迟到的结果不再写回 */
  function cancel() {
    sequence += 1;
    controller?.abort();
    loading.value = false;
  }

  function clearProtectedData() {
    cancel();
    requestError.value = '';
    data.value = null;
    forbidden.value = true;
    resets.value += 1;
  }

  function clearRevokedSections(latest: ProductionDashboardPayload) {
    const next = data.value && withRevokedSections(data.value, latest);
    if (!next) return;
    // 旧的主请求也不能把已撤权的内容带回来
    cancel();
    data.value = next;
  }

  async function load(clear = false) {
    // 总览的“今日入库”跟着上海日期走；车间保留手选的历史日期
    if (role() === 'executive') query = { ...query, production_date: dateInShanghai() };
    cancel();
    const request = new AbortController();
    controller = request;
    const current = sequence;
    loading.value = true;
    requestError.value = '';
    forbidden.value = false;
    if (clear) {
      resets.value += 1;
      data.value = null;
    }
    try {
      const result = await fetchProductionDashboard(query, request.signal);
      if (current !== sequence) return;
      data.value = result;
      if (result.sections.tasks.state === 'FORBIDDEN') resets.value += 1;
      now.value = Date.now();
    } catch (error) {
      if (current !== sequence || request.signal.aborted) return;
      if (isForbiddenError(error)) clearProtectedData();
      else requestError.value = '生产信息暂时无法加载，请稍后重试。';
    } finally {
      if (current === sequence) loading.value = false;
    }
  }

  function applyFilters() {
    focus.value = 'ALL';
    query = {
      q: form.q.trim(),
      days: form.days,
      status: form.status,
      focus: focus.value,
      workshop: category.value,
      production_date: form.production_date
    };
    load(true);
  }

  function reset() {
    Object.assign(form, { q: '', days: 7, status: 'ALL', production_date: dateInShanghai() });
    applyFilters();
  }

  /** 点指标只看这一类，再点一次恢复全部 */
  function selectFocus(value: ProductionDashboardFocus) {
    focus.value = focus.value === value ? 'ALL' : value;
    query = { ...query, focus: focus.value };
    load(true);
  }

  function selectCategory(value: ProductionDashboardCategory) {
    category.value = value;
    query = { ...query, workshop: value };
    load(true);
  }

  onMounted(() => {
    applyFilters();
    timer = setInterval(() => {
      now.value = Date.now();
    }, 30_000);
  });
  watch(role, reset);
  onBeforeUnmount(() => {
    cancel();
    clearInterval(timer);
  });

  return {
    data,
    loading,
    requestError,
    form,
    category,
    focus,
    resets,
    pageState,
    updated,
    load,
    applyFilters,
    reset,
    selectFocus,
    selectCategory,
    clearProtectedData,
    clearRevokedSections
  };
}

export type Dashboard = ReturnType<typeof useDashboard>;

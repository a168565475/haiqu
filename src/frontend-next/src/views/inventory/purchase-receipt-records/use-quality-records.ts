import { computed, onBeforeUnmount, ref, watch } from 'vue';
import { qualitySourcePermissions } from '@/config/sidebarMenu';
import { fetchPurchaseReceiptRecords } from '@/api/inventory';
import { fetchOutsourcingQualityReceipts } from '@/api/outsourcingQuality';
import { onPageReturn } from '@/composables/usePageActive';
import { apiErrorMessage } from '@/utils/api-error';
import { canOpenMenu } from '@/router/pageAccess';
import { useAuthStore } from '@/stores/auth';
import { sourceOptions, statusOptions } from './quality-records';
import type { QualityRow, QualitySource, QualityStatus } from './quality-records';

const DEFAULT_PAGE_SIZE = 20;

interface ListRequest {
  version: number;
  kind: QualitySource;
  status: QualityStatus;
  q: string;
  /** 只取数量时每页一条，不影响列表 */
  showRows: boolean;
}

/** 两种来源、两种状态的检验列表；角标数量和列表同一轮读取，换来源后旧结果一律作废 */
export function useQualityRecords() {
  const auth = useAuthStore();
  const allowed = (kind: QualitySource) =>
    canOpenMenu(
      { key: 'purchase-receipt-records', label: '品质检验', anyPermissions: qualitySourcePermissions[kind] },
      auth
    );
  const canPurchase = computed(() => allowed('PURCHASE'));
  const canOutsourcing = computed(() => allowed('OUTSOURCING'));

  const source = ref<QualitySource>('PURCHASE');
  const quality = ref<QualityStatus>('PENDING');
  const keyword = ref('');
  const appliedKeyword = ref('');
  const page = ref(1);
  const pageSize = ref(DEFAULT_PAGE_SIZE);
  const result = ref<{ data: QualityRow[]; total: number }>({ data: [], total: 0 });
  const loading = ref(false);
  const loadError = ref('');
  const countError = ref(false);
  const pendingBySource = ref<Partial<Record<QualitySource, number>>>({});
  const countsByStatus = ref<Partial<Record<QualityStatus, number>>>({});
  let latest = 0;
  /** 刚打开、还没点过任何东西 */
  let opening = true;

  const outsourcing = computed(() => source.value === 'OUTSOURCING');
  const sourceTabs = computed(() =>
    sourceOptions
      .filter(option => allowed(option.value))
      .map(option => ({ ...option, count: pendingBySource.value[option.value], note: '待检' }))
  );
  const statusTabs = computed(() =>
    statusOptions.map(option => ({ ...option, count: countsByStatus.value[option.value] }))
  );

  function requestParams({ status, q, showRows }: ListRequest) {
    if (!showRows) return { quality: status, q, page: 1, page_size: 1 };
    const size = pageSize.value === DEFAULT_PAGE_SIZE ? {} : { page_size: pageSize.value };
    return { quality: status, q, page: page.value, ...size };
  }

  async function fetchBatches(request: ListRequest): Promise<{ data: QualityRow[]; total: number }> {
    const params = requestParams(request);
    if (request.kind === 'PURCHASE') return fetchPurchaseReceiptRecords(params);
    const response = await fetchOutsourcingQualityReceipts(params);
    return { data: response.data, total: response.meta.total };
  }

  /** 默认来源没有待检、另一来源有，就直接停在有的那边，和菜单上的数字对得上 */
  function openPendingSource() {
    if (!opening) return;
    const counts = sourceTabs.value.map(tab => tab.count);
    if (counts.includes(undefined)) return;
    opening = false;
    const pending = sourceTabs.value.find(tab => tab.count);
    if (pending && !pendingBySource.value[source.value]) showSource(pending.value);
  }

  async function loadBatchList(request: ListRequest) {
    const { version, kind, status, q, showRows } = request;
    try {
      const response = await fetchBatches(request);
      if (version !== latest) return;
      if (kind === source.value && q === appliedKeyword.value) countsByStatus.value[status] = response.total;
      if (status === 'PENDING' && !q) pendingBySource.value[kind] = response.total;
      if (showRows) result.value = response;
      openPendingSource();
    } catch (cause) {
      if (version !== latest) return;
      if (showRows) {
        result.value = { data: [], total: 0 };
        loadError.value = apiErrorMessage(cause, { fallback: '品质检验记录加载失败，请重试。' });
      } else {
        countError.value = true;
      }
    } finally {
      if (showRows && version === latest) loading.value = false;
    }
  }

  function load() {
    latest += 1;
    const version = latest;
    const kind = source.value;
    const q = appliedKeyword.value;
    loading.value = allowed(kind);
    loadError.value = '';
    countError.value = false;
    pendingBySource.value = {};
    countsByStatus.value = {};
    if (!loading.value) {
      result.value = { data: [], total: 0 };
      return;
    }
    statusOptions.forEach(({ value: status }) => {
      loadBatchList({ version, kind, status, q, showRows: status === quality.value });
    });
    sourceTabs.value.forEach(({ value }) => {
      // 未搜索时，当前来源的待检列表同时提供来源角标
      if (value !== kind || q) loadBatchList({ version, kind: value, status: 'PENDING', q: '', showRows: false });
    });
  }

  function search() {
    opening = false;
    appliedKeyword.value = keyword.value.trim();
    page.value = 1;
    load();
  }

  function reset() {
    keyword.value = '';
    search();
  }

  function changeTab(value: QualityStatus) {
    opening = false;
    quality.value = value;
    page.value = 1;
    load();
  }

  function changePage(value: number) {
    page.value = value;
    load();
  }

  function changePageSize(value: number) {
    pageSize.value = value;
    changePage(1);
  }

  function showSource(next: QualitySource) {
    source.value = next;
    quality.value = 'PENDING';
    result.value = { data: [], total: 0 };
    keyword.value = '';
    appliedKeyword.value = '';
    page.value = 1;
    load();
  }

  function switchSource(next: QualitySource) {
    opening = false;
    showSource(next);
  }

  watch(
    [canPurchase, canOutsourcing],
    ([purchase, external]) => showSource(external && !purchase ? 'OUTSOURCING' : 'PURCHASE'),
    { immediate: true }
  );
  onPageReturn(load);
  onBeforeUnmount(() => {
    latest += 1;
  });

  return {
    source,
    outsourcing,
    sourceTabs,
    quality,
    statusTabs,
    keyword,
    page,
    pageSize,
    result,
    loading,
    loadError,
    countError,
    load,
    search,
    reset,
    changeTab,
    changePage,
    changePageSize,
    switchSource
  };
}

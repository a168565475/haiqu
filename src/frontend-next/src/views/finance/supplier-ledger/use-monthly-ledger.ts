import { computed, ref, shallowRef, watch } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import type { LocationQueryRaw } from 'vue-router';
import {
  fetchSupplierLedger,
  fetchSupplierLedgerEntries,
  fetchSupplierLedgerOptions
} from '@/api/financeSupplierLedger';
import { onPageReturn } from '@/composables/usePageActive';
import { PAGE_SIZES } from '@/hooks/use-list-page';
import { useAuthStore } from '@/stores/auth';
import type {
  SupplierLedgerEntryPage,
  SupplierLedgerOption,
  SupplierLedgerSummaryPage
} from '@/types/financeSupplierLedger';
import { httpStatus } from '../shared/request-error';
import { ledgerToday, optionKey, partyFilter } from '../supplierLedgerDisplay';

export type PartyTypeFilter = '' | 'SUPPLIER' | 'FACTORY';
const currentMonth = () => ledgerToday().slice(0, 7);

function errorText(cause: unknown) {
  const status = httpStatus(cause);
  if (status === 403) return '无权查看供应商往来明细。';
  return status === 404 ? '该供应商或页码没有可查看的记录。' : '供应商往来明细加载失败，请重试。';
}

/** 供应商月度往来：筛选、页码和正在看的单位都写在地址栏，点进逐笔明细后可以返回 */
export function useMonthlyLedger() {
  const route = useRoute();
  const router = useRouter();
  const auth = useAuthStore();
  const has = (code: string) => auth.user?.is_superuser === true || auth.hasPermission(code);
  const canView = computed(() => auth.identityReady && has('finance.view_supplierledger'));

  function queryValue(name: string) {
    const value = route.query[name];
    return typeof value === 'string' ? value : undefined;
  }
  function pageNumber(key: string) {
    const value = Number(queryValue(key));
    return Number.isSafeInteger(value) && value > 0 ? value : 1;
  }
  function pageSizeOf(key: string) {
    const value = Number(queryValue(key));
    return PAGE_SIZES.includes(value) ? value : 50;
  }
  const updateQuery = (change: LocationQueryRaw) =>
    router.push({ name: 'finance-supplier-ledger', query: { ...route.query, ...change } });

  const appliedMonth = computed(() => queryValue('month') ?? currentMonth());
  const appliedParty = computed(() => {
    const factoryId = queryValue('factory_id');
    return factoryId ? `factory:${factoryId}` : queryValue('supplier_id');
  });
  const partyType = computed<PartyTypeFilter>({
    get: () => (['SUPPLIER', 'FACTORY'] as const).find(key => key === queryValue('party_type')) ?? '',
    set: value => updateQuery({ party_type: value || undefined, page: undefined })
  });
  const withBalance = computed<boolean>({
    get: () => queryValue('with_balance') === '1',
    set: value => updateQuery({ with_balance: value ? '1' : undefined, page: undefined })
  });
  const detailId = computed(() => queryValue('detail'));
  const page = computed(() => pageNumber(detailId.value ? 'detail_page' : 'page'));
  const pageSize = computed(() => pageSizeOf(detailId.value ? 'detail_size' : 'page_size'));

  const changePage = (value: number) => updateQuery(detailId.value ? { detail_page: value } : { page: value });
  const changePageSize = (value: number) =>
    updateQuery(
      detailId.value ? { detail_size: value, detail_page: undefined } : { page_size: value, page: undefined }
    );

  const draftMonth = ref(appliedMonth.value);
  const draftSupplier = ref(appliedParty.value);
  watch([appliedMonth, appliedParty], ([month, supplier]) => {
    draftMonth.value = month;
    draftSupplier.value = supplier;
  });

  const options = shallowRef<SupplierLedgerOption[]>([]);
  const optionsError = ref(false);
  const optionsLoading = ref(false);
  const summary = shallowRef<SupplierLedgerSummaryPage>();
  const detail = shallowRef<SupplierLedgerEntryPage>();
  const error = ref('');
  const loading = ref(false);
  const reloads = ref(0);
  const optionReloads = ref(0);
  function reload() {
    reloads.value += 1;
  }
  function reloadOptions() {
    optionReloads.value += 1;
  }
  onPageReturn(reload);

  /** 筛选到某家加工厂时，要有已确认的外发应付才能付款和抵账 */
  const partyCanSettle = computed(
    () =>
      !queryValue('factory_id') || options.value.some(item => optionKey(item) === appliedParty.value && item.can_settle)
  );

  function applyFilters() {
    const month = draftMonth.value || currentMonth();
    const supplier = draftSupplier.value || undefined;
    if (month === appliedMonth.value && supplier === appliedParty.value && pageNumber('page') === 1) {
      reload();
      return;
    }
    updateQuery({
      month,
      supplier_id: undefined,
      factory_id: undefined,
      ...(supplier ? partyFilter(supplier) : {}),
      page: undefined
    });
  }

  function reset() {
    draftMonth.value = currentMonth();
    draftSupplier.value = undefined;
    applyFilters();
  }

  const filtered = computed(() => Boolean(appliedParty.value || partyType.value || withBalance.value));
  /** 只清往来单位、类型和欠款条件，保留正在看的月份 */
  function clearFilters() {
    draftSupplier.value = undefined;
    updateQuery({
      supplier_id: undefined,
      factory_id: undefined,
      party_type: undefined,
      with_balance: undefined,
      page: undefined
    });
  }

  const showDetail = (party: string) => updateQuery({ detail: party });
  const showSummary = () => updateQuery({ detail: undefined, detail_page: undefined, detail_size: undefined });

  watch(
    [canView, () => auth.identityGeneration, optionReloads],
    async ([allowed], _, cleanup) => {
      const controller = new AbortController();
      cleanup(() => controller.abort());
      options.value = [];
      optionsError.value = false;
      optionsLoading.value = allowed;
      if (!allowed) return;
      try {
        const result = await fetchSupplierLedgerOptions(controller.signal);
        if (!controller.signal.aborted) options.value = result;
      } catch {
        if (!controller.signal.aborted) optionsError.value = true;
      } finally {
        if (!controller.signal.aborted) optionsLoading.value = false;
      }
    },
    { immediate: true }
  );

  async function read(signal: AbortSignal) {
    const month = appliedMonth.value;
    const paging = { page: page.value, page_size: pageSize.value };
    if (detailId.value) {
      const result = await fetchSupplierLedgerEntries({ month, ...partyFilter(detailId.value), ...paging }, signal);
      if (!signal.aborted) detail.value = result;
      return;
    }
    const result = await fetchSupplierLedger(
      {
        month,
        ...(appliedParty.value ? partyFilter(appliedParty.value) : {}),
        ...(partyType.value ? { party_type: partyType.value } : {}),
        ...(withBalance.value ? { with_balance: true } : {}),
        ...paging
      },
      signal
    );
    if (!signal.aborted) summary.value = result;
  }

  watch(
    [
      appliedMonth,
      appliedParty,
      detailId,
      page,
      pageSize,
      partyType,
      withBalance,
      canView,
      () => auth.identityGeneration,
      reloads
    ],
    async (_, __, cleanup) => {
      const controller = new AbortController();
      cleanup(() => controller.abort());
      error.value = '';
      summary.value = undefined;
      detail.value = undefined;
      loading.value = canView.value;
      if (!canView.value) return;
      try {
        await read(controller.signal);
      } catch (cause) {
        if (!controller.signal.aborted) error.value = errorText(cause);
      } finally {
        if (!controller.signal.aborted) loading.value = false;
      }
    },
    { immediate: true }
  );

  return {
    has,
    canView,
    appliedMonth,
    appliedParty,
    partyType,
    withBalance,
    detailId,
    page,
    pageSize,
    changePage,
    changePageSize,
    draftMonth,
    draftSupplier,
    options,
    optionsError,
    optionsLoading,
    partyCanSettle,
    summary,
    detail,
    error,
    loading,
    reload,
    reloadOptions,
    applyFilters,
    reset,
    filtered,
    clearFilters,
    showDetail,
    showSummary
  };
}

import { computed, reactive, ref, shallowRef, watch } from 'vue';
import type { Ref } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import type { LocationQueryRaw } from 'vue-router';
import {
  fetchSupplierDuePayables,
  fetchSupplierPaymentApplications,
  fetchSupplierPaymentRecords,
  fetchSupplierPaymentSuppliers
} from '@/api/financeSupplierPayments';
import { onPageReturn } from '@/composables/usePageActive';
import { PAGE_SIZES } from '@/hooks/use-list-page';
import type { SupplierLedgerOption, SupplierLedgerQuery } from '@/types/financeSupplierLedger';
import type {
  SupplierDuePayableSummary,
  SupplierPaymentApplicationRow,
  SupplierPaymentPage,
  SupplierPaymentRecord
} from '@/types/financeSupplierPayments';
import { httpStatus, loadMessage } from '../shared/request-error';
import { ledgerToday, partyFilter } from '../supplierLedgerDisplay';

export type PaymentTab = 'applications' | 'payments' | 'due';

const currentMonth = () => ledgerToday().slice(0, 7);
const defaultFilters = () => ({ month: currentMonth(), supplierId: '' });

/** 三个列表共用的分页、加载和报错，直接交给 ListTable */
export interface PaymentTableState {
  total: number;
  page: number;
  pageSize: number;
  loading: boolean;
  error: string;
  errorTitle: string;
  onRetry: () => void;
  'onUpdate:page': (page: number) => void;
  'onUpdate:pageSize': (size: number) => void;
}

/** 付款申请、付款记录、到期货款三个列表。到期货款的筛选和页码写在地址栏，便于从别处直接打开 */
export function usePaymentLists(canView: Ref<boolean>) {
  const route = useRoute();
  const router = useRouter();

  function queryText(key: string) {
    const value = route.query[key];
    return typeof value === 'string' ? value : undefined;
  }
  function queryPage(key: string) {
    const value = Number(queryText(key));
    return Number.isSafeInteger(value) && value > 0 ? value : 1;
  }
  function querySize(key: string) {
    const value = Number(queryText(key));
    return PAGE_SIZES.includes(value) ? value : 50;
  }
  const queryFilters = () => ({
    month: queryText('month') || currentMonth(),
    supplierId: queryText('factory_id') ? `factory:${queryText('factory_id')}` : queryText('supplier_id') || ''
  });
  const queryPaging = () => ({ page: queryPage('page'), size: querySize('page_size') });

  const startsOnDue = queryText('tab') === 'due';
  const tab = ref<PaymentTab>(startsOnDue ? 'due' : 'applications');
  const initialDue = startsOnDue ? queryFilters() : defaultFilters();
  // 申请和付款记录共用一套筛选，到期货款另算
  const filtersByView = reactive({
    payments: { draft: defaultFilters(), applied: defaultFilters() },
    due: { draft: { ...initialDue }, applied: initialDue }
  });
  const filters = computed(() => (tab.value === 'due' ? filtersByView.due : filtersByView.payments));
  const applied = computed(() => filters.value.applied);
  const pagination = reactive({
    applications: { page: 1, size: 50 },
    payments: { page: 1, size: 50 },
    due: startsOnDue ? queryPaging() : { page: 1, size: 50 }
  });
  const paging = computed(() => pagination[tab.value]);

  const total = ref(0);
  const applications = shallowRef<SupplierPaymentApplicationRow[]>([]);
  const payments = shallowRef<SupplierPaymentRecord[]>([]);
  const duePayables = shallowRef<SupplierDuePayableSummary[]>([]);
  const suppliers = shallowRef<SupplierLedgerOption[]>([]);
  const rowsLoading = ref(false);
  const supplierLoading = ref(false);
  const rowsError = ref('');
  const supplierError = ref('');
  const rowReloads = ref(0);
  const supplierReloads = ref(0);
  function reloadRows() {
    rowReloads.value += 1;
  }
  function reloadSuppliers() {
    supplierReloads.value += 1;
  }
  onPageReturn(reloadRows);

  watch(
    [canView, supplierReloads],
    async ([visible], _, cleanup) => {
      if (!visible) return;
      const controller = new AbortController();
      cleanup(() => controller.abort());
      supplierLoading.value = true;
      supplierError.value = '';
      try {
        const options = await fetchSupplierPaymentSuppliers(controller.signal);
        if (!controller.signal.aborted) suppliers.value = options;
      } catch (cause) {
        if (!controller.signal.aborted) supplierError.value = loadMessage(cause, '供应商选项加载失败。');
      } finally {
        if (!controller.signal.aborted) supplierLoading.value = false;
      }
    },
    { immediate: true }
  );

  async function readInto<Row>(target: Ref<Row[]>, request: Promise<SupplierPaymentPage<Row>>, signal: AbortSignal) {
    const result = await request;
    if (signal.aborted) return;
    target.value = result.data;
    total.value = result.meta.total;
  }

  function readRows(current: PaymentTab, query: SupplierLedgerQuery, signal: AbortSignal) {
    if (current === 'applications') {
      return readInto(applications, fetchSupplierPaymentApplications(query, signal), signal);
    }
    if (current === 'payments') {
      return readInto(payments, fetchSupplierPaymentRecords(query, signal), signal);
    }
    return readInto(duePayables, fetchSupplierDuePayables(query, signal), signal);
  }

  watch(
    [canView, tab, applied, () => paging.value.page, () => paging.value.size, rowReloads],
    async ([visible, current, { month, supplierId }, page, size], _, cleanup) => {
      if (!visible) return;
      const controller = new AbortController();
      const { signal } = controller;
      cleanup(() => controller.abort());
      rowsError.value = '';
      rowsLoading.value = true;
      const party = supplierId ? partyFilter(supplierId) : {};
      try {
        await readRows(current, { month, ...party, page, page_size: size }, signal);
      } catch (cause) {
        if (signal.aborted) return;
        // 最后一页的记录办完后退到上一页
        if (page > 1 && httpStatus(cause) === 404) paging.value.page = page - 1;
        else rowsError.value = loadMessage(cause, '付款列表加载失败。');
      } finally {
        if (!signal.aborted) rowsLoading.value = false;
      }
    },
    { immediate: true }
  );

  const isCurrentPage = () => router.currentRoute.value.name === route.name;

  function updateDueQuery(change: LocationQueryRaw = {}) {
    if (!isCurrentPage()) return;
    const { month, supplierId } = filtersByView.due.applied;
    router.replace({
      query: {
        ...route.query,
        tab: 'due',
        month,
        supplier_id: undefined,
        factory_id: undefined,
        ...(supplierId ? partyFilter(supplierId) : {}),
        page: pagination.due.page,
        page_size: pagination.due.size,
        ...change
      }
    });
  }

  watch([tab, applied, () => pagination.due.page, () => pagination.due.size], ([current]) => {
    if (current === 'due') updateDueQuery();
  });

  // 页签已经打开时，从别处点 ?tab=due 的链接也要切到到期货款
  watch(
    () => queryText('tab'),
    value => {
      if (value !== 'due' || tab.value === 'due') return;
      const opened = queryFilters();
      filtersByView.due = { draft: { ...opened }, applied: opened };
      pagination.due = queryPaging();
      tab.value = 'due';
    }
  );

  const dueQueryKeys = [
    'tab',
    'month',
    'supplier_id',
    'factory_id',
    'page',
    'page_size',
    'detail',
    'detail_page',
    'detail_size'
  ];
  function selectTab(next: PaymentTab) {
    if (tab.value === 'due' && next !== 'due' && isCurrentPage()) {
      const rest = Object.entries(route.query).filter(([key]) => !dueQueryKeys.includes(key));
      router.replace({ query: Object.fromEntries(rest) });
    }
    tab.value = next;
  }

  function applyFilters() {
    const { draft } = filters.value;
    filters.value.applied = { ...draft, month: draft.month || currentMonth() };
    if (tab.value === 'due') {
      pagination.due.page = 1;
      return;
    }
    pagination.applications.page = 1;
    pagination.payments.page = 1;
  }
  function reset() {
    filters.value.draft = defaultFilters();
    applyFilters();
  }
  /** 只清往来单位，保留正在看的月份 */
  function clearSupplier() {
    filters.value.draft = { ...applied.value, supplierId: '' };
    applyFilters();
  }
  function changePage(page: number) {
    paging.value.page = page;
  }
  function changePageSize(size: number) {
    paging.value.size = size;
    paging.value.page = 1;
  }

  /** 到期货款明细窗口的单位和页码 */
  const dueDetailId = computed(() => (tab.value === 'due' ? queryText('detail') : undefined));
  const dueDetailPage = computed(() => queryPage('detail_page'));
  const dueDetailSize = computed(() => querySize('detail_size'));

  return {
    tab,
    selectTab,
    filters,
    applied,
    paging,
    total,
    applications,
    payments,
    duePayables,
    suppliers,
    rowsLoading,
    supplierLoading,
    rowsError,
    supplierError,
    reloadRows,
    reloadSuppliers,
    applyFilters,
    reset,
    clearSupplier,
    changePage,
    changePageSize,
    updateDueQuery,
    dueDetailId,
    dueDetailPage,
    dueDetailSize
  };
}

import { computed, ref, shallowRef, watch } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import type { LocationQueryRaw } from 'vue-router';
import { fetchLedgerDirectory, fetchLedgerDirectoryEntries } from '@/api/financeLedgerDirectory';
import { PAGE_SIZES } from '@/hooks/use-list-page';
import { useAuthStore } from '@/stores/auth';
import type { DirectoryEntriesResponse, DirectoryKind, DirectoryResponse } from '@/types/financeLedgerDirectory';
import { httpStatus, loadMessage } from '../../shared/request-error';
import { metrics, monthKey } from './directory-amounts';

export interface AccountScope {
  year?: string;
  month?: string;
  kind?: DirectoryKind;
  /** 从付款栏点进来时记住是哪个月的付款栏 */
  settlement?: string;
}

function errorText(error: unknown, fallback: string) {
  const status = httpStatus(error);
  if (status === 403) return '无权查看供应商往来明细。';
  if (status === 404) return '未找到该单位的明细或所选页，请返回往来目录。';
  return loadMessage(error, fallback);
}

/** 旧账原表目录：查看范围都写在地址栏，从目录任意一格可点进该单位的逐笔 */
export function useLedgerDirectory() {
  const route = useRoute();
  const router = useRouter();
  const auth = useAuthStore();
  const allowed = computed(
    () => auth.identityReady && (auth.user?.is_superuser === true || auth.hasPermission('finance.view_supplierledger'))
  );

  const textParam = (name: string) => (typeof route.query[name] === 'string' ? String(route.query[name]) : '');
  const accountCode = computed(() => textParam('a_code'));
  const year = computed(() => textParam('a_year'));
  const month = computed(() => textParam('a_month'));
  const kind = computed(() => metrics.find(metric => metric.kind === textParam('a_kind'))?.kind);
  const query = computed(() => textParam('a_q'));
  const page = computed(() => Math.max(1, Number.parseInt(textParam('a_page'), 10) || 1));
  const pageSize = computed(() => {
    const size = Number(textParam('a_size'));
    return PAGE_SIZES.includes(size) ? size : 50;
  });
  const filter = ref('');
  watch(
    query,
    value => {
      filter.value = value;
    },
    { immediate: true }
  );

  const catalog = shallowRef<DirectoryResponse>();
  const entries = shallowRef<DirectoryEntriesResponse>();
  const catalogError = ref('');
  const entriesError = ref('');
  const pendingCatalog = ref(false);
  const pendingEntries = ref(false);
  const catalogReloads = ref(0);
  const entryReloads = ref(0);
  function refreshCatalog() {
    catalogReloads.value += 1;
  }
  function refreshEntries() {
    entryReloads.value += 1;
  }

  const selected = computed(() => catalog.value?.data.find(row => row.code === accountCode.value));
  const settlementDetail = computed(() => {
    const period = textParam('a_settlement');
    if (period !== month.value || year.value !== '2026' || kind.value !== 'payment') return undefined;
    return selected.value?.settlements[monthKey(period)];
  });

  /** 已认领档案的单位可以直接看它的 ERP 往来 */
  const canNavigate = computed(() => Boolean(selected.value?.party_id && selected.value.party_type));
  const erpTarget = computed(() => {
    const row = selected.value;
    if (!row?.party_id || !row.party_type) {
      return { name: 'finance-supplier-ledger', query: { view: 'monthly' } };
    }
    const party = row.party_type === 'FACTORY' ? { factory_id: row.party_id } : { supplier_id: row.party_id };
    return { name: 'finance-supplier-ledger', query: { ...route.query, view: 'monthly', ...party } };
  });

  const scopeTitle = computed(() => {
    const period =
      year.value && kind.value === 'balance'
        ? `截至 ${year.value} 年末`
        : [year.value && `${year.value} 年`, month.value && `${Number(month.value)} 月`].filter(Boolean).join(' ');
    const label = metrics.find(metric => metric.kind === kind.value)?.label;
    return [period, label].filter(Boolean).join(' · ') || '全部流水';
  });
  const scoped = computed(() => Boolean(year.value || kind.value || month.value));

  const navigate = (change: LocationQueryRaw) =>
    router.push({
      name: 'finance-supplier-ledger',
      query: { ...route.query, view: 'directory', ...change }
    });
  const openAccount = (code: string, scope: AccountScope = {}) =>
    navigate({
      a_code: code,
      a_year: scope.year,
      a_month: scope.month,
      a_kind: scope.kind,
      a_settlement: scope.settlement,
      a_q: undefined,
      a_page: undefined,
      a_size: undefined
    });
  const showCatalog = () => router.push({ name: 'finance-supplier-ledger', query: { view: 'directory' } });

  function searchEntries() {
    const input = filter.value.trim();
    if (input === query.value && page.value === 1) refreshEntries();
    else navigate({ a_q: input || undefined, a_page: undefined });
  }
  function resetSearch() {
    filter.value = '';
    searchEntries();
  }

  watch(
    [allowed, () => auth.identityGeneration, catalogReloads],
    async ([canRead], _, cleanup) => {
      const controller = new AbortController();
      cleanup(() => controller.abort());
      catalog.value = undefined;
      catalogError.value = '';
      pendingCatalog.value = canRead;
      if (!canRead) return;
      try {
        const result = await fetchLedgerDirectory(controller.signal);
        if (!controller.signal.aborted) catalog.value = result;
      } catch (error) {
        if (!controller.signal.aborted) catalogError.value = errorText(error, '原表目录加载失败。');
      } finally {
        if (!controller.signal.aborted) pendingCatalog.value = false;
      }
    },
    { immediate: true }
  );

  watch(
    [allowed, () => auth.identityGeneration, accountCode, year, month, kind, query, page, pageSize, entryReloads],
    async (_, __, cleanup) => {
      const controller = new AbortController();
      cleanup(() => controller.abort());
      entries.value = undefined;
      entriesError.value = '';
      pendingEntries.value = allowed.value && Boolean(accountCode.value);
      if (!pendingEntries.value) return;
      const scope = {
        year: year.value || undefined,
        month: month.value || undefined,
        kind: kind.value,
        q: query.value || undefined,
        page: page.value,
        page_size: pageSize.value
      };
      try {
        const result = await fetchLedgerDirectoryEntries(accountCode.value, scope, controller.signal);
        if (!controller.signal.aborted) entries.value = result;
      } catch (error) {
        if (!controller.signal.aborted) entriesError.value = errorText(error, '原表明细加载失败。');
      } finally {
        if (!controller.signal.aborted) pendingEntries.value = false;
      }
    },
    { immediate: true }
  );

  return {
    allowed,
    accountCode,
    year,
    month,
    kind,
    page,
    pageSize,
    filter,
    catalog,
    entries,
    catalogError,
    entriesError,
    pendingCatalog,
    pendingEntries,
    selected,
    settlementDetail,
    canNavigate,
    erpTarget,
    scopeTitle,
    scoped,
    navigate,
    openAccount,
    showCatalog,
    searchEntries,
    resetSearch,
    refreshCatalog,
    refreshEntries
  };
}

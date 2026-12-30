import { computed, onBeforeUnmount, ref, shallowRef, watch } from 'vue';
import type { Ref } from 'vue';
import { fetchApprovals, printApprovals } from '@/api/approvalPrint';
import { apiErrorMessage, downloadErrorMessage } from '@/utils/api-error';
import { printPdf } from '@/utils/print-pdf';
import { useAuthStore } from '@/stores/auth';
import type { ApprovalSlip } from '@/types/approvalPrint';
import { shanghaiDate } from '@/views/attendance/attendancePresentation';

export const MAX_DAYS = 31;
export const MAX_PRINT = 100;
const DAY = 86400000;

const daysAgo = (days: number) => shanghaiDate(new Date(Date.now() - days * DAY));
const recent = (): [string, string] => [daysAgo(6), daysAgo(0)];

/** 一段日期里已通过的报销、付款：读一次，筛选在页面上做；打印时后端会重新读 */
export function useApprovals(canPrint: Ref<boolean>) {
  const auth = useAuthStore();
  const dates = ref<[string, string]>(recent());
  const type = ref('');
  const printed = ref('');
  const keyword = ref('');
  const slips = shallowRef<ApprovalSlip[]>([]);
  const selected = shallowRef<ApprovalSlip[]>([]);
  const loading = ref(false);
  const error = ref('');
  const printing = ref(false);
  const printError = ref('');
  let request: AbortController | undefined;

  const rows = computed(() => {
    const text = keyword.value.trim().toLowerCase();
    return slips.value.filter(
      row =>
        (!type.value || row.type === type.value) &&
        (!printed.value || Boolean(row.printed_at) === (printed.value === 'yes')) &&
        (!text || [row.id, row.applicant, row.reason].some(value => value.toLowerCase().includes(text)))
    );
  });
  const filtered = computed(() => Boolean(type.value || printed.value || keyword.value.trim()));

  async function load() {
    request?.abort();
    slips.value = [];
    selected.value = [];
    printError.value = '';
    if (!canPrint.value) return;
    const current = new AbortController();
    request = current;
    loading.value = true;
    error.value = '';
    try {
      const found = await fetchApprovals(...dates.value, current.signal);
      if (!current.signal.aborted) slips.value = found;
    } catch (cause) {
      if (!current.signal.aborted) {
        error.value = apiErrorMessage(cause, { fallback: '暂时读不到企业微信的审批单，请稍后重试。' });
      }
    } finally {
      if (!current.signal.aborted) loading.value = false;
    }
  }

  function clearFilters() {
    type.value = '';
    printed.value = '';
    keyword.value = '';
  }

  function reset() {
    clearFilters();
    dates.value = recent();
  }

  async function print() {
    const chosen = new Set(selected.value.map(row => row.id));
    // 按表格里的顺序打，不按勾选的先后
    const numbers = rows.value.filter(row => chosen.has(row.id)).map(row => row.id);
    if (!numbers.length || numbers.length > MAX_PRINT || printing.value) return;
    printing.value = true;
    printError.value = '';
    try {
      printPdf(await printApprovals(numbers));
      const mark = { printed_at: new Date().toISOString(), printed_by: auth.user?.display_name ?? '' };
      slips.value = slips.value.map(row => (chosen.has(row.id) ? { ...row, ...mark } : row));
    } catch (cause) {
      printError.value = await downloadErrorMessage(cause, { fallback: '打印文件没有生成，请重试。' });
    } finally {
      printing.value = false;
    }
  }

  watch([dates, canPrint], load, { immediate: true });
  onBeforeUnmount(() => request?.abort());

  return {
    dates,
    type,
    printed,
    keyword,
    rows,
    selected,
    loading,
    error,
    printing,
    printError,
    filtered,
    load,
    clearFilters,
    reset,
    print
  };
}

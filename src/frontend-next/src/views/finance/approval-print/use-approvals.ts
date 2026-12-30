import { computed, onBeforeUnmount, ref, shallowRef, watch } from 'vue';
import type { Ref } from 'vue';
import { exportApprovals, fetchSavedApprovals, printApprovals, syncApprovals } from '@/api/approvalPrint';
import { apiErrorMessage, downloadErrorMessage } from '@/utils/api-error';
import { printPdf } from '@/utils/print-pdf';
import { useAuthStore } from '@/stores/auth';
import type { ApprovalSlip } from '@/types/approvalPrint';
import { shanghaiDate } from '@/views/attendance/attendancePresentation';
import { useExcelExport } from '../excelExport';

export const MAX_DAYS = 31;
export const MAX_PRINT = 100;
export const MAX_PRINT_WITH_FILES = 30;
const DAY = 86400000;

const daysAgo = (days: number) => shanghaiDate(new Date(Date.now() - days * DAY));
const recent = (): [string, string] => [daysAgo(6), daysAgo(0)];

/** 一段日期里的审批单：先显示 ERP 存着的，再向企业微信补新的；筛选在页面上做 */
export function useApprovals(canPrint: Ref<boolean>) {
  const auth = useAuthStore();
  const dates = ref<[string, string]>(recent());
  const type = ref('');
  const status = ref('');
  const printed = ref('');
  const keyword = ref('');
  const slips = shallowRef<ApprovalSlip[]>([]);
  const selected = shallowRef<ApprovalSlip[]>([]);
  const loading = ref(false);
  const syncing = ref(false);
  const error = ref('');
  const syncError = ref('');
  const withFiles = ref(false);
  const printing = ref(false);
  const printError = ref('');
  const { exporting, exportExcel } = useExcelExport();
  let request: AbortController | undefined;

  const rows = computed(() => {
    const text = keyword.value.trim().toLowerCase();
    return slips.value.filter(
      row =>
        (!type.value || row.type === type.value) &&
        (!status.value || row.status === status.value) &&
        (!printed.value || (row.printable && Boolean(row.printed_at) === (printed.value === 'yes'))) &&
        (!text || [row.id, row.applicant, row.reason].some(value => value.toLowerCase().includes(text)))
    );
  });
  const limit = computed(() => (withFiles.value ? MAX_PRINT_WITH_FILES : MAX_PRINT));
  const filtered = computed(() => Boolean(type.value || status.value || printed.value || keyword.value.trim()));

  /** 没有变化就不换，免得把刚勾的清掉 */
  function show(found: ApprovalSlip[]) {
    if (JSON.stringify(found) !== JSON.stringify(slips.value)) slips.value = found;
  }

  async function load() {
    request?.abort();
    slips.value = [];
    selected.value = [];
    error.value = '';
    syncError.value = '';
    printError.value = '';
    loading.value = false;
    syncing.value = false;
    if (!canPrint.value) return;
    const current = new AbortController();
    request = current;
    const { signal } = current;
    loading.value = true;
    try {
      const saved = await fetchSavedApprovals(...dates.value, signal);
      if (signal.aborted) return;
      show(saved);
      loading.value = !saved.length;
      syncing.value = true;
      const latest = await syncApprovals(...dates.value, signal);
      if (!signal.aborted) show(latest);
    } catch (cause) {
      if (signal.aborted) return;
      const message = apiErrorMessage(cause, { fallback: '暂时读不到企业微信的审批单，请稍后重试。' });
      if (slips.value.length) syncError.value = `没有更新成，显示的是上次存下来的。${message}`;
      else error.value = message;
    } finally {
      if (!signal.aborted) {
        loading.value = false;
        syncing.value = false;
      }
    }
  }

  function clearFilters() {
    type.value = '';
    status.value = '';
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
    if (!numbers.length || numbers.length > limit.value || printing.value) return;
    printing.value = true;
    printError.value = '';
    try {
      printPdf(await printApprovals(numbers, withFiles.value));
      const mark = { printed_at: new Date().toISOString(), printed_by: auth.user?.display_name ?? '' };
      slips.value = slips.value.map(row => (chosen.has(row.id) ? { ...row, ...mark } : row));
    } catch (cause) {
      printError.value = await downloadErrorMessage(cause, { fallback: '打印文件没有生成，请重试。' });
    } finally {
      printing.value = false;
    }
  }

  /** 导出的就是页面上筛出来的这些，不管勾没勾 */
  function exportRows() {
    const [start, end] = dates.value;
    const numbers = rows.value.map(row => row.id);
    if (numbers.length) exportExcel(() => exportApprovals(start, end, numbers), `审批单_${start}_${end}.xlsx`);
  }

  watch([dates, canPrint], load, { immediate: true });
  onBeforeUnmount(() => request?.abort());

  return {
    dates,
    type,
    status,
    printed,
    keyword,
    rows,
    selected,
    loading,
    syncing,
    error,
    syncError,
    withFiles,
    limit,
    printing,
    printError,
    filtered,
    load,
    clearFilters,
    reset,
    print,
    exporting,
    exportRows
  };
}

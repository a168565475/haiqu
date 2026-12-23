import { computed, onBeforeUnmount, ref } from 'vue';
import { fetchWorkReports } from '@/api/workshopReporting';
import type { WorkReport, WorkReportFilters } from '@/types/workshopReporting';
import { recordsError } from './report-format';

/** 报工列表的分页读取和当前选中的一次报工；连续读取只采用最后一次 */
export function useReportPage() {
  const activeFilters = ref<WorkReportFilters | null>(null);
  const reports = ref<WorkReport[]>([]);
  const selectedReportId = ref('');
  const reportPage = ref(1);
  const reportPageSize = ref(20);
  const reportTotal = ref(0);
  const reportLoading = ref(false);
  const errorMessage = ref('');
  let reportRequest = 0;

  const selectedReport = computed(() => reports.value.find(item => item.id === selectedReportId.value) || null);

  function clearReports(resetTotal = true) {
    reportRequest += 1;
    reportLoading.value = false;
    selectedReportId.value = '';
    reports.value = [];
    if (resetTotal) reportTotal.value = 0;
  }

  async function loadReports(resetSelection = false) {
    const previousReportId = resetSelection ? '' : selectedReportId.value;
    if (resetSelection) clearReports(false);
    else reportRequest += 1;
    const requestId = reportRequest;
    if (!activeFilters.value) return;
    reportLoading.value = true;
    try {
      const result = await fetchWorkReports({
        page: reportPage.value,
        page_size: reportPageSize.value,
        ...activeFilters.value
      });
      if (requestId !== reportRequest) return;
      reports.value = result.data;
      reportTotal.value = result.meta.total;
      const kept = result.data.some(item => item.id === previousReportId);
      selectedReportId.value = kept ? previousReportId : result.data[0]?.id || '';
      errorMessage.value = '';
    } catch (error) {
      if (requestId !== reportRequest) return;
      reports.value = [];
      selectedReportId.value = '';
      reportTotal.value = 0;
      errorMessage.value = recordsError(error);
    } finally {
      if (requestId === reportRequest) reportLoading.value = false;
    }
  }

  /** 换筛选条件：回到第一页，并清掉原来选中的报工 */
  function showReports(filters: WorkReportFilters) {
    activeFilters.value = filters;
    reportPage.value = 1;
    return loadReports(true);
  }

  function selectReport(row: WorkReport) {
    selectedReportId.value = row.id;
  }

  function changePage(page: number) {
    reportPage.value = page;
    return loadReports(true);
  }

  function changePageSize(size: number) {
    reportPageSize.value = size;
    return changePage(1);
  }

  onBeforeUnmount(() => {
    reportRequest += 1;
  });

  return {
    activeFilters,
    reports,
    selectedReportId,
    selectedReport,
    reportPage,
    reportPageSize,
    reportTotal,
    reportLoading,
    errorMessage,
    clearReports,
    loadReports,
    showReports,
    selectReport,
    changePage,
    changePageSize
  };
}

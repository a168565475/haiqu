import { computed, onBeforeUnmount, ref } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import { fetchWorkReportDay } from '@/api/workshopReporting';
import { apiErrorMessage } from '@/utils/api-error';
import { useAuthStore } from '@/stores/auth';
import type { WorkReport } from '@/types/workshopReporting';

/** 某一天的全部报工：分页读取、编辑入口和删除后刷新 */
export function useReportDay() {
  const route = useRoute();
  const router = useRouter();
  const auth = useAuthStore();
  const reports = ref<WorkReport[]>([]);
  const loading = ref(false);
  const page = ref(1);
  const pageSize = ref(20);
  const total = ref(0);
  const errorMessage = ref('');
  const deleteOpen = ref(false);
  const deletingReport = ref<WorkReport | null>(null);
  let latest = 0;

  const productionDate = computed(() => String(route.params.productionDate));
  const scheduleProductId = computed(() => String(route.query.schedule_product_id || ''));
  const canEdit = computed(() => auth.user?.is_superuser || auth.hasPermission('workshop_reporting.change_workreport'));

  async function load() {
    latest += 1;
    const request = latest;
    loading.value = true;
    try {
      const result = await fetchWorkReportDay(productionDate.value, {
        page: page.value,
        page_size: pageSize.value,
        schedule_product_id: scheduleProductId.value || undefined
      });
      if (request !== latest) return;
      reports.value = result.data;
      total.value = result.meta.total;
      errorMessage.value = '';
    } catch (error) {
      if (request !== latest) return;
      errorMessage.value = apiErrorMessage(error, { fallback: '当日报工明细加载失败。' });
    } finally {
      if (request === latest) loading.value = false;
    }
  }

  function changePage(value: number) {
    page.value = value;
    return load();
  }

  function changePageSize(value: number) {
    pageSize.value = value;
    return changePage(1);
  }

  function openDelete(report: WorkReport) {
    deletingReport.value = report;
    deleteOpen.value = true;
  }

  /** 删掉本页最后一条后退到上一页 */
  function deleted() {
    if (reports.value.length === 1 && page.value > 1) page.value -= 1;
    return load();
  }

  function editReport(report: WorkReport) {
    router.push({ name: 'work-report-edit', params: { reportId: report.id } });
  }

  function back() {
    const query = scheduleProductId.value ? { schedule_product_id: scheduleProductId.value } : {};
    router.push({ name: 'work-report-days', query });
  }

  onBeforeUnmount(() => {
    latest += 1;
  });

  return {
    productionDate,
    scheduleProductId,
    reports,
    loading,
    page,
    pageSize,
    total,
    errorMessage,
    canEdit,
    deleteOpen,
    deletingReport,
    load,
    changePage,
    changePageSize,
    openDelete,
    deleted,
    editReport,
    back
  };
}

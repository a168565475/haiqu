import { computed, ref, watch } from 'vue';
import { useRoute } from 'vue-router';
import { ElMessage } from 'element-plus';
import { fetchSchedule, voidSchedule } from '@/api/productionScheduling';
import { fetchScheduleExecutionSummary } from '@/api/scheduleExecution';
import { apiErrorMessage } from '@/utils/api-error';
import { useAuthStore } from '@/stores/auth';
import type { ProductionSchedule } from '@/types/productionScheduling';
import type { ScheduleExecutionSummary } from '@/types/scheduleExecution';

const errorText = (error: unknown) => apiErrorMessage(error, { fallback: '排产详情加载失败。' });

/** 排产基本资料先显示，作业、外发、领料和金额另外加载，失败时可以单独重试 */
export function useScheduleDetail() {
  const route = useRoute();
  const auth = useAuthStore();
  const scheduleId = computed(() => String(route.params.scheduleId || ''));

  const loading = ref(true);
  const errorMessage = ref('');
  const schedule = ref<ProductionSchedule | null>(null);
  const etag = ref('');
  const activeProductId = ref('');
  const executionSummary = ref<ScheduleExecutionSummary | null>(null);
  const executionLoading = ref(false);
  const executionError = ref('');
  let loadSequence = 0;
  let executionSequence = 0;

  const activeProduct = computed(() => schedule.value?.products.find(item => item.id === activeProductId.value));
  const activeExecution = computed(
    () => executionSummary.value?.products.find(item => item.schedule_product_id === activeProductId.value) || null
  );

  const allowed = (permission: string) => Boolean(auth.user?.is_superuser) || auth.hasPermission(permission);
  const isActive = computed(() => schedule.value?.record_status === 'ACTIVE');
  const canEdit = computed(() => {
    const current = schedule.value;
    if (!current || !isActive.value || current.source_is_archived) return false;
    return (
      ['READY', 'IN_PRODUCTION'].includes(current.source_current_status) &&
      allowed('production_scheduling.change_productionschedule')
    );
  });
  const canVoid = computed(() => isActive.value && allowed('production_scheduling.void_productionschedule'));

  async function loadExecutionSummary() {
    executionSequence += 1;
    const current = executionSequence;
    executionLoading.value = true;
    executionSummary.value = null;
    executionError.value = '';
    try {
      const result = await fetchScheduleExecutionSummary(scheduleId.value);
      if (current === executionSequence) executionSummary.value = result;
    } catch (error) {
      if (current !== executionSequence) return;
      executionError.value = apiErrorMessage(error, {
        fallback: '内部作业、外发及领料信息加载失败，金额汇总暂不可用。'
      });
    } finally {
      if (current === executionSequence) executionLoading.value = false;
    }
  }

  async function load() {
    loadSequence += 1;
    const current = loadSequence;
    // 换排产后，上一张还没返回的关联信息作废
    executionSequence += 1;
    loading.value = true;
    schedule.value = null;
    executionSummary.value = null;
    executionError.value = '';
    errorMessage.value = '';
    try {
      const result = await fetchSchedule(scheduleId.value);
      if (current !== loadSequence) return;
      schedule.value = result.data;
      etag.value = result.etag;
      loadExecutionSummary();
    } catch (error) {
      if (current === loadSequence) errorMessage.value = errorText(error);
    } finally {
      if (current === loadSequence) loading.value = false;
    }
  }

  const voidDialogVisible = ref(false);
  const voidReason = ref('');
  const voidReasonError = ref('');
  const voiding = ref(false);

  function openVoidDialog() {
    voidReason.value = '';
    voidReasonError.value = '';
    voidDialogVisible.value = true;
  }

  async function submitVoid() {
    const reason = voidReason.value.trim();
    if (reason.length < 2) {
      voidReasonError.value = '作废原因至少 2 个字。';
      return;
    }
    if (voiding.value) return;
    voiding.value = true;
    voidReasonError.value = '';
    try {
      const result = await voidSchedule(scheduleId.value, reason, etag.value);
      schedule.value = result.data;
      etag.value = result.etag;
      voidDialogVisible.value = false;
      ElMessage.success('排产计划已作废');
      loadExecutionSummary();
    } catch (error) {
      voidReasonError.value = errorText(error);
    } finally {
      voiding.value = false;
    }
  }

  watch(voidReason, () => {
    voidReasonError.value = '';
  });
  watch(
    () => schedule.value?.products,
    products => {
      if (products?.some(product => product.id === activeProductId.value)) return;
      activeProductId.value = products?.[0]?.id || '';
    }
  );
  watch(scheduleId, load, { immediate: true });

  return {
    scheduleId,
    loading,
    errorMessage,
    schedule,
    activeProductId,
    activeProduct,
    activeExecution,
    executionSummary,
    executionLoading,
    executionError,
    isActive,
    canEdit,
    canVoid,
    voidDialogVisible,
    voidReason,
    voidReasonError,
    voiding,
    load,
    loadExecutionSummary,
    openVoidDialog,
    submitVoid
  };
}

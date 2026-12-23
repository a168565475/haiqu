import { computed, ref, shallowRef, watch } from 'vue';
import { fetchSupplierPaymentApplication, withdrawSupplierPaymentApplication } from '@/api/financeSupplierPayments';
import { useAuthStore } from '@/stores/auth';
import type { SupplierPaymentApplicationDetail } from '@/types/financeSupplierPayments';
import { loadMessage } from '../shared/request-error';

/** 付款申请详情：还有剩余金额时可登记付款，或填原因撤回未执行的部分 */
export function useApplicationDetail(id: () => string, changed: () => void) {
  const auth = useAuthStore();
  const application = shallowRef<SupplierPaymentApplicationDetail>();
  const etag = ref('');
  const reloads = ref(0);
  const loading = ref(false);
  const busy = ref(false);
  const editing = ref(false);
  const reason = ref('');
  const error = ref('');

  const actionable = computed(
    () =>
      Boolean(application.value) && !application.value?.withdrawn_at && application.value?.remaining_amount !== '0.00'
  );
  const allowed = (permission: string) =>
    auth.identityReady && (auth.user?.is_superuser === true || auth.hasPermission(permission));
  const canWithdraw = computed(() => actionable.value && allowed('finance.withdraw_supplierpaymentapplication'));
  const canRegister = computed(() => actionable.value && allowed('finance.add_supplierpayment'));

  function reload() {
    reloads.value += 1;
  }

  watch(
    [id, reloads],
    async ([applicationId], _, cleanup) => {
      const controller = new AbortController();
      cleanup(() => controller.abort());
      loading.value = true;
      error.value = '';
      editing.value = false;
      reason.value = '';
      try {
        const result = await fetchSupplierPaymentApplication(applicationId, controller.signal);
        if (controller.signal.aborted) return;
        application.value = result.record;
        etag.value = result.etag;
      } catch (cause) {
        if (controller.signal.aborted) return;
        application.value = undefined;
        error.value = loadMessage(cause, '付款申请加载失败。');
      } finally {
        if (!controller.signal.aborted) loading.value = false;
      }
    },
    { immediate: true }
  );

  async function withdraw() {
    if (busy.value || !canWithdraw.value) return;
    const text = reason.value.trim();
    if (!text) {
      error.value = '请填写撤回原因。';
      return;
    }
    busy.value = true;
    error.value = '';
    try {
      const result = await withdrawSupplierPaymentApplication(id(), text, etag.value);
      application.value = result.record;
      etag.value = result.etag;
      editing.value = false;
      changed();
    } catch (cause) {
      error.value = loadMessage(cause, '撤回结果未确认，请刷新单据核对。');
    } finally {
      busy.value = false;
    }
  }

  return { application, loading, busy, editing, reason, error, canWithdraw, canRegister, reload, withdraw };
}

import { computed, ref, shallowRef, watch } from 'vue';
import { fetchSupplierSettlement, voidSupplierSettlement } from '@/api/financeSupplierLedger';
import { fetchStandalonePayment, voidStandalonePayment } from '@/api/financeSupplierPayments';
import { useAuthStore } from '@/stores/auth';
import type {
  PayableKind,
  SupplierOffset,
  SupplierPayment,
  SupplierSettlementKind
} from '@/types/financeSupplierLedger';
import type { SupplierPaymentRecord } from '@/types/financeSupplierPayments';
import { loadMessage } from '../request-error';

export interface SettlementDetailProps {
  kind: SupplierSettlementKind;
  documentId: string;
  /** 从供应商付款页打开；带关联的付款申请 */
  standalone?: boolean;
}

type PaymentDetail = SupplierPayment & Partial<Pick<SupplierPaymentRecord, 'application_id' | 'application_number'>>;

/** 付款单、抵账单：查看、更正（填原因作废）、更正后重新登记 */
export function useSettlementDetail(props: SettlementDetailProps, changed: () => void) {
  const auth = useAuthStore();
  const document = shallowRef<PaymentDetail | SupplierOffset>();
  const etag = ref('');
  const loading = ref(false);
  const busy = ref(false);
  const error = ref('');
  const editing = ref(false);
  const reason = ref('');
  const reloads = ref(0);

  const payment = computed(() => (document.value && 'nature' in document.value ? document.value : undefined));
  const offset = computed(() => (document.value && 'allocations' in document.value ? document.value : undefined));

  const has = (code: string) => auth.user?.is_superuser === true || auth.hasPermission(code);
  const allowed = (action: 'add' | 'void') =>
    has(`finance.${action}_${props.kind === 'payments' ? 'supplierpayment' : 'supplieroffset'}`);
  const canCorrect = computed(() => document.value?.status === 'ACTIVE' && allowed('void'));
  const canReplace = computed(
    () => document.value?.status === 'VOID' && !document.value.replacement_id && allowed('add')
  );
  const canViewPayable = (kind: PayableKind) =>
    has(kind === 'OUTSOURCE' ? 'finance.view_outsourcepayable' : 'finance.view_purchasepayable');

  function reload() {
    reloads.value += 1;
  }

  watch(
    [() => props.kind, () => props.documentId, reloads],
    async ([kind, id], _, cleanup) => {
      const controller = new AbortController();
      cleanup(() => controller.abort());
      document.value = undefined;
      editing.value = false;
      reason.value = '';
      error.value = '';
      loading.value = true;
      try {
        const result =
          props.standalone && kind === 'payments'
            ? await fetchStandalonePayment(id, controller.signal)
            : await fetchSupplierSettlement(kind, id, controller.signal);
        if (controller.signal.aborted) return;
        document.value = result.record;
        etag.value = result.etag;
      } catch (cause) {
        if (!controller.signal.aborted) error.value = loadMessage(cause, '单据加载失败，请重试。');
      } finally {
        if (!controller.signal.aborted) loading.value = false;
      }
    },
    { immediate: true }
  );

  async function correct() {
    if (!canCorrect.value || busy.value) return;
    const text = reason.value.trim();
    if (!text) {
      error.value = '请填写更正原因。';
      return;
    }
    busy.value = true;
    error.value = '';
    try {
      document.value =
        props.standalone && props.kind === 'payments'
          ? await voidStandalonePayment(props.documentId, text, etag.value)
          : await voidSupplierSettlement(props.kind, props.documentId, text, etag.value);
      editing.value = false;
      changed();
    } catch (cause) {
      error.value = loadMessage(cause, '更正提交未确认，请刷新单据核对。');
    } finally {
      busy.value = false;
    }
  }

  return {
    document,
    payment,
    offset,
    loading,
    busy,
    error,
    editing,
    reason,
    canCorrect,
    canReplace,
    canViewPayable,
    reload,
    correct
  };
}

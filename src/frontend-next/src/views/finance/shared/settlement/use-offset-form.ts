import { computed, onMounted, ref, shallowRef, watch } from 'vue';
import { ElMessage } from 'element-plus';
import {
  createSupplierSettlement,
  fetchEligibleSupplierPayables,
  fetchEligibleSupplierPayments
} from '@/api/financeSupplierLedger';
import type {
  CreateSupplierOffset,
  EligibleSupplierPayable,
  EligibleSupplierPayment,
  SupplierOffset
} from '@/types/financeSupplierLedger';
import { amountInCents, ledgerToday, moneyFromCents, partyKey } from '../../supplierLedgerDisplay';
import { loadMessage } from '../request-error';
import { useIdempotentSubmit } from '../use-idempotent-submit';

export interface OffsetFormProps {
  /** 更正后重新抵账的原抵账单 */
  previous?: SupplierOffset;
  initialParty?: string;
}

/** 抵账：把一笔付款分到该单位的多张应付上 */
export function useOffsetForm({ previous, initialParty }: OffsetFormProps, saved: () => void) {
  const offsetDay = ref(previous?.business_date ?? ledgerToday());
  const paymentId = ref('');
  const payments = shallowRef<EligibleSupplierPayment[]>([]);
  const payables = shallowRef<EligibleSupplierPayable[]>([]);
  const allocations = ref<Record<string, string>>({});
  const payment = computed(() => payments.value.find(item => item.id === paymentId.value));
  const loadingOptions = ref(false);
  const loadingPayables = ref(false);
  const ready = ref(false);
  const refreshPayables = ref(0);
  /** 原抵账单的分配只带入一次，之后以手填的为准 */
  let seededOffset = false;

  const allocatedCents = computed(() =>
    Object.values(allocations.value).reduce((sum, amount) => sum + (amountInCents(amount) ?? 0n), 0n)
  );
  const allocatedText = computed(() => moneyFromCents(allocatedCents.value));

  function prepare() {
    if (!payment.value || !offsetDay.value) return '请选择付款单和抵账日期。';
    const chosen = payables.value.flatMap(row => {
      const amount = allocations.value[row.id]?.trim();
      return amount ? [{ row, amount, cents: amountInCents(amount) }] : [];
    });
    if (!chosen.length || chosen.some(({ cents }) => !cents)) {
      return '至少填写一笔大于 0 的抵账金额，最多两位小数。';
    }
    if (
      allocatedCents.value > amountInCents(payment.value.available_amount)! ||
      chosen.some(({ row, cents }) => cents! > amountInCents(row.available_amount)!)
    ) {
      return '抵账金额超出付款可用额或应付未抵额。';
    }
    const day = offsetDay.value;
    if (day < payment.value.business_date || chosen.some(({ row }) => day < row.confirmed_date)) {
      return '抵账日期不得早于付款日期或应付确认日期。';
    }
    const body: CreateSupplierOffset = {
      payment_id: paymentId.value,
      offset_on: day,
      allocations: chosen.map(({ row, amount }) => ({ payable_id: row.id, amount })),
      replaces_id: previous?.id
    };
    return { body, etag: payment.value.etag };
  }

  const submit = useIdempotentSubmit({
    prepare,
    async send({ body, etag }, key) {
      const result = await createSupplierSettlement('offsets', body, etag, key);
      ElMessage.success(`已保存 ${result.number}`);
      saved();
    },
    waiting: () => loadingOptions.value || loadingPayables.value,
    conflicts: [409, 412],
    uncertainText: '暂时无法确认提交结果，请使用原单据重试。',
    failText: '保存失败，请核对输入。'
  });
  const { error, refreshRequired } = submit;

  /** 刷新后付款单还在就重读应付，不在了就让用户重选 */
  function restorePayment() {
    const original = payments.value.find(item => item.id === previous?.payment_id);
    if (!paymentId.value && original && !seededOffset) paymentId.value = original.id;
    else if (payment.value) refreshPayables.value += 1;
    else paymentId.value = '';
  }

  async function loadOptions() {
    error.value = '';
    refreshRequired.value = false;
    loadingOptions.value = true;
    try {
      const options = await fetchEligibleSupplierPayments();
      payments.value = initialParty && !previous ? options.filter(item => partyKey(item) === initialParty) : options;
      restorePayment();
      ready.value = true;
    } catch (cause) {
      error.value = loadMessage(cause, '选项加载失败，请重试。');
      refreshRequired.value = true;
    } finally {
      loadingOptions.value = false;
    }
  }

  function restoreAllocations(id: string) {
    const validIds = new Set(payables.value.map(row => row.id));
    const entries: Array<[string, string]> =
      previous && !seededOffset && id === previous.payment_id
        ? previous.allocations.map(row => [row.payable_id, row.amount])
        : Object.entries(allocations.value);
    allocations.value = Object.fromEntries(entries.filter(([rowId]) => validIds.has(rowId)));
    seededOffset = true;
  }

  watch([paymentId, refreshPayables], async ([id], [previousId], cleanup) => {
    const controller = new AbortController();
    cleanup(() => controller.abort());
    if (id !== previousId) allocations.value = {};
    payables.value = [];
    loadingPayables.value = Boolean(id);
    if (!id) return;
    try {
      const result = await fetchEligibleSupplierPayables(id, controller.signal);
      if (controller.signal.aborted) return;
      payables.value = result;
      restoreAllocations(id);
    } catch (cause) {
      if (controller.signal.aborted) return;
      error.value = loadMessage(cause, '待抵应付加载失败，请刷新选项。');
      refreshRequired.value = true;
    } finally {
      if (!controller.signal.aborted) loadingPayables.value = false;
    }
  });

  onMounted(loadOptions);

  return {
    ...submit,
    offsetDay,
    paymentId,
    payments,
    payment,
    payables,
    allocations,
    allocatedText,
    loadingOptions,
    loadingPayables,
    ready,
    loadOptions
  };
}

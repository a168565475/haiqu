import { computed, ref, shallowRef, watch } from 'vue';
import { ElMessage } from 'element-plus';
import { fetchApplicationPayables, submitSupplierPaymentApplication } from '@/api/financeSupplierPayments';
import type { SupplierLedgerOption } from '@/types/financeSupplierLedger';
import type {
  ApplicationPayable,
  ApplicationPayableMonth,
  CreateSupplierPaymentApplication
} from '@/types/financeSupplierPayments';
import { loadMessage } from '../shared/request-error';
import { useIdempotentSubmit } from '../shared/use-idempotent-submit';
import { amountInCents, ledgerToday, optionKey, partyFilter } from '../supplierLedgerDisplay';

export interface ApplicationFormProps {
  initialSupplier: string;
  suppliers: SupplierLedgerOption[];
  loadingSuppliers: boolean;
  /** 从到期货款进来时，先只列到这个月为止到期的 */
  dueThroughMonth?: string;
}

export const selectable = (item: ApplicationPayable) => item.requestable_amount !== '0.00';

/** 付款申请：按货款月勾选应付，勾上带出可申请额，可以改小 */
export function useApplicationForm(props: ApplicationFormProps, saved: (id: string) => void) {
  const supplier = ref(props.initialSupplier);
  const isFactory = computed(() => supplier.value.startsWith('factory:'));
  const date = ref(ledgerToday());
  const payee = ref('');
  const note = ref('');
  const months = shallowRef<ApplicationPayableMonth[]>([]);
  const showAll = ref(!props.dueThroughMonth);
  const expanded = ref<string[]>([]);
  /** 勾选的应付和本次申请金额；没有对应键就是没勾 */
  const amounts = ref<Record<string, string>>({});
  const loading = ref(false);
  const reloads = ref(0);

  const chosen = (id: string) => Object.hasOwn(amounts.value, id);
  const monthTotal = (month: ApplicationPayableMonth) =>
    month.payables.reduce((sum, item) => sum + (amountInCents(amounts.value[item.id] ?? '') ?? 0n), 0n);
  const total = computed(() => months.value.reduce((sum, month) => sum + monthTotal(month), 0n));

  function prepare(): CreateSupplierPaymentApplication | string {
    const title = payee.value.trim();
    if (!supplier.value || !date.value || !title) return '请填写往来单位、申请日期和收款抬头。';
    const payables = months.value.flatMap(month => month.payables).filter(item => chosen(item.id));
    if (!payables.length) return '请选择应付单并填写申请金额。';
    const wrong = payables.find(item => {
      const amount = amountInCents(amounts.value[item.id]);
      return !amount || amount > amountInCents(item.requestable_amount)!;
    });
    if (wrong) return `${wrong.number} 的申请金额须大于 0 且不超过可申请额，最多两位小数。`;
    return {
      ...partyFilter(supplier.value),
      applied_on: date.value,
      payee: title,
      note: note.value.trim(),
      lines: payables.map(item => ({ payable_id: item.id, amount: amounts.value[item.id].trim() }))
    };
  }

  const submission = useIdempotentSubmit({
    prepare,
    async send(body, key) {
      const result = await submitSupplierPaymentApplication(body, key);
      ElMessage.success(`已提交 ${result.number}`);
      saved(result.id);
    },
    waiting: () => loading.value,
    conflicts: [409],
    uncertainText: '暂时无法确认结果，请使用原申请重试。',
    failText: '申请提交失败。'
  });
  const { error, refreshRequired } = submission;

  watch(
    [supplier, reloads, showAll],
    async ([id, , all], previous, cleanup) => {
      if (id !== previous?.[0]) {
        payee.value = props.suppliers.find(item => optionKey(item) === id)?.supplier_name ?? '';
        expanded.value = [];
        amounts.value = {};
      }
      const controller = new AbortController();
      cleanup(() => controller.abort());
      error.value = '';
      refreshRequired.value = false;
      loading.value = Boolean(id);
      if (!id) {
        months.value = [];
        return;
      }
      try {
        const result = await fetchApplicationPayables(
          partyFilter(id),
          controller.signal,
          all ? undefined : props.dueThroughMonth
        );
        if (controller.signal.aborted) return;
        // 刷新后不能再申请的应付去掉勾选，其余已填金额保留
        const validIds = new Set(result.flatMap(month => month.payables.filter(selectable).map(item => item.id)));
        amounts.value = Object.fromEntries(Object.entries(amounts.value).filter(([key]) => validIds.has(key)));
        months.value = result;
      } catch (cause) {
        if (controller.signal.aborted) return;
        months.value = [];
        refreshRequired.value = true;
        error.value = loadMessage(cause, '可申请应付加载失败。');
      } finally {
        if (!controller.signal.aborted) loading.value = false;
      }
    },
    { immediate: true }
  );

  /** 改动选款后收起上次的提示；要求刷新的提示一直留着 */
  function clearError() {
    if (!refreshRequired.value) error.value = '';
  }
  function reload() {
    reloads.value += 1;
  }

  function selectPayable(item: ApplicationPayable, checked: boolean) {
    clearError();
    if (!checked) {
      amounts.value = Object.fromEntries(Object.entries(amounts.value).filter(([key]) => key !== item.id));
    } else if (selectable(item) && !chosen(item.id)) {
      amounts.value[item.id] = item.requestable_amount;
    }
  }
  const selectMonth = (month: ApplicationPayableMonth, checked: boolean) =>
    month.payables.forEach(item => selectPayable(item, checked));

  function toggleMonth(month: string) {
    expanded.value = expanded.value.includes(month)
      ? expanded.value.filter(value => value !== month)
      : [...expanded.value, month];
  }

  return {
    ...submission,
    supplier,
    isFactory,
    date,
    payee,
    note,
    months,
    showAll,
    expanded,
    amounts,
    loading,
    chosen,
    monthTotal,
    total,
    clearError,
    reload,
    selectPayable,
    selectMonth,
    toggleMonth
  };
}

export type ApplicationFormState = ReturnType<typeof useApplicationForm>;

import { computed, onMounted, reactive, ref, shallowRef } from 'vue';
import { ElMessage } from 'element-plus';
import { createSupplierSettlement, fetchSupplierPaymentOptions } from '@/api/financeSupplierLedger';
import { fetchStandalonePaymentOptions, registerStandalonePayment } from '@/api/financeSupplierPayments';
import type {
  CreateSupplierPayment,
  PaymentAccountOption,
  SupplierLedgerOption,
  SupplierPayment
} from '@/types/financeSupplierLedger';
import type { SupplierPaymentApplicationContext } from '@/types/financeSupplierPayments';
import { amountInCents, ledgerToday, optionKey, partyFilter, partyKey } from '../../supplierLedgerDisplay';
import { loadMessage } from '../request-error';
import { useIdempotentSubmit } from '../use-idempotent-submit';

export interface PaymentFormProps {
  /** 更正后重新登记的原付款单 */
  previous?: SupplierPayment;
  initialParty?: string;
  /** 从供应商付款页登记；不传则按往来明细登记 */
  standalone?: boolean;
  application?: SupplierPaymentApplicationContext;
}

function initialParty({ previous, application, initialParty: chosen }: PaymentFormProps) {
  if (previous) return partyKey(previous);
  return application ? partyKey(application) : (chosen ?? '');
}

const initialForm = ({ previous, application }: PaymentFormProps) => ({
  account_id: previous?.account_id ?? '',
  nature: previous?.nature ?? ('GOODS' as const),
  paid_on: previous?.business_date ?? ledgerToday(),
  payee: previous?.payee ?? application?.payee ?? '',
  amount: previous?.amount ?? '',
  voucher: previous?.voucher ?? ''
});

/** 登记实际付款：金额不能超过申请剩余，可在付款后自动抵账 */
export function usePaymentForm(props: PaymentFormProps, saved: () => void) {
  const { previous, application, standalone } = props;
  const selectedParty = ref(initialParty(props));
  const paymentForm = reactive(initialForm(props));
  const autoOffset = ref(true);
  const suppliers = shallowRef<SupplierLedgerOption[]>([]);
  const accounts = shallowRef<PaymentAccountOption[]>([]);
  const account = computed(() => accounts.value.find(item => item.id === paymentForm.account_id));
  const loadingOptions = ref(false);
  const ready = ref(false);

  function prepare() {
    const payee = paymentForm.payee.trim();
    const voucher = paymentForm.voucher.trim();
    if (!selectedParty.value || !account.value || !paymentForm.paid_on || !payee || !voucher) {
      return '请补全往来单位、日期、账户、收款人和付款凭证编号。';
    }
    const amount = paymentForm.amount.trim();
    const cents = amountInCents(amount);
    if (!cents) return '实付金额须大于 0，最多两位小数。';
    if (application && cents > amountInCents(application.remaining_amount, 22)!) {
      return '实付金额不能超过申请剩余金额。';
    }
    const body: CreateSupplierPayment = {
      ...partyFilter(selectedParty.value),
      ...paymentForm,
      payee,
      voucher,
      amount,
      replaces_id: previous?.id
    };
    return { body, etag: account.value.etag };
  }

  const submit = useIdempotentSubmit({
    prepare,
    async send({ body, etag }, key) {
      const result = standalone
        ? await registerStandalonePayment(
            {
              ...body,
              application_id: application?.id,
              ...(application ? { auto_offset: autoOffset.value } : {})
            },
            etag,
            key
          )
        : await createSupplierSettlement('payments', body, etag, key);
      ElMessage.success(`已保存 ${result.number}${application && autoOffset.value ? ' 并自动抵账' : ''}`);
      saved();
    },
    waiting: () => loadingOptions.value,
    conflicts: [409, 412],
    uncertainText: '暂时无法确认提交结果，请使用原单据重试。',
    failText: '保存失败，请核对输入。'
  });
  const { error, refreshRequired } = submit;

  async function loadOptions() {
    error.value = '';
    refreshRequired.value = false;
    loadingOptions.value = true;
    try {
      const result = await (standalone ? fetchStandalonePaymentOptions() : fetchSupplierPaymentOptions());
      suppliers.value = result.suppliers;
      accounts.value = result.accounts;
      // 选过的单位或账户已不可用时清掉，免得带着旧值提交
      if (!suppliers.value.some(item => optionKey(item) === selectedParty.value)) selectedParty.value = '';
      if (!account.value) paymentForm.account_id = '';
      ready.value = true;
    } catch (cause) {
      error.value = loadMessage(cause, '选项加载失败，请重试。');
      refreshRequired.value = true;
    } finally {
      loadingOptions.value = false;
    }
  }

  onMounted(loadOptions);

  return { ...submit, selectedParty, paymentForm, autoOffset, suppliers, accounts, loadingOptions, ready, loadOptions };
}

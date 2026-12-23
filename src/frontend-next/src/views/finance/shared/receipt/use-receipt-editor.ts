import { computed, onBeforeUnmount, ref, watch } from 'vue';
import { ElMessage, ElMessageBox } from 'element-plus';
import { isCancel } from 'axios';
import { createFinanceReceipt, fetchReceiptAttachment } from '@/api/financeReceipts';
import { fetchFinanceStatement } from '@/api/financeStatements';
import { useAuthStore } from '@/stores/auth';
import type {
  Receipt,
  ReceiptAccountDraft,
  ReceiptDepositAllocationInput,
  ReceiptFile,
  ReceiptInput,
  ReceiptType,
  ReceiptUpload
} from '@/types/financeReceipts';
import type { FinanceSourceTask, FinanceStatement } from '@/types/financeStatements';
import { receiptCents, receiptMoney, receiptSum } from '../../receiptAmounts';
import { httpStatus, isUncertain, requestMessage, serverFieldErrors } from '../request-error';
import { useImagePreview } from '../use-image-preview';
import { checkReceipt, flattenFieldErrors, keepLineErrors } from './receipt-check';

export interface ReceiptEditorProps {
  modelValue: boolean;
  receiptType: ReceiptType;
  initialStatementId?: string;
}

interface EditorEvents {
  close: () => void;
  saved: (receipt: Receipt) => void;
}

interface UploadPanel {
  discardAll: () => Promise<boolean>;
}

const message = (error: unknown) => requestMessage(error, '请求结果尚未确认，请重试。');

async function confirmDiscard(text: string) {
  try {
    await ElMessageBox.confirm(text, '确认放弃当前草稿', {
      confirmButtonText: '放弃并继续',
      cancelButtonText: '继续填写'
    });
    return true;
  } catch {
    return false;
  }
}

/** 登记订金、登记货款：来源、到账明细、水单、订金抵扣和提交 */
export function useReceiptEditor(props: ReceiptEditorProps, events: EditorEvents) {
  const auth = useAuthStore();
  const task = ref<Pick<FinanceSourceTask, 'id' | 'task_number' | 'salesperson'>>();
  const statement = ref<FinanceStatement | null>(null);
  const latest = ref<FinanceStatement>();
  const accountLines = ref<ReceiptAccountDraft[]>([]);
  const uploads = ref<ReceiptUpload[]>([]);
  const uploadRef = ref<UploadPanel>();
  const uploadBusy = ref(false);
  const uploadPending = ref(false);
  const depositAllocations = ref<ReceiptDepositAllocationInput[]>([]);
  const discountAmount = ref('0.00');
  const pureDeposit = ref(false);
  const goodsValid = ref(false);
  const goodsSummary = ref({ settledAmount: '0.00', outstandingAfter: '—' });
  const submitting = ref(false);
  const loading = ref(false);
  const switchingSource = ref(false);
  const uncertain = ref(false);
  const conflict = ref(false);
  const error = ref('');
  const fieldErrors = ref<Record<string, string>>({});
  const { preview, showPreview, hidePreview } = useImagePreview(cause => {
    error.value = message(cause);
  });
  /** 每次打开、关闭或换来源都会变，用来作废之前没完成的读取和确认 */
  let session = 0;
  let controller: AbortController | undefined;
  let creationKey = crypto.randomUUID();
  let submitted: { body: ReceiptInput; etag: string } | undefined;

  const cash = computed(() => receiptSum(accountLines.value.map(line => line.cash_amount)));
  const fees = computed(() => receiptSum(accountLines.value.map(line => line.fee_amount)));
  const accountInputs = computed(() =>
    accountLines.value.map(line => ({
      account_id: line.account_id,
      account_etag: line.account_etag,
      cash_amount: line.cash_amount,
      fee_amount: line.fee_amount,
      received_on: line.received_on
    }))
  );
  const hasUploads = () => uploads.value.length > 0 || uploadPending.value;
  const dirty = computed(
    () =>
      Boolean(task.value || statement.value) ||
      accountLines.value.length > 0 ||
      hasUploads() ||
      depositAllocations.value.length > 0 ||
      discountAmount.value !== '0.00' ||
      pureDeposit.value
  );
  const disabled = computed(
    () => submitting.value || uncertain.value || loading.value || uploadBusy.value || switchingSource.value
  );
  const canAdd = computed(() => auth.user?.is_superuser || auth.hasPermission('finance.add_receipt'));

  /** 账单上的现有金额加上本次到账；任一金额无效时显示“—” */
  function plusCash(current?: string) {
    const base = receiptCents(current || '');
    const amount = receiptCents(cash.value || '');
    return base === null || amount === null ? '—' : receiptMoney(base + amount);
  }
  const afterDeposit = computed(() => plusCash(statement.value?.available_deposit_amount));
  const afterBank = computed(() => plusCash(statement.value?.bank_received_amount));

  watch(accountLines, (next, previous) => {
    fieldErrors.value = keepLineErrors(fieldErrors.value, next, previous);
  });

  function beginSession() {
    session += 1;
    controller?.abort();
    return session;
  }

  function resetFunds() {
    hidePreview();
    fieldErrors.value = {};
    accountLines.value = [];
    uploads.value = [];
    uploadPending.value = false;
    depositAllocations.value = [];
    discountAmount.value = '0.00';
    pureDeposit.value = false;
    error.value = '';
    conflict.value = false;
    latest.value = undefined;
  }

  const cleanUploads = async () => !hasUploads() || (await uploadRef.value?.discardAll()) === true;

  async function switchAllowed(needConfirm: boolean) {
    if (disabled.value) return false;
    const request = session;
    const isCurrent = () => request === session && props.modelValue;
    switchingSource.value = true;
    try {
      const text = '更换来源会清理当前到账、手续费、日期、订金抵扣、折让及新水单。是否继续？';
      if (needConfirm && !(await confirmDiscard(text))) return false;
      return isCurrent() && (await cleanUploads()) && isCurrent();
    } finally {
      if (request === session) switchingSource.value = false;
    }
  }

  async function chooseTask(value: FinanceSourceTask) {
    if (value.id === task.value?.id || !(await switchAllowed(dirty.value))) return;
    beginSession();
    resetFunds();
    statement.value = null;
    task.value = value;
  }

  async function chooseStatement(value: FinanceStatement) {
    if (value.id === statement.value?.id) return;
    if (value.production_task_id !== task.value?.id) {
      error.value = '所选对账单不属于当前生产任务。';
      return;
    }
    if (value.status !== 'ACTIVE') {
      error.value = '已作废对账单不能登记收款。';
      return;
    }
    const filled = Boolean(statement.value) || accountLines.value.length > 0 || hasUploads();
    if (!(await switchAllowed(filled))) return;
    beginSession();
    resetFunds();
    statement.value = value;
  }

  async function setPureDeposit(value: boolean) {
    if (disabled.value || value === pureDeposit.value) return;
    if (value && (accountLines.value.length || hasUploads())) {
      const text = '仅订金核销将移除本次到账及新水单，原订金水单继续保留。是否继续？';
      if (!(await confirmDiscard(text)) || !(await cleanUploads())) return;
      accountLines.value = [];
      uploads.value = [];
    }
    pureDeposit.value = value;
  }

  async function close(done?: () => void) {
    if (disabled.value) {
      ElMessage.warning('请求尚未完成，请先核对原提交结果。');
      return false;
    }
    if (dirty.value && !(await confirmDiscard('当前收款尚未保存。放弃后将清理本草稿未绑定的水单。'))) return false;
    if (!(await cleanUploads())) return false;
    beginSession();
    hidePreview();
    if (done) done();
    else events.close();
    return true;
  }

  async function loadInitial(id: string) {
    const request = beginSession();
    controller = new AbortController();
    loading.value = true;
    try {
      const value = await fetchFinanceStatement(id, controller.signal);
      if (request !== session) return;
      if (value.status !== 'ACTIVE') throw new Error('已作废对账单不能登记收款。');
      statement.value = value;
      task.value = { id: value.production_task_id, task_number: value.task_number, salesperson: value.salesperson };
    } catch (cause) {
      if (request === session && !isCancel(cause)) error.value = message(cause);
    } finally {
      if (request === session) loading.value = false;
    }
  }

  async function compareLatest() {
    if (!statement.value || disabled.value) return;
    loading.value = true;
    try {
      latest.value = await fetchFinanceStatement(statement.value.id);
    } catch (cause) {
      error.value = message(cause);
    } finally {
      loading.value = false;
    }
  }

  function acceptLatest() {
    if (latest.value?.status !== 'ACTIVE') return;
    statement.value = latest.value;
    latest.value = undefined;
    conflict.value = false;
    error.value = '';
  }

  function buildBody(statementId: string): ReceiptInput {
    const common = {
      statement_id: statementId,
      account_lines: accountInputs.value.map(line => ({ ...line })),
      upload_ids: uploads.value.map(item => item.id)
    };
    if (props.receiptType === 'DEPOSIT') return { receipt_type: 'DEPOSIT', ...common };
    return {
      receipt_type: 'GOODS',
      ...common,
      deposit_allocations: depositAllocations.value.map(item => ({ ...item })),
      discount_amount: discountAmount.value
    };
  }

  /** 结果不明时沿用上次提交的内容，不重新读取界面 */
  function prepare() {
    if (uncertain.value) return submitted;
    error.value = checkReceipt({
      receiptType: props.receiptType,
      taskId: task.value?.id,
      statement: statement.value,
      accountLines: accountLines.value,
      uploads: uploads.value,
      uploadPending: uploadPending.value,
      cash: cash.value,
      afterDeposit: afterDeposit.value,
      goodsValid: goodsValid.value
    });
    if (error.value || !statement.value) return undefined;
    submitted = { body: buildBody(statement.value.id), etag: statement.value.etag };
    return submitted;
  }

  const savingBlocked = () =>
    submitting.value || loading.value || uploadBusy.value || switchingSource.value || !canAdd.value;

  async function save() {
    if (savingBlocked()) return;
    const request = prepare();
    if (!request) return;
    submitting.value = true;
    error.value = '';
    fieldErrors.value = {};
    conflict.value = false;
    try {
      const result = await createFinanceReceipt(request.body, creationKey, request.etag);
      uncertain.value = false;
      hidePreview();
      events.saved(result);
      events.close();
      ElMessage.success(result.status === 'VOID' ? '原提交已核实，该收款现已作废。' : '收款已保存生效。');
    } catch (cause) {
      error.value = message(cause);
      fieldErrors.value = flattenFieldErrors(serverFieldErrors(cause));
      uncertain.value = isUncertain(cause);
      conflict.value = [409, 412].includes(httpStatus(cause) ?? 0);
      if (!uncertain.value) creationKey = crypto.randomUUID();
    } finally {
      submitting.value = false;
    }
  }

  function showAttachment(receiptId: string, file: ReceiptFile) {
    if (!props.modelValue || !statement.value) return;
    showPreview(file.original_name, () => fetchReceiptAttachment(receiptId, file.file_id));
  }

  watch(
    () => props.modelValue,
    open => {
      beginSession();
      hidePreview();
      loading.value = false;
      switchingSource.value = false;
      if (!open) return;
      task.value = undefined;
      statement.value = null;
      resetFunds();
      creationKey = crypto.randomUUID();
      submitted = undefined;
      uncertain.value = false;
      if (props.initialStatementId) loadInitial(props.initialStatementId);
    },
    { immediate: true }
  );
  onBeforeUnmount(beginSession);

  const confirmLeave = () => (props.modelValue ? close() : Promise.resolve(true));

  /** 离开本页前要保住的内容；窗口没打开或什么都没填时为空 */
  function pendingContent() {
    if (!props.modelValue || !(dirty.value || submitting.value || uncertain.value)) return null;
    return {
      statement: statement.value?.id,
      task: task.value?.id,
      lines: accountInputs.value,
      uploads: uploads.value.map(item => item.id),
      deposits: depositAllocations.value,
      discount: discountAmount.value
    };
  }

  return {
    task,
    statement,
    latest,
    accountLines,
    accountInputs,
    uploads,
    uploadRef,
    uploadBusy,
    uploadPending,
    depositAllocations,
    discountAmount,
    pureDeposit,
    goodsValid,
    goodsSummary,
    submitting,
    loading,
    switchingSource,
    uncertain,
    conflict,
    error,
    fieldErrors,
    preview,
    hidePreview,
    cash,
    fees,
    disabled,
    canAdd,
    afterDeposit,
    afterBank,
    chooseTask,
    chooseStatement,
    setPureDeposit,
    close,
    compareLatest,
    acceptLatest,
    save,
    showAttachment,
    confirmLeave,
    pendingContent
  };
}

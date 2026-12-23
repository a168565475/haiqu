import { computed, onBeforeUnmount, ref } from 'vue';
import { ElMessage, ElMessageBox } from 'element-plus';
import { isCancel } from 'axios';
import { createFinanceStatement, fetchFinanceStatement, updateFinanceStatement } from '@/api/financeStatements';
import type {
  FinanceSourceProduct,
  FinanceSourceTask,
  FinanceStatement,
  FinanceStatementInput
} from '@/types/financeStatements';
import { requestMessage, serverError } from '../shared/request-error';
import { useSubmitState } from '../shared/use-submit-state';
import { previewLineAmount } from '../statementAmounts';
import type StatementReceipts from './modules/statement-receipts.vue';
import { useStatementProducts } from './use-statement-products';

export type StatementMode = 'create' | 'edit' | 'detail';

const titles: Record<StatementMode, string> = {
  create: '新增应收对账单',
  edit: '编辑应收对账单',
  detail: '应收对账单详情'
};
const modePermission: Record<StatementMode, string> = { create: 'add', edit: 'change', detail: 'view' };

/** 对账单的详情、新增和编辑窗口 */
export function useStatementEditor(can: (action: string) => boolean, reloadList: () => Promise<unknown>) {
  const dialog = ref(false);
  const mode = ref<StatementMode>('create');
  const record = ref<FinanceStatement>();
  const latest = ref<FinanceStatement>();
  const detailLoading = ref(false);
  const original = ref('');
  const receiptSection = ref<InstanceType<typeof StatementReceipts>>();
  const submit = useSubmitState();
  const { submitting, uncertain, formError, fieldErrors, conflict, creationKey } = submit;
  let submittedBody: FinanceStatementInput | undefined;
  let detailController: AbortController | undefined;

  const uneditable = computed(() => mode.value === 'edit' && !record.value?.can_edit);
  const formLocked = computed(() => submitting.value || uncertain.value || detailLoading.value || uneditable.value);
  const source = useStatementProducts({
    record,
    readable: () => dialog.value && mode.value !== 'detail' && !submitting.value && !uncertain.value,
    locked: () => formLocked.value
  });
  const { task, selected, prices, revision, acknowledged, salespersonChanges, draftSnapshot } = source;
  const title = computed(() => titles[mode.value]);
  const dirty = computed(() => dialog.value && mode.value !== 'detail' && draftSnapshot() !== original.value);
  const saveDisabled = computed(() => {
    if (detailLoading.value || !task.value || uneditable.value) return true;
    if (uncertain.value) return false;
    return source.productSelectionBlocked.value || !selected.value.length || source.invalidSelected.value.length > 0;
  });

  function stopReading() {
    detailController?.abort();
    detailController = undefined;
    detailLoading.value = false;
  }

  /** 读取最新单据；窗口已关或又点开别的单据时返回空 */
  async function readRecord(id: string) {
    stopReading();
    const request = new AbortController();
    detailController = request;
    detailLoading.value = true;
    try {
      const value = await fetchFinanceStatement(id, request.signal);
      return detailController === request ? value : undefined;
    } catch (error) {
      if (detailController === request && !isCancel(error)) formError.value = requestMessage(error);
      return undefined;
    } finally {
      if (detailController === request) detailLoading.value = false;
    }
  }

  async function openEditor(action: StatementMode, row?: FinanceStatement) {
    if (!can(modePermission[action])) return;
    mode.value = action;
    record.value = undefined;
    latest.value = undefined;
    submittedBody = undefined;
    submit.reset();
    source.resetProducts();
    stopReading();
    original.value = draftSnapshot();
    dialog.value = true;
    if (!row) return;
    const value = await readRecord(row.id);
    if (!value) return;
    record.value = value;
    source.fillFromRecord(value);
    original.value = draftSnapshot();
    if (action !== 'edit') return;
    if (!value.can_edit) formError.value = value.blocked_reason || '当前对账单不可编辑。';
    await source.loadProducts(1);
  }

  async function confirmLeave() {
    if (receiptSection.value && !(await receiptSection.value.confirmLeave())) return false;
    if (submitting.value || uncertain.value) {
      ElMessage.warning('提交结果尚未确认，请先完成当前请求。');
      return false;
    }
    if (!dirty.value) return true;
    try {
      await ElMessageBox.confirm('有未保存的内容，确定放弃？', '离开未保存表单', {
        confirmButtonText: '放弃修改',
        cancelButtonText: '继续填写'
      });
      return true;
    } catch {
      return false;
    }
  }

  function closeEditor(id?: string) {
    if (id && record.value?.id !== id) return;
    stopReading();
    source.resetProducts();
    dialog.value = false;
    record.value = undefined;
  }

  async function closeDialog(done?: () => void) {
    if (!(await confirmLeave())) return;
    closeEditor();
    done?.();
  }

  async function confirmTaskChange() {
    try {
      await ElMessageBox.confirm('更换生产任务将清除已选产品、调整单价及归属确认。确定更换？', '更换生产任务', {
        confirmButtonText: '更换并重新选择',
        cancelButtonText: '保留当前任务'
      });
      return true;
    } catch {
      return false;
    }
  }

  async function chooseTask(value: FinanceSourceTask) {
    const previousTask = task.value?.id;
    if (value.id === previousTask || formLocked.value) return;
    const openedRecord = record.value;
    if (previousTask && !(await confirmTaskChange())) return;
    if (!dialog.value || openedRecord !== record.value || previousTask !== task.value?.id) return;
    source.resetProducts(value);
    submit.clearErrors();
    await source.loadProducts(1);
  }

  function toggleProduct(row: FinanceSourceProduct, checked: boolean) {
    if (source.toggleProduct(row, checked)) fieldErrors.value = {};
  }

  const priceError = (row: FinanceSourceProduct) =>
    fieldErrors.value[`lines.${selected.value.findIndex(item => item.id === row.id)}.unit_price`];

  /** 保存前核对；不通过时写好原因 */
  function checkInput() {
    fieldErrors.value = Object.fromEntries(
      selected.value.flatMap((row, index) =>
        previewLineAmount(row.quantity, prices.value[row.id] || '') === null
          ? [[`lines.${index}.unit_price`, '请填写大于零、最多4位小数的单价。']]
          : []
      )
    );
    if (Object.keys(fieldErrors.value).length) {
      formError.value = '请核对标记的单价。';
      return false;
    }
    if (source.amountPreview.value === '0.00') {
      formError.value = '逐行舍入后的对账总额须大于零，请核对单价。';
      return false;
    }
    return true;
  }

  const buildBody = (): FinanceStatementInput => ({
    production_task_id: task.value!.id,
    source_revision: revision.value,
    acknowledge_salesperson_change: acknowledged.value,
    lines: selected.value.map(row => ({ production_task_product_id: row.id, unit_price: prices.value[row.id] }))
  });

  async function save() {
    if (submitting.value || saveDisabled.value || !can(modePermission[mode.value])) return;
    submit.clearErrors();
    if (!uncertain.value) {
      if (!checkInput()) return;
      submittedBody = buildBody();
    }
    submitting.value = true;
    const creating = mode.value === 'create';
    try {
      if (creating) await createFinanceStatement(submittedBody!, creationKey.value);
      else await updateFinanceStatement(record.value!.id, submittedBody!, record.value!.etag);
      uncertain.value = false;
      closeEditor();
      ElMessage.success('对账单已保存');
      await reloadList();
    } catch (error) {
      submit.fail(error, creating);
      const detail = serverError(error);
      if (detail?.code === 'SALESPERSON_CONFIRMATION_REQUIRED') {
        salespersonChanges.value = (detail.meta?.previous_statements ?? []) as typeof salespersonChanges.value;
      }
    } finally {
      submitting.value = false;
    }
  }

  async function compareLatest() {
    if (!record.value) {
      await source.loadProducts();
      return;
    }
    if (detailLoading.value) return;
    const value = await readRecord(record.value.id);
    if (value) latest.value = value;
  }

  function acceptLatest() {
    if (!record.value || !latest.value) return;
    const { etag, can_edit, blocked_reason } = latest.value;
    record.value = { ...record.value, etag, can_edit, blocked_reason };
    latest.value = undefined;
    conflict.value = false;
    formError.value = '最新版本已比较，当前输入保留。请刷新产品并核对来源与金额。';
  }

  async function refreshAfterReceipt() {
    if (record.value) await openEditor('detail', record.value);
    await reloadList();
  }

  async function refreshDetail(row: FinanceStatement) {
    if (dialog.value && mode.value === 'detail' && record.value?.id === row.id) await openEditor('detail', row);
  }

  /** 离开本页前要保住的内容 */
  const pendingContent = () => (dirty.value || submitting.value || uncertain.value ? draftSnapshot() : null);

  onBeforeUnmount(stopReading);

  return {
    ...submit,
    ...source,
    toggleProduct,
    dialog,
    mode,
    title,
    record,
    latest,
    detailLoading,
    formLocked,
    saveDisabled,
    receiptSection,
    openEditor,
    closeEditor,
    closeDialog,
    chooseTask,
    priceError,
    save,
    compareLatest,
    acceptLatest,
    refreshAfterReceipt,
    refreshDetail,
    pendingContent
  };
}

export type StatementEditor = ReturnType<typeof useStatementEditor>;

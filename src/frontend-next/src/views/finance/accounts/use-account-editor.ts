import { computed, reactive, ref } from 'vue';
import { ElMessage, ElMessageBox } from 'element-plus';
import type { FormInstance } from 'element-plus';
import { isCancel } from 'axios';
import { createFinanceAccount, fetchFinanceAccount, updateFinanceAccount } from '@/api/financeAccounts';
import { fetchMasterDataList } from '@/api/referenceData';
import type { FinanceAccount, FinanceAccountInput } from '@/types/financeAccounts';
import type { Currency } from '@/types/referenceData';
import { requestMessage } from '../shared/request-error';
import { useSubmitState } from '../shared/use-submit-state';

export type EditorMode = 'create' | 'edit' | 'detail';

const blank = (): FinanceAccountInput => ({
  account_type: '',
  category: '',
  name: '',
  account_number: '',
  currency_id: '',
  status: 'ACTIVE'
});
const titles: Record<EditorMode, string> = {
  create: '新增公司账户',
  edit: '编辑公司账户',
  detail: '公司账户详情'
};
const modePermission: Record<EditorMode, string> = { create: 'add', edit: 'change', detail: 'view' };

function useCurrencyOptions() {
  const currencies = ref<Currency[]>([]);
  const currencyLoading = ref(false);
  const currencyError = ref('');
  let currencyRequest = 0;

  async function loadCurrencies(q = '') {
    currencyRequest += 1;
    const request = currencyRequest;
    currencyLoading.value = true;
    currencyError.value = '';
    try {
      const result = await fetchMasterDataList<Currency>('currencies', {
        q,
        status: 'ACTIVE',
        page: 1,
        page_size: 100
      });
      if (request === currencyRequest) currencies.value = result.data;
    } catch (error) {
      if (request === currencyRequest) currencyError.value = requestMessage(error);
    } finally {
      if (request === currencyRequest) currencyLoading.value = false;
    }
  }

  return { currencies, currencyLoading, currencyError, loadCurrencies };
}

export function useAccountEditor(can: (action: string) => boolean, onSaved: () => Promise<void>) {
  const dialog = ref(false);
  const mode = ref<EditorMode>('create');
  const record = ref<FinanceAccount>();
  const latest = ref<FinanceAccount>();
  const detailLoading = ref(false);
  const formRef = ref<FormInstance>();
  const form = reactive<FinanceAccountInput>(blank());
  const original = ref('');
  const submit = useSubmitState();
  const { submitting, uncertain, formError, conflict, creationKey } = submit;
  const currencyOptions = useCurrencyOptions();
  let submittedBody: FinanceAccountInput | undefined;
  let detailController: AbortController | undefined;

  const title = computed(() => titles[mode.value]);
  const dirty = computed(() => dialog.value && mode.value !== 'detail' && JSON.stringify(form) !== original.value);

  function fill(value: FinanceAccountInput) {
    Object.assign(form, {
      account_type: value.account_type,
      category: value.category,
      name: value.name,
      account_number: value.account_number,
      currency_id: value.currency_id,
      status: value.status
    });
    original.value = JSON.stringify(form);
  }

  function stopReading() {
    detailController?.abort();
    detailController = undefined;
    detailLoading.value = false;
  }

  async function openEditor(action: EditorMode, row?: FinanceAccount) {
    if (!can(modePermission[action])) return;
    mode.value = action;
    record.value = undefined;
    latest.value = undefined;
    submittedBody = undefined;
    submit.reset();
    fill(blank());
    stopReading();
    dialog.value = true;
    if (action !== 'detail') currencyOptions.loadCurrencies();
    if (!row) return;
    const controller = new AbortController();
    detailController = controller;
    detailLoading.value = true;
    try {
      const result = await fetchFinanceAccount(row.id, controller.signal);
      if (controller !== detailController) return;
      record.value = result;
      fill(result);
    } catch (error) {
      if (controller === detailController && !isCancel(error)) formError.value = requestMessage(error);
    } finally {
      if (controller === detailController) detailLoading.value = false;
    }
  }

  async function confirmLeave() {
    if (submitting.value || uncertain.value) {
      ElMessage.warning(uncertain.value ? '提交结果尚未确认，请先重试原提交以核实结果。' : '正在提交，请稍候。');
      return false;
    }
    if (!dirty.value) return true;
    try {
      await ElMessageBox.confirm('有未保存的账户信息，确定放弃修改？', '离开未保存表单', {
        confirmButtonText: '放弃修改',
        cancelButtonText: '继续填写'
      });
      return true;
    } catch {
      return false;
    }
  }

  async function closeDialog(done?: () => void) {
    if (!(await confirmLeave())) return;
    stopReading();
    if (done) done();
    else dialog.value = false;
  }

  const blocked = () =>
    submitting.value ||
    detailLoading.value ||
    (mode.value === 'edit' && !record.value) ||
    !can(modePermission[mode.value]);

  async function save() {
    if (blocked()) return;
    if (!uncertain.value && !(await formRef.value?.validate().catch(() => false))) return;
    // 校验是异步的，连点两次时第二次要在这里挡住
    if (submitting.value) return;
    submitting.value = true;
    submit.clearErrors();
    if (!uncertain.value) submittedBody = { ...form };
    try {
      if (mode.value === 'create') await createFinanceAccount(submittedBody!, creationKey.value);
      else await updateFinanceAccount(record.value!.id, submittedBody!, record.value!.etag);
      uncertain.value = false;
      original.value = JSON.stringify(form);
      dialog.value = false;
      ElMessage.success(`账户${mode.value === 'create' ? '新增' : '修改'}成功`);
      await onSaved();
    } catch (error) {
      submit.fail(error, mode.value === 'create');
    } finally {
      submitting.value = false;
    }
  }

  async function compareLatest() {
    if (!record.value) return;
    try {
      latest.value = await fetchFinanceAccount(record.value.id);
    } catch (error) {
      formError.value = requestMessage(error);
    }
  }

  function acceptLatestVersion() {
    if (!latest.value || !record.value) return;
    record.value = { ...record.value, etag: latest.value.etag };
    latest.value = undefined;
    conflict.value = false;
    formError.value = '已确认最新版本；当前输入保留，请核对后重新保存。';
  }

  /** 离开本页前要保住的内容：填到一半的账户，以及还没确认结果的提交 */
  const pendingContent = () =>
    dirty.value || submitting.value || uncertain.value ? { form: { ...form }, uncertain: uncertain.value } : null;

  return {
    ...submit,
    ...currencyOptions,
    dialog,
    mode,
    record,
    latest,
    detailLoading,
    formRef,
    form,
    title,
    openEditor,
    closeDialog,
    save,
    compareLatest,
    acceptLatestVersion,
    pendingContent
  };
}

export type AccountEditor = ReturnType<typeof useAccountEditor>;

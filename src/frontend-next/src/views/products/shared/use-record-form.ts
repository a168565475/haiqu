import { computed, nextTick, ref, watch } from 'vue';
import type { Ref } from 'vue';
import { ElMessage, ElMessageBox } from 'element-plus';
import type { FormInstance } from 'element-plus';
import { useUnsavedChanges } from '@/hooks/use-unsaved-changes';
import { fieldErrorMessage, responseStatus } from './field-error';

interface Versioned<Item> {
  data: Item;
  etag: string;
}

export interface RecordFormConfig<Form, Item, Options> {
  /** 提示里用的称呼，如“产品” */
  noun: string;
  /** 选项读取失败时的提示 */
  optionsFailed: string;
  formRef: Ref<FormInstance | undefined>;
  emptyForm: () => Form;
  toForm: (item: Item) => Form;
  emptyOptions: () => Options;
  fetchOptions: () => Promise<Options>;
  fetchItem: (id: string) => Promise<Versioned<Item>>;
  /** id 为空表示新增 */
  submit: (form: Form, id: string, etag: string) => Promise<unknown>;
  /** 表单规则之外的检查，返回“字段名：提示” */
  check?: () => Record<string, string>;
}

export interface RecordFormTarget {
  visible: () => boolean;
  /** 空表示新增 */
  recordId: () => string | undefined;
}

export interface RecordFormEmit {
  (event: 'saved'): void;
  (event: 'update:modelValue', value: boolean): void;
}

function serverFieldErrors(error: unknown): Record<string, string> {
  const data = (error as { response?: { data?: { error?: { field_errors?: Record<string, string[]> } } } })?.response
    ?.data;
  return Object.fromEntries(
    Object.entries(data?.error?.field_errors ?? {}).map(([key, messages]) => [key, messages[0] || '填写不正确'])
  );
}

/**
 * 产品、原料资料窗口共用的读取、保存和版本冲突处理。
 * 别人先改过时本次输入保留；重新读取最新资料后，还能把刚才填的内容恢复回来。
 */
export function useRecordForm<Form extends object, Item, Options>(
  target: RecordFormTarget,
  emit: RecordFormEmit,
  config: RecordFormConfig<Form, Item, Options>
) {
  const { noun, formRef } = config;
  const form = ref(config.emptyForm()) as Ref<Form>;
  const options = ref(config.emptyOptions()) as Ref<Options>;
  const loaded = ref() as Ref<Item | undefined>;
  const previousDraft = ref() as Ref<Form | undefined>;
  const loading = ref(false);
  const optionsLoading = ref(false);
  const saving = ref(false);
  const detailError = ref('');
  const optionsError = ref('');
  const saveError = ref('');
  /** 保存时版本对不上：有人先改了，或者缺少版本 */
  const versionProblem = ref('');
  const serverErrors = ref<Record<string, string>>({});
  const baseline = ref('');
  const etag = ref('');
  let requestId = 0;

  const editing = computed(() => Boolean(target.recordId()));
  const isDirty = computed(() => JSON.stringify(form.value) !== baseline.value);

  function fill(next: Form) {
    form.value = next;
    nextTick(() => formRef.value?.clearValidate());
  }

  function start(next: Form) {
    baseline.value = JSON.stringify(next);
    fill(next);
  }

  async function loadOptions() {
    const request = requestId;
    optionsLoading.value = true;
    optionsError.value = '';
    try {
      const response = await config.fetchOptions();
      if (request === requestId) options.value = response;
    } catch {
      if (request === requestId) optionsError.value = config.optionsFailed;
    } finally {
      if (request === requestId) optionsLoading.value = false;
    }
  }

  async function loadItem(id: string) {
    const request = requestId;
    loading.value = true;
    try {
      const response = await config.fetchItem(id);
      if (request !== requestId) return;
      loaded.value = response.data;
      etag.value = response.etag;
      start(config.toForm(response.data));
    } catch {
      if (request === requestId) detailError.value = `${noun}详情加载失败，本次没有沿用上一条记录。`;
    } finally {
      if (request === requestId) loading.value = false;
    }
  }

  function clearMessages() {
    detailError.value = '';
    saveError.value = '';
    versionProblem.value = '';
    serverErrors.value = {};
  }

  async function load() {
    const id = target.recordId();
    requestId += 1;
    clearMessages();
    loading.value = false;
    loaded.value = undefined;
    etag.value = '';
    start(config.emptyForm());
    await Promise.all([loadOptions(), id ? loadItem(id) : undefined]);
  }

  function open() {
    previousDraft.value = undefined;
    return load();
  }

  async function focusFirstError() {
    await nextTick();
    const item = formRef.value?.$el.querySelector('.el-form-item.is-error');
    item?.querySelector('input, textarea, .el-select__wrapper')?.focus();
  }

  function showSaveError(error: unknown) {
    const status = responseStatus(error);
    serverErrors.value = serverFieldErrors(error);
    if (status === 412) versionProblem.value = '数据已被其他人更新，本次未保存。';
    else if (status === 428) versionProblem.value = '缺少数据版本，本次未保存。';
    else saveError.value = fieldErrorMessage(error, `${noun}信息保存失败，输入内容已保留。`);
  }

  async function save() {
    if (saving.value || loading.value || detailError.value) return;
    saveError.value = '';
    serverErrors.value = {};
    const valid = await formRef.value?.validate().catch(() => false);
    if (valid) serverErrors.value = config.check?.() ?? {};
    if (!valid || Object.keys(serverErrors.value).length) {
      await focusFirstError();
      return;
    }
    // 连点两次时，两次校验都会走到这里
    if (saving.value) return;
    saving.value = true;
    versionProblem.value = '';
    try {
      await config.submit(form.value, target.recordId() ?? '', etag.value);
      baseline.value = JSON.stringify(form.value);
      previousDraft.value = undefined;
      ElMessage.success(`${noun}信息已${editing.value ? '更新' : '新增'}`);
      emit('saved');
      emit('update:modelValue', false);
    } catch (error) {
      showSaveError(error);
      await focusFirstError();
    } finally {
      saving.value = false;
    }
  }

  async function reloadLatest() {
    const draft = { ...form.value };
    const before = {
      etag: etag.value,
      loaded: loaded.value,
      baseline: baseline.value,
      versionProblem: versionProblem.value
    };
    previousDraft.value = draft;
    const reading = load();
    const request = requestId;
    await reading;
    if (request !== requestId || !detailError.value) return;
    // 没读到最新资料，退回重读之前的样子
    clearMessages();
    saveError.value = `${noun}最新资料读取失败，刚才填写的内容已保留，请稍后重试。`;
    etag.value = before.etag;
    loaded.value = before.loaded;
    baseline.value = before.baseline;
    versionProblem.value = before.versionProblem;
    previousDraft.value = undefined;
    fill(draft);
  }

  function restoreDraft() {
    if (!previousDraft.value) return;
    fill(previousDraft.value);
    previousDraft.value = undefined;
  }

  async function confirmDiscard() {
    if (!isDirty.value && !previousDraft.value) return true;
    try {
      await ElMessageBox.confirm('当前修改尚未保存，确定放弃并关闭吗？', '放弃修改', {
        confirmButtonText: '放弃修改',
        cancelButtonText: '继续编辑',
        type: 'warning'
      });
      return true;
    } catch {
      return false;
    }
  }

  async function canLeave() {
    if (saving.value) {
      ElMessage.warning(`${noun}信息正在保存，请等待请求完成后再离开。`);
      return false;
    }
    return confirmDiscard();
  }

  async function beforeClose(done: () => void) {
    if (await canLeave()) done();
  }

  const requestClose = () => beforeClose(() => emit('update:modelValue', false));

  watch(
    () => [target.visible(), target.recordId()] as const,
    ([visible]) => {
      if (visible) open();
      else requestId += 1;
    },
    { immediate: true }
  );
  useUnsavedChanges(() => target.visible() && (saving.value || isDirty.value || Boolean(previousDraft.value)));

  return {
    form,
    options,
    loaded,
    previousDraft,
    editing,
    loading,
    optionsLoading,
    saving,
    detailError,
    optionsError,
    saveError,
    versionProblem,
    serverErrors,
    load,
    loadOptions,
    save,
    reloadLatest,
    restoreDraft,
    beforeClose,
    requestClose
  };
}

type RecordForm = ReturnType<typeof useRecordForm<object, unknown, unknown>>;
/** 窗口外框只关心状态和按钮，不关心具体有哪些字段 */
export type RecordFormState = Omit<RecordForm, 'form' | 'options' | 'loaded' | 'previousDraft'> & {
  previousDraft: Ref<object | undefined>;
};

import { computed, reactive, ref } from 'vue';
import { ElMessage, ElMessageBox } from 'element-plus';
import type { FormInstance } from 'element-plus';
import { isCancel } from 'axios';
import { createFinanceSubject, fetchFinanceSubject, updateFinanceSubject } from '@/api/financeSubjects';
import type { FinanceSubject, FinanceSubjectInput } from '@/types/financeSubjects';
import { requestMessage } from '../shared/request-error';
import { useSubmitState } from '../shared/use-submit-state';
import { confirmImpact } from './confirm-impact';
import { useParentOptions } from './use-parent-options';

export type EditorMode = 'create' | 'edit' | 'detail';

const blank = (): FinanceSubjectInput => ({ parent_id: null, level: 3, name: '', status: 'ACTIVE' });
const titles: Record<EditorMode, string> = {
  create: '新增会计科目',
  edit: '编辑会计科目',
  detail: '会计科目详情'
};
const modePermission: Record<EditorMode, string> = { create: 'add', edit: 'change', detail: 'view' };

export function useSubjectEditor(can: (action: string) => boolean, onSaved: () => Promise<void>) {
  const dialog = ref(false);
  const mode = ref<EditorMode>('create');
  const record = ref<FinanceSubject>();
  const latest = ref<FinanceSubject>();
  const detailLoading = ref(false);
  const formRef = ref<FormInstance>();
  const form = reactive(blank());
  const original = ref('');
  const submit = useSubmitState();
  const { submitting, uncertain, formError, conflict, creationKey } = submit;
  const options = useParentOptions();
  const { rootId, roots, parents } = options;
  let submittedBody: FinanceSubjectInput | undefined;
  let detailController: AbortController | undefined;

  const fingerprint = () => JSON.stringify({ ...form, rootId: rootId.value });
  const title = computed(() => titles[mode.value]);
  const dirty = computed(() => dialog.value && mode.value !== 'detail' && fingerprint() !== original.value);
  const pathPreview = computed(() => {
    const name = form.name || '待填写名称';
    if (mode.value !== 'create' && record.value) return [...record.value.path_names.slice(0, -1), name].join(' / ');
    const path = [name];
    if (form.level === 3) {
      path.unshift(parents.value.find(item => item.id === form.parent_id)?.name || '待选一级科目');
    }
    if (form.level > 1) path.unshift(roots.value.find(item => item.id === rootId.value)?.name || '待选费用类型');
    return path.join(' / ');
  });

  function changeLevel() {
    rootId.value = '';
    form.parent_id = null;
    options.clearParents();
  }

  function changeRoot() {
    form.parent_id = form.level === 2 ? rootId.value : null;
    options.clearParents();
    if (form.level === 3 && rootId.value) options.loadOptions('parent');
  }

  function stopReading() {
    detailController?.abort();
    detailController = undefined;
    detailLoading.value = false;
  }

  async function openEditor(action: EditorMode, row?: FinanceSubject) {
    if (!can(modePermission[action])) return;
    mode.value = action;
    record.value = undefined;
    latest.value = undefined;
    submittedBody = undefined;
    submit.reset();
    options.resetOptions();
    Object.assign(form, blank());
    original.value = fingerprint();
    stopReading();
    dialog.value = true;
    if (action === 'create') options.loadOptions('root');
    if (!row) return;
    const controller = new AbortController();
    detailController = controller;
    detailLoading.value = true;
    try {
      const result = await fetchFinanceSubject(row.id, controller.signal);
      if (controller !== detailController) return;
      record.value = result;
      Object.assign(form, {
        parent_id: result.parent_id,
        level: result.level,
        name: result.name,
        status: result.status
      });
      original.value = fingerprint();
    } catch (error) {
      if (controller === detailController && !isCancel(error)) formError.value = requestMessage(error);
    } finally {
      if (controller === detailController) detailLoading.value = false;
    }
  }

  async function confirmLeave() {
    if (submitting.value || uncertain.value) {
      ElMessage.warning(uncertain.value ? '提交结果尚未确认，请先重试原提交。' : '正在提交，请稍候。');
      return false;
    }
    if (!dirty.value) return true;
    try {
      await ElMessageBox.confirm('有未保存的科目信息，确定放弃修改？', '离开未保存表单', {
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
    options.resetOptions();
    if (done) done();
    else dialog.value = false;
  }

  const blocked = () =>
    submitting.value ||
    detailLoading.value ||
    (mode.value === 'edit' && !record.value) ||
    !can(modePermission[mode.value]);

  async function submitForm() {
    if (!uncertain.value && mode.value === 'edit') {
      if (!(await confirmImpact(record.value!, form.name.trim(), form.status))) return;
    }
    submit.clearErrors();
    if (!uncertain.value) submittedBody = { ...form };
    const body = submittedBody!;
    if (mode.value === 'create') await createFinanceSubject(body, creationKey.value);
    else {
      await updateFinanceSubject(record.value!.id, { name: body.name, status: body.status }, record.value!.etag);
    }
    uncertain.value = false;
    original.value = fingerprint();
    dialog.value = false;
    ElMessage.success('科目保存成功');
    await onSaved();
  }

  async function save() {
    if (blocked()) return;
    if (!uncertain.value && !(await formRef.value?.validate().catch(() => false))) return;
    // 校验是异步的，连点两次时第二次要在这里挡住
    if (submitting.value) return;
    submitting.value = true;
    try {
      await submitForm();
    } catch (error) {
      submit.fail(error, mode.value === 'create');
    } finally {
      submitting.value = false;
    }
  }

  async function compareLatest() {
    const current = record.value;
    if (!current) return;
    try {
      const result = await fetchFinanceSubject(current.id);
      if (dialog.value && record.value === current) latest.value = result;
    } catch (error) {
      if (dialog.value && record.value === current) formError.value = requestMessage(error);
    }
  }

  function acceptLatest() {
    if (!latest.value) return;
    record.value = latest.value;
    latest.value = undefined;
    conflict.value = false;
    formError.value = '已确认最新版本；当前名称和状态输入保留，请核对后保存。';
  }

  /** 离开本页前要保住的内容：填到一半的科目，以及还没确认结果的提交 */
  const pendingContent = () =>
    dirty.value || submitting.value || uncertain.value ? { form: { ...form }, uncertain: uncertain.value } : null;

  return {
    ...submit,
    ...options,
    dialog,
    mode,
    record,
    latest,
    detailLoading,
    formRef,
    form,
    title,
    pathPreview,
    changeLevel,
    changeRoot,
    openEditor,
    closeDialog,
    save,
    compareLatest,
    acceptLatest,
    pendingContent
  };
}

export type SubjectEditor = ReturnType<typeof useSubjectEditor>;

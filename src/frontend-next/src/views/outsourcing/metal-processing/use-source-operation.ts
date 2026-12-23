import { computed, ref } from 'vue';
import type { Ref } from 'vue';
import { ElMessage } from 'element-plus';
import { isAxiosError } from 'axios';
import {
  closeP4Source,
  fetchP4Source,
  fetchP4SourceClosurePreview,
  newP4RequestId,
  registerP4SourceCompletion
} from '@/api/metalProcessingP4';
import { useAuthStore } from '@/stores/auth';
import type { P4Source } from '@/types/metalProcessingP4';
import { blockerTexts, errorText, positiveInteger, today } from './metal-text';

export type DialogMode = 'source-completion' | 'source-close';

interface OperationOptions {
  source: Ref<P4Source | null>;
  dialog: Ref<DialogMode | null>;
  saving: Ref<boolean>;
  error: Ref<string>;
  loadSources: () => Promise<void>;
}

const permissions: Record<DialogMode, string> = {
  'source-completion': 'material_issues.register_metalprocessingcompletion',
  'source-close': 'material_issues.close_metalprocessingsource'
};
const maximumPieces = 99_999_999_999_999;

/** 登记加工完成和来源结清：读取最新版本、校验、提交，结果不明时只允许重试原请求 */
export function useSourceOperation({ source, dialog, saving, error, loadSources }: OperationOptions) {
  const auth = useAuthStore();

  const dialogError = ref('');
  const uncertainOutcome = ref(false);
  const contextLoading = ref(false);
  const sourceContext = ref<P4Source | null>(null);
  const sourceCompletionForm = ref({ pieces: '', date: today() });
  const sourceCloseForm = ref({ remark: '' });
  let latestContext = 0;
  let pendingRequest: { signature: string; id: string; etag: string } | null = null;

  const canAct = (mode: DialogMode) => Boolean(auth.user?.is_superuser || auth.hasPermission(permissions[mode]));
  const allowedBy = (context: P4Source | null, mode: DialogMode) =>
    Boolean(mode === 'source-completion' ? context?.can_register : context?.can_close);

  const submitDisabled = computed(
    () => contextLoading.value || (dialog.value !== null && !allowedBy(sourceContext.value, dialog.value))
  );

  function resetDialog() {
    if (saving.value) return;
    if (uncertainOutcome.value) {
      dialogError.value = '上次保存结果尚未确认，请点击保存重试原请求，避免重复登记。';
      return;
    }
    dialog.value = null;
    latestContext += 1;
    contextLoading.value = false;
    dialogError.value = '';
    pendingRequest = null;
  }

  async function openSourceOperation(mode: DialogMode) {
    if (!source.value || !canAct(mode) || saving.value || uncertainOutcome.value) return;
    const id = source.value.issue_line_id;
    dialogError.value = '';
    pendingRequest = null;
    dialog.value = mode;
    sourceContext.value = null;
    sourceCompletionForm.value = { pieces: '', date: today() };
    sourceCloseForm.value = { remark: '' };
    latestContext += 1;
    const request = latestContext;
    contextLoading.value = true;
    try {
      const detail = mode === 'source-close' ? await fetchP4SourceClosurePreview(id) : await fetchP4Source(id);
      if (request !== latestContext || dialog.value !== mode) return;
      sourceContext.value = detail;
      if (!detail.etag || !allowedBy(detail, mode)) {
        const closed = detail.status === 'CLOSED';
        dialogError.value =
          blockerTexts(detail.blockers).join('；') ||
          (closed ? '该来源已结清，不能继续登记或结清。' : '当前来源不满足操作条件，请刷新核对。');
      }
    } catch (cause) {
      if (request === latestContext) dialogError.value = errorText(cause, '加工来源信息加载失败，请关闭弹窗后重试。');
    } finally {
      if (request === latestContext) contextLoading.value = false;
    }
  }

  /** 内容没变就沿用同一个请求编号，后端据此去重 */
  function writeRequest(target: string, payload: Record<string, unknown>, etag: string) {
    const signature = JSON.stringify({ mode: dialog.value, target, payload });
    if (pendingRequest && pendingRequest.signature !== signature && uncertainOutcome.value) {
      throw new Error('上次保存结果尚未确认，请恢复原内容后重试。');
    }
    if (!pendingRequest || pendingRequest.signature !== signature) {
      pendingRequest = { signature, id: newP4RequestId(), etag };
    }
    return pendingRequest;
  }

  function completionRequest(context: P4Source) {
    if (!context.etag || !context.can_register || context.status !== 'OPEN') {
      throw new Error('当前来源不能继续登记加工完成，请刷新核对。');
    }
    const { date } = sourceCompletionForm.value;
    const pieces = positiveInteger(sourceCompletionForm.value.pieces, maximumPieces);
    if (!pieces || !date) throw new Error('请填写正整数合格完成支数和完成日期。');
    if (pieces > context.remaining_completion_pieces) {
      throw new Error('本次完成支数超过剩余可登记数量，累计不能超过已领支数。');
    }
    const payload = { good_pieces: pieces, completion_date: date };
    const request = writeRequest(context.issue_line_id, payload, context.etag);
    return () =>
      registerP4SourceCompletion(context.issue_line_id, { request_id: request.id, ...payload }, request.etag);
  }

  function closeRequest(context: P4Source) {
    if (!context.etag || !context.can_close || context.status !== 'OPEN' || context.reserved_pieces > 0) {
      throw new Error('当前来源不能结清；存在待外发占用时，请先处理交接或取消分配。');
    }
    const remark = sourceCloseForm.value.remark.trim();
    if (!remark || remark.length > 1000) throw new Error('请填写结清备注，去除空格后为 1～1000 字。');
    const request = writeRequest(context.issue_line_id, { remark }, context.etag);
    return () => closeP4Source(context.issue_line_id, { request_id: request.id, remark }, request.etag);
  }

  function handleFailure(cause: unknown, sent: boolean) {
    const status = isAxiosError(cause) ? cause.response?.status : undefined;
    if (sent) {
      uncertainOutcome.value = !status || status >= 500 || status === 408;
      if (!uncertainOutcome.value) pendingRequest = null;
    }
    const notes = [errorText(cause, '操作失败，请核对数量和最新单据状态。')];
    if (uncertainOutcome.value) notes.push('保存结果尚未确认，请点击保存重试原请求。');
    if (status === 412 || status === 428) notes.push('请关闭弹窗，刷新最新数据后重试。');
    dialogError.value = notes.join(' ');
  }

  async function submit() {
    const mode = dialog.value;
    if (!mode || saving.value || contextLoading.value) return;
    if (!canAct(mode)) {
      dialogError.value = '当前账号没有执行此操作的权限。';
      return;
    }
    saving.value = true;
    dialogError.value = '';
    let sent = false;
    let saved = false;
    try {
      const context = sourceContext.value;
      if (!context?.etag) throw new Error('当前操作缺少有效来源或版本，请关闭弹窗并刷新后重试。');
      const send = mode === 'source-completion' ? completionRequest(context) : closeRequest(context);
      sent = true;
      await send();
      saved = true;
      uncertainOutcome.value = false;
    } catch (cause) {
      handleFailure(cause, sent);
    } finally {
      saving.value = false;
    }
    if (!saved) return;
    resetDialog();
    ElMessage.success('操作已保存。');
    await loadSources();
    if (error.value) error.value = `操作已保存，但刷新失败：${error.value} 请点击刷新，勿重复登记。`;
  }

  return {
    dialogError,
    uncertainOutcome,
    contextLoading,
    sourceContext,
    sourceCompletionForm,
    sourceCloseForm,
    submitDisabled,
    canAct,
    resetDialog,
    openSourceOperation,
    submit
  };
}

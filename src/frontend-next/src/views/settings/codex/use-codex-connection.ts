import { computed, onBeforeUnmount, ref, watch } from 'vue';
import { ElMessage, ElMessageBox } from 'element-plus';
import { isAxiosError, isCancel } from 'axios';
import * as api from '@/api/codexConnection';
import type {
  CodexConnectionAction,
  CodexConnectionResponse,
  CodexConnectionSnapshot,
  CodexLoginChallenge
} from '@/types/codexConnection';
import { useAuthStore } from '@/stores/auth';
import { accountConfirms, longestDelay } from './connection-text';

type Action = CodexConnectionAction | 'model';

const interruptibleActions = ['test', 'discover', 'extract'];

export function useCodexConnection() {
  const auth = useAuthStore();
  const permitted = computed(
    () => auth.isAuthenticated && !auth.waitingForRole && auth.managementCan('access_control.manage_codex_connection')
  );
  const allowed = computed(() => permitted.value && auth.identityReady);
  const connection = ref<CodexConnectionSnapshot>();
  const etag = ref('');
  const model = ref('');
  const error = ref('');
  const notice = ref('');
  const challenge = ref<CodexLoginChallenge>();
  const challengeDisplayEnded = ref(false);
  const loading = ref(false);
  const writing = ref(false);
  const confirming = ref(false);

  const busy = computed(() => loading.value || writing.value || confirming.value);
  const writable = computed(() => allowed.value && Boolean(etag.value) && !busy.value);
  const operation = computed(() => connection.value?.operation);
  const operating = computed(() => Boolean(operation.value));
  const ownsOperation = computed(
    () => Boolean(operation.value) && operation.value?.actor_id === auth.user?.employee?.id
  );
  const canCancel = computed(() => writable.value && ownsOperation.value && Boolean(operation.value?.can_cancel));
  const canEdit = computed(() => writable.value && Boolean(connection.value) && !operating.value);
  const canChangeAccount = computed(
    () => writable.value && (!operating.value || interruptibleActions.includes(operation.value?.action || ''))
  );
  const modelChanged = computed(() => Boolean(connection.value) && model.value !== connection.value?.selected_model);
  const validModel = computed(
    () => Boolean(model.value) && Boolean(connection.value?.models.some(item => item.id === model.value))
  );
  const canSaveModel = computed(() => canEdit.value && validModel.value && modelChanged.value);
  const canTest = computed(
    () => canEdit.value && Boolean(connection.value?.account) && validModel.value && !modelChanged.value
  );

  let generation = 0;
  let disposed = false;
  let pollTimer: ReturnType<typeof setTimeout> | undefined;
  let expiryTimer: ReturnType<typeof setTimeout> | undefined;
  let readController: AbortController | undefined;

  function stopPolling() {
    clearTimeout(pollTimer);
    pollTimer = undefined;
  }

  function clearChallenge() {
    clearTimeout(expiryTimer);
    expiryTimer = undefined;
    challenge.value = undefined;
    challengeDisplayEnded.value = false;
  }

  function endChallengeDisplay() {
    clearChallenge();
    challengeDisplayEnded.value = true;
  }

  const current = (version: number) => !disposed && version === generation && allowed.value;

  function reset() {
    generation += 1;
    stopPolling();
    clearChallenge();
    readController?.abort();
    readController = undefined;
    connection.value = undefined;
    etag.value = '';
    model.value = '';
    error.value = '';
    notice.value = '';
    loading.value = false;
    writing.value = false;
    confirming.value = false;
  }

  function apply(result: CodexConnectionResponse) {
    const previous = connection.value;
    const next = result.data;
    const generationChanged = previous?.config_generation !== next.config_generation;
    if (previous?.operation?.id !== next.operation?.id || generationChanged || next.status !== 'LOGIN_PENDING') {
      clearChallenge();
    }
    connection.value = next;
    etag.value = result.etag;
    if (generationChanged || previous?.selected_model !== next.selected_model) model.value = next.selected_model;
  }

  function showChallenge(result: CodexLoginChallenge) {
    const remaining = Date.parse(result.expires_at) - Date.now();
    if (remaining <= 0) {
      endChallengeDisplay();
      return;
    }
    challenge.value = result;
    expiryTimer = setTimeout(endChallengeDisplay, Math.min(remaining, longestDelay));
  }

  async function readChallenge(version: number, signal: AbortSignal) {
    const pending = operation.value;
    if (connection.value?.status !== 'LOGIN_PENDING' || !ownsOperation.value || !pending?.can_cancel) {
      clearChallenge();
      return;
    }
    if (challenge.value?.operation_id === pending.id || challengeDisplayEnded.value) return;
    try {
      const result = await api.getCodexLoginChallenge(pending.id, signal);
      if (current(version) && operation.value?.id === pending.id) showChallenge(result);
    } catch (caught) {
      if (!current(version) || isCancel(caught)) return;
      // 409 只表示授权信息尚未就绪，下一次状态轮询再读取
      if (isAxiosError(caught) && caught.response?.status === 409) return;
      clearChallenge();
      error.value = api.codexConnectionError(caught);
    }
  }

  function handleReadFailure(caught: unknown) {
    etag.value = '';
    clearChallenge();
    error.value = api.codexConnectionError(caught);
    if (isAxiosError(caught) && [401, 403].includes(caught.response?.status || 0)) connection.value = undefined;
  }

  async function load() {
    if (!allowed.value || disposed || loading.value) return;
    stopPolling();
    loading.value = true;
    const version = generation;
    const controller = new AbortController();
    readController = controller;
    try {
      const result = await api.getCodexConnection(controller.signal);
      if (!current(version)) return;
      apply(result);
      await readChallenge(version, controller.signal);
    } catch (caught) {
      if (current(version) && !isCancel(caught)) handleReadFailure(caught);
    } finally {
      if (current(version)) {
        loading.value = false;
        if (operating.value) pollTimer = setTimeout(load, 2000);
      }
    }
  }

  async function refreshView() {
    error.value = '';
    notice.value = '';
    await load();
  }

  function canPerform(action: Action) {
    if (action === 'login-cancel') return canCancel.value;
    if (action === 'switch' || action === 'disconnect') return canChangeAccount.value;
    if (action === 'model') return canSaveModel.value;
    if (action === 'test') return canTest.value;
    return canEdit.value;
  }

  /** 更换和断开会影响正在排队的任务，先让管理员确认；等待期间版本变了就不再提交 */
  async function confirmAccountChange(action: 'switch' | 'disconnect', version: number, expectedEtag: string) {
    const { message, title } = accountConfirms[action];
    confirming.value = true;
    try {
      await ElMessageBox.confirm(message, title, {
        confirmButtonText: '继续',
        cancelButtonText: '返回',
        type: 'warning'
      });
    } catch (caught) {
      if (caught !== 'cancel' && caught !== 'close' && current(version)) error.value = '无法确认操作，请重试。';
      return false;
    } finally {
      if (current(version)) confirming.value = false;
    }
    return current(version) && etag.value === expectedEtag;
  }

  async function perform(action: Action) {
    if (!canPerform(action)) return;
    const version = generation;
    const expectedEtag = etag.value;
    const operationId = operation.value?.id;
    if (action === 'switch' || action === 'disconnect') {
      if (!(await confirmAccountChange(action, version, expectedEtag))) return;
    }
    stopPolling();
    readController?.abort();
    clearChallenge();
    error.value = '';
    notice.value = '';
    writing.value = true;
    try {
      const result =
        action === 'model'
          ? await api.saveCodexModel(model.value, expectedEtag)
          : await api.runCodexConnectionAction(action, expectedEtag, operationId);
      if (!current(version)) return;
      apply(result);
      notice.value = action === 'model' ? '模型已保存，请完成最小测试。' : '操作已受理，实际结果以连接状态为准。';
    } catch (caught) {
      if (current(version) && !isCancel(caught)) error.value = api.codexConnectionError(caught);
    } finally {
      if (current(version)) {
        writing.value = false;
        await load();
      }
    }
  }

  function canClose() {
    if (writing.value || confirming.value) {
      ElMessage.warning('操作正在提交，请稍候再关闭。');
      return false;
    }
    clearChallenge();
    stopPolling();
    readController?.abort();
    generation += 1;
    loading.value = false;
    return true;
  }

  watch(
    [allowed, () => auth.identityRequestGeneration],
    () => {
      reset();
      if (allowed.value) load();
    },
    { immediate: true, flush: 'sync' }
  );
  onBeforeUnmount(() => {
    disposed = true;
    reset();
  });

  return {
    permitted,
    allowed,
    connection,
    model,
    error,
    notice,
    challenge,
    challengeDisplayEnded,
    loading,
    busy,
    operating,
    ownsOperation,
    canCancel,
    canEdit,
    canChangeAccount,
    canSaveModel,
    canTest,
    modelChanged,
    refreshView,
    perform,
    canClose
  };
}

import { computed, onBeforeUnmount, onMounted, ref } from 'vue';
import { ElMessage, ElMessageBox } from 'element-plus';
import { isAxiosError } from 'axios';
import * as api from '@/api/wecom';
import type {
  WeComMessageAttempt,
  WeComMessageTemplate,
  WeComMessageTemplateResponse,
  WeComMessageTestWrite
} from '@/types/wecom';
import { useAuthStore } from '@/stores/auth';
import { MAX_BYTES, byteLength, renderMessage, templateProblem } from './message-text';
import { useMessageRecipients } from './use-message-recipients';
import { useMessageRecords } from './use-message-records';

/** 服务端明确没有发送的状态；其余（包括代理 408）都要当作结果未知去核对 */
const rejectedStatuses = [400, 401, 403, 404, 409, 412, 428, 429];

/** 消息模板的编辑、保存和单人测试。结果不明时只查询、不重发 */
export function useMessagePanel(erpOrigin: () => string) {
  const auth = useAuthStore();
  const saved = ref<WeComMessageTemplate>();
  const etag = ref('');
  const name = ref('');
  const body = ref('');
  const loading = ref(false);
  const saving = ref(false);
  const stale = ref(false);
  const templateError = ref('');
  const notice = ref('');
  const messageContent = ref('这是一条海趣 ERP 企业微信消息通道测试通知，无需业务处理。');
  const sending = ref(false);
  const querying = ref(false);
  const sendError = ref('');
  const pendingRequest = ref<{ data: WeComMessageTestWrite; etag: string }>();
  const previewTime = new Date().toLocaleString('sv-SE', { hour12: false });
  let disposed = false;

  const records = useMessageRecords();
  const recipientState = useMessageRecipients();
  const { recipientId, recipientLoading, recipientError, selectedRecipient, loadRecipients } = recipientState;

  const templateEdited = computed(
    () => Boolean(saved.value) && (name.value !== saved.value?.name || body.value !== saved.value?.body)
  );
  const dirty = computed(() => !saved.value?.is_saved || templateEdited.value);
  const busy = computed(() => loading.value || saving.value || sending.value);
  const locked = computed(() => busy.value || Boolean(pendingRequest.value));
  const hasPendingChanges = computed(
    () => templateEdited.value || saving.value || sending.value || querying.value || Boolean(pendingRequest.value)
  );
  const validationError = computed(() => templateProblem(name.value, body.value));
  const renderedBody = computed(() =>
    renderMessage(body.value, {
      接收人: selectedRecipient.value?.employee_name || '接收员工',
      消息内容: messageContent.value,
      发送时间: previewTime,
      系统地址: erpOrigin() || '系统地址未配置'
    })
  );
  const byteCount = computed(() => byteLength(renderedBody.value));
  const canSave = computed(
    () => Boolean(saved.value) && Boolean(etag.value) && !locked.value && !stale.value && !validationError.value
  );
  const recipientReady = computed(
    () => Boolean(selectedRecipient.value) && !recipientLoading.value && !recipientError.value
  );
  const contentReady = computed(
    () => Boolean(messageContent.value.trim()) && byteCount.value <= MAX_BYTES && Boolean(erpOrigin())
  );
  const canSend = computed(
    () =>
      auth.user?.is_superuser === true && canSave.value && !dirty.value && recipientReady.value && contentReady.value
  );

  function applyTemplate(result: WeComMessageTemplateResponse) {
    saved.value = { ...result.data };
    name.value = result.data.name;
    body.value = result.data.body;
    etag.value = result.etag;
    stale.value = false;
  }

  async function loadTemplate() {
    if (busy.value) return;
    loading.value = true;
    templateError.value = '';
    notice.value = '';
    try {
      const result = await api.getWeComMessageTemplate();
      if (!disposed) applyTemplate(result);
    } catch (error) {
      if (!disposed) templateError.value = `无法读取消息模板。${api.wecomError(error)}`;
    } finally {
      loading.value = false;
    }
  }

  async function saveTemplate() {
    if (!canSave.value) return;
    saving.value = true;
    templateError.value = '';
    notice.value = '';
    try {
      const payload = { name: name.value.trim(), body: body.value };
      const result = await api.saveWeComMessageTemplate(payload, etag.value);
      if (disposed) return;
      applyTemplate(result);
      notice.value = '模板已保存。';
    } catch (error) {
      if (disposed) return;
      stale.value = isAxiosError(error) && error.response?.status === 412;
      templateError.value = stale.value ? '模板已被其他操作修改，请重新加载后核对。' : api.wecomError(error);
    } finally {
      saving.value = false;
    }
  }

  function applyAttempt(attempt: WeComMessageAttempt) {
    records.loadRecords(1);
    if (attempt.status === 'ACCEPTED') {
      pendingRequest.value = undefined;
      sendError.value = '';
      notice.value = '企业微信已受理，不等于送达或已读。';
    } else if (attempt.status === 'FAILED') {
      pendingRequest.value = undefined;
      sendError.value = attempt.message || '发送失败，请核对配置与接收员工。';
      notice.value = '';
    } else {
      sendError.value =
        attempt.status === 'PROCESSING'
          ? '请求仍在处理，请查询发送结果，不要重复发送。'
          : '结果未确认，可能已被企业微信受理。请查询发送结果，不要重复发送。';
    }
  }

  async function queryResult() {
    const key = pendingRequest.value?.data.idempotency_key;
    if (!key || querying.value) return;
    querying.value = true;
    try {
      const result = await api.getWeComMessageAttempts({ page: 1, page_size: 20, idempotency_key: key });
      if (disposed || pendingRequest.value?.data.idempotency_key !== key) return;
      const attempt = result.data.find(item => item.idempotency_key === key);
      if (attempt) applyAttempt(attempt);
      else sendError.value = '结果未确认，暂未查询到发送记录。请稍后再次查询，不要重复发送。';
    } catch (error) {
      if (!disposed) sendError.value = `结果未确认，查询暂时不可用。${api.wecomError(error)}`;
    } finally {
      querying.value = false;
    }
  }

  async function handleSendFailure(error: unknown) {
    const status = isAxiosError(error) ? error.response?.status : undefined;
    if (!status || !rejectedStatuses.includes(status)) {
      sendError.value = '结果未确认，正在核实发送记录，请勿重复发送。';
      await queryResult();
      return;
    }
    pendingRequest.value = undefined;
    stale.value = status === 412;
    sendError.value = stale.value ? '模板版本已变化，本次未发送。请重新加载模板后核对。' : api.wecomError(error);
  }

  async function sendTest() {
    if (!canSend.value) return;
    if (typeof crypto.randomUUID !== 'function') {
      sendError.value = '当前浏览器不支持安全请求编号，请使用 HTTPS 或 localhost 后重试。';
      return;
    }
    const data = {
      binding_id: recipientId.value,
      message_content: messageContent.value,
      idempotency_key: crypto.randomUUID()
    };
    pendingRequest.value = { data, etag: etag.value };
    sending.value = true;
    sendError.value = '';
    notice.value = '';
    try {
      const result = await api.sendWeComMessageTest(data, etag.value);
      if (!disposed) applyAttempt(result);
    } catch (error) {
      if (!disposed) await handleSendFailure(error);
    } finally {
      sending.value = false;
    }
  }

  async function canClose() {
    if (saving.value || sending.value || querying.value) {
      ElMessage.warning('消息模板正在保存、发送或查询结果，请稍候再关闭。');
      return false;
    }
    if (!hasPendingChanges.value) return true;
    const [title, message] = pendingRequest.value
      ? ['发送结果未确认', '发送结果尚未确认。离开后请先查看最近发送记录，避免重复发送。确定离开吗？']
      : ['未保存的修改', '消息模板有未保存的修改，确定放弃并离开吗？'];
    try {
      await ElMessageBox.confirm(message, title, {
        confirmButtonText: '仍然离开',
        cancelButtonText: '继续处理',
        type: 'warning'
      });
      return true;
    } catch (action) {
      if (action === 'cancel' || action === 'close') return false;
      throw action;
    }
  }

  onMounted(() => {
    loadTemplate();
    loadRecipients();
    records.loadRecords();
  });
  onBeforeUnmount(() => {
    disposed = true;
    saved.value = undefined;
    pendingRequest.value = undefined;
  });

  return {
    ...recipientState,
    records,
    saved,
    name,
    body,
    loading,
    saving,
    stale,
    busy,
    locked,
    dirty,
    templateError,
    notice,
    messageContent,
    sending,
    querying,
    sendError,
    pendingRequest,
    hasPendingChanges,
    validationError,
    renderedBody,
    byteCount,
    canSave,
    canSend,
    loadTemplate,
    saveTemplate,
    queryResult,
    sendTest,
    canClose
  };
}

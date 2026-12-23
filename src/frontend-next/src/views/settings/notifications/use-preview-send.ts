import { computed, ref } from 'vue';
import type { Ref } from 'vue';
import { isAxiosError } from 'axios';
import * as api from '@/api/notifications';
import type {
  NotificationPreviewAttempt,
  NotificationPreviewRecipients,
  NotificationRule
} from '@/types/notifications';
import { useAuthStore } from '@/stores/auth';
import type { RuleList } from './use-rule-list';
import type { RulePreview } from './use-rule-preview';

export interface PreviewSendContext {
  list: RuleList;
  previewer: RulePreview;
  selected: Ref<NotificationRule | undefined>;
  saving: Ref<boolean>;
  /** 登录失效：连同编辑窗口一起清空 */
  rejectAccess: (error: unknown) => boolean;
}

/** 把预览发给指定的一位员工。结果不明时只查询原来那次，不重发 */
export function usePreviewSend(context: PreviewSendContext) {
  const auth = useAuthStore();
  const { preview, previewDraft, previewExpired } = context.previewer;
  const recipients = ref<NotificationPreviewRecipients>();
  const recipientSearch = ref('');
  const recipientLoading = ref(false);
  const bindingId = ref('');
  const sending = ref(false);
  const checking = ref(false);
  const sendStarted = ref(false);
  const sentPreviewId = ref('');
  const sendForbidden = ref(false);
  const sendError = ref('');
  const attempt = ref<NotificationPreviewAttempt>();
  let recipientRequest = 0;
  let sendRequest = 0;
  let attemptQuery = 0;

  const sendPermitted = computed(
    () => auth.user?.is_superuser === true && auth.managementCan('access_control.manage_wecom')
  );
  const canSend = computed(() => context.list.canManage.value && sendPermitted.value && !sendForbidden.value);
  const awaitingOutcome = computed(
    () => sendStarted.value && (!attempt.value || ['PROCESSING', 'UNCERTAIN'].includes(attempt.value.status))
  );
  const previewReady = computed(
    () =>
      Boolean(preview.value?.preview_token && previewDraft.value) &&
      !preview.value?.send_blocked_reason &&
      !previewExpired.value
  );
  const sendReady = computed(
    () =>
      canSend.value &&
      previewReady.value &&
      Boolean(recipients.value?.available && bindingId.value) &&
      !context.saving.value &&
      !sending.value &&
      !sendStarted.value
  );

  function clearSendState() {
    sendRequest += 1;
    attemptQuery += 1;
    sending.value = false;
    checking.value = false;
    sendStarted.value = false;
    sendError.value = '';
    attempt.value = undefined;
    sentPreviewId.value = '';
  }

  function clearRecipients() {
    recipientRequest += 1;
    recipients.value = undefined;
    recipientLoading.value = false;
    bindingId.value = '';
  }

  function resetSender() {
    clearSendState();
    clearRecipients();
    recipientSearch.value = '';
    sendForbidden.value = false;
  }

  function handleSendError(error: unknown, fallback: string) {
    const status = isAxiosError(error) ? error.response?.status : undefined;
    if (status === 401) {
      context.rejectAccess(error);
      return;
    }
    if (status === 403) {
      clearSendState();
      clearRecipients();
      sendForbidden.value = true;
      context.list.loadRules();
    }
    sendError.value = api.notificationPreviewError(error, fallback);
  }

  async function loadRecipients(search = '', more = false) {
    if (!canSend.value || sending.value) return;
    recipientRequest += 1;
    const request = recipientRequest;
    recipientSearch.value = search;
    recipientLoading.value = true;
    sendError.value = '';
    try {
      const page = more ? (recipients.value?.page || 1) + 1 : 1;
      const result = await api.getNotificationPreviewRecipients(search, page);
      if (request !== recipientRequest || !canSend.value) return;
      const loaded = more ? recipients.value?.data || [] : [];
      recipients.value = { ...result, data: [...loaded, ...result.data] };
    } catch (error) {
      if (request !== recipientRequest) return;
      recipients.value = undefined;
      handleSendError(error, '接收人员读取失败，请重试。');
    } finally {
      if (request === recipientRequest) recipientLoading.value = false;
    }
  }

  async function sendPreview() {
    const rule = context.selected.value;
    const token = preview.value?.preview_token;
    if (!sendReady.value || !rule || !token || !previewDraft.value || !recipients.value) return;
    sendRequest += 1;
    const request = sendRequest;
    sending.value = true;
    sendStarted.value = true;
    sendError.value = '';
    sentPreviewId.value = preview.value?.preview_id || '';
    try {
      const result = await api.sendNotificationPreview(rule.event_code, {
        preview_token: token,
        binding_id: bindingId.value,
        config_etag: recipients.value.config_etag,
        draft: previewDraft.value
      });
      if (request !== sendRequest || !canSend.value) return;
      attempt.value = result;
      sentPreviewId.value = result.preview_id;
    } catch (error) {
      if (request !== sendRequest) return;
      // 服务端明确拒绝说明没发出去；超时或 5xx 可能已经发出，要保留“已发起”状态
      const rejected = isAxiosError(error) && error.response && error.response.status < 500;
      if (rejected) sendStarted.value = false;
      handleSendError(error, '发送结果未确认，请查询本次结果，勿重复发送。');
    } finally {
      if (request === sendRequest) sending.value = false;
    }
  }

  async function checkAttempt() {
    const id = attempt.value?.preview_id || sentPreviewId.value;
    if (!id || !canSend.value || checking.value) return;
    attemptQuery += 1;
    const query = attemptQuery;
    checking.value = true;
    sendError.value = '';
    try {
      const result = await api.getNotificationPreviewAttempt(id);
      if (query === attemptQuery && canSend.value) attempt.value = result;
    } catch (error) {
      if (query === attemptQuery) handleSendError(error, '暂未确认本次结果，请稍后再查询，勿重复发送。');
    } finally {
      if (query === attemptQuery) checking.value = false;
    }
  }

  return {
    recipients,
    recipientSearch,
    recipientLoading,
    bindingId,
    sending,
    checking,
    sendStarted,
    sendError,
    attempt,
    sendPermitted,
    canSend,
    awaitingOutcome,
    sendReady,
    clearSendState,
    resetSender,
    loadRecipients,
    sendPreview,
    checkAttempt
  };
}

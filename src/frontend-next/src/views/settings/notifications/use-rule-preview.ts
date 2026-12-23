import { ref } from 'vue';
import * as api from '@/api/notifications';
import type { NotificationPreview, NotificationPreviewDraft } from '@/types/notifications';

/** 服务端生成的预览和它对应的草稿；发送时必须用生成预览的那一份 */
export function useRulePreview() {
  const preview = ref<NotificationPreview>();
  const previewDraft = ref<NotificationPreviewDraft>();
  const previewExpired = ref(false);
  const previewing = ref(false);
  let request = 0;
  let expiryTimer: ReturnType<typeof setTimeout> | undefined;

  function clearPreview() {
    request += 1;
    previewing.value = false;
    preview.value = undefined;
    previewDraft.value = undefined;
    previewExpired.value = false;
    clearTimeout(expiryTimer);
  }

  /** 返回失败原因；已经过时的请求返回 undefined */
  async function generate(eventCode: string, draft: NotificationPreviewDraft, etag: string) {
    clearPreview();
    const current = request;
    previewing.value = true;
    try {
      const result = await api.previewNotificationRule(eventCode, draft, etag);
      if (current !== request) return undefined;
      preview.value = result;
      previewDraft.value = draft;
      if (result.expires_at) {
        const remaining = Math.max(0, Date.parse(result.expires_at) - Date.now());
        expiryTimer = setTimeout(() => {
          previewExpired.value = true;
        }, remaining);
      }
      return undefined;
    } catch (error) {
      return current === request ? { error } : undefined;
    } finally {
      if (current === request) previewing.value = false;
    }
  }

  return { preview, previewDraft, previewExpired, previewing, clearPreview, generate };
}

export type RulePreview = ReturnType<typeof useRulePreview>;

import { onBeforeUnmount, ref, watchEffect } from 'vue';
import type { Ref } from 'vue';
import type { PurchaseGroup } from '@/types/purchaseGroup';
import { usePurchaseBatchDraft } from '../purchaseBatchDraft';

/** 本机没填完的采购批次；到期后按钮自动变回「新增采购批次」。包材批次的草稿在后端，不看本机 */
export function useUnfinishedDraft(group: Ref<PurchaseGroup | null>, packaging: Ref<boolean>) {
  const localDrafts = usePurchaseBatchDraft(() => group.value!.id);
  const unfinishedSession = ref<string>();
  let expiryTimer: number | undefined;

  function refreshUnfinishedSession() {
    window.clearTimeout(expiryTimer);
    const draft = !packaging.value && group.value ? localDrafts.read()[0] : undefined;
    unfinishedSession.value = draft?.sessionId;
    if (draft) {
      expiryTimer = window.setTimeout(refreshUnfinishedSession, Math.max(0, draft.expiresAt - Date.now()));
    }
    return draft?.sessionId;
  }

  watchEffect(() => {
    refreshUnfinishedSession();
  });
  onBeforeUnmount(() => window.clearTimeout(expiryTimer));

  return { unfinishedSession, refreshUnfinishedSession };
}

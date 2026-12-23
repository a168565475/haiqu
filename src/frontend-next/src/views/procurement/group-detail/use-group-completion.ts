import { computed, ref } from 'vue';
import type { Ref } from 'vue';
import { isAxiosError } from 'axios';
import { completePurchaseGroup } from '@/api/purchaseGroups';
import { apiErrorMessage } from '@/utils/api-error';
import { applyGroup } from './group-context';
import type { GroupContext } from './group-context';

const REMARK_LIMIT = 2000;

/** 手动完成采购：打开前重读条件和版本，冲突时保留备注，由用户核对后再次确认 */
export function useGroupCompletion(context: GroupContext, canComplete: Ref<boolean>, deleting: Ref<boolean>) {
  const { group, groupEtag, packaging, fetchGroup, startRequest, currentRequest } = context;

  const completionVisible = ref(false);
  const completionLoading = ref(false);
  const completionSubmitting = ref(false);
  const completionRemark = ref('');
  const completionError = ref('');
  const completionSuccess = ref('');
  const completionBlockedReason = computed(() => {
    const completion = group.value?.completion;
    if (completion?.can_complete === true) return '';
    return completion?.blocked_reason || '采购完成条件待核对，请刷新后重试。';
  });
  const completionRemarkTooLong = computed(() => Array.from(completionRemark.value.trim()).length > REMARK_LIMIT);

  const completing = () => completionVisible.value || completionLoading.value || completionSubmitting.value;

  function clearCompletionMessages() {
    completionError.value = '';
    completionSuccess.value = '';
  }

  function resetCompletion() {
    completionVisible.value = false;
    completionLoading.value = false;
    completionSubmitting.value = false;
    completionRemark.value = '';
  }

  async function openCompletion() {
    if (!group.value || !canComplete.value || completionBlockedReason.value) return;
    if (completionLoading.value || completionSubmitting.value || deleting.value) return;
    const { id } = group.value;
    const request = startRequest();
    completionLoading.value = true;
    clearCompletionMessages();
    try {
      const latest = await fetchGroup(id);
      if (request !== currentRequest()) return;
      applyGroup(context, latest);
      completionError.value = completionBlockedReason.value || (latest.etag ? '' : '未取得最新版本，请刷新后重试。');
      completionVisible.value = !completionError.value;
    } catch (error) {
      if (request === currentRequest()) {
        completionError.value = apiErrorMessage(error, { fallback: '采购完成条件读取失败，请重试。' });
      }
    } finally {
      if (request === currentRequest()) completionLoading.value = false;
    }
  }

  function closeCompletion() {
    if (!completionSubmitting.value) completionVisible.value = false;
  }

  async function recoverFromConflict(id: string, request: number) {
    try {
      const latest = await fetchGroup(id);
      if (request !== currentRequest()) return;
      applyGroup(context, latest);
      completionError.value = completionBlockedReason.value || '采购需求已更新，请核对最新信息后再次确认；备注已保留。';
    } catch {
      if (request === currentRequest()) {
        completionError.value = '采购需求已更新，但最新信息读取失败。请关闭弹窗并刷新后重试，备注已保留。';
      }
    }
  }

  async function submitCompletion() {
    if (!completionVisible.value || !group.value || !canComplete.value || completionBlockedReason.value) return;
    if (!groupEtag.value || completionRemarkTooLong.value || completionSubmitting.value || deleting.value) return;
    const { id } = group.value;
    const remark = completionRemark.value.trim();
    const request = currentRequest();
    completionSubmitting.value = true;
    completionError.value = '';
    try {
      const result = await (packaging.value
        ? completePurchaseGroup(id, remark, groupEtag.value, true)
        : completePurchaseGroup(id, remark, groupEtag.value));
      if (request !== currentRequest()) return;
      applyGroup(context, result);
      completionVisible.value = false;
      completionRemark.value = '';
      completionSuccess.value = '采购需求已完成，材料进度保留实际入库情况，仍可新增采购批次。';
    } catch (error) {
      if (request !== currentRequest()) return;
      // 版本作废后不能再用旧版本重试
      groupEtag.value = '';
      if (isAxiosError(error) && [409, 412].includes(error.response?.status ?? 0)) {
        await recoverFromConflict(id, request);
      } else {
        const message = apiErrorMessage(error, { fallback: '完成采购未成功。' });
        completionError.value = `${message} 请关闭弹窗并刷新后核对，备注已保留。`;
      }
    } finally {
      if (request === currentRequest()) completionSubmitting.value = false;
    }
  }

  return {
    completionVisible,
    completionLoading,
    completionSubmitting,
    completionRemark,
    completionError,
    completionSuccess,
    completionBlockedReason,
    completionRemarkTooLong,
    completing,
    clearCompletionMessages,
    resetCompletion,
    openCompletion,
    closeCompletion,
    submitCompletion
  };
}

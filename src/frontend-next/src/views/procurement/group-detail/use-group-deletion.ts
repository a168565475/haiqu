import { computed, ref } from 'vue';
import type { Ref } from 'vue';
import { ElMessage } from 'element-plus';
import { isAxiosError } from 'axios';
import { deletePurchaseGroup } from '@/api/purchaseGroups';
import { apiErrorMessage } from '@/utils/api-error';
import { confirmPurchaseGroupDeletion, purchaseGroupDeletionBlock } from '../purchaseGroupDeletion';
import { applyGroup } from './group-context';
import type { GroupContext } from './group-context';

interface DeletionOptions {
  canDelete: Ref<boolean>;
  deleting: Ref<boolean>;
  /** 正在完成采购时不能删除 */
  completing: () => boolean;
  onStart: () => void;
}

/** 删除条件不满足时抛出的是带原因的普通错误，原样显示 */
function deletionMessage(error: unknown): string {
  if (error instanceof Error && !isAxiosError(error)) return error.message;
  return apiErrorMessage(error, { fallback: '采购需求删除失败，请稍后重试。' });
}

/** 删除采购需求及未确认草稿：确认前重读，冲突时重读条件但不自动重试 */
export function useGroupDeletion(context: GroupContext, { canDelete, deleting, completing, onStart }: DeletionOptions) {
  const { group, groupEtag, packaging, fetchGroup, startRequest, currentRequest, returnToList } = context;

  const deletionError = ref('');
  const deletionBlockedReason = computed(() => purchaseGroupDeletionBlock(group.value));

  function resetDeletion() {
    deleting.value = false;
    deletionError.value = '';
  }

  async function recoverFromConflict(id: string, request: number, message: string) {
    try {
      const latest = await fetchGroup(id);
      if (request !== currentRequest()) return;
      applyGroup(context, latest);
      deletionError.value =
        deletionBlockedReason.value || `${message} 已读取最新信息，请重新点击“删除采购需求”核对并确认。`;
    } catch {
      if (request === currentRequest()) {
        deletionError.value = '采购需求已变化，但最新信息读取失败。请刷新后重新确认删除。';
      }
    }
  }

  async function removeGroup() {
    if (!group.value || !canDelete.value || deletionBlockedReason.value || deleting.value || completing()) return;
    const { id } = group.value;
    const request = startRequest();
    deleting.value = true;
    deletionError.value = '';
    onStart();
    try {
      const latest = await fetchGroup(id);
      if (request !== currentRequest()) return;
      applyGroup(context, latest);
      await confirmPurchaseGroupDeletion(latest);
      if (request !== currentRequest() || !canDelete.value) return;
      await (packaging.value ? deletePurchaseGroup(id, latest.etag, true) : deletePurchaseGroup(id, latest.etag));
      if (request !== currentRequest()) return;
      group.value = null;
      groupEtag.value = '';
      ElMessage.success('采购需求及未确认草稿批次已删除，可按最新 BOM 重新创建。');
      returnToList();
    } catch (error) {
      if (request !== currentRequest() || error === 'cancel' || error === 'close') return;
      const message = deletionMessage(error);
      groupEtag.value = '';
      if (isAxiosError(error) && [409, 412].includes(error.response?.status ?? 0)) {
        await recoverFromConflict(id, request, message);
      } else {
        deletionError.value = message;
      }
    } finally {
      if (request === currentRequest()) deleting.value = false;
    }
  }

  return { deletionError, deletionBlockedReason, resetDeletion, removeGroup };
}

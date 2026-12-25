import { onBeforeUnmount, ref } from 'vue';
import type { Ref } from 'vue';
import { ElMessage } from 'element-plus';
import { deletePurchaseGroup, fetchVersionedPurchaseGroup } from '@/api/purchaseGroups';
import type { PurchaseGroup } from '@/types/purchaseGroup';
import { errorResponse } from '../list-error';
import { confirmPurchaseGroupDeletion, purchaseGroupDeletionBlock } from '../purchaseGroupDeletion';

interface GroupRemovalOptions {
  list: { rows: Ref<PurchaseGroup[]>; state: { page: number }; load: () => Promise<void> };
  /** 列表每查询一次加一 */
  loadVersion: () => number;
  canDelete: () => boolean;
}

function removalErrorMessage(error: unknown): string {
  const message = errorResponse(error)?.data?.error?.message;
  return message || (error instanceof Error ? error.message : '包材采购删除失败，请刷新后重试。');
}

/** 删除包材采购：先取最新版本，确认后带版本号提交；期间列表重新查询过或页面已关闭就放弃 */
export function useGroupRemoval({ list, loadVersion, canDelete }: GroupRemovalOptions) {
  const { rows, state, load } = list;
  const deletingId = ref('');
  const deleteError = ref('');
  let disposed = false;

  async function removeGroup(row: PurchaseGroup): Promise<void> {
    if (!canDelete() || deletingId.value || purchaseGroupDeletionBlock(row)) return;
    const version = loadVersion();
    const outdated = () => disposed || version !== loadVersion();
    deletingId.value = row.id;
    deleteError.value = '';
    try {
      const latest = await fetchVersionedPurchaseGroup(row.id, undefined, true);
      if (outdated()) return;
      rows.value = rows.value.map(item => (item.id === row.id ? latest.data : item));
      await confirmPurchaseGroupDeletion(latest);
      if (outdated() || !canDelete()) return;
      await deletePurchaseGroup(row.id, latest.etag, true);
      if (outdated()) return;
      ElMessage.success('包材采购和没确认的草稿已删除。');
      if (state.page > 1 && rows.value.length === 1) state.page -= 1;
      await load();
    } catch (error) {
      if (outdated() || error === 'cancel' || error === 'close') return;
      deleteError.value = removalErrorMessage(error);
      if ([404, 409, 412].includes(errorResponse(error)?.status ?? 0)) await load();
    } finally {
      deletingId.value = '';
    }
  }

  onBeforeUnmount(() => {
    disposed = true;
  });

  return { deletingId, deleteError, removeGroup };
}

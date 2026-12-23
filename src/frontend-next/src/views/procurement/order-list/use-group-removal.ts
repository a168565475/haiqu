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
  packaging: () => boolean;
  canDelete: () => boolean;
}

function removalErrorMessage(error: unknown): string {
  const message = errorResponse(error)?.data?.error?.message;
  return message || (error instanceof Error ? error.message : '采购需求删除失败，请刷新后重试。');
}

/** 删除采购需求：先取最新版本，确认后带版本号提交；期间列表重新查询过或页面已关闭就放弃 */
export function useGroupRemoval({ list, loadVersion, packaging, canDelete }: GroupRemovalOptions) {
  const { rows, state, load } = list;
  const deletingId = ref('');
  const deleteError = ref('');
  let disposed = false;

  const fetchLatest = (id: string) =>
    packaging() ? fetchVersionedPurchaseGroup(id, undefined, true) : fetchVersionedPurchaseGroup(id);
  const submitRemoval = (id: string, etag: string) =>
    packaging() ? deletePurchaseGroup(id, etag, true) : deletePurchaseGroup(id, etag);

  async function removeGroup(row: PurchaseGroup): Promise<void> {
    if (!canDelete() || deletingId.value || purchaseGroupDeletionBlock(row)) return;
    const version = loadVersion();
    const outdated = () => disposed || version !== loadVersion();
    deletingId.value = row.id;
    deleteError.value = '';
    try {
      const latest = await fetchLatest(row.id);
      if (outdated()) return;
      rows.value = rows.value.map(item => (item.id === row.id ? latest.data : item));
      await confirmPurchaseGroupDeletion(latest);
      if (outdated() || !canDelete()) return;
      await submitRemoval(row.id, latest.etag);
      if (outdated()) return;
      ElMessage.success('采购需求及未确认草稿批次已删除。');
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

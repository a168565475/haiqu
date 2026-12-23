import { onBeforeUnmount, ref } from 'vue';
import type { Ref } from 'vue';
import { ElMessage } from 'element-plus';
import { completePurchaseOrder, fetchVersionedPurchaseOrder } from '@/api/purchaseOrders';
import type { PurchaseOrderListItem, VersionedPurchaseOrder } from '@/types/purchaseOrder';
import { errorResponse } from '../list-error';
import { orderErrorMessage } from './order-error';

export const isPurchasing = ({ status }: { status: string }) => ['SUBMITTED', 'PURCHASING'].includes(status);

/** 完成采购：先读最新版本核对条件，再在弹窗里确认提交 */
export function useOrderCompletion(canComplete: Ref<boolean>, reloadAll: () => Promise<unknown>) {
  const completingId = ref('');
  const completionVisible = ref(false);
  const completionSubmitting = ref(false);
  const completionSnapshot = ref<VersionedPurchaseOrder | null>(null);
  let disposed = false;

  function hideCompletion() {
    completionVisible.value = false;
    completionSnapshot.value = null;
  }

  async function finishPurchase(row: PurchaseOrderListItem): Promise<void> {
    if (!canComplete.value || completingId.value || !isPurchasing(row)) return;
    completingId.value = row.id;
    try {
      const current = await fetchVersionedPurchaseOrder(row.id);
      if (disposed) return;
      if (!isPurchasing(current.data) || !current.data.completion?.can_complete) {
        ElMessage.warning(current.data.completion?.blocked_reason || '当前采购单不能完成，请刷新后重试。');
        return;
      }
      if (!current.etag) {
        ElMessage.error('未取得采购单版本，请刷新后重试。');
        return;
      }
      completionSnapshot.value = current;
      completionVisible.value = true;
    } catch (error) {
      if (!disposed) ElMessage.error(orderErrorMessage(error, '采购单读取失败，请刷新后重试。'));
    } finally {
      if (!completionVisible.value) completingId.value = '';
    }
  }

  function closeCompletion(): void {
    if (completionSubmitting.value) return;
    hideCompletion();
    completingId.value = '';
  }

  /** 弹窗打开期间权限可能变化，提交前再核对一次；返回 null 表示不能提交 */
  function completionPayload(remark: string) {
    const current = completionSnapshot.value;
    if (disposed || completionSubmitting.value || !completionVisible.value || !canComplete.value) return null;
    if (!current?.etag || !isPurchasing(current.data) || !current.data.completion?.can_complete) return null;
    const hasReturns = current.data.completion.has_returns;
    const value = hasReturns ? remark.trim() : '';
    if ((hasReturns && !value) || Array.from(value).length > 2000) return null;
    return { id: current.data.id, remark: value, etag: current.etag };
  }

  async function submitCompletion(remark: string): Promise<void> {
    const payload = completionPayload(remark);
    if (!payload) return;
    completionSubmitting.value = true;
    try {
      // 使用打开弹窗时核对的同一版本，避免备注提交覆盖其他人的更新
      await completePurchaseOrder(payload.id, payload.remark, payload.etag);
      if (disposed) return;
      hideCompletion();
      ElMessage.success('采购已完成。');
      await reloadAll();
    } catch (error) {
      if (disposed) return;
      const status = errorResponse(error)?.status ?? 0;
      ElMessage.error(
        status === 403 ? '当前账号没有完成该采购单的权限。' : orderErrorMessage(error, '完成采购失败，请重试。')
      );
      if ([403, 404, 409, 412].includes(status)) {
        hideCompletion();
        await reloadAll();
      }
    } finally {
      completionSubmitting.value = false;
      if (!completionVisible.value) completingId.value = '';
    }
  }

  onBeforeUnmount(() => {
    disposed = true;
    hideCompletion();
  });

  return {
    completingId,
    completionVisible,
    completionSubmitting,
    completionSnapshot,
    finishPurchase,
    closeCompletion,
    submitCompletion
  };
}

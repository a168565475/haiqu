import { onBeforeUnmount, ref } from 'vue';
import type { Ref } from 'vue';
import { ElMessage } from 'element-plus';
import { advancePurchaseReturn, fetchPurchaseReturn } from '@/api/purchaseReturns';
import { apiErrorMessage } from '@/utils/api-error';
import type { PurchaseReturn } from '@/types/purchaseReturn';
import { isPending } from './return-display';

interface AdvanceContext {
  loading: Ref<boolean>;
  canAdvance: (row: PurchaseReturn) => boolean;
  /** 操作成功后回到第一页重新读取 */
  loadFirstPage: () => Promise<void>;
  /** 状态已变化或操作失败时重新读取当前页 */
  loadRows: () => Promise<void>;
}

/** 确认退货、完成退货和查看明细，共用一个弹窗 */
export function useReturnAdvance({ loading, canAdvance, loadFirstPage, loadRows }: AdvanceContext) {
  const busyId = ref('');
  const confirmationVisible = ref(false);
  const confirmationSubmitting = ref(false);
  const confirmationRecord = ref<PurchaseReturn | null>(null);
  const confirmationAction = ref<'confirm' | 'complete' | 'view'>('confirm');
  let resolveConfirmation: ((confirmed: boolean) => void) | null = null;
  let disposed = false;

  function answerConfirmation(confirmed: boolean) {
    if (!resolveConfirmation || confirmationSubmitting.value) return;
    const resolve = resolveConfirmation;
    resolveConfirmation = null;
    if (confirmed) confirmationSubmitting.value = true;
    else confirmationVisible.value = false;
    resolve(confirmed);
  }

  function closeDialog() {
    if (confirmationAction.value === 'view') {
      confirmationVisible.value = false;
      confirmationRecord.value = null;
      return;
    }
    answerConfirmation(false);
  }

  function viewDetails(row: PurchaseReturn) {
    if (loading.value || busyId.value) return;
    confirmationAction.value = 'view';
    confirmationRecord.value = row;
    confirmationVisible.value = true;
  }

  function askConfirmation(record: PurchaseReturn, action: 'confirm' | 'complete') {
    confirmationAction.value = action;
    confirmationRecord.value = record;
    confirmationVisible.value = true;
    return new Promise<boolean>(resolve => {
      resolveConfirmation = resolve;
    });
  }

  async function advance(row: PurchaseReturn) {
    if (!canAdvance(row) || loading.value || busyId.value || !isPending(row)) return;
    busyId.value = row.id;
    const action = row.status === 'QUALITY_GENERATED' ? 'confirm' : 'complete';
    try {
      // 先读取并冻结版本；确认后使用同一版本提交，避免覆盖其他人的操作
      const snapshot = await fetchPurchaseReturn(row.id);
      if (disposed) return;
      if (snapshot.data.status !== row.status) {
        ElMessage.info('退货状态已更新，请查看最新记录。');
        await loadRows();
        return;
      }
      if (!snapshot.etag) {
        ElMessage.error('未取得退货单版本，请刷新后重试。');
        return;
      }
      const confirmed = await askConfirmation(snapshot.data, action);
      if (!confirmed || disposed) return;
      await advancePurchaseReturn(snapshot.data.id, action, snapshot.etag);
      if (disposed) return;
      ElMessage.success(action === 'confirm' ? '已确认退货，待退货完成。' : '退货已完成。');
      await loadFirstPage();
    } catch (error) {
      if (disposed) return;
      const label = action === 'confirm' ? '确认退货' : '完成退货';
      ElMessage.error(apiErrorMessage(error, { fallback: `${label}失败，请刷新后重试。` }));
      await loadRows();
    } finally {
      resolveConfirmation = null;
      if (!disposed) {
        busyId.value = '';
        confirmationVisible.value = false;
        confirmationSubmitting.value = false;
      }
    }
  }

  onBeforeUnmount(() => {
    disposed = true;
    resolveConfirmation?.(false);
    resolveConfirmation = null;
  });

  return {
    busyId,
    confirmationVisible,
    confirmationSubmitting,
    confirmationRecord,
    confirmationAction,
    answerConfirmation,
    closeDialog,
    viewDetails,
    advance
  };
}

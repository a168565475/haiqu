import { computed, onBeforeUnmount, onMounted, ref } from 'vue';
import { useRouter } from 'vue-router';
import { isCancel } from 'axios';
import { fetchTubeOrder } from '@/api/tubeOutsourcing';
import { isTubeSprayOrder } from '@/utils/outsourcingPrint';
import { canOpenPage } from '@/router/pageAccess';
import { useAuthStore } from '@/stores/auth';
import type { TubePendingAction } from '@/types/tubeOutsourcing';
import { errorText } from './order-text';
import { useCancelOrder } from './use-cancel-order';
import { useLoadDetail } from './use-load-detail';
import { useOrderLabels } from './use-order-labels';
import { useOrderState } from './use-order-state';

/** 只有总单取消会登记待核对请求；已退役的独立外发单发出请求按损坏处理并原样保留 */
function parsePendingAction(raw: string, orderId: string): TubePendingAction {
  const value = JSON.parse(raw) as TubePendingAction | null;
  const owner = value?.order_id === orderId && value.kind === 'CANCEL';
  const versioned = typeof value?.etag === 'string' && value.etag;
  const requestId = value?.payload?.client_request_id;
  const identified = typeof requestId === 'string' && requestId && typeof value?.payload.remark === 'string';
  if (!value || !owner || !versioned || !identified) throw new Error('记录不完整');
  return value;
}

/** 委外单详情：总单可取消，收发在总单组件里分次办理；总单下已发出的批次单只读 */
export function useOrderDetail(printTracking: boolean) {
  const auth = useAuthStore();
  const router = useRouter();
  const orderState = useOrderState();
  const { orderId, warehouse, warehouseArgs, detail, loading, saving, readError, storageError, pending } = orderState;
  const { session, owned, identityBlocked } = orderState;
  const labels = useOrderLabels(detail, { printTracking, warehouse });
  const printPreview = ref(false);

  const showDetails = computed(
    () => !identityBlocked.value && Boolean(detail.value) && !loading.value && !readError.value
  );
  const listName = warehouse ? 'warehouse-outsourcing' : 'workshop-outsourcing';
  const canOpenList = computed(() => canOpenPage(listName, auth));
  const canPrintSpray = computed(
    () => !warehouse && showDetails.value && !printTracking && detail.value !== null && isTubeSprayOrder(detail.value)
  );
  const locked = computed(
    () =>
      identityBlocked.value ||
      loading.value ||
      saving.value ||
      Boolean(pending.value) ||
      storageError.value ||
      !showDetails.value
  );
  const canCancel = computed(() => {
    const order = detail.value;
    if (warehouse || locked.value || order?.is_plan !== true || order.permissions.can_cancel !== true) return false;
    if (order.sewing_group_id) return true;
    const hasLines = order.lines.length > 0 && Number(order.total_quantity) > 0;
    return order.status === 'PENDING_DISPATCH' && (hasLines || Boolean(order.internal_sewing_parts?.length));
  });

  const { loadDetail } = useLoadDetail(orderState, printTracking);
  const { openCancel, submitCancel, recoverPending } = useCancelOrder(orderState, { canCancel, loadDetail });

  function back() {
    if (owned.isCurrent()) router.push({ name: canOpenList.value ? listName : 'workshop-scheduling' });
  }

  function restorePending(): boolean {
    try {
      const raw = owned.read();
      session.pendingRaw = raw;
      if (raw !== null) pending.value = parsePendingAction(raw, orderId);
      return true;
    } catch (cause) {
      if (isCancel(cause) || !owned.isCurrent()) return false;
      storageError.value = true;
      readError.value = '本地待核对记录无法读取，已暂停办理。请先核对之前的操作结果。';
      return false;
    }
  }

  /** 详情照常可读，动作结果仍只按已保存的原请求编号核对 */
  async function resumePending() {
    try {
      owned.assertCurrent();
      const order = await fetchTubeOrder(orderId, ...warehouseArgs);
      owned.assertCurrent();
      detail.value = order;
    } catch (cause) {
      if (isCancel(cause) || !owned.isCurrent()) return;
      readError.value = errorText(cause, '外发单读取失败。');
    }
    if (owned.isCurrent()) await recoverPending();
  }

  onMounted(async () => {
    if (!orderId) {
      readError.value = '外发单编号缺失，请返回列表重新打开。';
      return;
    }
    if (printTracking) {
      await loadDetail();
      return;
    }
    if (!orderState.storageAvailable() || !restorePending()) return;
    if (pending.value) await resumePending();
    else await loadDetail();
  });

  onBeforeUnmount(() => {
    session.disposed = true;
    session.readSequence += 1;
  });

  return {
    ...orderState,
    ...labels,
    printTracking,
    printPreview,
    showDetails,
    canOpenList,
    canPrintSpray,
    locked,
    canCancel,
    loadDetail,
    openCancel,
    submitCancel,
    recoverPending,
    back
  };
}

export type OrderDetailPage = ReturnType<typeof useOrderDetail>;

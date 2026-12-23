import { fetchPrintOrder } from '@/api/cutPiecePrinting';
import { fetchTubeOrder } from '@/api/tubeOutsourcing';
import { fetchTubeReceiptPreview } from '@/api/tubeReceipts';
import type { TubeOrderDetail } from '@/types/tubeOutsourcing';
import type { TubeReceiptPreview } from '@/types/tubeReceipts';
import { errorText, responseStatus } from './order-text';
import type { OrderState } from './use-order-state';

const incomplete = '外发单详情不完整，请重新加载。';

function assertReadable(order: TubeOrderDetail | undefined, orderId: string) {
  if (!order || order.id !== orderId || !order.etag || !Array.isArray(order.lines)) throw new Error(incomplete);
}

/** 读取单据：跟单丝印只走跟单接口；其余先读回货预览，没有权限或不是总单时读普通详情 */
export function useLoadDetail(state: OrderState, printTracking: boolean) {
  const { orderId, warehouseArgs, detail, loading, saving, readError, readStatus, storageError, pending } = state;
  const { session, owned, ignored } = state;

  async function readPreview(isLatest: () => boolean): Promise<TubeReceiptPreview | null> {
    try {
      owned.assertCurrent();
      const preview = await fetchTubeReceiptPreview(orderId, ...warehouseArgs);
      owned.assertCurrent();
      return preview;
    } catch (cause) {
      // 无回货权限(403)或批次单(404)沿普通详情的权限检查读取
      if (ignored(cause) || !isLatest() || ![403, 404].includes(responseStatus(cause) ?? 0)) throw cause;
      return null;
    }
  }

  async function readOrder(isLatest: () => boolean): Promise<TubeOrderDetail | null> {
    if (printTracking) return fetchPrintOrder(orderId);
    const preview = await readPreview(isLatest);
    if (!isLatest()) return null;
    if (preview) assertReadable(preview.order, orderId);
    if (preview?.order.is_plan) return preview.order;
    owned.assertCurrent();
    const order = await fetchTubeOrder(orderId, ...warehouseArgs);
    owned.assertCurrent();
    return order;
  }

  async function loadDetail() {
    if (!owned.isCurrent() || saving.value || pending.value || storageError.value) return;
    session.readSequence += 1;
    const sequence = session.readSequence;
    const isLatest = () => state.alive() && sequence === session.readSequence;
    loading.value = true;
    readError.value = '';
    readStatus.value = undefined;
    detail.value = null;
    try {
      const order = await readOrder(isLatest);
      if (!order || !isLatest()) return;
      assertReadable(order, orderId);
      detail.value = order;
    } catch (cause) {
      if (ignored(cause) || !isLatest()) return;
      readStatus.value = responseStatus(cause);
      readError.value = errorText(cause, '外发单读取失败，请重新加载。');
    } finally {
      if (isLatest()) loading.value = false;
    }
  }

  return { loadDetail };
}

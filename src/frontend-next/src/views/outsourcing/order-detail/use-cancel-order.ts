import type { ComputedRef } from 'vue';
import { ElMessage } from 'element-plus';
import { isCancel } from 'axios';
import { cancelTubeOrder, fetchTubeOrder, findTubeAction } from '@/api/tubeOutsourcing';
import { createClientUuid } from '@/utils/clientUuid';
import type { TubeOrderDetail, TubePendingAction } from '@/types/tubeOutsourcing';
import { errorText, responseStatus } from './order-text';
import type { OrderState } from './use-order-state';

interface CancelOptions {
  canCancel: ComputedRef<boolean>;
  loadDetail: () => Promise<void>;
}

const finishedStatuses = ['PROCESSING', 'COMPLETED', 'CANCELLED'];

/** 取消委外总单，以及结果不明时按原请求编号核对 */
export function useCancelOrder(state: OrderState, { canCancel, loadDetail }: CancelOptions) {
  const {
    orderId,
    warehouse,
    warehouseArgs,
    detail,
    saving,
    storageError,
    pending,
    dialog,
    cancellationRemark,
    session,
    owned
  } = state;
  const { alive, ignored, warn, storageAvailable, clearPending, showOrder } = state;

  function openCancel() {
    if (!canCancel.value) return;
    cancellationRemark.value = '';
    dialog.value = 'cancel';
  }

  function applyResult(result: TubeOrderDetail) {
    owned.assertCurrent();
    const action = pending.value;
    const matched =
      action &&
      result.id === action.order_id &&
      result.action?.client_request_id === action.payload.client_request_id &&
      result.action.kind === action.kind;
    if (!matched || result.status !== 'CANCELLED' || !result.etag || !Array.isArray(result.lines)) {
      throw new Error('操作结果不完整，请继续核对原请求。');
    }
    if (!clearPending()) return;
    showOrder(result);
    ElMessage.success({ message: '委外总单已取消，原单保留，库存未发生变化。', duration: 5000 });
  }

  /** 按原请求编号查结果，查到就采用 */
  async function confirmAction(action: TubePendingAction) {
    owned.assertCurrent();
    const result = await findTubeAction(action.order_id, action.payload.client_request_id, ...warehouseArgs);
    owned.assertCurrent();
    if (!session.disposed) applyResult(result);
  }

  /** 后端明确拒绝：清掉本次记录，重新读取真实单据后再说明原因 */
  async function settleRejected(message: string) {
    if (clearPending()) {
      dialog.value = '';
      saving.value = false;
      await loadDetail();
      if (!owned.isCurrent()) return;
    }
    warn(message);
  }

  /** 单据已有结论：第一次查不到和读取单据之间，原请求可能刚提交，要再查一次才能归因 */
  async function settleFinished(action: TubePendingAction, current: TubeOrderDetail) {
    try {
      await confirmAction(action);
    } catch (cause) {
      if (isCancel(cause) || !owned.isCurrent()) return;
      if (responseStatus(cause) !== 404) throw cause;
      if (!alive()) return;
      showOrder(current);
      if (!clearPending()) return;
      warn('原请求未登记，单据已由其他操作处理。已按当前真实状态展示，未重复办理。');
    }
  }

  async function settleReplayFailure(action: TubePendingAction, cause: unknown, replaySubmitted: boolean) {
    const status = responseStatus(cause);
    const message = errorText(cause, '原请求结果仍未确认，请继续核对，不要重新取消。');
    if (replaySubmitted && (status === 403 || status === 404)) {
      // 权限或入口拒绝重放，不证明先前在途请求未提交；再次查原编号，失败仍保留记录
      try {
        await confirmAction(action);
      } catch (confirmationCause) {
        if (ignored(confirmationCause)) return;
        warn(`${message} 原请求结果仍需核对，已保留请求记录，未生成新操作。`);
      }
      return;
    }
    if (replaySubmitted && [400, 409, 412, 428].includes(status ?? 0)) await settleRejected(message);
    else warn(message);
  }

  /** 原请求未登记时只能重放原编号、原内容、原版本；先读取真实状态及权限 */
  async function resolveMissing(action: TubePendingAction, allowRetry: boolean) {
    let replaySubmitted = false;
    try {
      owned.assertCurrent();
      const current = await fetchTubeOrder(action.order_id, ...warehouseArgs);
      owned.assertCurrent();
      if (current.id !== action.order_id || !current.etag || !Array.isArray(current.lines)) {
        throw new Error('原单详情不完整，请继续核对原请求。');
      }
      if (finishedStatuses.includes(current.status)) {
        await settleFinished(action, current);
        return;
      }
      if (!allowRetry) {
        warn('原请求尚未登记。请点击“核对本次提交”，使用原请求编号继续核对。');
        return;
      }
      const unchanged = current.status === 'PENDING_DISPATCH' && current.etag === action.etag;
      if (warehouse || !unchanged || !current.permissions.can_cancel) {
        if (alive()) warn('原请求尚未登记，但原单状态、版本或操作权限已变化，不能自动重试。请继续核对原请求。');
        return;
      }
      if (!storageAvailable()) return;
      owned.assertCurrent();
      replaySubmitted = true;
      const result = await cancelTubeOrder(action.order_id, action.payload, action.etag);
      if (alive()) applyResult(result);
    } catch (cause) {
      if (!ignored(cause)) await settleReplayFailure(action, cause, replaySubmitted);
    }
  }

  async function recoverPending(allowRetry = false) {
    const action = pending.value;
    if (!action || !owned.isCurrent() || saving.value || storageError.value) return;
    saving.value = true;
    try {
      await confirmAction(action);
    } catch (cause) {
      if (ignored(cause)) return;
      if (responseStatus(cause) === 404) await resolveMissing(action, allowRetry);
      else warn(errorText(cause, '提交结果尚未确认，请继续核对原请求，不要重复取消。'));
    } finally {
      if (alive()) saving.value = false;
    }
  }

  /** 写入之前固定请求编号和版本；刷新、超时后仅查询这个编号，不重复写 */
  function recordAction(etag: string): TubePendingAction | null {
    try {
      if (owned.read() !== null) {
        warn('另一个页面有待核对的操作，请刷新本页核对后再办理。');
        return null;
      }
      const payload = { client_request_id: createClientUuid(), remark: cancellationRemark.value.trim() };
      const action: TubePendingAction = { order_id: orderId, kind: 'CANCEL', etag, payload };
      const raw = JSON.stringify(action);
      owned.write(raw);
      session.pendingRaw = raw;
      return action;
    } catch (cause) {
      if (isCancel(cause) || !owned.isCurrent()) return null;
      storageError.value = true;
      warn('浏览器无法保存请求编号，本次尚未提交。请允许本站本地存储后重试。');
      return null;
    }
  }

  /** 连接中断、服务器错误或登录失效不能等同于未写入，先查原请求 */
  async function settleUnknown(action: TubePendingAction) {
    try {
      await confirmAction(action);
    } catch (cause) {
      if (ignored(cause)) return;
      dialog.value = '';
      warn('提交结果尚未确认，请点击“核对本次提交”，继续核对原请求，避免重复办理。');
    }
  }

  async function submitCancel() {
    if (!owned.isCurrent() || !storageAvailable() || !canCancel.value || !detail.value) return;
    const action = recordAction(detail.value.etag);
    if (!action) return;
    pending.value = action;
    saving.value = true;
    try {
      owned.assertCurrent();
      const result = await cancelTubeOrder(orderId, action.payload, action.etag);
      if (alive()) applyResult(result);
    } catch (cause) {
      if (ignored(cause)) return;
      if ([400, 403, 404, 409, 412, 428].includes(responseStatus(cause) ?? 0)) {
        await settleRejected(errorText(cause, '操作未能办理，请刷新后核对原单。'));
      } else await settleUnknown(action);
    } finally {
      if (alive()) saving.value = false;
    }
  }

  return { openCancel, submitCancel, recoverPending };
}

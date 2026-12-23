import { onBeforeUnmount } from 'vue';
import type { Ref } from 'vue';
import { ElMessage, ElMessageBox } from 'element-plus';
import { httpStatus, requestMessage } from './request-error';

interface RemovableRecord {
  id: string;
  number: string;
  status: string;
  etag: string;
  can_delete: boolean;
  delete_block_reason: string | null;
}

interface RemovalOptions<Row extends RemovableRecord> {
  /** 单据叫法，用在提示里：收款单、对账单 */
  label: string;
  /** 正在处理的单据编号，和作废等操作共用，防止同时提交 */
  busy: Ref<string>;
  allowed: () => boolean;
  read: (id: string) => Promise<Row>;
  remove: (id: string, etag: string) => Promise<void>;
  reload: () => Promise<unknown>;
  blockedText: string;
  confirmText: (row: Row) => string;
  /** 单据已经没有了：关闭它的详情窗口 */
  closeDetail: (id: string) => void;
  /** 单据被别人改过：它的详情窗口还开着就重新读取 */
  refreshDetail: (row: Row) => Promise<void> | void;
  /** 确实少了一张单据，通知外层更新余额 */
  onGone?: () => void;
  /** 所在的上级单据；处理期间换了上级就作废本次操作 */
  context?: () => string;
}

/** 彻底删除已作废单据：先读最新版本、确认、带版本号删除，失败时按原因刷新 */
export function useRecordRemoval<Row extends RemovableRecord>(options: RemovalOptions<Row>) {
  const { label, busy } = options;
  let disposed = false;
  onBeforeUnmount(() => {
    disposed = true;
  });

  async function confirmed(row: Row) {
    try {
      await ElMessageBox.confirm(options.confirmText(row), `彻底删除${label}`, {
        confirmButtonText: '彻底删除',
        cancelButtonText: '取消',
        type: 'warning'
      });
      return true;
    } catch {
      return false;
    }
  }

  async function submit(row: Row, isCurrent: () => boolean) {
    const current = await options.read(row.id);
    if (!isCurrent()) return;
    if (current.status !== 'VOID' || !current.can_delete) {
      ElMessage.warning(current.delete_block_reason || options.blockedText);
      await options.reload();
      return;
    }
    if (!current.etag) {
      ElMessage.error('未取得单据版本，请刷新后重试。');
      return;
    }
    if (!(await confirmed(current)) || !isCurrent() || !options.allowed()) return;
    await options.remove(current.id, current.etag);
    if (!isCurrent()) return;
    options.closeDetail(current.id);
    ElMessage.success(`${label} ${current.number} 已彻底删除。`);
    await options.reload();
    if (isCurrent()) options.onGone?.();
  }

  async function recover(error: unknown, row: Row, isCurrent: () => boolean) {
    const status = httpStatus(error);
    if (status === 404) {
      ElMessage.warning(`该${label}已不存在，正在刷新。`);
      options.closeDetail(row.id);
      await options.reload();
      if (isCurrent()) options.onGone?.();
      return;
    }
    if (status === 412) {
      ElMessage.warning(`${label}已被更新，本次未删除；请核对刷新后的记录并重新确认。`);
      await options.refreshDetail(row);
      await options.reload();
      return;
    }
    ElMessage.error(requestMessage(error));
  }

  async function deleteRecord(row: Row) {
    if (!options.allowed() || row.status !== 'VOID' || busy.value) return;
    const context = options.context?.();
    const isCurrent = () => !disposed && options.context?.() === context;
    busy.value = row.id;
    try {
      await submit(row, isCurrent);
    } catch (error) {
      if (isCurrent()) await recover(error, row, isCurrent);
    } finally {
      busy.value = '';
    }
  }

  return { deleteRecord };
}

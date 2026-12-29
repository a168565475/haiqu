import { ref } from 'vue';
import { ElMessage, ElMessageBox } from 'element-plus';
import { isAxiosError } from 'axios';

export interface RemovableReceipt {
  id: string;
  /** 半成品记录里，单子的编号和这一行的编号可能不同 */
  receipt_id?: string;
  receipt_number: string;
  status?: string;
  etag?: string;
  can_delete?: boolean;
}

interface RemovalOptions {
  request: (id: string, etag: string) => Promise<void>;
  errorMessage: (error: unknown) => string;
  /** 删掉了，或者单子已经变了：关掉详情，重新读列表 */
  refresh: () => Promise<unknown>;
}

/** 仓库还没收的、自己交的才能删，由后端逐张判断 */
export const canRemove = (row: RemovableReceipt) => row.status === 'PENDING' && row.can_delete === true;

/** 单子已被别人处理过，旧内容不能再用 */
const outdated = (cause: unknown) => isAxiosError(cause) && [404, 409, 412, 428].includes(cause.response?.status || 0);

/** 车间删掉自己填错、仓库还没收的入库单 */
export function useReceiptRemoval({ request, errorMessage, refresh }: RemovalOptions) {
  /** 正在问要不要删，或正在删 */
  const removing = ref('');
  const removedCount = ref(0);

  async function confirmed(row: RemovableReceipt) {
    try {
      await ElMessageBox.confirm(`入库单“${row.receipt_number}”会整张删掉，删完可以重新填。`, '删除这张入库单？', {
        type: 'warning',
        confirmButtonText: '删除',
        cancelButtonText: '取消'
      });
      return true;
    } catch {
      return false;
    }
  }

  async function remove(row: RemovableReceipt) {
    if (removing.value || !canRemove(row)) return;
    removing.value = row.id;
    try {
      if (!(await confirmed(row))) return;
      await request(row.receipt_id || row.id, row.etag ?? '');
      removedCount.value += 1;
      ElMessage.success('已删除，可以重新入库。');
      await refresh();
    } catch (cause) {
      ElMessage.error(errorMessage(cause));
      if (outdated(cause)) await refresh();
    } finally {
      removing.value = '';
    }
  }

  return { removing, removedCount, remove };
}

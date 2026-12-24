import { onBeforeUnmount, ref } from 'vue';
import type { Ref } from 'vue';
import { ElMessageBox } from 'element-plus';
import { isAxiosError } from 'axios';
import {
  confirmInternalReceiptBatch,
  confirmInternalReceiptRecord,
  deleteInternalReceiptRecord,
  fetchSemiReceiptRecord
} from '@/api/internalReceipts';
import type { SemiReceiptRecord } from '@/types/internalReceipt';
import { usePlacement } from './use-placement';
import { recordErrorMessage } from './use-semi-records';

interface RecordList {
  rows: Ref<SemiReceiptRecord[]>;
  state: { page: number };
  load: () => Promise<void>;
}

interface DetailOptions {
  outgoing: Ref<boolean>;
  canConfirm: Ref<boolean>;
  list: () => RecordList;
}

/** 单据已被别人处理过，旧内容不能再用 */
const outdated = (cause: unknown) => isAxiosError(cause) && [404, 409, 412, 428].includes(cause.response?.status || 0);

/** 查看来源详情，并在里面分配库区、确认入库、删除待入库单 */
export function useRecordDetail({ outgoing, canConfirm, list }: DetailOptions) {
  const visible = ref(false);
  const detail = ref<SemiReceiptRecord | null>(null);
  const detailLoading = ref(false);
  const detailError = ref('');
  /** 确认、删除失败的原因；弹窗已关时显示在列表上方 */
  const actionError = ref('');
  const confirming = ref<string | null>(null);
  const deleting = ref<string | null>(null);
  /** 正开着的这张刚确认入库 */
  const confirmed = ref(false);
  const placement = usePlacement(detail, () => !outgoing.value && canConfirm.value);
  let latest = 0;

  async function open(row: SemiReceiptRecord) {
    latest += 1;
    const current = latest;
    visible.value = true;
    detailLoading.value = true;
    detail.value = null;
    detailError.value = '';
    confirmed.value = false;
    placement.clearPlacement();
    try {
      const result = await fetchSemiReceiptRecord(row.id, outgoing.value ? 'OUT' : 'IN');
      if (current !== latest) return;
      detail.value = result;
      placement.presetPlacement(result);
    } catch (cause) {
      if (current === latest) detailError.value = recordErrorMessage(cause);
    } finally {
      if (current === latest) detailLoading.value = false;
    }
  }

  function close() {
    latest += 1;
    visible.value = false;
    detail.value = null;
  }

  function showFailure(message: string) {
    if (visible.value) detailError.value = message;
    else actionError.value = message;
  }

  async function submitPlacement(row: SemiReceiptRecord) {
    if (!row.batch_items?.length) {
      await confirmInternalReceiptRecord(row.receipt_id || row.id, row.etag, placement.zoneId.value);
      return;
    }
    await confirmInternalReceiptBatch(
      row.batch_items.map(item => ({
        id: item.receipt_id || item.id,
        etag: item.etag!,
        zone_id: placement.zoneOf(item)
      }))
    );
  }

  async function confirm(row: SemiReceiptRecord) {
    if (confirming.value || deleting.value || row.status !== 'PENDING' || !canConfirm.value) return;
    if (!placement.hasSelectedZone.value) return;
    detailError.value = '';
    actionError.value = '';
    confirming.value = row.id;
    try {
      await submitPlacement(row);
      confirmed.value = true;
      if (detail.value?.id === row.id) close();
      await list().load();
    } catch (cause) {
      if (visible.value && detail.value?.id === row.id) detailError.value = recordErrorMessage(cause);
      else actionError.value = recordErrorMessage(cause);
    } finally {
      confirming.value = null;
    }
  }

  async function deleteRecord(row: SemiReceiptRecord, inBatch: boolean) {
    const { rows, state, load } = list();
    if (!row.etag) {
      await load();
      showFailure('记录版本缺失，请刷新后重试。');
      return;
    }
    try {
      await deleteInternalReceiptRecord(row.receipt_id || row.id, row.etag);
    } catch (cause) {
      const message = recordErrorMessage(cause);
      if (outdated(cause)) {
        if (inBatch || detail.value?.id === row.id) close();
        await load();
      }
      showFailure(message);
      return;
    }
    if (inBatch || detail.value?.id === row.id) close();
    if (!inBatch && rows.value.length === 1 && state.page > 1) state.page -= 1;
    await load();
  }

  async function remove(row: SemiReceiptRecord) {
    if (confirming.value || deleting.value || outgoing.value || row.status !== 'PENDING' || !row.can_delete) return;
    const inBatch = Boolean(detail.value?.batch_items?.some(item => item.id === row.id));
    actionError.value = '';
    deleting.value = row.id;
    try {
      await ElMessageBox.confirm(
        `确定删除待入库单“${row.receipt_number}”？本单全部明细将删除，可重新提交入库。`,
        '删除待入库记录',
        { type: 'warning', confirmButtonText: '删除', cancelButtonText: '取消' }
      );
      await deleteRecord(row, inBatch);
    } catch (cause) {
      if (cause !== 'cancel' && cause !== 'close') throw cause;
    } finally {
      deleting.value = null;
    }
  }

  onBeforeUnmount(() => {
    latest += 1;
  });

  return {
    visible,
    detail,
    detailLoading,
    detailError,
    actionError,
    confirming,
    deleting,
    confirmed,
    placement,
    open,
    close,
    confirm,
    remove
  };
}

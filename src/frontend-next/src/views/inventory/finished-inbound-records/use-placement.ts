import { computed, reactive, ref, watch } from 'vue';
import type { Ref } from 'vue';
import { ElMessageBox } from 'element-plus';
import { isAxiosError } from 'axios';
import {
  confirmAssemblyReceiptBatch,
  confirmAssemblyReceiptRecord,
  deleteAssemblyReceiptRecord
} from '@/api/finishedReceipts';
import { deleteOffTaskReceipt } from '@/api/offTaskReceipts';
import { fetchInventoryOptions } from '@/api/inventory';
import type { FinishedPlacement, FinishedRecord } from '@/types/finishedReceipts';
import type { InventoryOptions } from '@/types/inventory';
import { quantity } from '@/views/workshop/finished-receipts/finished-display';
import { selectedFinishedLocation, validBoxQuantity } from '../FinishedPlacementFields.vue';
import { recordErrorMessage } from './use-inbound-records';

interface PlacementOptions {
  canConfirm: () => boolean;
  /** 已入库的历史记录不能删除，只有不在任务单里的填错了可以删 */
  readOnly: () => boolean;
  list: { rows: Ref<FinishedRecord[]>; state: { page: number }; load: () => Promise<void> };
  /** 单据已删除或已变化，正开着的来源详情要关掉 */
  closeDetail: (id: string) => void;
}

const newPlacement = (item?: FinishedRecord): FinishedPlacement => ({
  warehouseId: item?.warehouse_id || '',
  zoneId: item?.zone_id || '',
  locationId: item?.location_id || '',
  perBox: item?.quantity_per_box === null || item?.quantity_per_box === undefined ? '' : String(item.quantity_per_box)
});

const isOffTask = (row: FinishedRecord) => row.source_type === 'OFF_TASK';

const boxQuantity = (value: string) => (value === '' ? null : Number(value));

/** 单据已被别人处理过，旧内容不能再用 */
const outdated = (cause: unknown) => isAxiosError(cause) && [404, 409, 412, 428].includes(cause.response?.status || 0);

/** 成品入库确认：选成品仓、库区、库位和每箱数量；一次交几个颜色时可以统一填，再逐色改 */
export function usePlacement({ canConfirm, readOnly, list, closeDetail }: PlacementOptions) {
  const placementVisible = ref(false);
  const placementTarget = ref<FinishedRecord>();
  const placementOptions = ref<InventoryOptions>();
  const placementLoading = ref(false);
  const placementError = ref('');
  const placement = reactive(newPlacement());
  const batchRows = ref<Array<{ id: string; item: FinishedRecord; place: FinishedPlacement }>>([]);
  const batchViewOnly = ref(false);
  const confirming = ref<string | null>(null);
  const deleting = ref<string | null>(null);
  /** 正开着的这张刚确认入库 */
  const confirmed = ref(false);
  /** 删除失败的原因；弹窗已关时显示在列表上方 */
  const actionError = ref('');
  let latest = 0;

  const placementReady = computed(() => {
    const places = batchRows.value.length ? batchRows.value.map(row => row.place) : [placement];
    return places.every(place => selectedFinishedLocation(placementOptions.value, place));
  });

  // 统一调整库位只联动位置，分款核过的每箱数量保持不变，反之亦然。
  watch(
    () => [placement.warehouseId, placement.zoneId, placement.locationId] as const,
    ([warehouseId, zoneId, locationId]) => {
      for (const { place } of batchRows.value) Object.assign(place, { warehouseId, zoneId, locationId });
    },
    { flush: 'sync' }
  );
  watch(
    () => placement.perBox,
    value => {
      for (const { place } of batchRows.value) place.perBox = value;
    },
    { flush: 'sync' }
  );

  async function loadPlacements() {
    latest += 1;
    const current = latest;
    placementLoading.value = true;
    try {
      const choices = await fetchInventoryOptions();
      if (current === latest) placementOptions.value = choices;
    } catch (cause) {
      if (current === latest) placementError.value = recordErrorMessage(cause, '成品库位读取失败。');
    } finally {
      if (current === latest) placementLoading.value = false;
    }
  }

  async function openPlacement(row: FinishedRecord, viewOnly = false) {
    if (confirming.value || deleting.value) return;
    if (row.source_type !== 'ASSEMBLY' && !(viewOnly && isOffTask(row))) return;
    if (!viewOnly && (row.status !== 'PENDING' || !canConfirm())) return;
    latest += 1;
    batchViewOnly.value = viewOnly;
    placementTarget.value = row;
    placementOptions.value = undefined;
    placementError.value = '';
    confirmed.value = false;
    placementLoading.value = false;
    placementVisible.value = true;
    batchRows.value = [];
    Object.assign(placement, newPlacement(row.batch_items?.length ? undefined : row));
    batchRows.value = (row.batch_items || []).map(item => ({ id: item.id, item, place: newPlacement(item) }));
    if (!viewOnly) await loadPlacements();
  }

  function placementProblem(row: FinishedRecord) {
    if (!row.etag || batchRows.value.some(({ item }) => !item.etag)) return '记录版本缺失，请刷新后重试。';
    const invalid = batchRows.value.find(({ place }) => !validBoxQuantity(place.perBox));
    if (invalid) return `${invalid.item.actual_color} · 每箱数量必须为正整数，或留空。`;
    if (!batchRows.value.length && !validBoxQuantity(placement.perBox)) return '每箱数量必须为正整数，或留空。';
    return '';
  }

  async function submitPlacement(row: FinishedRecord) {
    if (!batchRows.value.length) {
      const payload = { location_id: placement.locationId, quantity_per_box: boxQuantity(placement.perBox) };
      await confirmAssemblyReceiptRecord(row.id, payload, row.etag!);
      return;
    }
    await confirmAssemblyReceiptBatch(
      batchRows.value.map(({ item, place }) => ({
        id: item.id,
        etag: item.etag!,
        location_id: place.locationId,
        quantity_per_box: boxQuantity(place.perBox)
      }))
    );
  }

  async function confirmPlacement() {
    const row = placementTarget.value;
    if (!row || confirming.value || deleting.value || batchViewOnly.value) return;
    if (!canConfirm() || !placementReady.value) return;
    placementError.value = placementProblem(row);
    if (placementError.value) return;
    confirming.value = row.id;
    try {
      await submitPlacement(row);
      confirmed.value = true;
      placementVisible.value = false;
      await list.load();
    } catch (cause) {
      placementError.value = recordErrorMessage(cause, '确认入库失败，请重试。');
    } finally {
      confirming.value = null;
    }
  }

  function showFailure(message: string) {
    if (placementVisible.value) placementError.value = message;
    else actionError.value = message;
  }

  async function deleteRecord(row: FinishedRecord, inBatch: boolean) {
    if (!row.etag) {
      await list.load();
      showFailure('记录版本缺失，请刷新后重试。');
      return;
    }
    try {
      if (isOffTask(row)) await deleteOffTaskReceipt(row.id, row.etag);
      else await deleteAssemblyReceiptRecord(row.id, row.etag);
    } catch (cause) {
      const message = recordErrorMessage(cause, '删除失败，请重试。');
      if (outdated(cause)) {
        if (inBatch) placementVisible.value = false;
        closeDetail(row.id);
        await list.load();
      }
      showFailure(message);
      return;
    }
    closeDetail(row.id);
    if (inBatch) placementVisible.value = false;
    else if (list.rows.value.length === 1 && list.state.page > 1) list.state.page -= 1;
    await list.load();
  }

  async function remove(row: FinishedRecord) {
    if (confirming.value || deleting.value || !row.can_delete) return;
    if (!isOffTask(row) && (readOnly() || row.status !== 'PENDING')) return;
    const inBatch = placementVisible.value && batchRows.value.some(({ item }) => item.id === row.id);
    actionError.value = '';
    deleting.value = row.id;
    try {
      const [question, title] = isOffTask(row)
        ? [`入库单“${row.receipt_number}”会删掉，库存同时减掉 ${quantity(row)}。`, '删除这张入库单？']
        : [`确定删除待入库单“${row.receipt_number}”？删除后可重新提交入库。`, '删除待入库记录'];
      await ElMessageBox.confirm(question, title, {
        type: 'warning',
        confirmButtonText: '删除',
        cancelButtonText: '取消'
      });
      await deleteRecord(row, inBatch);
    } catch (cause) {
      if (cause !== 'cancel' && cause !== 'close') throw cause;
    } finally {
      deleting.value = null;
    }
  }

  return {
    placementVisible,
    placementTarget,
    placementOptions,
    placementLoading,
    placementError,
    placement,
    batchRows,
    batchViewOnly,
    placementReady,
    confirming,
    deleting,
    confirmed,
    actionError,
    openPlacement,
    confirmPlacement,
    remove
  };
}

export type PlacementState = ReturnType<typeof usePlacement>;

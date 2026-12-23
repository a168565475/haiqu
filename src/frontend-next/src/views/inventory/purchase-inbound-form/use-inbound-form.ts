import { computed, onBeforeUnmount, onMounted, reactive, ref } from 'vue';
import { useRouter } from 'vue-router';
import { ElMessage } from 'element-plus';
import { CanceledError, isCancel } from 'axios';
import { useIdentityOwnedStorage } from '@/composables/useIdentityOwnedStorage';
import { useUnsavedChanges } from '@/hooks/use-unsaved-changes';
import { receiptMaterialTables } from '@/utils/receiptMaterialTables';
import { useAuthStore } from '@/stores/auth';
import type { DirectReceivingDetails } from '@/types/inventory';
import { localToday, validDate } from './receiving-date';
import { hasArrivalQuantity, missingOverReceiptRemark, validQuantity } from './receiving-line';
import type { ReceivingLine, ReceivingRow } from './receiving-line';
import { asRecord, remarkOf, restoreRow } from './receiving-restore';
import { receivingErrorMessage } from './request-error';
import { useReceivingSource } from './use-receiving-source';
import type { LoadedLines } from './use-receiving-source';
import { useReceivingSubmit } from './use-receiving-submit';
import { useReceivingZones } from './use-receiving-zones';

const MAX_LINES = 100;

/** 采购入库和直接入库共用的填写页 */
export function useInboundForm() {
  const auth = useAuthStore();
  const router = useRouter();
  const source = useReceivingSource();
  const { isDirect, directDetails, options, materialSection, selectedOrder, isSample, mode, sourceId } = source;
  const { draftSource, draftKey } = source;

  const canReceive = computed(
    () => auth.user?.is_superuser === true || auth.hasPermission('inventory.receive_material')
  );
  const loading = ref(false);
  const submitting = ref(false);
  const loadError = ref('');
  const historyRefreshKey = ref(0);
  const materialSectionLabel = ref('');
  const receivingVersion = ref('');
  const rows = ref<ReceivingRow[]>([]);
  const form = reactive({ inboundDate: localToday(), remark: '' });

  const owned = useIdentityOwnedStorage({
    storage: 'local',
    key: uid => `${draftKey.value}:user:${uid}`,
    legacyKeys: () => [draftKey.value]
  });
  let draftRaw: string | null = null;
  let disposed = false;

  function assertCurrent() {
    owned.assertCurrent();
    if (disposed) throw new CanceledError('页面已关闭');
  }

  /** 直接入库填了数量就算选中；打样单必须整单收；采购单看勾选 */
  const selectedRows = computed(() => {
    if (mode.value === 'SAMPLE') return rows.value;
    return rows.value.filter(row => (isDirect ? hasArrivalQuantity(row) : row.included));
  });

  const submission = useReceivingSubmit({
    mode,
    rows,
    selectedRows,
    form,
    sourceId,
    materialSection,
    receivingVersion,
    submitting,
    assertCurrent: owned.assertCurrent,
    isCurrent: owned.isCurrent,
    refreshHistory: () => {
      historyRefreshKey.value += 1;
    }
  });
  const { receiptCreated } = submission;
  const locked = computed(() => !owned.isCurrent() || loading.value || submitting.value || receiptCreated.value);

  const zones = useReceivingZones({
    options,
    rows,
    selectedRows,
    mode,
    materialSection,
    editable: computed(() => !locked.value && canReceive.value)
  });

  const suppliersByCategory = computed(() => {
    const grouped = new Map<string, DirectReceivingDetails['suppliers']>();
    directDetails.value?.suppliers.forEach(supplier => {
      supplier.supplier_categories.forEach(category => {
        const suppliers = grouped.get(category) ?? [];
        suppliers.push(supplier);
        grouped.set(category, suppliers);
      });
    });
    return grouped;
  });
  function supplierOptions(line: ReceivingLine) {
    const category = line.suggested_supplier_category;
    return category ? (suppliersByCategory.value.get(category) ?? []) : (directDetails.value?.suppliers ?? []);
  }
  const validSupplier = (row: ReceivingRow) =>
    !isDirect || supplierOptions(row.line).some(item => item.id === row.supplierId);

  function readyRow(row: ReceivingRow): boolean {
    return (
      validSupplier(row) &&
      zones.validRowZone(row) &&
      validQuantity(row, mode.value) &&
      !missingOverReceiptRemark(row, mode.value)
    );
  }

  const materialTables = computed(() => receiptMaterialTables(rows.value, !isSample.value));
  const allRowsByRoots = computed(
    () => rows.value.length > 0 && rows.value.every(row => row.line.receipt_quantity_mode === 'ROOTS')
  );
  const zoneReadyCount = computed(() => selectedRows.value.filter(zones.validRowZone).length);
  const unfinishedCount = computed(() => selectedRows.value.filter(row => !readyRow(row)).length);
  const sourceReady = computed(() => {
    // 直接入库和打样单靠版本号防止按旧明细收货；采购单靠逐行的剩余量核对
    if (isDirect) return Boolean(directDetails.value && receivingVersion.value);
    return Boolean(selectedOrder.value) && (!isSample.value || Boolean(receivingVersion.value));
  });
  const readyToSubmit = computed(() => {
    if (!canReceive.value || locked.value || loadError.value || !sourceReady.value) return false;
    const count = selectedRows.value.length;
    return validDate(form.inboundDate) && count > 0 && count <= MAX_LINES && unfinishedCount.value === 0;
  });

  const canPickRows = computed(() => !locked.value && mode.value === 'ORDER');
  function setSelected(targets: ReceivingRow[], selected: boolean) {
    if (!canPickRows.value) return;
    targets.forEach(row => {
      row.included = selected;
    });
  }
  const allSelected = computed({
    get: () => rows.value.length > 0 && selectedRows.value.length === rows.value.length,
    set: (value: boolean) => setSelected(rows.value, value)
  });

  /** 刷新前已经填的内容，刷新后按行带回 */
  function currentInput(): Record<string, unknown> | null {
    if (!rows.value.length) return null;
    return {
      ...draftSource.value,
      inboundDate: form.inboundDate,
      remark: form.remark,
      rows: Object.fromEntries(rows.value.map(row => [row.line.id, row]))
    };
  }

  function readDraft(): Record<string, unknown> {
    // 历史无主草稿从不读取、迁移或删除，只恢复当前已核验 UID 的草稿
    draftRaw = owned.read();
    try {
      return asRecord(JSON.parse(draftRaw || '{}'));
    } catch {
      // 当前用户普通草稿损坏时不恢复内容，原文保留
      return {};
    }
  }

  const belongsHere = (draft: Record<string, unknown>) =>
    Object.entries(draftSource.value).every(([key, value]) => draft[key] === value);

  function restoreRows(response: LoadedLines) {
    const current = currentInput();
    if (!current) {
      form.inboundDate = localToday();
      form.remark = '';
    }
    receivingVersion.value = response.etag;
    materialSectionLabel.value = response.materialSectionDisplay ?? '';
    const saved = current ?? readDraft();
    const draft = belongsHere(saved) ? saved : {};
    if (validDate(draft.inboundDate)) form.inboundDate = draft.inboundDate;
    if (typeof draft.remark === 'string') form.remark = remarkOf(draft.remark);
    const savedRows = asRecord(draft.rows);
    rows.value = response.data.map(line => {
      const row = restoreRow(line, asRecord(savedRows[line.id]), mode.value);
      if (!validSupplier(row)) row.supplierId = '';
      zones.settleRowZone(row);
      return row;
    });
    zones.settleBulkCategory();
  }

  async function loadBase() {
    if (!owned.isCurrent()) {
      loadError.value = '身份尚未核验或已变化，请核验身份后重新打开本页。';
      return;
    }
    if (locked.value || !canReceive.value) return;
    loading.value = true;
    loadError.value = '';
    historyRefreshKey.value += 1;
    try {
      const loaded = await source.loadSource(assertCurrent);
      if (typeof loaded === 'string') {
        loadError.value = loaded;
        return;
      }
      zones.settleBulkZone();
      restoreRows(loaded);
    } catch (error) {
      if (isCancel(error) || !owned.isCurrent() || disposed) return;
      loadError.value = receivingErrorMessage(error, '采购入库数据加载失败，请刷新重试。');
    } finally {
      if (owned.isCurrent()) loading.value = false;
    }
  }

  function draftContent() {
    return {
      ...draftSource.value,
      inboundDate: form.inboundDate,
      remark: form.remark,
      rows: Object.fromEntries(
        rows.value.map(row => [
          row.line.id,
          {
            included: row.included,
            receivedQuantity: row.receivedQuantity,
            quantityInputUnit: row.quantityInputUnit,
            warehouseId: row.warehouseId,
            zoneId: row.zoneId,
            remark: row.remark,
            ...(isDirect ? { supplierId: row.supplierId || '' } : {})
          }
        ])
      )
    };
  }
  const { markSaved } = useUnsavedChanges(draftContent, () => !loading.value && rows.value.length > 0);

  function saveDraft() {
    if (locked.value || !canReceive.value) return;
    if (!sourceId.value || !rows.value.length) {
      ElMessage.warning(isDirect ? '请选择有可入库材料的生产任务单。' : '请先选择有待收货明细的采购单。');
      return;
    }
    try {
      const raw = JSON.stringify(draftContent());
      owned.write(raw);
      draftRaw = raw;
      markSaved();
      ElMessage.success('收货草稿已保存在当前浏览器。');
    } catch {
      ElMessage.error('浏览器无法保存草稿，请检查存储空间或浏览器设置。当前填写内容仍保留。');
    }
  }

  /** 收货已登记，草稿清不掉也不能算提交失败 */
  function clearDraft(consumed: string | null) {
    if (consumed === null) return;
    try {
      if (!owned.removeIfUnchanged(consumed)) {
        ElMessage.warning('收货已登记，但当前用户草稿已变化，已保留后写入的内容。');
      }
    } catch {
      if (owned.isCurrent()) ElMessage.warning('收货已登记，但当前用户草稿未能清理。');
    }
  }

  async function submitReceiving() {
    if (locked.value || !canReceive.value) return;
    if (!readyToSubmit.value) {
      submission.warnNotReady();
      return;
    }
    const consumedDraft = draftRaw;
    if (!(await submission.sendReceiving())) return;
    markSaved();
    clearDraft(consumedDraft);
    if (!owned.isCurrent()) return;
    ElMessage.success(isSample.value ? '样品采购材料已全部入库。' : '收货已登记。待检批次可在「品质检验」查看。');
    try {
      await router.push({ name: 'purchase-inbounds' });
    } catch {
      if (owned.isCurrent()) ElMessage.warning('收货已登记，请从采购入库列表继续处理。');
    } finally {
      if (owned.isCurrent()) submitting.value = false;
    }
  }

  onMounted(() => {
    if (canReceive.value) loadBase();
  });
  onBeforeUnmount(() => {
    disposed = true;
  });

  return {
    ...source,
    ...zones,
    canReceive,
    loading,
    submitting,
    loadError,
    historyRefreshKey,
    materialSectionLabel,
    rows,
    form,
    receiptCreated,
    locked,
    isCurrent: owned.isCurrent,
    selectedRows,
    supplierOptions,
    validSupplier,
    readyRow,
    materialTables,
    allRowsByRoots,
    zoneReadyCount,
    unfinishedCount,
    readyToSubmit,
    allSelected,
    setSelected,
    loadBase,
    saveDraft,
    submitReceiving
  };
}

export type InboundForm = ReturnType<typeof useInboundForm>;

import { computed, onBeforeUnmount, onMounted, reactive, ref } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import { ElMessage, ElMessageBox } from 'element-plus';
import { isAxiosError, isCancel } from 'axios';
import { confirmMaterialQuality, fetchMaterialQualityBatch, fetchMaterialQualityBatches } from '@/api/inventory';
import { useIdentityOwnedStorage } from '@/composables/useIdentityOwnedStorage';
import { useUnsavedChanges } from '@/hooks/use-unsaved-changes';
import { apiErrorMessage } from '@/utils/api-error';
import { receiptMaterialTables } from '@/utils/receiptMaterialTables';
import { useAuthStore } from '@/stores/auth';
import type { MaterialInbound } from '@/types/inventory';
import { asRecord, bulkFits, hasReturn, qualityPayload, restoreRow, validRow } from './quality-line';
import type { QualityRow } from './quality-line';

const MAX_LINES = 100;

/** 品质确认：选批次、填退货数量、整批确认。后发的读取总是盖过先发的 */
export function useQualityForm() {
  const auth = useAuthStore();
  const route = useRoute();
  const router = useRouter();
  const canConfirm = computed(
    () => auth.user?.is_superuser === true || auth.hasPermission('inventory.quality_confirm_material')
  );
  /** 从入库记录进来时只处理这一单，不给换批次 */
  const recordId = computed(() => (typeof route.query?.receipt === 'string' ? route.query.receipt : ''));

  const batches = ref<MaterialInbound[]>([]);
  const selectedBatchId = ref('');
  const batch = ref<MaterialInbound | null>(null);
  const rows = ref<QualityRow[]>([]);
  const bulk = reactive({ returnQuantity: '0', remark: '' });
  const loading = ref(false);
  const confirming = ref(false);
  const confirmed = ref(false);
  /** 正开着最后一次确认的窗口 */
  const asking = ref(false);
  const loadError = ref('');

  const owned = useIdentityOwnedStorage({
    storage: 'local',
    key: uid => `material-quality-draft:v2:${selectedBatchId.value}:user:${uid}`,
    legacyKeys: () => [`material-quality-draft:v2:${selectedBatchId.value}`]
  });
  let draftRaw: string | null = null;
  let latest = 0;
  let disposed = false;

  const locked = computed(
    () => !owned.isCurrent() || loading.value || confirming.value || confirmed.value || !canConfirm.value
  );
  const materialTables = computed(() => receiptMaterialTables(rows.value));
  const selectedRows = computed(() => rows.value.filter(row => row.included));
  const bulkUnit = computed(() => {
    const unit = selectedRows.value[0]?.quantityInputUnit;
    return unit && selectedRows.value.every(row => row.quantityInputUnit === unit) ? unit : '按行单位';
  });
  const completeCount = computed(() => rows.value.filter(validRow).length);
  const returnCount = computed(() => rows.value.filter(hasReturn).length);
  const allComplete = computed(() => {
    const count = rows.value.length;
    return count > 0 && count <= MAX_LINES && completeCount.value === count;
  });
  const canSubmit = computed(
    () => !locked.value && !loadError.value && batch.value?.status === 'PENDING_QUALITY' && allComplete.value
  );

  function setSelected(targets: QualityRow[], selected: boolean) {
    if (locked.value) return;
    targets.forEach(row => {
      row.included = selected;
    });
  }
  const allSelected = computed({
    get: () => rows.value.length > 0 && selectedRows.value.length === rows.value.length,
    set: (value: boolean) => setSelected(rows.value, value)
  });

  const { markSaved } = useUnsavedChanges(
    () => rows.value.map(row => [row.line.id, row.returnQuantity, row.qualityRemark]),
    () => !loading.value && rows.value.length > 0
  );

  function readDraft(): Record<string, unknown> {
    // 无主历史草稿不读取、不迁移、不删除；损坏的当前用户草稿也保持原文
    draftRaw = owned.read();
    try {
      return asRecord(JSON.parse(draftRaw || '{}'));
    } catch {
      return {};
    }
  }

  const stillWanted = (version: number) => owned.isCurrent() && !disposed && version === latest;

  async function selectBatch(preserve = false, loadedBatch?: MaterialInbound) {
    if (!owned.isCurrent() || confirming.value || confirmed.value) return;
    latest += 1;
    const version = latest;
    const id = selectedBatchId.value;
    const previous = new Map(preserve ? rows.value.map(row => [row.line.id, row]) : []);
    if (!preserve) {
      batch.value = null;
      rows.value = [];
    }
    loadError.value = '';
    loading.value = Boolean(id);
    if (!id) return;
    try {
      owned.assertCurrent();
      const data = loadedBatch?.id === id ? loadedBatch : await fetchMaterialQualityBatch(id);
      owned.assertCurrent();
      if (disposed || version !== latest) return;
      const draft = readDraft();
      batch.value = data;
      rows.value = data.lines.map(line => restoreRow(line, asRecord(previous.get(line.id) ?? draft[line.id])));
      // 换批次后以新批次读出来的内容为准，不把换批次当成改动
      if (!preserve) markSaved();
      if (data.status !== 'PENDING_QUALITY') loadError.value = '此批次已完成品质确认，请刷新选择其他批次。';
    } catch (error) {
      if (!isCancel(error) && stillWanted(version)) {
        loadError.value = apiErrorMessage(error, { fallback: '待质检明细或当前用户草稿无法读取，请刷新重试。' });
      }
    } finally {
      if (stillWanted(version)) loading.value = false;
    }
  }

  async function loadBatches() {
    if (!owned.isCurrent()) {
      loadError.value = '身份尚未核验或已变化，请核验身份后重新打开本页。';
      return;
    }
    if (confirming.value || confirmed.value) return;
    latest += 1;
    const version = latest;
    loading.value = true;
    loadError.value = '';
    try {
      owned.assertCurrent();
      if (recordId.value) {
        selectedBatchId.value = recordId.value;
        await selectBatch(recordId.value === batch.value?.id);
        return;
      }
      const data = await fetchMaterialQualityBatches();
      owned.assertCurrent();
      if (disposed || version !== latest) return;
      batches.value = data.filter(item => item.status === 'PENDING_QUALITY');
      const next = batches.value.find(item => item.id === selectedBatchId.value) ?? batches.value[0];
      const preserve = (next?.id ?? '') === batch.value?.id;
      selectedBatchId.value = next?.id ?? '';
      // 列表已经返回完整批次，直接使用本次响应，省去首个批次的重复读取
      await selectBatch(preserve, next);
    } catch (error) {
      if (isCancel(error) || !stillWanted(version)) return;
      loadError.value = apiErrorMessage(error, { fallback: '待质检批次加载失败，请刷新重试。' });
      loading.value = false;
    }
  }

  function applyBulk() {
    if (locked.value || loadError.value) return;
    if (!selectedRows.value.length) {
      ElMessage.warning('请先勾选需要批量设置的明细。');
      return;
    }
    if (!bulkFits(selectedRows.value, bulk)) {
      ElMessage.warning('请按各行单位填写退货数量，不能超过到货数量。管材按整根退货。');
      return;
    }
    selectedRows.value.forEach(row => {
      row.returnQuantity = bulk.returnQuantity;
      if (bulk.remark) row.qualityRemark = bulk.remark;
    });
  }

  function saveDraft() {
    if (!batch.value || locked.value) return;
    try {
      const entries = rows.value.map(({ line, returnQuantity, quantityInputUnit, qualityRemark }) => [
        line.id,
        { returnQuantity, quantityInputUnit, qualityRemark }
      ]);
      const raw = JSON.stringify(Object.fromEntries(entries));
      owned.write(raw);
      draftRaw = raw;
      markSaved();
      ElMessage.success('质检草稿已保存在当前浏览器。');
    } catch {
      ElMessage.error('浏览器无法保存草稿，填写内容仍保留在页面中。');
    }
  }

  async function askConfirm(count: number): Promise<boolean> {
    asking.value = true;
    try {
      await ElMessageBox.confirm(
        `确认本批次全部 ${count} 项质检结果？系统会根据质检结果更新库存和应付，有退货时生成退货单。`,
        '确认质检',
        { type: 'warning', confirmButtonText: '确认质检', cancelButtonText: '取消' }
      );
      return true;
    } catch {
      return false;
    } finally {
      asking.value = false;
    }
  }

  /** 质检已登记，草稿清不掉也不能算失败 */
  function clearDraft(consumed: string | null) {
    if (consumed === null) return;
    try {
      if (!owned.removeIfUnchanged(consumed)) {
        ElMessage.warning('入库已成功，但当前用户草稿已变化，已保留后写入内容。');
      }
    } catch {
      if (owned.isCurrent()) ElMessage.warning('入库已成功，但当前用户草稿未能清除。');
    }
  }

  const openReceiptRecords = () => router.push({ name: 'purchase-receipt-records' });

  async function leaveAfterConfirm() {
    ElMessage.success('品质确认完成，库存和采购应付已按质检结果更新。');
    try {
      await openReceiptRecords();
    } catch {
      if (owned.isCurrent()) ElMessage.warning('入库已成功，请从采购入库列表继续。');
    }
  }

  function reportFailure(error: unknown) {
    if (isCancel(error) || !owned.isCurrent() || disposed) return;
    ElMessage.error(apiErrorMessage(error, { fallback: '品质确认失败，填写内容已保留。' }));
    if (isAxiosError(error) && error.response?.status === 409) {
      loadError.value = '批次数据已变化，请刷新后重新核对。';
    }
  }

  async function confirmInbound() {
    if (!canSubmit.value || !batch.value) return;
    const { id } = batch.value;
    const consumedDraft = draftRaw;
    // 勾选只控制批量设置；接口要求提交整个批次，并冻结确认框打开前的内容
    const payload = { items: rows.value.map(qualityPayload) };
    confirming.value = true;
    try {
      if (!(await askConfirm(payload.items.length))) return;
      owned.assertCurrent();
      if (disposed || !canConfirm.value || selectedBatchId.value !== id) return;
      await confirmMaterialQuality(id, payload);
      owned.assertCurrent();
      if (selectedBatchId.value !== id) return;
      confirmed.value = true;
      markSaved();
      clearDraft(consumedDraft);
      if (disposed || !owned.isCurrent()) return;
      await leaveAfterConfirm();
    } catch (error) {
      reportFailure(error);
    } finally {
      if (owned.isCurrent()) confirming.value = false;
    }
  }

  onMounted(() => {
    if (canConfirm.value) loadBatches();
  });
  onBeforeUnmount(() => {
    disposed = true;
    latest += 1;
    if (asking.value) ElMessageBox.close();
  });

  return {
    canConfirm,
    recordId,
    batches,
    selectedBatchId,
    batch,
    rows,
    bulk,
    bulkUnit,
    loading,
    confirming,
    confirmed,
    asking,
    loadError,
    locked,
    materialTables,
    selectedRows,
    allSelected,
    setSelected,
    completeCount,
    returnCount,
    allComplete,
    canSubmit,
    loadBatches,
    selectBatch,
    applyBulk,
    saveDraft,
    openReceiptRecords,
    confirmInbound
  };
}

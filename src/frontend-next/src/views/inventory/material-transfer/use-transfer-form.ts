import { computed, onBeforeUnmount, onMounted, reactive, ref } from 'vue';
import { ElMessage, ElMessageBox } from 'element-plus';
import { isCancel } from 'axios';
import { createMaterialTransfer, fetchMaterialReceivingOptions } from '@/api/inventory';
import { fetchInboundMaterialOptions } from '@/api/inventoryMaterialSources';
import { useUnsavedChanges } from '@/hooks/use-unsaved-changes';
import { apiErrorMessage } from '@/utils/api-error';
import { createClientUuid } from '@/utils/clientUuid';
import { useAuthStore } from '@/stores/auth';
import type { MaterialReceivingOptions, MaterialTransferDirection, MaterialTransferPayload } from '@/types/inventory';
import type { SampleMaterialCategory } from '@/types/sampleMaterial';
import { transferRowError } from './transfer-errors';
import {
  CATEGORY_LABELS,
  colorRows,
  createRow,
  duplicateRow,
  materialSelection,
  hasField as rowHasField,
  setColor,
  tubeLengthMeters,
  unitsFor,
  valuesFor
} from './transfer-row';
import type { CatalogCategory, TransferRow } from './transfer-row';
import { SAVE_FAILED, useTransferCatalogs } from './use-transfer-catalogs';

const MAX_ROWS = 100;
const sections = Object.keys(CATEGORY_LABELS) as SampleMaterialCategory[];

export function localToday(): string {
  const format = new Intl.DateTimeFormat('en-CA', {
    timeZone: 'Asia/Shanghai',
    year: 'numeric',
    month: '2-digit',
    day: '2-digit'
  });
  return format.format(new Date());
}

/** 材料收发：一张单只收发一个分区的材料，保存后留在本页继续登记 */
export function useTransferForm() {
  const auth = useAuthStore();
  const canEdit = computed(() => auth.user?.is_superuser === true || auth.hasPermission('inventory.receive_material'));
  const operatorName = computed(() => auth.user?.employee?.display_name || auth.user?.display_name || '当前登录人');

  const direction = ref<MaterialTransferDirection>('IN');
  const sectionFilter = ref<SampleMaterialCategory>('tube');
  const form = reactive({ transferDate: localToday(), remark: '' });
  const rows = ref<TransferRow[]>([createRow('tube')]);
  const options = ref<MaterialReceivingOptions>({ warehouses: [], zones: [] });
  const catalogOptions = ref<{ categories: CatalogCategory[] }>({ categories: [] });
  const categories = computed(() => catalogOptions.value.categories);

  const loading = ref(false);
  const submitting = ref(false);
  /** 上次保存没有明确结果，锁住页面避免重复收发 */
  const blocked = ref(false);
  const submitError = ref('');
  /** 刚保存成功一张 */
  const saved = ref(false);
  const draftDisabled = computed(() => !canEdit.value || loading.value || submitting.value || blocked.value);

  const source = useTransferCatalogs({ rows, options, categories });
  const { loadCategory, loadRowMaterial } = source;

  const rowError = (row: TransferRow) =>
    transferRowError(row, { categories: categories.value, options: options.value });
  const hasField = (row: TransferRow, key: string) => rowHasField(row, key, categories.value);

  const firstError = computed(() => {
    const index = rows.value.findIndex(row => rowError(row));
    return index < 0 ? '' : `第 ${index + 1} 行：${rowError(rows.value[index])}`;
  });
  const validationHint = computed(() => {
    if (!/^\d{4}-\d{2}-\d{2}$/.test(form.transferDate)) return '请填写收发日期。';
    if (form.transferDate > localToday()) return '收发日期不能晚于今天。';
    if (!form.remark.trim()) return '请填写备注。';
    return firstError.value;
  });
  const ready = computed(() => !draftDisabled.value && !validationHint.value);

  const { markSaved } = useUnsavedChanges(
    () => [
      form.remark,
      rows.value.map(row => [row.catalogId, row.attributes, row.color, row.zoneId, row.quantity, row.rawLength])
    ],
    () => !loading.value
  );

  function chooseMaterial(row: TransferRow, value: string): Promise<void> {
    return draftDisabled.value ? Promise.resolve() : loadRowMaterial(row, value);
  }

  function chooseColor(row: TransferRow, id: string) {
    if (draftDisabled.value) return;
    setColor(
      row,
      colorRows(row).find(item => item.id === id)
    );
  }

  /** 换形状后原规格不适用就清掉，只剩一种规格时直接带出 */
  function attributeChanged(row: TransferRow, key: string) {
    if (draftDisabled.value || key !== 'shape') return;
    const sizes = valuesFor(row, 'section_size');
    if (!sizes.includes(row.attributes.section_size || '')) {
      row.attributes.section_size = sizes.length === 1 ? sizes[0] : '';
    }
  }

  function warehouseChanged(row: TransferRow) {
    if (!draftDisabled.value) source.settleZone(row);
  }

  function sectionChanged(value: SampleMaterialCategory) {
    if (draftDisabled.value) return;
    sectionFilter.value = value;
    rows.value = [createRow(value)];
    submitError.value = '';
    loadCategory(value);
  }

  /** 换分区会清空明细，已经填过就先问 */
  async function chooseSection(value: SampleMaterialCategory) {
    if (draftDisabled.value || value === sectionFilter.value) return;
    const filled = rows.value.filter(row => row.catalogId || row.quantity || row.rawLength).length;
    if (filled) {
      const confirmed = await ElMessageBox.confirm(
        `${CATEGORY_LABELS[sectionFilter.value]}里填的 ${filled} 行还没保存，换到${CATEGORY_LABELS[value]}后会清空。`,
        '明细还没保存',
        { type: 'warning', confirmButtonText: '清空，换分区', cancelButtonText: '留在这里' }
      ).catch(() => false);
      if (!confirmed) return;
    }
    sectionChanged(value);
  }

  const canAddRow = computed(() => !draftDisabled.value && rows.value.length < MAX_ROWS);

  function addRow() {
    if (!canAddRow.value) return;
    rows.value.push(createRow(sectionFilter.value));
    loadCategory(sectionFilter.value);
  }

  function removeRow(row: TransferRow) {
    if (draftDisabled.value || rows.value.length <= 1) return;
    rows.value = rows.value.filter(item => item.key !== row.key);
  }

  function copyRow(row: TransferRow) {
    if (!canAddRow.value || row.selectionLoading) return;
    rows.value.splice(rows.value.findIndex(item => item.key === row.key) + 1, 0, duplicateRow(row));
    loadCategory(row.category);
  }

  async function loadPageOptions() {
    if (draftDisabled.value) return;
    loading.value = true;
    source.resetCatalogs();
    try {
      const [receiving, catalogsData] = await Promise.all([
        fetchMaterialReceivingOptions(),
        fetchInboundMaterialOptions()
      ]);
      // 半成品仓、成品仓不收原材料；旧仓库没有类型时仍可选
      const warehouses = receiving.warehouses.filter(
        item => !item.warehouse_type || item.warehouse_type === 'MATERIAL'
      );
      const ids = new Set(warehouses.map(item => item.id));
      options.value = { warehouses, zones: receiving.zones.filter(item => ids.has(item.warehouse)) };
      catalogOptions.value = catalogsData;
      const filledRows = rows.value.filter(row => row.catalogId);
      await Promise.all([
        ...sections.map(loadCategory),
        ...filledRows.map(row => loadRowMaterial(row, row.catalogId, true))
      ]);
    } catch (error) {
      if (!isCancel(error)) ElMessage.error(apiErrorMessage(error, { fallback: '材料收发资料加载失败，请刷新重试。' }));
    } finally {
      loading.value = false;
    }
  }

  function payload(): MaterialTransferPayload {
    return {
      client_request_id: createClientUuid(),
      direction: direction.value,
      transfer_date: form.transferDate,
      remark: form.remark.trim(),
      items: rows.value.map(row => ({
        material_catalog_id: row.catalogId,
        material_selection: materialSelection(row, categories.value),
        zone_id: row.zoneId,
        ...(row.category === 'tube'
          ? { raw_bar_count: row.quantity, raw_bar_length_m: tubeLengthMeters(row) }
          : { quantity: row.quantity })
      }))
    };
  }

  async function submit() {
    if (!ready.value) {
      ElMessage.warning(validationHint.value || '请填写收发日期、备注和完整明细。');
      return;
    }
    submitting.value = true;
    submitError.value = '';
    saved.value = false;
    const submitted = payload();
    try {
      const record = await createMaterialTransfer(submitted);
      ElMessage.success(`${submitted.direction === 'IN' ? '入库' : '出库'}已保存，单号 ${record.transfer_number}`);
      rows.value = [createRow(sectionFilter.value)];
      form.remark = '';
      submitted.items.forEach(item => source.forgetMaterial(item.material_catalog_id));
      markSaved();
      saved.value = true;
    } catch (error) {
      submitError.value = apiErrorMessage(error, { fallback: SAVE_FAILED });
      ElMessage.error(submitError.value);
      const status = (error as { response?: { status?: number } }).response?.status;
      // 没有回应或服务器出错时，单据可能已经保存
      if (!status || status >= 500) blocked.value = true;
    } finally {
      submitting.value = false;
    }
  }

  onMounted(loadPageOptions);
  onBeforeUnmount(source.resetCatalogs);

  return {
    ...source,
    canEdit,
    operatorName,
    direction,
    sectionFilter,
    form,
    rows,
    options,
    catalogOptions,
    categories,
    loading,
    submitting,
    blocked,
    submitError,
    saved,
    validationHint,
    draftDisabled,
    canAddRow,
    firstError,
    ready,
    rowError,
    hasField,
    valuesFor,
    unitsFor,
    chooseMaterial,
    chooseColor,
    attributeChanged,
    warehouseChanged,
    sectionChanged,
    chooseSection,
    addRow,
    removeRow,
    copyRow,
    loadPageOptions,
    submit
  };
}

export type TransferForm = ReturnType<typeof useTransferForm>;

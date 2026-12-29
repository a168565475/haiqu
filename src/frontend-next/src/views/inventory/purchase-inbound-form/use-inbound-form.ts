import { computed, onBeforeUnmount, onMounted, reactive, ref } from 'vue';
import { useRouter } from 'vue-router';
import { ElMessage, ElMessageBox } from 'element-plus';
import { CanceledError, isCancel } from 'axios';
import { moveDeliveryPlace } from '@/api/inventory';
import { useIdentityOwnedStorage } from '@/composables/useIdentityOwnedStorage';
import { useUnsavedChanges } from '@/hooks/use-unsaved-changes';
import { receiptMaterialTables } from '@/utils/receiptMaterialTables';
import { useAuthStore } from '@/stores/auth';
import type { DeliveryReceivingResult } from '@/types/inventory';
import { localToday, validDate } from './receiving-date';
import { hasArrivalQuantity, missingOverReceiptRemark, validQuantity } from './receiving-line';
import type { ReceivingLine, ReceivingRow } from './receiving-line';
import { asRecord, remarkOf, restoreRow } from './receiving-restore';
import { materialTitle } from './receiving-text';
import { receivingErrorMessage } from './request-error';
import { remainingOf, useReceivingPick } from './use-receiving-pick';
import type { PickBy } from './use-receiving-pick';
import { useReceivingSource } from './use-receiving-source';
import type { LoadedLines } from './use-receiving-source';
import { useReceivingSubmit } from './use-receiving-submit';
import { useSharedSupplier } from './use-shared-supplier';
import { useReceivingZones } from './use-receiving-zones';

const MAX_LINES = 100;
const noPlace = { warehouseId: '', zoneId: '' };

/** 收货时改成以后都放别处的一样料 */
export interface MovedPlace {
  line: ReceivingLine;
  name: string;
  from: string;
  to: string;
  /** 转到了哪里，如“包材仓 / 四楼” */
  label: string;
}

/** 一车货一张表：各类材料收了几样，一句话说完 */
function deliverySummary(result: DeliveryReceivingResult | undefined): string {
  const sections = result?.sections ?? [];
  if (!sections.length) return '已入库 · 待质检。';
  const parts = sections.map(item => `${item.material_section_display} ${item.line_count} 样`);
  const receipts = sections.reduce((total, item) => total + item.inbound_numbers.length, 0);
  return `已入库 · 待质检：${parts.join('、')}，共生成 ${receipts} 张入库单。`;
}

/** 采购单收货和按任务收货共用的填写页 */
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
  const materialSectionLabel = ref('');
  const receivingVersion = ref('');
  const rows = ref<ReceivingRow[]>([]);
  const pick = useReceivingPick(directDetails, options);
  const shared = useSharedSupplier();
  const form = reactive({ inboundDate: localToday(), remark: '' });

  const owned = useIdentityOwnedStorage({
    storage: 'local',
    key: uid => `${draftKey.value}:user:${uid}`,
    legacyKeys: () => [draftKey.value]
  });
  let draftRaw: string | null = null;
  let disposed = false;
  /** 草稿里选的材料只在第一次打开时带回，之后以页面上选的为准 */
  let pickRestored = false;

  function assertCurrent() {
    owned.assertCurrent();
    if (disposed) throw new CanceledError('页面已关闭');
  }

  /** 勾上的才入库；打样单必须整单收 */
  const selectedRows = computed(() => (isSample.value ? rows.value : rows.value.filter(row => row.included)));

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
    isCurrent: owned.isCurrent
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

  const validSupplier = (row: ReceivingRow) => !isDirect || pick.canSupply(row.line, row.supplierId);

  /** 这一行比这家订的还多：多出来的记成没下采购单的到货 */
  function overOrdered(row: ReceivingRow): string {
    if (!isDirect) return '';
    const remaining = remainingOf(row.line, row.supplierId);
    const extra = Number(row.receivedQuantity) - Number(remaining);
    if (!remaining || !Number.isFinite(extra) || extra <= 0) return '';
    return `${Number(extra.toFixed(4))} ${row.quantityInputUnit}`;
  }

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
    // 按任务收货和打样单靠版本号防止按旧明细收货；采购单靠逐行的剩余量核对
    if (isDirect) return Boolean(directDetails.value && receivingVersion.value);
    return Boolean(selectedOrder.value) && (!isSample.value || Boolean(receivingVersion.value));
  });
  const readyToSubmit = computed(() => {
    if (!canReceive.value || locked.value || loadError.value || !sourceReady.value) return false;
    const count = selectedRows.value.length;
    return validDate(form.inboundDate) && count > 0 && count <= MAX_LINES && unfinishedCount.value === 0;
  });

  const canPickRows = computed(() => !locked.value && !isSample.value);
  /** 全选只管填了数量或还有货没到的；已到齐、没下单的，和不知道是不是这一层的，要收就在那一行单独勾 */
  function selectable(targets: ReceivingRow[]) {
    if (!isDirect) return targets;
    const own = targets.filter(row => !pick.unplacedHere(row.line));
    const waiting = own.filter(row => hasArrivalQuantity(row) || remainingOf(row.line, row.supplierId));
    return waiting.length ? waiting : own;
  }
  /** 只看一层时，没设过位置的料勾上了，就是放在这一层 */
  function include(row: ReceivingRow, included: boolean) {
    row.included = included;
    if (included && pick.unplacedHere(row.line) && !zones.validRowZone(row)) {
      zones.setRowPlace(row, pick.floorZone(row.line));
    }
  }
  /** 去掉勾时填过的都留着；勾上时没填数量的，带出还没到的 */
  function setIncluded(row: ReceivingRow, included: boolean) {
    if (!canPickRows.value) return;
    include(row, included);
    if (isDirect && included && !hasArrivalQuantity(row)) row.receivedQuantity = remainingOf(row.line, row.supplierId);
  }
  function setSelected(targets: ReceivingRow[], selected: boolean) {
    (selected ? selectable(targets) : targets).forEach(row => setIncluded(row, selected));
  }
  function selection(targets: ReceivingRow[]) {
    const own = selectable(targets);
    const all = own.length > 0 && (isSample.value || own.every(row => row.included));
    return { all, some: !all && targets.some(row => row.included), none: !own.length };
  }
  const allSelected = computed({
    get: () => selection(rows.value).all,
    set: (value: boolean) => setSelected(rows.value, value)
  });
  /** 按任务收货：填了数量就是到了，清掉就是没到 */
  function enterQuantity(row: ReceivingRow, value: string) {
    row.receivedQuantity = value;
    if (isDirect) include(row, hasArrivalQuantity(row));
  }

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

  /** 填过的带回；没填过的，供应商和还没到的数量按采购单带出 */
  function buildRows(lines: ReceivingLine[], savedRows: Record<string, unknown>) {
    rows.value = lines.map(line => {
      const saved = asRecord(savedRows[line.id]);
      const row = restoreRow(line, saved, mode.value);
      // 位置是当时自动带出的，后来品名改放别处了，就跟着换
      const place = saved.place ?? asRecord(saved.line).suggested_zone_id;
      if (place && place === row.zoneId && place !== line.suggested_zone_id) Object.assign(row, noPlace);
      if (isDirect) {
        if (!saved.supplierId || !pick.canSupply(line, row.supplierId)) row.supplierId = pick.defaultSupplier(line);
        if (saved.receivedQuantity === undefined) row.receivedQuantity = remainingOf(line, row.supplierId);
        row.included ??= hasArrivalQuantity(row) && !pick.unplacedHere(line);
      }
      zones.settleRowZone(row);
      return row;
    });
    zones.settleBulkCategory();
  }

  /** 选好材料或供应商：两次都选中的物料，填过的内容留着 */
  function applyPick(by: PickBy, keys: string[], floor = '') {
    if (!isDirect || locked.value) return;
    // 按供应商选时，供应商以这次选的为准
    const kept = by === pick.by.value && by === 'MATERIAL' ? asRecord(currentInput()?.rows) : {};
    if (floor !== pick.floor.value) {
      // 没设过位置的在哪层都列着，换了楼层就重新勾，不把上一层的位置带过来
      rows.value
        .filter(({ line }) => pick.hasFloors(line) && !pick.floorOf(line))
        .forEach(({ line }) => Reflect.deleteProperty(kept, line.id));
    }
    pick.choose(by, keys, floor);
    buildRows(pick.pickedLines.value, kept);
  }

  /** 这次收货时转到别处的料；留在页面上，让人知道这样料去哪了，转错了能改回来 */
  const movedPlaces = ref<MovedPlace[]>([]);

  /** 品名改放别处：这张单上同一个品名的几行一起换 */
  async function movePlace(line: ReceivingLine, zoneId: string) {
    loading.value = true;
    try {
      const moved = await moveDeliveryPlace({
        production_task_id: sourceId.value,
        line_keys: [line.id],
        zone_id: zoneId
      });
      assertCurrent();
      const keys = new Set(moved.line_keys);
      const place = { suggested_zone_id: moved.zone_id, suggested_warehouse_id: moved.warehouse_id };
      const details = directDetails.value!;
      const lines = details.lines.map(item => (keys.has(item.id) ? { ...item, ...place } : item));
      directDetails.value = { ...details, lines };
      buildRows(pick.pickedLines.value, asRecord(currentInput()?.rows));
      return true;
    } catch (error) {
      if (isCancel(error) || !owned.isCurrent() || disposed) return false;
      ElMessage.error(receivingErrorMessage(error, '没有改成，请刷新后重试。'));
      return false;
    } finally {
      if (owned.isCurrent()) loading.value = false;
    }
  }

  /** 改存放位置。平时有固定位置的分楼层的料，问清楚是以后都放那里，还是只有这次 */
  async function changePlace(row: ReceivingRow, zoneId: string) {
    const { line } = row;
    const from = line.suggested_zone_id;
    const usual = line.material_catalog_id && pick.hasFloors(line) && pick.floorOf(line);
    if (!from || !usual || from === zoneId) {
      zones.setRowPlace(row, zoneId);
      return;
    }
    const floor = options.value.zones.find(zone => zone.id === zoneId)?.zone_name;
    const label = zones.placeLabel(zoneId);
    const always = await ElMessageBox.confirm(
      `「${materialTitle(line)}」平时放${zones.placeLabel(from)}，现在改到${label}。以后都放那里的话，别的任务单也一起改。`,
      '改放别处',
      { confirmButtonText: `以后都放${floor}`, cancelButtonText: '只这次', distinguishCancelAndClose: true }
    ).then(
      () => true,
      (action: unknown) => (action === 'cancel' ? false : undefined)
    );
    if (always === undefined || locked.value) return;
    if (!always) {
      zones.setRowPlace(row, zoneId);
      return;
    }
    // 这一行先跟着平时的位置，转过去以后一起换
    zones.setRowPlace(row, from);
    if (!(await movePlace(line, zoneId))) return;
    // 同一样料转了几次，只记最早是从哪转走的
    const earlier = movedPlaces.value.find(item => item.line.id === line.id);
    const others = movedPlaces.value.filter(item => item !== earlier);
    const origin = earlier?.from ?? from;
    movedPlaces.value =
      origin === zoneId ? others : [...others, { line, from: origin, to: zoneId, name: materialTitle(line), label }];
  }
  /** 转错了，改回原来的地方 */
  async function undoMove(moved: MovedPlace) {
    if (locked.value || !(await movePlace(moved.line, moved.from))) return;
    movedPlaces.value = movedPlaces.value.filter(item => item !== moved);
  }

  /** 换了供应商：数量还是带出来的那个数，就换成这一家还没到的；自己填过的不动 */
  function setRowSupplier(row: ReceivingRow, supplierId: string) {
    const had = hasArrivalQuantity(row);
    const untouched = !had || row.receivedQuantity === remainingOf(row.line, row.supplierId);
    row.supplierId = supplierId;
    if (untouched) row.receivedQuantity = remainingOf(row.line, supplierId);
    if (had !== hasArrivalQuantity(row)) include(row, !had);
  }

  /** 没下单的几样是同一家送的，一次选好 */
  function setUnorderedSupplier(supplierId: string) {
    if (locked.value || !supplierId) return;
    const targets = pick.unorderedRows(rows.value).filter(row => pick.canSupply(row.line, supplierId));
    targets.forEach(row => setRowSupplier(row, supplierId));
    shared.rejoinSuppliers(targets);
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
    if (!isDirect) {
      buildRows(response.data, asRecord(draft.rows));
      return;
    }
    if (!pickRestored) pick.restore(draft);
    pickRestored = true;
    pick.settle();
    buildRows(pick.pickedLines.value, asRecord(draft.rows));
  }

  async function loadBase() {
    if (!owned.isCurrent()) {
      loadError.value = '身份尚未核验或已变化，请核验身份后重新打开本页。';
      return;
    }
    if (locked.value || !canReceive.value) return;
    loading.value = true;
    loadError.value = '';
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
      ...(isDirect ? pick.draft() : {}),
      rows: Object.fromEntries(
        rows.value.map(row => [
          row.line.id,
          {
            included: row.included,
            ...(isDirect ? { supplierId: row.supplierId, place: row.line.suggested_zone_id } : {}),
            receivedQuantity: row.receivedQuantity,
            quantityInputUnit: row.quantityInputUnit,
            warehouseId: row.warehouseId,
            zoneId: row.zoneId,
            remark: row.remark
          }
        ])
      )
    };
  }
  const { markSaved } = useUnsavedChanges(draftContent, () => !loading.value && rows.value.length > 0);

  function saveDraft() {
    if (locked.value || !canReceive.value) return;
    if (!sourceId.value || !rows.value.length) {
      ElMessage.warning(isDirect ? '请先选择材料。' : '请先选择有待收货明细的采购单。');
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
    if (isSample.value) ElMessage.success('样品采购材料已全部入库。');
    else if (isDirect) ElMessage.success({ message: deliverySummary(submission.deliveryResult.value), duration: 6000 });
    else ElMessage.success('已入库 · 待质检。待检批次可在「品质检验」查看。');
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
    ...shared,
    canReceive,
    loading,
    submitting,
    loadError,
    materialSectionLabel,
    rows,
    form,
    receiptCreated,
    locked,
    isCurrent: owned.isCurrent,
    selectedRows,
    pick,
    applyPick,
    changePlace,
    movedPlaces,
    undoMove,
    setRowSupplier,
    setUnorderedSupplier,
    overOrdered,
    validSupplier,
    readyRow,
    materialTables,
    allRowsByRoots,
    zoneReadyCount,
    unfinishedCount,
    readyToSubmit,
    allSelected,
    selection,
    setIncluded,
    setSelected,
    enterQuantity,
    loadBase,
    saveDraft,
    submitReceiving
  };
}

export type InboundForm = ReturnType<typeof useInboundForm>;

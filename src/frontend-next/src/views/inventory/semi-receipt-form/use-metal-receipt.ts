import { computed, onBeforeUnmount, onMounted, ref } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import { ElMessage } from 'element-plus';
import { isAxiosError, isCancel } from 'axios';
import { confirmInternalReceipt, fetchMetalReceiptPreview, findInternalReceipt } from '@/api/internalReceipts';
import { useIdentityOwnedStorage } from '@/composables/useIdentityOwnedStorage';
import { useReceiptSets } from '@/composables/useReceiptSets';
import { useUnsavedChanges } from '@/hooks/use-unsaved-changes';
import { metalReceiptPendingKey } from '@/utils/metalReceipt';
import { canOpenPage } from '@/router/pageAccess';
import { useAuthStore } from '@/stores/auth';
import type { InternalReceiptResult, MetalReceiptPreview, MetalReceiptSource } from '@/types/internalReceipt';
import {
  capacity,
  confirmColumns as dialogColumns,
  errorText,
  format,
  metalColumns,
  missingReason,
  receiptRow,
  validPending,
  wholeQuantity
} from './metal-receipt-view';
import type { PendingReceipt, ReceiptRow } from './metal-receipt-view';

const conflictMessage = '原请求编号的保存内容与本次内容不一致，已保留原请求，请先核对入库记录。';

function warn(message: string) {
  ElMessage.closeAll();
  ElMessage.warning({ message, duration: 4500 });
}

function responseOf(cause: unknown) {
  if (!isAxiosError(cause)) return { status: undefined, code: undefined };
  return { status: cause.response?.status, code: cause.response?.data?.error?.code as string | undefined };
}

export function useMetalReceipt(props: { warehouseDirect?: boolean }) {
  const route = useRoute();
  const router = useRouter();
  const auth = useAuthStore();
  const source: MetalReceiptSource =
    typeof route.query.production_task_id === 'string'
      ? { production_task_id: route.query.production_task_id }
      : { schedule_product_id: String(route.query.schedule_product_id || '') };
  const wholeTask = Boolean(source.production_task_id);
  const matchesSource = (value: MetalReceiptSource) =>
    value.production_task_id === source.production_task_id && value.schedule_product_id === source.schedule_product_id;

  const preview = ref<MetalReceiptPreview | null>(null);
  const rows = ref<ReceiptRow[]>([]);
  const loading = ref(true);
  const saving = ref(false);
  /** 刚成功交上去一张 */
  const submitted = ref(false);
  const error = ref('');
  const forbidden = ref(false);
  const storageError = ref(false);
  const receiptDate = ref('');
  const remark = ref('');
  const zoneId = ref('');
  const zone = computed(() => preview.value?.zones.find(item => item.id === zoneId.value));
  const pending = ref<PendingReceipt | null>(null);
  const dialog = ref('');
  const selectedPart = ref<ReceiptRow | null>(null);
  let pendingRaw: string | null = null;
  let loadVersion = 0;
  let disposed = false;

  // 历史无主键只做存在检测，所有新记录按已核验的 user.id 隔离。
  const pendingKey = metalReceiptPendingKey(source, props.warehouseDirect);
  const owned = useIdentityOwnedStorage({ storage: 'session', key: pendingKey, legacyKeys: [pendingKey] });

  function blockStorage(message: string) {
    storageError.value = true;
    loading.value = false;
    error.value = message;
    return false;
  }

  function checkStorage(): boolean {
    if (!owned.isCurrent()) return blockStorage('身份尚未核验或已变化，请核验身份后重新打开本页。');
    try {
      if (owned.legacyExists()) {
        return blockStorage(
          '发现历史无主待核对记录，已原样隔离保留并暂停新提交。请联系管理员人工核对，不能认领或删除后重试。'
        );
      }
      return !storageError.value;
    } catch {
      return blockStorage('本地待核对请求记录无法读取，已暂停新入库，请联系管理员人工核对。');
    }
  }

  const canReceive = computed(() =>
    props.warehouseDirect
      ? canOpenPage('direct-semi-receipt', auth)
      : Boolean(auth.user?.is_superuser) ||
        (auth.hasPermission('inventory.add_internalsemifinishedreceipt') &&
          auth.hasPermission('inventory.view_internalsemifinishedreceipt'))
  );
  const pageBlockers = computed(() => preview.value?.metal_processing.blockers || []);
  const futureBlockers = computed(() => preview.value?.metal_processing.future_blockers || []);
  const processingUnavailable = computed(() => [
    ...new Set(rows.value.map(row => row.processing_not_enabled_reason).filter(Boolean) as string[])
  ]);
  const formLocked = computed(
    () =>
      !owned.isCurrent() ||
      loading.value ||
      saving.value ||
      Boolean(pending.value) ||
      storageError.value ||
      !canReceive.value ||
      forbidden.value ||
      Boolean(error.value) ||
      Boolean(pageBlockers.value.length) ||
      Boolean(futureBlockers.value.length)
  );
  const showForm = computed(() => Boolean(preview.value) && !loading.value && !forbidden.value && canReceive.value);
  const entered = computed(() => rows.value.filter(row => (wholeQuantity(row.quantity) || 0) > 0));
  const total = computed(() => entered.value.reduce((sum, row) => sum + (wholeQuantity(row.quantity) || 0), 0));
  const info = computed(() => [
    { label: '生产任务单号', value: preview.value?.production_order },
    { label: '产品名称', value: preview.value?.product },
    { label: '工序', value: '金工' },
    {
      label: '订单数量',
      value:
        preview.value?.order_quantity_display ||
        (preview.value ? `${format(preview.value.order_quantity)} ${preview.value.product_unit}` : '')
    },
    { label: '入库来源', value: '厂内金工' }
  ]);
  const usageUnit = computed(() => preview.value?.product_unit || (wholeTask ? '' : '把'));
  const { workspace, setCount, setError, canFillSets, changeSets, focusEntry } = useReceiptSets(
    rows,
    row => Boolean(usageUnit.value) && capacity(row) > 0,
    row => row.quantity,
    (row, value) => {
      row.quantity = value;
    }
  );
  const overLimit = (row: ReceiptRow) => Number(row.quantity) > capacity(row);
  const hasExcess = computed(() => rows.value.some(overLimit));
  const columns = computed(() => metalColumns(wholeTask, usageUnit.value));
  const confirmColumns = dialogColumns(wholeTask);
  const rowDisabled = (row: ReceiptRow) => formLocked.value || capacity(row) <= 0;

  // 待核对的内容已存在浏览器里，关掉页签也不会丢，不算没保存
  const { markSaved } = useUnsavedChanges(() =>
    pending.value ? [] : [entered.value.map(row => [row.id, row.quantity]), remark.value]
  );

  function validQuantity(row: ReceiptRow): boolean {
    const quantity = wholeQuantity(row.quantity);
    if (quantity === null) {
      warn(`${row.part}：请填写整数支数，不支持负数、小数或文字。`);
      return false;
    }
    if (quantity > 0 && !row.metal_processing.basis_ready) {
      warn(`${row.part}：${missingReason(row)}`);
      return false;
    }
    if (quantity > capacity(row)) {
      warn(`${row.part}：本次最多可入 ${format(capacity(row))} 支。`);
      return false;
    }
    return true;
  }

  function validate(): boolean {
    if (formLocked.value || setError.value) return false;
    if (!rows.value.every(validQuantity)) return false;
    if (!entered.value.length) {
      warn('请至少填写一项大于 0 的本次入库数量。');
      return false;
    }
    if (!receiptDate.value) {
      warn('请选择收货日期。');
      return false;
    }
    if (props.warehouseDirect && !zone.value) {
      warn('请选择入库仓库和库区。');
      return false;
    }
    return true;
  }

  function openBasis(row: ReceiptRow) {
    selectedPart.value = row;
    dialog.value = 'basis';
  }

  function clearQuantities() {
    setCount.value = '';
    for (const row of rows.value) row.quantity = '';
  }

  function reset() {
    if (formLocked.value) return;
    clearQuantities();
    ElMessage.closeAll();
  }

  function closeDialog(value: boolean) {
    if (!value && !saving.value) dialog.value = '';
  }

  function checkPreview(data: MetalReceiptPreview) {
    if (!data.metal_processing) throw new Error('当前环境尚未启用新版金工入库，缺少加工数量依据，暂不可办理。');
    if (data.plan_category !== 'METAL' || !matchesSource(data) || data.lines.some(line => !line.metal_processing)) {
      throw new Error('入库接口未提供当前金工计划的完整数量依据，请刷新后重试。');
    }
  }

  async function load(preserve = true) {
    if (!checkStorage()) return;
    if (!source.schedule_product_id && !source.production_task_id) {
      error.value = '缺少金工计划，请从作业计划进入半成品入库。';
      loading.value = false;
      return;
    }
    if (!canReceive.value) {
      forbidden.value = true;
      loading.value = false;
      return;
    }
    loadVersion += 1;
    const version = loadVersion;
    const outdated = () => !owned.isCurrent() || disposed || version !== loadVersion;
    const quantities = new Map(preserve ? rows.value.map(row => [row.bom_line_id, row.quantity]) : []);
    loading.value = true;
    error.value = '';
    forbidden.value = false;
    try {
      owned.assertCurrent();
      const data = props.warehouseDirect
        ? await fetchMetalReceiptPreview(source, true)
        : await fetchMetalReceiptPreview(source);
      owned.assertCurrent();
      if (outdated()) return;
      checkPreview(data);
      preview.value = data;
      setCount.value = '';
      const pendingLines = new Map(pending.value?.payload.lines.map(line => [line.bom_line_id, line.quantity]));
      rows.value = data.lines.map(line =>
        receiptRow(line, String(pendingLines.get(line.bom_line_id) ?? quantities.get(line.bom_line_id) ?? ''))
      );
      if (!receiptDate.value) receiptDate.value = data.receipt_date;
    } catch (cause) {
      if (isCancel(cause) || outdated()) return;
      forbidden.value = responseOf(cause).status === 403;
      error.value = errorText(cause, '入库资料读取失败，请重试。');
    } finally {
      if (!outdated()) loading.value = false;
    }
  }

  function clearPending(): boolean {
    try {
      owned.assertCurrent();
      if (pendingRaw === null || !owned.removeIfUnchanged(pendingRaw)) throw new Error('pending changed');
      pending.value = null;
      pendingRaw = null;
      return true;
    } catch {
      storageError.value = true;
      error.value = '浏览器无法更新待核对请求记录，请先确认本次入库结果，暂勿再次提交。';
      return false;
    }
  }

  function pendingUnchanged(): boolean {
    if (owned.read() === pendingRaw) return true;
    storageError.value = true;
    error.value = '待核对请求记录已变化，请重新打开本页并联系管理员人工核对。';
    return false;
  }

  async function saved(result: InternalReceiptResult) {
    owned.assertCurrent();
    if (!clearPending()) return;
    dialog.value = '';
    ElMessage.success({
      message: `${props.warehouseDirect ? '已入库' : '已提交待入库'}，单号：${result.receipt_number}`,
      duration: 4500
    });
    clearQuantities();
    markSaved();
    submitted.value = true;
    if (props.warehouseDirect) router.push({ name: 'semi-receipt-records' });
    await load(false);
  }

  /** 同一编号的内容与服务器已存的不一致：保留原请求并标记，之后不再自动重发 */
  function keepConflict(original: PendingReceipt) {
    original.conflict = true;
    try {
      if (owned.read() !== pendingRaw) throw new Error('pending changed');
      const raw = JSON.stringify(original);
      owned.write(raw);
      pendingRaw = raw;
    } catch {
      storageError.value = true;
    }
    error.value = conflictMessage;
    warn(error.value);
  }

  async function handleRejected(cause: unknown, status: number) {
    if (!clearPending()) return;
    dialog.value = '';
    if (status === 412 || status === 428) {
      await load(true);
      if (owned.isCurrent()) warn('数量依据已变化，已重新读取当前额度，请重新核对后确认入库。');
      return;
    }
    const message = errorText(cause, '未能入库，请检查填写内容。');
    if (status === 403 || status === 404) {
      error.value = message;
      forbidden.value = status === 403;
    }
    warn(message);
  }

  async function handleFailure(cause: unknown, original: PendingReceipt, recovering: boolean) {
    const { status, code } = responseOf(cause);
    if (status === 409 && ['RECEIPT_REQUEST_DELETED', 'DATABASE_MIGRATION_REQUIRED'].includes(code ?? '')) {
      if (!clearPending()) return;
      dialog.value = '';
      error.value = '';
      warn(errorText(cause, '本次待入库记录已删除，不能重复提交；如需重新入库，请重新填写。'));
      return;
    }
    if (status === 409) {
      dialog.value = '';
      keepConflict(original);
      return;
    }
    // 原请求结果不明时，权限或参数校验可先于幂等回查拒绝，不能据此抹掉原请求。
    if (recovering && status && [400, 403, 404].includes(status)) {
      dialog.value = '';
      error.value = `原提交结果仍待核对：${errorText(cause, '暂时无法核对原入库请求。')}`;
      warn(error.value);
      return;
    }
    if (status && [400, 403, 404, 412, 428].includes(status)) {
      await handleRejected(cause, status);
      return;
    }
    // 网络中断和超时不能当作未保存，先按原请求编号回查，不自动重复写入。
    dialog.value = '';
    await recoverPending(false);
  }

  async function postPending(recovering = false) {
    const original = pending.value;
    if (!original || !checkStorage()) return;
    try {
      owned.assertCurrent();
      if (!pendingUnchanged()) return;
      const result = props.warehouseDirect
        ? await confirmInternalReceipt(original.payload, original.etag, true)
        : await confirmInternalReceipt(original.payload, original.etag);
      owned.assertCurrent();
      await saved(result);
    } catch (cause) {
      if (isCancel(cause) || !owned.isCurrent()) return;
      await handleFailure(cause, original, recovering);
    }
  }

  async function recoverPending(allowRetry: boolean) {
    if (!pending.value || !checkStorage()) return;
    if (pending.value.conflict) {
      error.value = conflictMessage;
      return;
    }
    try {
      owned.assertCurrent();
      if (!pendingUnchanged()) return;
      const requestId = pending.value.payload.request_id;
      const result = props.warehouseDirect
        ? await findInternalReceipt(requestId, true)
        : await findInternalReceipt(requestId);
      owned.assertCurrent();
      await saved(result);
    } catch (cause) {
      if (isCancel(cause) || !owned.isCurrent()) return;
      if (allowRetry && responseOf(cause).status === 404) {
        await postPending(true);
        return;
      }
      error.value = '';
      warn(errorText(cause, '提交结果尚未确认，请点击“核对本次提交”，避免重复入库。'));
    }
  }

  function createPending(): boolean {
    if (!validate() || !preview.value) return false;
    try {
      if (owned.read() !== null) {
        warn('已有待核对请求，请刷新本页核对原提交结果。');
        return false;
      }
      const original: PendingReceipt = {
        etag: preview.value.etag,
        payload: {
          request_id: crypto.randomUUID(),
          ...source,
          plan_category: 'METAL',
          ...(props.warehouseDirect ? { zone_id: zoneId.value } : {}),
          receipt_date: receiptDate.value,
          remark: remark.value.trim(),
          lines: entered.value.map(row => ({
            bom_line_id: row.bom_line_id,
            quantity: String(wholeQuantity(row.quantity))
          }))
        }
      };
      const raw = JSON.stringify(original);
      owned.write(raw);
      pendingRaw = raw;
      pending.value = original;
      return true;
    } catch {
      warn('浏览器无法保存请求编号，本次尚未提交。请允许本站会话存储后重试。');
      return false;
    }
  }

  async function runSaving(action: () => Promise<void>) {
    saving.value = true;
    try {
      await action();
    } finally {
      if (owned.isCurrent()) saving.value = false;
    }
  }

  async function save() {
    if (!checkStorage() || saving.value || storageError.value || !canReceive.value) return;
    if (pending.value?.conflict) {
      warn(conflictMessage);
      return;
    }
    const retrying = Boolean(pending.value);
    if (!retrying && !createPending()) return;
    error.value = '';
    submitted.value = false;
    await runSaving(() => (retrying ? recoverPending(true) : postPending()));
  }

  function confirmReceipt() {
    if (pending.value) save();
    else if (validate()) dialog.value = 'confirm';
  }

  function restorePending(text: string) {
    pendingRaw = text;
    const original = JSON.parse(text) as PendingReceipt;
    if (!validPending(original, Boolean(props.warehouseDirect)) || !matchesSource(original.payload)) {
      throw new Error('待核对记录不完整');
    }
    const { payload } = original;
    pending.value = original;
    receiptDate.value = payload.receipt_date;
    remark.value = payload.remark;
    zoneId.value = payload.zone_id || '';
  }

  onMounted(async () => {
    if (!checkStorage()) return;
    try {
      const text = owned.read();
      if (text !== null) restorePending(text);
    } catch {
      blockStorage('本地待核对请求记录无法读取，已暂停新入库。请先核对之前的提交结果。');
      return;
    }
    await load(false);
    if (owned.isCurrent() && pending.value && canReceive.value) await runSaving(() => recoverPending(false));
    else if (!formLocked.value) await focusEntry();
  });
  onBeforeUnmount(() => {
    disposed = true;
    loadVersion += 1;
  });

  return {
    router,
    wholeTask,
    owned,
    preview,
    rows,
    loading,
    saving,
    submitted,
    error,
    forbidden,
    storageError,
    receiptDate,
    remark,
    zoneId,
    zone,
    pending,
    dialog,
    selectedPart,
    canReceive,
    pageBlockers,
    futureBlockers,
    processingUnavailable,
    formLocked,
    showForm,
    entered,
    total,
    info,
    usageUnit,
    workspace,
    setCount,
    setError,
    canFillSets,
    changeSets,
    overLimit,
    hasExcess,
    columns,
    confirmColumns,
    rowDisabled,
    validQuantity,
    openBasis,
    confirmReceipt,
    reset,
    closeDialog,
    load,
    save
  };
}

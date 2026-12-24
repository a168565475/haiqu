import { computed, nextTick, onMounted, ref, shallowReactive, watch } from 'vue';
import type { Ref } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import { ElMessage } from 'element-plus';
import type { SelectInstance } from 'element-plus';
import { AxiosError, isCancel } from 'axios';
import { confirmInternalReceipt, fetchReceiptPreview } from '@/api/internalReceipts';
import { useIdentityOwnedStorage } from '@/composables/useIdentityOwnedStorage';
import { useReceiptFocus } from '@/composables/useReceiptSets';
import {
  receiptLineUnit as lineUnit,
  receiptQuantityError as quantityError,
  receiptColorDraft
} from '@/composables/useSemiReceiptColors';
import type { ReceiptDraft } from '@/composables/useSemiReceiptColors';
import { useUnsavedChanges } from '@/hooks/use-unsaved-changes';
import {
  commonReceiptZones,
  directReceiptTitle,
  internalReceiptTitle,
  receiptPendingKey
} from '@/utils/internalReceipt';
import type { ReceiptPayload, ReceiptPreview, ReceiptProduct } from '@/types/internalReceipt';
import type SewingColorQuantities from '@/components/workshop/SewingColorQuantities.vue';
import { receiptColorOptions, receiptColumns, total } from './color-receipt-view';
import { usePiecePicker } from './use-piece-picker';

export interface ColorReceiptProps {
  choices?: ReceiptProduct[];
  sourceId?: string;
  category?: 'CUTTING' | 'SEWING';
  warehouseDirect?: boolean;
}

interface PendingRequest {
  payload: ReceiptPayload;
  etag: string;
}

interface ColorReceiptRefs {
  colorSelect: Ref<SelectInstance | undefined>;
  colorInput: Ref<InstanceType<typeof SewingColorQuantities> | undefined>;
}

function errorText(cause: unknown) {
  if (cause instanceof AxiosError) return cause.response?.data?.error?.message || '请求未完成，请重试。';
  return '页面加载失败，请重试。';
}

/** 这些回复说明服务器没有保存，可以重新填写；其他情况一律当作结果不明 */
function rejected(cause: unknown) {
  if (!(cause instanceof AxiosError) || !cause.response) return false;
  const { status, data } = cause.response;
  if ([400, 412, 428].includes(status)) return true;
  return status === 409 && ['RECEIPT_REQUEST_DELETED', 'DATABASE_MIGRATION_REQUIRED'].includes(data?.error?.code ?? '');
}

export function useColorReceipt(props: ColorReceiptProps, { colorSelect, colorInput }: ColorReceiptRefs) {
  const route = useRoute();
  const router = useRouter();
  const initialId = props.sourceId ?? String(route.query.schedule_product_id ?? '');
  const sourceCategory = props.category ?? String(route.query.plan_category);
  const title = props.warehouseDirect ? directReceiptTitle(sourceCategory) : internalReceiptTitle(sourceCategory);
  const isCutting = sourceCategory === 'CUTTING';
  const categoryLabel = isCutting ? '裁剪' : '车缝';
  const loading = ref(false);
  const saving = ref(false);
  /** 刚成功交上去一张 */
  const submitted = ref(false);
  const error = ref('');
  const previewReady = ref(false);
  const receiptDate = ref('');
  const pending = ref<PendingRequest | null>(null);

  const cache = shallowReactive(new Map<string, ReceiptDraft>());
  const stale = new Set<string>();
  const ids = ref(initialId ? [initialId] : []);
  const picking = ref([...ids.value]);
  const changed = computed(() => picking.value.join() !== ids.value.join());
  const drafts = computed(() => ids.value.flatMap(id => cache.get(id) || []));
  const preview = computed(() => drafts.value[0]?.preview ?? null);
  const multi = computed(() => ids.value.length > 1);
  const filled = computed(() => drafts.value.filter(draft => draft.entry.lines.length));
  const invalidDraft = computed(() => drafts.value.find(draft => draft.invalid));
  const entryLines = computed(() => drafts.value.flatMap(draft => draft.lines));

  const sewingZone = ref('');
  const sharedPlacement = computed(() => {
    const original = pending.value?.payload;
    // 旧请求可能已经按不同库区提交。核对时只读展示原记录，不能替换原库区。
    return (
      props.warehouseDirect && !isCutting && !original?.other_products?.some(item => item.zone_id !== original.zone_id)
    );
  });
  const sewingZones = computed(() => commonReceiptZones(drafts.value.map(draft => draft.preview.zones)));
  watch([drafts, sewingZone, sharedPlacement], ([selected, zone, shared]) => {
    if (!shared || pending.value) return;
    for (const draft of selected) draft.zoneId = zone;
  });

  const remarkId = ref(initialId);
  const remark = computed({
    get: () => cache.get(remarkId.value)?.remark || '',
    set: value => {
      const draft = cache.get(remarkId.value);
      if (draft) draft.remark = value;
    }
  });

  const colorOptions = computed(() => receiptColorOptions(props.choices || []));
  const colors = computed(
    () => new Map(ids.value.map(id => [id, colorOptions.value.find(option => option.id === id)?.name || ''] as const))
  );
  const orderCounts = computed(() => new Map(drafts.value.map(draft => [draft.id, draft.preview.order_quantity])));
  const units = computed(() => new Map(ids.value.map(id => [id, '套'])));
  const counts = computed(() => Object.fromEntries(drafts.value.map(draft => [draft.id, draft.setCount])));
  const disabledIds = computed(() => new Set(drafts.value.filter(draft => !draft.canFillSets).map(draft => draft.id)));
  const invalidColor = computed(() => colors.value.get(invalidDraft.value?.id || ''));

  const { workspace, focusEntry } = useReceiptFocus();
  function firstQuantity() {
    return workspace.value?.querySelector<HTMLInputElement>('.d1-lines tbody input:enabled') || undefined;
  }

  let pendingOwner = initialId;
  let pendingRaw: string | null = null;
  const pendingKey = () => receiptPendingKey(pendingOwner, sourceCategory, props.warehouseDirect);
  const owned = useIdentityOwnedStorage({
    storage: 'session',
    key: uid => `${pendingKey()}:user:${uid}`,
    legacyKeys: () => [pendingKey()]
  });
  const storageBlocked = ref(false);

  function blockStorage(message: string) {
    storageBlocked.value = true;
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
      return !storageBlocked.value;
    } catch {
      return blockStorage('浏览器无法读取待核对记录，请联系管理员人工核对，暂勿提交。');
    }
  }

  function consumePending(): boolean {
    try {
      if (pendingRaw === null || !owned.removeIfUnchanged(pendingRaw)) throw new Error('pending changed');
      pending.value = null;
      pendingRaw = null;
      pendingOwner = ids.value[0] || initialId;
      return true;
    } catch {
      return blockStorage('待核对记录已变化或无法更新，已保留记录并暂停提交，请联系管理员人工核对。');
    }
  }

  const locked = computed(
    () => storageBlocked.value || !owned.isCurrent() || saving.value || loading.value || Boolean(pending.value)
  );

  async function focusCounts() {
    await nextTick();
    if (locked.value || !previewReady.value || !workspace.value?.isConnected) return;
    if (multi.value && drafts.value.some(draft => draft.canFillSets && !draft.setCount)) {
      await colorInput.value?.focusEntry();
    } else await focusEntry();
  }

  const pieces = usePiecePicker({
    drafts,
    editable: () => previewReady.value && !locked.value,
    applied: focusCounts
  });
  const { pieceDraft, choicesByPiece, canPickPieces, openPieces } = pieces;

  function changeCounts(next: Record<string, string>) {
    for (const draft of drafts.value) {
      const value = next[draft.id];
      if (value !== undefined && draft.setCount !== value && draft.canFillSets) draft.changeSets(value);
    }
  }

  const quantityTotal = computed(
    () =>
      total(entryLines.value.filter(row => Number(row.quantity) > 0).map(row => [lineUnit(row), row.quantity])) || '0'
  );
  const productNames = computed(() =>
    preview.value
      ? drafts.value.map(draft => draft.preview.product)
      : props.choices?.map(row => row.product.product_name)
  );
  const info = computed(() => [
    { label: '生产任务单号', value: preview.value?.production_order || props.choices?.[0]?.task_number },
    { label: '产品名称', value: [...new Set(productNames.value)].join('、') },
    { label: '工序', value: categoryLabel },
    {
      label: '订单数量',
      value: total(
        drafts.value.map(draft => [
          props.choices?.find(row => row.id === draft.id)?.unit_name || '',
          draft.preview.order_quantity
        ])
      )
    },
    { label: '入库来源', value: `厂内${categoryLabel}` }
  ]);
  const columns = computed(() => receiptColumns(isCutting, multi.value));

  // 待核对的内容已存在浏览器里，关掉页签也不会丢，不算没保存
  useUnsavedChanges(() =>
    pending.value
      ? []
      : drafts.value
          .filter(draft => draft.entry.lines.length || draft.remark)
          .map(draft => [draft.id, draft.entry.lines, draft.remark])
  );

  function resetQuantities() {
    if (saving.value || pending.value) return;
    for (const draft of drafts.value) draft.reset();
  }

  function acceptPreview(row: ReceiptPreview) {
    const id = row.schedule_product_id;
    const payload = pending.value?.payload;
    const saved =
      payload &&
      [{ ...payload, etag: pending.value!.etag }, ...(payload.other_products || [])].find(
        entry => entry.schedule_product_id === id
      );
    const draft = receiptColorDraft(row, Boolean(props.warehouseDirect), saved, () => Boolean(pending.value));
    const previous = cache.get(id);
    if (!saved && previous) {
      draft.remark = previous.remark;
      draft.zoneId = previous.zoneId;
      draft.selectPieces(new Set(previous.lines.map(line => line.rowKey)));
    }
    cache.set(id, draft);
    stale.delete(id);
    receiptDate.value ||= row.receipt_date;
  }

  async function load(refresh = true) {
    if (!ids.value.length || !checkStorage() || loading.value) return;
    loading.value = true;
    previewReady.value = false;
    error.value = '';
    const requested = ids.value.filter(id => refresh || stale.has(id) || !cache.has(id));
    // 更新失败的款色必须重新取额度，其他款色的手填数仍保留。
    for (const id of requested) stale.add(id);
    try {
      owned.assertCurrent();
      const data = await Promise.all(
        requested.map(id =>
          props.warehouseDirect
            ? fetchReceiptPreview(id, sourceCategory, true)
            : fetchReceiptPreview(id, sourceCategory)
        )
      );
      owned.assertCurrent();
      if (data.some((row, i) => row.schedule_product_id !== requested[i] || row.plan_category !== sourceCategory)) {
        error.value = '入库预览与当前款色不符，请刷新后重试。';
        return;
      }
      data.forEach(acceptPreview);
      if (!pending.value && choicesByPiece.value.size === 1) {
        for (const draft of drafts.value) draft.selectPieces(new Set(draft.pieces.map(row => row.rowKey)));
      }
      previewReady.value = true;
    } catch (cause) {
      if (!isCancel(cause) && owned.isCurrent()) error.value = errorText(cause);
    } finally {
      if (owned.isCurrent()) loading.value = false;
    }
  }

  async function applyColors() {
    if (!changed.value || locked.value) return;
    ids.value = [...picking.value];
    if (!ids.value.includes(remarkId.value)) remarkId.value = ids.value[0] || '';
    pieceDraft.value = null;
    error.value = '';
    if (!ids.value.length) return;
    pendingOwner = ids.value[0]!;
    await load(false);
    if (!previewReady.value || locked.value) return;
    if (canPickPieces.value && drafts.value.some(draft => draft.pieces.length && !draft.pieceIds.size)) openPieces();
    else await focusCounts();
  }

  function pickColors(values: string[]) {
    if (locked.value) return;
    picking.value = values;
    // 从已收起的选择框删除标签时，不会再触发收起事件。
    if (!colorSelect.value?.expanded) applyColors();
    else if (values.length === props.choices?.length) colorSelect.value.toggleMenu();
  }

  /** 按页面从上到下的顺序找第一个没填对的地方 */
  function invalidMessage() {
    const draft = invalidDraft.value;
    if (draft) {
      if (props.warehouseDirect && draft.entry.lines.length && !draft.entry.zone_id) {
        return sharedPlacement.value
          ? '请选择入库仓库和库区。'
          : `请为${invalidColor.value || '当前款色'}选择入库仓库和库区。`;
      }
      const line = entryLines.value.find(quantityError);
      return `${line?.attributes.part_name || invalidColor.value || '当前款色'}：本次入库须为非负整数，且不能超过剩余可入数量。`;
    }
    if (!receiptDate.value) return '请选择收货日期。';
    return filled.value.length ? '' : '请至少填写一项大于 0 的本次入库数量。';
  }

  function createPending(): boolean {
    if (!preview.value || !previewReady.value) return false;
    error.value = invalidMessage();
    if (error.value) return false;
    const [head, ...others] = filled.value.map(({ entry }) => ({ ...entry, remark: entry.remark.trim() }));
    const first = head!;
    const original: PendingRequest = {
      etag: first.etag,
      payload: {
        request_id: crypto.randomUUID(),
        schedule_product_id: first.schedule_product_id,
        plan_category: preview.value.plan_category,
        receipt_date: receiptDate.value,
        remark: first.remark,
        lines: first.lines,
        ...(props.warehouseDirect ? { zone_id: first.zone_id } : {}),
        ...(others.length ? { other_products: others } : {})
      }
    };
    try {
      // 停在空白颜色也可交仓，未确认请求始终挂在实际提交的第一款下。
      for (const entry of [...others, first]) {
        pendingOwner = entry.schedule_product_id;
        if (!checkStorage() || owned.read() !== null) throw new Error('existing pending');
      }
      const raw = JSON.stringify(original);
      owned.write(raw);
      pendingRaw = raw;
      pending.value = original;
      return true;
    } catch {
      return blockStorage('无法保存提交编号或已有待核对记录，请重新打开本页核对，暂勿提交。');
    }
  }

  function handleFailure(cause: unknown) {
    if (!rejected(cause)) {
      error.value = '提交结果尚未确认。请点击“核对本次提交”，使用原请求核对，避免重复入库。';
      return;
    }
    if (!consumePending()) return;
    const stalePreview = (cause as AxiosError).response?.status === 412;
    error.value = errorText(cause) + (stalePreview ? ' 请刷新后重新填写。' : '');
  }

  async function submit() {
    if (changed.value || pieceDraft.value || !checkStorage() || loading.value || saving.value) return;
    if (!pending.value && !createPending()) return;
    error.value = '';
    submitted.value = false;
    saving.value = true;
    try {
      owned.assertCurrent();
      if (owned.read() !== pendingRaw) {
        blockStorage('待核对记录已变化，请重新打开本页并联系管理员人工核对。');
        return;
      }
      const { payload, etag } = pending.value!;
      const result = props.warehouseDirect
        ? await confirmInternalReceipt(payload, etag, true)
        : await confirmInternalReceipt(payload, etag);
      owned.assertCurrent();
      if (!consumePending()) return;
      for (const draft of drafts.value) {
        draft.reset();
        draft.remark = '';
      }
      for (const id of cache.keys()) if (!ids.value.includes(id)) cache.delete(id);
      submitted.value = true;
      ElMessage.success(`${props.warehouseDirect ? '已入库' : '已提交待入库'}：${result.receipt_number}`);
      if (props.warehouseDirect) router.push({ name: 'semi-receipt-records' });
      await load();
    } catch (cause) {
      if (!isCancel(cause) && owned.isCurrent()) handleFailure(cause);
    } finally {
      if (owned.isCurrent()) saving.value = false;
    }
  }

  function validOthers(payload: ReceiptPayload) {
    const others = payload.other_products;
    if (others === undefined) return true;
    if (sourceCategory === 'METAL' || !Array.isArray(others) || !others.length) return false;
    return (
      others.every(row => row?.schedule_product_id && row.etag && Array.isArray(row.lines) && row.lines.length) &&
      new Set([initialId, ...others.map(row => row.schedule_product_id)]).size === others.length + 1
    );
  }

  function restorePending(saved: string) {
    pendingRaw = saved;
    const original = JSON.parse(saved) as PendingRequest;
    const payload = original?.payload;
    if (
      !payload?.request_id ||
      !original.etag ||
      payload.schedule_product_id !== initialId ||
      payload.plan_category !== sourceCategory ||
      !Array.isArray(payload.lines)
    ) {
      throw new Error('未确认请求格式不完整');
    }
    if (!validOthers(payload)) throw new Error('多款入库请求格式不完整');
    const others = payload.other_products || [];
    if (props.warehouseDirect && (!payload.zone_id || others.some(row => !row.zone_id))) {
      throw new Error('缺少入库库区');
    }
    pending.value = original;
    sewingZone.value = payload.zone_id || '';
    ids.value = [initialId, ...others.map(row => row.schedule_product_id)];
    picking.value = [...ids.value];
    receiptDate.value = payload.receipt_date;
  }

  /** 多款色时先展开颜色选择，选好才读额度 */
  async function promptColors() {
    await nextTick();
    const select = colorSelect.value;
    if (!select || !workspace.value?.isConnected || !owned.isCurrent()) return;
    if (!props.choices || props.choices.length <= 1) return;
    select.focus();
    if (!select.expanded) select.toggleMenu();
  }

  onMounted(async () => {
    if (!initialId) {
      await promptColors();
      return;
    }
    if (!checkStorage()) return;
    try {
      const saved = owned.read();
      if (saved !== null) restorePending(saved);
    } catch {
      blockStorage('本地待核对请求记录无法读取，已保留并暂停新提交，请联系管理员人工核对。');
      return;
    }
    await load();
    if (!previewReady.value || pending.value) return;
    if (canPickPieces.value) openPieces();
    else await focusCounts();
  });

  return {
    ...pieces,
    router,
    title,
    isCutting,
    categoryLabel,
    loading,
    saving,
    submitted,
    error,
    previewReady,
    receiptDate,
    pending,
    cache,
    ids,
    picking,
    changed,
    drafts,
    preview,
    multi,
    filled,
    invalidDraft,
    entryLines,
    sewingZone,
    sharedPlacement,
    sewingZones,
    remarkId,
    remark,
    colorOptions,
    colors,
    orderCounts,
    units,
    counts,
    disabledIds,
    invalidColor,
    workspace,
    firstQuantity,
    owned,
    storageBlocked,
    locked,
    changeCounts,
    quantityTotal,
    info,
    columns,
    resetQuantities,
    load,
    applyColors,
    pickColors,
    submit
  };
}

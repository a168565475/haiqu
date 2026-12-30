import { computed, onBeforeUnmount, onMounted, reactive, ref } from 'vue';
import type { Ref } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import { ElMessage, ElMessageBox } from 'element-plus';
import { fetchPurchaseOrderOptions } from '@/api/purchaseOrders';
import {
  fetchTaskOrder,
  flagTaskOrderLines,
  markBomChangesSeen,
  openTaskOrder,
  saveTaskOrder,
  setTaskOffline,
  skipTaskOrderLines
} from '@/api/taskOrders';
import { onPageReturn } from '@/composables/usePageActive';
import { useUnsavedChanges } from '@/hooks/use-unsaved-changes';
import { formatQuantity } from '@/utils/format';
import { cellBounds } from '@/utils/mergedCells';
import { useAuthStore } from '@/stores/auth';
import { usePageTabsStore } from '@/stores/pageTabs';
import type {
  PurchaseProblemReason,
  PurchaseSkipReason,
  TaskOrderLine,
  TaskOrderPage,
  VersionedTaskOrder
} from '@/types/taskOrder';
import { formatScaled } from '../purchaseAmounts';
import { applySetPricing } from '../purchaseSetPricing';
import type { SetPricingChange } from '../purchaseSetPricing';
import { sortedBatchLines } from '../order-form/group-lines';
import { isPositiveDecimal } from '../order-form/line-quantity';
import { apiErrorMessage, responseStatus } from '../order-form/order-form-error';
import type { PurchaseLineDraft } from '../order-form/types';
import { useBulkTerms } from '../order-form/use-bulk-terms';
import { useFormState } from '../order-form/use-form-state';
import type { FormState } from '../order-form/use-form-state';
import { useGridNavigation } from '../order-form/use-grid-navigation';
import { useLineQuantity } from '../order-form/use-line-quantity';
import {
  dropBrokenSets,
  editable,
  formatError,
  isPending,
  lineInput,
  missingTerms,
  setChoices,
  taskDraft
} from './task-lines';
import type { TaskLineDraft } from './task-lines';
import { arrangeLines } from './line-order';
import { useSharedTerms } from './use-shared-terms';

/** 表格从左到右的填写顺序 */
const gridColumns = { supplier: 0, quantity: 1, price: 2, delivery: 3 };

/** 采购单页面：一张生产任务单要买的全部物料，填好按一次“下单” */
export function useTaskOrder(taskId: string) {
  const router = useRouter();
  const auth = useAuthStore();
  const route = useRoute();
  const pageTabs = usePageTabsStore();
  const base = useFormState();
  const page = ref<TaskOrderPage | null>(null);
  const canEdit = computed(() => base.canAdd.value && Boolean(page.value?.group_id && !page.value.closed));
  const state: FormState = {
    ...base,
    inTaskOrder: computed(() => true),
    canCreateSupplier: computed(
      () =>
        auth.user?.is_superuser === true ||
        (auth.hasPermission('procurement.view_supplier') && auth.hasPermission('procurement.add_supplier'))
    ),
    canWriteLines: computed(() => canEdit.value && !base.saving.value)
  };
  const quantity = useLineQuantity(state);
  const terms = useBulkTerms(state);
  const shared = useSharedTerms(state.lines as Ref<TaskLineDraft[]>);
  /** 合并的格子放在第一行，键盘移动和填写都按整格算 */
  const cellRows = (row: number, column: number) => {
    if (column === gridColumns.supplier) return cellBounds(shared.termSizes.supplier_id.value, row);
    if (column === gridColumns.delivery) return cellBounds(shared.termSizes.delivery_date.value, row);
    return column === gridColumns.price ? cellBounds(shared.setSizes.value, row) : { first: row, last: row };
  };
  const grid = useGridNavigation(state, terms, { gridColumns, cellRows });

  const etag = ref('');
  const loadError = ref('');
  const actionError = ref('');
  const loading = ref(true);
  const busy = state.saving;
  const lines = state.lines as Ref<TaskLineDraft[]>;

  const canPlace = computed(
    () =>
      canEdit.value &&
      Boolean(page.value?.can_order) &&
      (auth.user?.is_superuser === true ||
        (auth.hasPermission('procurement.submit_purchaseorder') &&
          auth.hasPermission('procurement.view_purchaseorder') &&
          auth.moduleCan('access_control.generate_purchasesheets', 'procurement.add_purchaseorder')))
  );
  const rows = computed(() => page.value?.lines ?? []);
  const skippedLines = computed(() => rows.value.filter(line => line.skip_reason));
  const blockedLines = computed(() =>
    rows.value.filter(line => line.blocked_reason && !line.is_ordered && !line.skip_reason && !line.problem_reason)
  );
  const flaggedLines = computed(() => rows.value.filter(line => line.problem_reason && !line.is_ordered));
  const orderedLines = computed(() =>
    rows.value.filter(line => line.is_ordered && !lines.value.some(draft => draft.purchase_group_line_id === line.id))
  );

  const { markSaved } = useUnsavedChanges(
    () => lines.value.map(editable),
    () => Boolean(page.value) && !loading.value
  );

  const arrange = (drafts: TaskLineDraft[]) =>
    arrangeLines(sortedBatchLines(drafts, (page.value?.products.length ?? 0) > 1) as TaskLineDraft[]);

  /** 供应商和交期可能是几行合用一格，整格一起改 */
  function editLine(line: PurchaseLineDraft, { supplier_id, delivery_date, ...rest }: Partial<PurchaseLineDraft>) {
    if (supplier_id !== undefined) grid.setTerm(line, 'supplier_id', supplier_id);
    if (delivery_date !== undefined) grid.setTerm(line, 'delivery_date', delivery_date);
    Object.assign(line, rest);
  }

  /** keep：刷新后需求量没变的行，接着用正在填的内容 */
  function apply(result: VersionedTaskOrder, keep: boolean) {
    const previous = new Map(keep ? lines.value.map(line => [line.purchase_group_line_id, line]) : []);
    page.value = result.data;
    etag.value = result.etag;
    pageTabs.setTabTitle(route, `采购单 ${result.data.task_number}`);
    const drafts = result.data.lines.flatMap(line => {
      const old = previous.get(line.id);
      const extra = Boolean(old?.extra || line.terms.extra);
      if (!isPending(line) && !(line.is_ordered && extra && !line.blocked_reason)) return [];
      const draft = reactive(taskDraft(line, extra));
      if (old && old.required_quantity === line.required_quantity) Object.assign(draft, editable(old));
      return [draft];
    });
    lines.value = arrange(drafts);
    actionError.value = '';
    if (!keep) markSaved();
  }

  async function load(keep = false) {
    loading.value = true;
    loadError.value = '';
    try {
      const [options, result] = await Promise.all([
        state.options.value.suppliers.length || !state.canAdd.value ? null : fetchPurchaseOrderOptions('detail'),
        state.canAdd.value ? openTaskOrder(taskId) : fetchTaskOrder(taskId)
      ]);
      if (options) {
        state.options.value = options;
        state.form.currencyId = options.default_currency_id ?? '';
      }
      apply(result, keep);
    } catch (error) {
      loadError.value = apiErrorMessage(error, '采购单读取失败，请重试。');
    } finally {
      loading.value = false;
      state.sourceLoading.value = false;
    }
  }

  /** 单子被别人改过或 BOM 变了：重新读最新的，正在填的内容留着 */
  async function recover(error: unknown, fallback: string) {
    const status = responseStatus(error);
    if (status === 412 || status === 409) {
      const reason = status === 409 ? apiErrorMessage(error, fallback) : '这张采购单刚被改过，';
      await load(true);
      actionError.value = loadError.value || `${reason}已经读取最新内容，你填的还在，请核对后再试。`;
      return;
    }
    actionError.value = apiErrorMessage(error, fallback);
  }

  async function run(action: () => Promise<VersionedTaskOrder>, fallback: string, keep: boolean): Promise<boolean> {
    if (busy.value) return false;
    busy.value = true;
    actionError.value = '';
    try {
      apply(await action(), keep);
      return true;
    } catch (error) {
      await recover(error, fallback);
      return false;
    } finally {
      busy.value = false;
    }
  }

  const amountOf = (line: PurchaseLineDraft) => quantity.pricedAmount(line) ?? 0n;
  const quantityOf = (line: PurchaseLineDraft) => quantity.effectivePurchaseQuantity(line);
  const missingOf = (line: TaskLineDraft) => missingTerms(line, quantityOf(line));

  const ready = computed(() => lines.value.filter(line => !missingOf(line).length));
  const readyTotal = computed(() => formatScaled(ready.value.reduce((total, line) => total + amountOf(line), 0n)));

  function firstFormatError(): string {
    for (const line of lines.value) {
      const error = formatError(line, quantityOf(line));
      if (error) return `「${line.part_name || '未命名物料'}」${error}。`;
    }
    return '';
  }

  async function save() {
    actionError.value = firstFormatError();
    if (actionError.value) return;
    const saved = await run(
      () => saveTaskOrder(taskId, lines.value.map(lineInput), etag.value),
      '保存失败，请重试。',
      false
    );
    if (saved) ElMessage.success('已保存，没填完的下次打开还在。');
  }

  /** 拿走几行（不买、有问题）或放回来：一套里只剩一样时退回自己的单价，再重新排 */
  async function moveLines(request: () => Promise<VersionedTaskOrder>) {
    const done = await run(request, '操作失败，请重试。', true);
    if (done) {
      dropBrokenSets(lines.value);
      lines.value = arrange(lines.value);
    }
    return done;
  }

  const idsOf = (marked: TaskOrderLine[]) => marked.map(line => line.id);
  const skip = (marked: TaskOrderLine[], reason: PurchaseSkipReason | '') =>
    moveLines(() => skipTaskOrderLines(taskId, { line_ids: idsOf(marked), reason }, etag.value));

  const flag = (marked: TaskOrderLine[], reason: PurchaseProblemReason | '', note = '') =>
    moveLines(() => flagTaskOrderLines(taskId, { line_ids: idsOf(marked), reason, note }, etag.value));

  async function setOffline(offline: boolean) {
    if (offline) {
      const confirmed = await ElMessageBox.confirm(
        '这张单已经在系统外买过了，不用再在这里下单。标错了可以撤销。',
        '标为已采购',
        {
          confirmButtonText: '确定',
          cancelButtonText: '取消'
        }
      ).catch(() => null);
      if (!confirmed) return;
    }
    const changed = await run(() => setTaskOffline(taskId, offline), '操作失败，请重试。', true);
    if (changed && offline) router.push({ name: 'purchase-orders' });
  }

  /** “知道了”：只收起提示，正在填的内容不动 */
  async function hideBomChanges() {
    const latest = page.value?.bom_changes[0];
    if (!latest) return;
    try {
      const { data } = await markBomChangesSeen(taskId, latest.recorded_at);
      if (page.value) page.value.bom_changes = data.bom_changes;
    } catch (error) {
      ElMessage.error(apiErrorMessage(error, '没有收起来，请再点一次。'));
    }
  }

  /** 买够了又要再买：把这些物料放回采购明细，数量自己填 */
  function buyMore(ids: string[]) {
    const added = rows.value.filter(line => ids.includes(line.id)).map(line => reactive(taskDraft(line, true)));
    lines.value = arrange([...lines.value, ...added]);
  }

  function removeExtra(line: TaskLineDraft) {
    const left = lines.value.filter(item => item !== line);
    dropBrokenSets(left);
    lines.value = arrange(left);
  }

  const editingSetId = ref('');
  const setCandidates = computed(() =>
    setChoices(lines.value, editingSetId.value).map(line => {
      const quantityText = quantityOf(line);
      return { ...line, quantityText, eligible: isPositiveDecimal(quantityText) };
    })
  );
  const setSource = computed(() =>
    setCandidates.value.find(line => line.purchase_group_line_id === editingSetId.value)
  );
  const defaultSetQuantity = computed(() => {
    const total = (page.value?.products ?? []).reduce((sum, item) => sum + Number(item.quantity), 0);
    return Number.isSafeInteger(total) && total > 0 ? String(total) : '';
  });

  function saveSet(change: SetPricingChange) {
    applySetPricing(lines.value, change);
    lines.value = arrange(lines.value);
    editingSetId.value = '';
  }

  const products = computed(() =>
    (page.value?.products ?? []).map(item => ({
      name: item.product_name,
      specification: item.specification,
      color: item.color_name,
      material: item.material,
      quantity: formatQuantity(item.quantity, item.unit_name)
    }))
  );
  const totalQuantity = computed(() => {
    const items = page.value?.products ?? [];
    return formatQuantity(
      items.reduce((sum, item) => sum + Number(item.quantity), 0),
      items[0]?.unit_name
    );
  });
  const waitingProducts = computed(() => (page.value?.products ?? []).filter(item => item.blocked_reason));

  let mounted = true;
  onMounted(() => load());
  onBeforeUnmount(() => {
    mounted = false;
  });
  onPageReturn(() => {
    if (mounted && page.value && !busy.value) load(true);
  });

  return {
    ...state,
    ...quantity,
    ...terms,
    ...grid,
    ...shared,
    taskId,
    page,
    etag,
    loading,
    loadError,
    actionError,
    busy,
    taskLines: computed(() => lines.value),
    canEdit,
    canPlace,
    skippedLines,
    blockedLines,
    flaggedLines,
    orderedLines,
    ready,
    readyTotal,
    products,
    totalQuantity,
    waitingProducts,
    editingSetId,
    setCandidates,
    setSource,
    defaultSetQuantity,
    editLine,
    amountOf,
    missingOf,
    firstFormatError,
    apply,
    load,
    recover,
    save,
    skip,
    flag,
    setOffline,
    hideBomChanges,
    buyMore,
    removeExtra,
    saveSet
  };
}

export type TaskOrder = ReturnType<typeof useTaskOrder>;

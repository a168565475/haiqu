import { computed, onBeforeUnmount, ref } from 'vue';
import type { Ref } from 'vue';
import { isCancel } from 'axios';
import { fetchFinanceSourceProducts } from '@/api/financeStatements';
import type {
  FinanceSourcePage,
  FinanceSourceProduct,
  FinanceSourceTask,
  FinanceStatement
} from '@/types/financeStatements';
import { requestMessage } from '../shared/request-error';
import { displayCents, previewLineAmount } from '../statementAmounts';

export const PRODUCT_PAGE_SIZE = 20;
const SOURCE_CHANGED = '生产来源已变化，已选行及调整单价已保留。请重新载入并核对后再保存。';
const CHANGED_AGAIN = '载入期间生产来源再次变化，当前选择和单价已保留，请重试。';

interface ProductContext {
  record: Ref<FinanceStatement | undefined>;
  /** 窗口已关闭、只是查看，或正在提交时不读取 */
  readable: () => boolean;
  locked: () => boolean;
}

/** 对账单的来源产品：分页展示、跨页保留勾选和手改单价、来源变化时要求重新核对 */
export function useStatementProducts({ record, readable, locked }: ProductContext) {
  const task = ref<FinanceSourceTask>();
  const selected = ref<FinanceSourceProduct[]>([]);
  const prices = ref<Record<string, string>>({});
  /** 手改过单价的行，来源更新时不再套用新的参考价 */
  const customPriceIds = ref(new Set<string>());
  const revision = ref('');
  const acknowledged = ref(false);
  const salespersonChanges = ref<FinanceSourcePage['salesperson_changes']>([]);
  const products = ref<FinanceSourceProduct[]>([]);
  const productPage = ref(1);
  const productTotal = ref(0);
  const productLoading = ref(false);
  const productLoaded = ref(false);
  const productError = ref('');
  const sourceChanged = ref(false);
  let controller: AbortController | undefined;

  const selectedIds = computed(() => new Set(selected.value.map(row => row.id)));
  const invalidSelected = computed(() => selected.value.filter(row => !row.selectable));
  const productSelectionBlocked = computed(
    () => productLoading.value || !productLoaded.value || Boolean(productError.value) || sourceChanged.value
  );

  const lineCents = (row: FinanceSourceProduct) => previewLineAmount(row.quantity, prices.value[row.id] || '');
  function linePreview(row: FinanceSourceProduct) {
    const cents = lineCents(row);
    return cents === null ? '请填写有效单价' : displayCents(cents);
  }
  const amountPreview = computed(() => {
    let sum = 0n;
    for (const row of selected.value) {
      const cents = lineCents(row);
      if (cents === null) return '请核对单价';
      sum += cents;
    }
    return displayCents(sum);
  });
  const quantities = computed(() => {
    const units = new Map<string, { name: string; quantity: bigint }>();
    for (const row of selected.value) {
      const quantity = (units.get(row.unit_code)?.quantity ?? 0n) + BigInt(row.quantity);
      units.set(row.unit_code, { name: row.unit_name, quantity });
    }
    return [...units.values()].map(unit => `${unit.quantity} ${unit.name}`).join('；') || '尚未选择产品';
  });

  function stopReading() {
    controller?.abort();
    controller = undefined;
    productLoading.value = false;
  }

  /** 换任务或重开窗口：清空勾选、单价、归属确认和产品列表 */
  function resetProducts(value?: FinanceSourceTask) {
    stopReading();
    task.value = value;
    selected.value = [];
    prices.value = {};
    customPriceIds.value = new Set();
    revision.value = '';
    acknowledged.value = false;
    salespersonChanges.value = [];
    products.value = [];
    productPage.value = 1;
    productTotal.value = 0;
    productLoaded.value = false;
    productError.value = '';
    sourceChanged.value = false;
  }

  function fillFromRecord(value: FinanceStatement) {
    task.value = {
      id: value.production_task_id,
      task_number: value.task_number,
      source_order_date: value.source_order_date,
      task_order_date: value.task_order_date,
      task_delivery_date: value.task_delivery_date,
      salesperson: value.salesperson,
      status: ''
    };
    selected.value = value.lines.map(line => ({
      ...line,
      id: line.production_task_product_id,
      selectable: true,
      reason: null,
      error_code: null,
      occupied_statement_number: value.number
    }));
    prices.value = Object.fromEntries(value.lines.map(line => [line.production_task_product_id, line.unit_price]));
    customPriceIds.value = new Set(value.lines.map(line => line.production_task_product_id));
    revision.value = value.source_revision;
  }

  /** 接受新来源前核对所有页，避免跨页勾选仍用旧数量或已移除的产品；期间来源又变则返回空 */
  async function readRemainingPages(first: FinanceSourcePage, read: (page: number) => Promise<FinanceSourcePage>) {
    const numbers = Array.from({ length: first.meta.total_pages }, (_, index) => index + 1).filter(
      number => number !== first.meta.page
    );
    const pages = await Promise.all(numbers.map(read));
    if (pages.some(page => page.source_revision !== first.source_revision)) return undefined;
    return pages.flatMap(page => page.data);
  }

  function applyRows(rows: FinanceSourceProduct[], acceptChanged: boolean) {
    const current = new Map(rows.map(row => [row.id, row]));
    const removed = { selectable: false, reason: '该产品已从生产任务移除，请取消选择。' };
    selected.value = selected.value.map(row => current.get(row.id) ?? (acceptChanged ? { ...row, ...removed } : row));
    for (const row of rows) {
      const reference = row.reference_unit_price_cny ?? '';
      if (!selectedIds.value.has(row.id) && !customPriceIds.value.has(row.id)) prices.value[row.id] = reference;
      else prices.value[row.id] ??= reference;
    }
  }

  function applyTask(taskId: string, response: FinanceSourcePage) {
    if (record.value?.production_task_id !== taskId) {
      task.value = response.task;
      salespersonChanges.value = response.salesperson_changes;
      return;
    }
    // 编辑原任务时只更新日期，业务员等沿用单据保存时的内容
    const { task_order_date, task_delivery_date } = response.task;
    task.value = { ...task.value!, task_order_date, task_delivery_date };
  }

  async function loadProducts(requestedPage = productPage.value, acceptChanged = false) {
    if (!task.value || !readable()) return;
    const taskId = task.value.id;
    controller?.abort();
    const request = new AbortController();
    controller = request;
    const read = (page: number) =>
      fetchFinanceSourceProducts(
        taskId,
        { page, page_size: PRODUCT_PAGE_SIZE, editing_statement_id: record.value?.id },
        request.signal
      );
    productLoading.value = true;
    productError.value = '';
    try {
      const response = await read(requestedPage);
      if (controller !== request) return;
      if (revision.value && revision.value !== response.source_revision && !acceptChanged) {
        sourceChanged.value = true;
        productError.value = SOURCE_CHANGED;
        return;
      }
      const others = acceptChanged && selected.value.length ? await readRemainingPages(response, read) : [];
      if (controller !== request) return;
      if (!others) {
        sourceChanged.value = true;
        productError.value = CHANGED_AGAIN;
        return;
      }
      applyRows([...response.data, ...others], acceptChanged);
      products.value = response.data;
      productTotal.value = response.meta.total;
      productPage.value = response.meta.page;
      applyTask(taskId, response);
      if (revision.value !== response.source_revision) acknowledged.value = false;
      revision.value = response.source_revision;
      sourceChanged.value = false;
      productLoaded.value = true;
    } catch (cause) {
      if (controller !== request || isCancel(cause)) return;
      productError.value = `${productLoaded.value ? '刷新失败，保留上次产品及选择。' : ''}${requestMessage(cause)}`;
    } finally {
      if (controller === request) productLoading.value = false;
    }
  }

  function toggleProduct(row: FinanceSourceProduct, checked: boolean) {
    if (locked() || productLoading.value) return false;
    if (!checked) {
      selected.value = selected.value.filter(item => item.id !== row.id);
      return true;
    }
    if (!row.selectable || productSelectionBlocked.value || selectedIds.value.has(row.id)) return false;
    selected.value = [...selected.value, row];
    return true;
  }

  const draftSnapshot = () =>
    JSON.stringify({
      task: task.value?.id,
      selected: selected.value.map(row => [row.id, prices.value[row.id]]),
      revision: revision.value,
      acknowledged: acknowledged.value
    });

  onBeforeUnmount(stopReading);

  return {
    task,
    selected,
    prices,
    customPriceIds,
    revision,
    acknowledged,
    salespersonChanges,
    products,
    productPage,
    productTotal,
    productLoading,
    productLoaded,
    productError,
    sourceChanged,
    selectedIds,
    invalidSelected,
    productSelectionBlocked,
    linePreview,
    amountPreview,
    quantities,
    resetProducts,
    fillFromRecord,
    loadProducts,
    toggleProduct,
    draftSnapshot
  };
}

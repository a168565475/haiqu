import { computed, h, onBeforeUnmount, ref } from 'vue';
import { ElMessage, ElMessageBox } from 'element-plus';
import {
  confirmPurchasePayable,
  fetchPurchasePayable,
  fetchPurchasePayableLines,
  priceLegacyPurchasePackage,
  updatePurchasePayablePricing
} from '@/api/financePurchasePayables';
import type { PurchasePayable } from '@/types/financePurchasePayables';
import { scaledProduct } from '@/views/procurement/purchaseAmounts';
import { requestMessage } from '../shared/request-error';
import { runInOrder } from '../shared/run-in-order';
import { displayCents } from '../statementAmounts';
import { formatAmount, priceUnit, rowsForPayableLine, supplierName } from './payable-display';
import type { PayableTableRow } from './payable-display';
import {
  hasLegacyPriceChanges,
  hasSettlementQuantity,
  legacyInput,
  legacyIssue,
  lineDraftIssue,
  lineInput,
  pricingChanged,
  pricingDraft,
  pricingLine
} from './pricing-draft';
import type { PricingDraft, PricingLine } from './pricing-draft';
import {
  editableLegacyPackage,
  groupSelection,
  selectionAmount,
  selectionReferenceUnitPrice,
  settlementOptions,
  supplierTotals
} from './selection-rows';
import type { SelectionAmount, SelectionRow } from './selection-rows';

interface LegacyTask {
  row: SelectionRow;
  draft: PricingDraft;
}

interface DocumentPricing {
  lines: PricingLine[];
  reference?: string;
}

const LINES_PER_READ = 100;

/** 一张应付单的全部明细，来源单带 payable_id 打开时用 */
async function readPayableRows(payableId: string, signal: AbortSignal) {
  const query = { payable_id: payableId, page: 1, page_size: LINES_PER_READ };
  const first = await fetchPurchasePayableLines(query, signal);
  const rest = Array.from({ length: Math.max(first.meta.total_pages - 1, 0) }, (_, index) => index + 2);
  const pages = await Promise.all(rest.map(page => fetchPurchasePayableLines({ ...query, page }, signal)));
  return [first, ...pages].flatMap(page => page.data).flatMap(row => rowsForPayableLine(row));
}

/** 确认前按供应商列出整张应付单的合计 */
function confirmationSupplierList(payables: PurchasePayable[]) {
  const groups = new Map<string, { name: string; amounts: Array<SelectionAmount | null> }>();
  for (const payable of payables) {
    const name = supplierName(payable);
    const key = payable.supplier ? `id:${payable.supplier.id}` : `name:${name}`;
    const group = groups.get(key) ?? { name, amounts: [] };
    const currency = payable.currency_code || payable.currency_code_snapshot || '';
    const cents = scaledProduct(payable.amount ?? '', '1', 2);
    group.amounts.push(cents === null ? null : { cents, currency, reference: false });
    groups.set(key, group);
  }
  const suppliers = [...groups.values()].sort((first, second) => first.name.localeCompare(second.name, 'zh-CN'));
  return h(
    'ul',
    { class: 'flex-col gap-6px' },
    suppliers.map(group => {
      const { totals, pending } = supplierTotals(group.amounts);
      const amounts = totals.map(({ cents, currency }) => formatAmount(displayCents(cents), currency));
      if (pending) amounts.push(totals.length ? '部分金额待确认' : '金额待确认');
      return h('li', `${group.name}\u3000${amounts.join(' / ')}`);
    })
  );
}

/** 所选应付明细窗口：核价、定结算依据、确认应付，三步在同一窗口完成 */
export function usePayableSelection(
  can: (action: 'change' | 'confirm') => boolean,
  reloadList: () => Promise<unknown>
) {
  const selectionDialog = ref(false);
  const openedRows = ref<SelectionRow[]>([]);
  const selectionRecords = ref<Record<string, PurchasePayable>>({});
  const selectionDrafts = ref<Record<string, PricingDraft>>({});
  const selectionErrors = ref<string[]>([]);
  const selectionLoading = ref(false);
  const selectionSaving = ref(false);
  /** 带出时的内容，用来判断是否有人手改过 */
  const original = new Map<string, string>();
  let selectionRequest: AbortController | undefined;

  const selectionRows = computed(() =>
    openedRows.value.map((row, index) => {
      const line = row.legacy_package
        ? undefined
        : selectionRecords.value[row.payable_id]?.lines.find(item => item.line_id === row.line_id);
      return {
        ...row,
        pricingLine: line,
        inputNumber: index + 1,
        displayedAmount: selectionAmount(row, line ?? row),
        settlementOptions: settlementOptions(row, line),
        draft: selectionDrafts.value[row.id] as PricingDraft | undefined
      };
    })
  );
  type DisplayRow = (typeof selectionRows.value)[number];

  const selectionSupplierGroups = computed(() => {
    const groups = new Map<string, { name: string; rows: DisplayRow[] }>();
    for (const row of selectionRows.value) {
      const name = row.supplier_name || '未指定供应商';
      const key = row.supplier_id ? `id:${row.supplier_id}` : `name:${name}`;
      const group = groups.get(key) ?? { name, rows: [] };
      group.rows.push(row);
      groups.set(key, group);
    }
    return [...groups].map(([key, group]) => ({
      key,
      ...group,
      ...supplierTotals(group.rows.filter(row => row.pricingRowSpan).map(row => row.displayedAmount))
    }));
  });

  const selectionDocumentDirty = (payable: PurchasePayable) =>
    selectionRows.value.some(
      row =>
        row.payable_id === payable.id &&
        row.draft &&
        row.pricingLine &&
        pricingChanged(row.draft, pricingLine(row.pricingLine))
    );
  const selectionDocuments = computed(() =>
    Object.values(selectionRecords.value).filter(
      payable =>
        openedRows.value.some(row => row.payable_id === payable.id && !row.legacy_package) &&
        ((can('change') && payable.can_price) || (can('confirm') && payable.status === 'WAITING_FINANCE_CONFIRM'))
    )
  );
  const selectionNeedsReview = computed(() =>
    selectionRows.value.some(
      row => row.draft && (row.legacy_package || selectionRecords.value[row.payable_id]?.status === 'WAITING_PRICE')
    )
  );
  const selectionHasChanges = computed(
    () =>
      selectionDocuments.value.some(payable => payable.can_price && selectionDocumentDirty(payable)) ||
      selectionRows.value.some(row => row.legacy_package && row.draft && hasLegacyPriceChanges(row.draft))
  );
  const selectionAwaitingConfirmation = computed(() =>
    selectionDocuments.value.filter(
      payable => can('confirm') && payable.status === 'WAITING_FINANCE_CONFIRM' && !payable.can_sync_packages
    )
  );
  const confirmableSelection = computed(() =>
    selectionAwaitingConfirmation.value.filter(payable => payable.can_confirm && !selectionDocumentDirty(payable))
  );
  const openingNotice = computed(() =>
    openedRows.value.some(row => row.covered_by_opening)
      ? '标为“计入期初”的明细在切账日及以前收货，货款已计入期初余额，不用再核价和确认。'
      : ''
  );
  const reconciliationDocuments = computed(() => [
    ...new Map(
      openedRows.value.filter(row => !row.legacy_package).map(row => [row.payable_id, row.payable_number])
    ).entries()
  ]);

  function setDraft(id: string, draft: PricingDraft) {
    selectionDrafts.value[id] = draft;
    original.set(id, JSON.stringify(draft));
  }

  function draftFor(row: SelectionRow, payable: PurchasePayable) {
    if (!can('change')) return undefined;
    if (row.legacy_package) {
      if (!payable.can_sync_packages || !editableLegacyPackage(row)) return undefined;
      const fields = { line_id: row.line_id, unit_price: '', price_unit_text: '套' };
      return pricingDraft(fields, selectionReferenceUnitPrice(row, row));
    }
    const line = payable.lines.find(item => item.line_id === row.line_id);
    if (!payable.can_price || !line || !hasSettlementQuantity(line) || !priceUnit(line)) return undefined;
    return pricingDraft(pricingLine(line), selectionReferenceUnitPrice(row, line));
  }

  function applySelectionRecord(payable: PurchasePayable) {
    selectionRecords.value[payable.id] = payable;
    const rows = openedRows.value.filter(row => row.payable_id === payable.id && row.pricingRowSpan);
    for (const row of rows) {
      const draft = draftFor(row, payable);
      // 旧套餐是逐个保存的，保存别的套餐时不能覆盖这一套已填的内容
      const keep = row.legacy_package && selectionDrafts.value[row.id];
      if (draft && !keep) setDraft(row.id, draft);
      if (!draft && !row.legacy_package) Reflect.deleteProperty(selectionDrafts.value, row.id);
    }
  }

  async function readRecords(signal: AbortSignal) {
    const payables = new Map(
      openedRows.value
        .filter(row => !row.legacy_package || editableLegacyPackage(row))
        .map(row => [row.payable_id, row.payable_number])
    );
    const entries = [...payables];
    const results = await Promise.allSettled(entries.map(([id]) => fetchPurchasePayable(id, signal)));
    if (signal.aborted) return;
    results.forEach((result, index) => {
      if (result.status === 'fulfilled') applySelectionRecord(result.value);
      else selectionErrors.value.push(`${entries[index][1]} 加载失败：${requestMessage(result.reason)}`);
    });
  }

  async function openSelection(chosen: PayableTableRow[], payableId?: string) {
    selectionRequest?.abort();
    const request = new AbortController();
    selectionRequest = request;
    openedRows.value = groupSelection(chosen);
    selectionRecords.value = {};
    selectionDrafts.value = {};
    selectionErrors.value = [];
    original.clear();
    selectionDialog.value = true;
    selectionLoading.value = true;
    try {
      if (payableId) {
        const rows = await readPayableRows(payableId, request.signal);
        if (request.signal.aborted) return;
        openedRows.value = groupSelection(rows);
      }
      if (can('change') || can('confirm')) await readRecords(request.signal);
    } catch (error) {
      if (!request.signal.aborted) selectionErrors.value.push(requestMessage(error));
    } finally {
      if (selectionRequest === request) selectionLoading.value = false;
    }
  }

  function closeSelection() {
    if (selectionSaving.value) return;
    selectionRequest?.abort();
    selectionRequest = undefined;
    selectionLoading.value = false;
    selectionDialog.value = false;
  }

  function applyLegacyPackagePrice(task: LegacyTask, result: { data: PurchasePayable; source_etag: string }) {
    const source = selectionRecords.value[task.row.payable_id];
    source.etag = result.source_etag;
    const anchor = task.row.package_summary!.anchor_component_id;
    const { data: payable } = result;
    const [line] = payable.lines;
    openedRows.value = openedRows.value.map(row =>
      row.legacy_package && row.payable_id === source.id && row.package_summary?.anchor_component_id === anchor
        ? {
            ...row,
            legacy_package: false,
            payable_id: payable.id,
            payable_number: payable.number,
            status: payable.status,
            line_id: line.line_id,
            package: line.package,
            amount: line.amount,
            unit_price: line.unit_price
          }
        : row
    );
    applySelectionRecord(payable);
  }

  /** 收集改过的行并逐行检查；有一行不对就提示并停下 */
  function collectChanges() {
    const documents = new Map<string, DocumentPricing>();
    const legacy: LegacyTask[] = [];
    let issue = '';
    for (const row of selectionRows.value) {
      const { draft, pricingLine: line } = row;
      if (!issue && draft && row.legacy_package && row.package_summary && hasLegacyPriceChanges(draft)) {
        issue = legacyIssue(draft, row.package_summary.name);
        legacy.push({ row, draft });
      } else if (!issue && draft && line && pricingChanged(draft, pricingLine(line))) {
        issue = lineDraftIssue(draft, line, row.displayName);
        const document = documents.get(row.payable_id) ?? { lines: [] };
        document.lines.push(lineInput(draft, line));
        document.reference = draft.short_delivery_reference?.trim() ?? document.reference;
        documents.set(row.payable_id, document);
      }
    }
    return { documents, legacy, issue };
  }

  async function saveLegacy(task: LegacyTask) {
    const source = selectionRecords.value[task.row.payable_id];
    const summary = task.row.package_summary!;
    try {
      const input = legacyInput(task.draft, summary.anchor_component_id);
      const result = await priceLegacyPurchasePackage(source.id, input, source.etag);
      applyLegacyPackagePrice(task, result);
      return result.data.id;
    } catch (error) {
      selectionErrors.value.push(`${summary.name} 保存失败：${requestMessage(error)}`);
      return '';
    }
  }

  async function saveDocument(id: string, { lines, reference }: DocumentPricing) {
    const payable = selectionRecords.value[id];
    try {
      const input = {
        lines,
        tax_mode: payable.tax_mode,
        freight_mode: payable.freight_mode,
        short_delivery_reference: reference
      };
      applySelectionRecord(await updatePurchasePayablePricing(id, input, payable.etag));
      return id;
    } catch (error) {
      selectionErrors.value.push(`${payable.number} 保存失败：${requestMessage(error)}`);
      return '';
    }
  }

  function reportSaved(saved: Set<string>) {
    if (selectionErrors.value.length) {
      if (saved.size) ElMessage.warning(`已保存 ${saved.size} 张应付单，请检查未保存的明细。`);
      return;
    }
    const incomplete = [...saved].filter(id => selectionRecords.value[id]?.status === 'WAITING_PRICE').length;
    if (incomplete) ElMessage.warning(`核对已保存，还有 ${incomplete} 张应付单的价格或结算量待核对。`);
    else ElMessage.success('核对已保存，待财务确认。');
  }

  async function saveSelection() {
    if (selectionLoading.value || selectionSaving.value || !selectionHasChanges.value) return;
    const { documents, legacy, issue } = collectChanges();
    if (issue) {
      ElMessage.warning(issue);
      return;
    }
    if (!documents.size && !legacy.length) return;
    selectionSaving.value = true;
    selectionErrors.value = [];
    const saved = new Set<string>();
    const remember = (id: string) => id && saved.add(id);
    try {
      // 逐个保存：同一来源单的多个旧套餐要接着用上一次返回的版本号
      await runInOrder(legacy, async task => remember(await saveLegacy(task)));
      await runInOrder([...documents], async ([id, document]) => remember(await saveDocument(id, document)));
      reportSaved(saved);
      if (saved.size) await reloadList();
    } finally {
      selectionSaving.value = false;
    }
  }

  async function confirmDocument(payable: PurchasePayable) {
    try {
      applySelectionRecord(await confirmPurchasePayable(payable.id, payable.etag));
      return true;
    } catch (error) {
      selectionErrors.value.push(`${payable.number} 确认失败：${requestMessage(error)}`);
      return false;
    }
  }

  async function confirmSelection() {
    if (selectionLoading.value || selectionSaving.value) return;
    const payables = confirmableSelection.value;
    if (!payables.length) return;
    try {
      await ElMessageBox.confirm(confirmationSupplierList(payables), '确认采购应付', { type: 'warning' });
    } catch {
      return;
    }
    if (selectionSaving.value || !selectionDialog.value) return;
    selectionSaving.value = true;
    selectionErrors.value = [];
    let confirmed = 0;
    try {
      await runInOrder(payables, async payable => {
        if (await confirmDocument(payable)) confirmed += 1;
      });
      if (confirmed) {
        ElMessage.success(`已确认 ${confirmed} 张应付单。`);
        await reloadList();
      }
    } finally {
      selectionSaving.value = false;
    }
  }

  /** 离开本页前要保住的内容：手改过、还没保存的核价 */
  const pendingContent = () =>
    selectionDialog.value
      ? Object.entries(selectionDrafts.value).filter(([id, draft]) => original.get(id) !== JSON.stringify(draft))
      : [];

  onBeforeUnmount(() => selectionRequest?.abort());

  return {
    selectionDialog,
    selectionRecords,
    selectionErrors,
    selectionLoading,
    selectionSaving,
    selectionSupplierGroups,
    selectionNeedsReview,
    selectionHasChanges,
    selectionAwaitingConfirmation,
    confirmableSelection,
    openingNotice,
    reconciliationDocuments,
    openSelection,
    closeSelection,
    saveSelection,
    confirmSelection,
    pendingContent
  };
}

export type PayableSelection = ReturnType<typeof usePayableSelection>;
export type SelectionDisplayRow = PayableSelection['selectionSupplierGroups']['value'][number]['rows'][number];

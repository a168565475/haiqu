import { computed, reactive } from 'vue';
import { allocateTaskQuantity, groupPackagingRows, sumQuantities } from '../packagingPurchaseRows';
import type { PackagingLine } from '../packagingPurchaseRows';
import { formatScaled, scaledProduct } from '../purchaseAmounts';
import { purchaseMaterialName } from '../purchaseMaterialDisplay';
import { availableLines, commonValue, lineAmount, positive, updateTerms, wholePriceShares } from './packaging-lines';
import type { usePackagingPage } from './use-packaging-page';

type PageState = Pick<
  ReturnType<typeof usePackagingPage>,
  'groups' | 'inputs' | 'options' | 'sessionId' | 'busy' | 'canEdit' | 'taskOptions'
>;

/** 同一任务有多条来源行时，先记下填写的合计；分不到各行就提示，不丢掉输入 */
export const newQuantityDrafts = () => reactive(new Map<string, { value: string; error: string }>());
export const newPrintFiles = () => reactive(new Map<string, File[]>());

/** 采购明细表：把相同实物合并成一行，填写的内容分回各任务 */
export function usePackagingRows(
  { groups, inputs, options, sessionId, busy, canEdit, taskOptions }: PageState,
  quantityDrafts: ReturnType<typeof newQuantityDrafts>,
  printFiles: ReturnType<typeof newPrintFiles>
) {
  const blockedGroups = computed(() =>
    groups.value.filter(
      group => group.combined_into_group_id || group.manual_completed_at || group.progress.status === 'UNKNOWN'
    )
  );
  const blockedGroupIds = computed(() => new Set(blockedGroups.value.map(group => group.id)));
  const requirementGroups = computed(() => groups.value.filter(group => !blockedGroupIds.value.has(group.id)));
  const sourceRows = computed(() =>
    groups.value.flatMap(group => availableLines(group).map(line => inputs.get(line.id)!))
  );
  const tableRows = computed(() => groupPackagingRows(sourceRows.value, blockedGroupIds.value));
  const editableRows = computed(() => sourceRows.value.filter(row => !blockedGroupIds.value.has(row.group_id)));
  const canEditRow = (row: PackagingLine) => canEdit.value && !blockedGroupIds.value.has(row.group_id);

  const emptyTableText = computed(() => {
    if (groups.value.length) return '暂无待采购包材';
    if (busy.value) return '正在读取包材采购资料…';
    return taskOptions.value.length ? '选择生产任务单后即可填写包材' : '暂无可采购包材的生产任务单';
  });

  const supplierChoices = computed(() => options.value?.suppliers ?? []);
  const commonSupplier = computed(() =>
    editableRows.value.length ? commonValue(editableRows.value, 'supplier_id') || null : null
  );
  const commonDelivery = computed(() =>
    editableRows.value.length ? commonValue(editableRows.value, 'delivery_date') || '' : ''
  );
  const bulkSupplier = (supplierId: string | null) => updateTerms(editableRows.value, 'supplier_id', supplierId);
  const bulkDelivery = (date: string | null) => updateTerms(editableRows.value, 'delivery_date', date);

  const quantityKey = (rows: PackagingLine[]) => rows.map(row => row.purchase_group_line_id).join(',');
  function taskQuantity(rows: PackagingLine[]) {
    if (rows.length === 1) return rows[0].actual_purchase_quantity;
    const total = sumQuantities(rows.map(row => row.actual_purchase_quantity || '0'));
    return quantityDrafts.get(quantityKey(rows))?.value ?? total ?? '';
  }
  function setTaskQuantity(rows: PackagingLine[], value: string) {
    const issue = allocateTaskQuantity(rows, value);
    if (rows.length > 1) quantityDrafts.set(quantityKey(rows), { value, error: issue });
  }
  const quantityError = computed(
    () =>
      tableRows.value
        .flatMap(row => row.tasks.map(task => quantityDrafts.get(quantityKey(task.members))?.error))
        .find(Boolean) ?? ''
  );

  function selectedPrintFiles(members: PackagingLine[]) {
    return [...new Set(members.flatMap(member => printFiles.get(member.purchase_group_line_id) ?? []))];
  }
  function changePrintFiles(members: PackagingLine[], files: File[]) {
    const previous = new Set(selectedPrintFiles(members));
    const added = files.filter(file => !previous.has(file));
    for (const member of members) {
      const kept = (printFiles.get(member.purchase_group_line_id) ?? []).filter(file => files.includes(file));
      printFiles.set(member.purchase_group_line_id, [...kept, ...added]);
    }
  }
  /** 本批已保存的供应商草稿和采购单里上传过的附件 */
  const savedPrintFiles = computed(() =>
    groups.value.flatMap(group =>
      group.batches
        .filter(batch => batch.batch_session_id === sessionId.value)
        .flatMap(batch =>
          group.progress.lines
            .map(line => ({
              id: `${batch.id}:${line.id}`,
              label: `${group.production_task_number_snapshot} · ${batch.order_number} · 第 ${line.line_number} 项 ${purchaseMaterialName(line.source_snapshot, line.source_snapshot.part_name_snapshot)}`,
              files: (batch.print_files ?? []).filter(file => file.purchase_group_line_id === line.id)
            }))
            .filter(item => item.files.length)
        )
    )
  );

  const wholePrices = computed(() =>
    tableRows.value.filter(row => row.whole_order).map(row => wholePriceShares(row.members))
  );
  /** 按整单计价的明细各自分到多少钱 */
  const wholeShares = computed(() => new Map(wholePrices.value.flatMap(item => [...item.shares])));
  const priceError = computed(() => wholePrices.value.find(item => item.error)?.error ?? '');
  const priced = (row: PackagingLine) =>
    row.whole_order ? wholeShares.value.has(row.purchase_group_line_id) : positive(row.unit_price);

  /** 有数量、有价格的明细才算本批采购 */
  const readyRows = computed(() =>
    editableRows.value.filter(row => positive(row.actual_purchase_quantity) && priced(row))
  );
  const pricedMaterials = computed(() => {
    const ready = new Set(readyRows.value);
    return tableRows.value.filter(row => row.members.some(member => ready.has(member)));
  });
  const completeLineCount = computed(
    () =>
      pricedMaterials.value.filter(row =>
        row.members.every(
          member =>
            !positive(member.actual_purchase_quantity) || (member.supplier_id && member.delivery_date && priced(member))
        )
      ).length
  );
  const supplierCount = computed(() => new Set(readyRows.value.map(row => row.supplier_id).filter(Boolean)).size);
  const savedDrafts = computed(() =>
    groups.value.flatMap(group =>
      (group.batch_page?.draft_orders ?? []).map(order => ({
        ...order,
        taskNumber: group.production_task_number_snapshot
      }))
    )
  );
  const totalAmount = computed(() => {
    const amounts = [
      ...readyRows.value.map(row => lineAmount(row, wholeShares.value)),
      ...savedDrafts.value.map(order => scaledProduct('1', order.total_amount ?? ''))
    ];
    if (!amounts.length || amounts.includes(null)) return '待计算';
    return `¥ ${formatScaled(amounts.reduce<bigint>((total, amount) => total + (amount ?? 0n), 0n))}`;
  });
  const draftSuppliers = computed(() => {
    const ids = new Set(readyRows.value.map(row => row.supplier_id));
    return supplierChoices.value.filter(supplier => ids.has(supplier.id));
  });

  return {
    blockedGroups,
    requirementGroups,
    tableRows,
    editableRows,
    canEditRow,
    emptyTableText,
    supplierChoices,
    commonSupplier,
    commonDelivery,
    bulkSupplier,
    bulkDelivery,
    taskQuantity,
    setTaskQuantity,
    quantityError,
    selectedPrintFiles,
    changePrintFiles,
    savedPrintFiles,
    wholeShares,
    priceError,
    readyRows,
    pricedMaterials,
    completeLineCount,
    supplierCount,
    savedDrafts,
    totalAmount,
    draftSuppliers
  };
}

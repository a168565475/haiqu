import { computed, ref } from 'vue';
import type { Ref } from 'vue';
import { useRouter } from 'vue-router';
import { ElMessage } from 'element-plus';
import { isAxiosError } from 'axios';
import type { PackagingKind } from '@/api/packagingKinds';
import { writePackagingPurchasePage } from '@/api/purchaseGroups';
import { useUnsavedChanges } from '@/hooks/use-unsaved-changes';
import { apiErrorMessage } from '@/utils/api-error';
import { createClientUuid } from '@/utils/clientUuid';
import { compactDecimal } from '@/utils/compactDecimal';
import { useAuthStore } from '@/stores/auth';
import type {
  PackagingRequirementInput,
  PurchaseBatchInput,
  PurchaseGroup,
  PurchaseGroupProgressLine
} from '@/types/purchaseGroup';
import { combinedSource } from '../packagingPurchaseRows';
import type { PackagingLine } from '../packagingPurchaseRows';
import { usePackagingKinds } from './use-packaging-kinds';
import type { KindRow } from './use-packaging-kinds';
import { usePackagingPage } from './use-packaging-page';
import type { PackagingPage } from './use-packaging-page';
import { newPrintFiles, newQuantityDrafts, usePackagingRows } from './use-packaging-rows';

export type ReviewAction = 'save' | 'confirm';
export type RequirementOperation = Exclude<PackagingRequirementInput['operation'], 'separate'>;

/** 打开核对窗口时就定下提交内容和请求号，重试时原样再发，不会重复下单 */
export interface PurchaseReview {
  action: ReviewAction;
  rows: PackagingLine[];
  wholeShares: Map<string, string>;
  batch?: PurchaseBatchInput;
  etag: string;
  error: string;
  /** 没收到明确结果，只能重试，不能返回修改 */
  uncertain: boolean;
  publishSheets: boolean;
}

interface PurchaseRequirement {
  operation: RequirementOperation;
  group?: PurchaseGroup;
  line?: PurchaseGroupProgressLine;
  lines?: PurchaseGroupProgressLine[];
  /** 从“BOM 里没录”点进来的：只加这张单的这一类 */
  taskId?: string;
  kind?: PackagingKind;
}

/** 选任务带出的默认数量不算填写 */
function edited(line: PackagingLine) {
  const defaultQuantity = compactDecimal(line.source.remaining_purchase_quantity, '');
  return Boolean(
    line.supplier_id ||
    line.delivery_date ||
    line.unit_price ||
    line.whole_total ||
    line.actual_purchase_quantity !== defaultQuantity
  );
}

export function usePackagingForm() {
  const auth = useAuthStore();
  const router = useRouter();
  const canPurchase = computed(
    () => auth.user?.is_superuser || auth.hasPermission('procurement.manage_packagingpurchase')
  );

  const printFiles = newPrintFiles();
  const quantityDrafts = newQuantityDrafts();
  const review: Ref<PurchaseReview | null> = ref(null);
  const requirement: Ref<PurchaseRequirement | null> = ref(null);

  const { mergePage, requestVersion, ...page } = usePackagingPage({
    canPurchase: () => Boolean(canPurchase.value),
    onReset: () => {
      printFiles.clear();
      review.value = null;
      requirement.value = null;
    },
    onMerge: () => quantityDrafts.clear()
  });
  const rows = usePackagingRows(page, quantityDrafts, printFiles);
  const kinds = usePackagingKinds(page);
  const { groups, groupIds, options, sessionId, etag, batchType, busy, error, canEdit } = page;
  const { markSaved } = useUnsavedChanges(() =>
    [...page.inputs.values()].filter(edited).map(({ source: _source, ...filled }) => filled)
  );
  const currencyId = computed(() => options.value?.currencies.find(currency => currency.code === 'CNY')?.id);

  function openRequirement(operation: RequirementOperation, members?: PackagingLine[]) {
    requirement.value = {
      operation,
      ...(members && {
        group: groups.value.find(group => group.id === members[0].group_id),
        line: combinedSource(members),
        lines: members.map(row => row.source)
      })
    };
  }

  function addKind(row: KindRow) {
    requirement.value = {
      operation: 'add',
      taskId: row.taskId,
      kind: kinds.kinds.value.find(kind => kind.name === row.name)
    };
  }
  const canAddKind = (taskId: string) =>
    rows.requirementGroups.value.some(group => group.production_task_id === taskId);

  function applyRequirement(result: PackagingPage) {
    mergePage(result);
    ElMessage.success('包材需求已更新。');
  }

  /** 按整单的不填单价，把分到的钱作为这一行的总价 */
  function linePrice(row: PackagingLine) {
    if (!row.whole_order) return { unit_price: row.unit_price.trim() };
    return {
      unit_price: null,
      set_pricing: {
        anchor_id: row.purchase_group_line_id,
        quantity: 1,
        unit_price: rows.wholeShares.value.get(row.purchase_group_line_id)!,
        whole_order: true
      }
    };
  }

  function batchInput(lines: PackagingLine[], currency: string): PurchaseBatchInput {
    return {
      request_id: createClientUuid(),
      currency_id: currency,
      batch_type: batchType.value,
      lines: lines.map(row => ({
        purchase_group_line_id: row.purchase_group_line_id,
        supplier_id: row.supplier_id,
        delivery_date: row.delivery_date,
        actual_purchase_quantity: row.actual_purchase_quantity.trim(),
        ...linePrice(row)
      }))
    };
  }

  function openReview(action: ReviewAction, supplierId?: string) {
    if (!canEdit.value || rows.quantityError.value) return;
    if (rows.priceError.value) {
      error.value = rows.priceError.value;
      return;
    }
    const lines = supplierId
      ? rows.readyRows.value.filter(row => row.supplier_id === supplierId)
      : rows.readyRows.value;
    const incomplete = lines.find(row => !row.supplier_id || !row.delivery_date);
    if (incomplete) {
      error.value = `任务 ${incomplete.task_number} 第 ${incomplete.source.line_number} 行需要填写供应商和采购交期。`;
      return;
    }
    if (lines.length && !currencyId.value) {
      error.value = '系统未找到人民币（CNY）采购币种。';
      return;
    }
    error.value = '';
    review.value = {
      action,
      rows: lines,
      wholeShares: rows.wholeShares.value,
      etag: etag.value,
      error: '',
      uncertain: false,
      publishSheets: action === 'confirm',
      ...(lines.length && currencyId.value ? { batch: batchInput(lines, currencyId.value) } : {})
    };
  }

  function closeReview() {
    if (!busy.value && !review.value?.uncertain) review.value = null;
  }

  function showSupplierSheets() {
    router.push({
      name: 'supplier-purchase-sheets',
      query: { purchase_scope: 'PACKAGING', batch_session_id: sessionId.value }
    });
  }

  function finishReview(submission: PurchaseReview, result: PackagingPage) {
    for (const row of submission.rows) printFiles.delete(row.purchase_group_line_id);
    mergePage(
      result,
      submission.rows.map(row => row.purchase_group_line_id)
    );
    review.value = null;
    markSaved();
    if (submission.action === 'save') {
      ElMessage.success('供应商草稿已保存。');
      return;
    }
    const needsPublication = result.groups.some(group =>
      group.batches.some(batch => batch.batch_session_id === sessionId.value && batch.status === 'SUBMITTED')
    );
    if (needsPublication || !submission.publishSheets) {
      ElMessage.success('本批包材采购已确认。');
      showSupplierSheets();
    } else {
      ElMessage.success('本批供应商采购表已发布。');
    }
  }

  async function submitReview() {
    const submission = review.value;
    if (!submission || busy.value) return;
    const version = requestVersion();
    busy.value = true;
    submission.error = '';
    try {
      const result = await writePackagingPurchasePage(
        submission.action,
        groupIds.value,
        sessionId.value,
        submission.etag,
        submission.batch,
        printFiles,
        submission.publishSheets
      );
      if (review.value === submission) finishReview(submission, result);
    } catch (cause) {
      if (review.value !== submission) return;
      const status = isAxiosError(cause) ? cause.response?.status : undefined;
      submission.uncertain = !status || status >= 500;
      submission.error = submission.uncertain
        ? '提交结果尚未确认。请重试本次提交。'
        : apiErrorMessage(cause, { fallback: '包材采购提交失败。' });
      if (status === 412) error.value = '采购单已变化。请关闭核对窗口后刷新。';
    } finally {
      if (version === requestVersion()) busy.value = false;
    }
  }

  const back = () => router.push({ name: 'packaging-purchases' });

  return {
    canPurchase,
    review,
    requirement,
    openRequirement,
    kinds,
    addKind,
    canAddKind,
    applyRequirement,
    openReview,
    closeReview,
    showSupplierSheets,
    submitReview,
    back,
    ...page,
    ...rows
  };
}

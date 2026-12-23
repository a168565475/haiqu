import { ElMessage } from 'element-plus';
import { fetchVersionedPurchaseGroup } from '@/api/purchaseGroups';
import type { PurchaseGroup } from '@/types/purchaseGroup';
import { groupDraft, sortedBatchLines } from './group-lines';
import { hasNoRemainingPurchase } from './line-quantity';
import { apiErrorMessage } from './order-form-error';
import type { BatchDraft } from './use-batch-draft';
import type { FormState } from './use-form-state';
import type { Sections } from './use-sections';

/** 新增采购批次：读取采购需求，或保留输入重新读取最新版本 */
export function useGroupBatch(state: FormState, sections: Sections, draft: BatchDraft) {
  const { route, sourceRequest, sourceLoading, sourceError, group, groupEtag, batchSessionId } = state;
  const { currentBatchNumber, batchType, batchConflict, batchRequest, fulfilledSupplierLineIds } = state;
  const { allLines, selectedSections, sectionPickerOpen, savedSupplierOrders, canWriteLines } = state;

  function sortBatchLines(): void {
    allLines.value = sortedBatchLines(allLines.value, (group.value?.products?.length ?? 0) > 1);
  }

  function refreshFulfilledLines(data: PurchaseGroup): void {
    const submitted = new Set(data.batch_page?.submitted_line_ids);
    for (const line of data.progress.lines) {
      if (!hasNoRemainingPurchase(line)) fulfilledSupplierLineIds.delete(line.id);
      else if (submitted.has(line.id)) fulfilledSupplierLineIds.add(line.id);
    }
  }

  function initializeLines(data: PurchaseGroup): void {
    allLines.value = data.progress.lines.filter(line => !fulfilledSupplierLineIds.has(line.id)).map(groupDraft);
    batchRequest.id = '';
    batchRequest.signature = '';
    batchType.value = 'NORMAL';
  }

  /** 套餐里有部件改由外部供应，剩下的不能再按原套数计价 */
  function releaseChangedSets(anchorIds: Set<string>, external: Set<string>): void {
    for (const anchorId of anchorIds) {
      const members = allLines.value.filter(line => line.set_pricing?.anchor_id === anchorId);
      if (external.has(anchorId) || members.length < 2) {
        for (const line of members) {
          line.set_pricing = null;
          line.unit_price = '';
        }
        if (members.length) ElMessage.warning('采购需求已变化，原套餐剩余部件请重新按套或填写单价。');
      }
    }
  }

  function mergeLines(data: PurchaseGroup): void {
    const previous = new Map(allLines.value.map(line => [line.purchase_group_line_id, line]));
    const external = new Set(data.progress.external_supply_line_ids || []);
    const changedSets = new Set(
      allLines.value
        .filter(line => line.set_pricing && external.has(line.purchase_group_line_id!))
        .map(line => line.set_pricing!.anchor_id)
    );
    allLines.value = allLines.value.filter(
      line => !external.has(line.purchase_group_line_id!) && !fulfilledSupplierLineIds.has(line.purchase_group_line_id!)
    );
    for (const source of data.progress.lines) {
      if (!fulfilledSupplierLineIds.has(source.id)) {
        const existingLine = previous.get(source.id);
        if (existingLine) existingLine.batch_source = source;
        else allLines.value.push(groupDraft(source));
      }
    }
    releaseChangedSets(changedSets, external);
  }

  async function loadGroup(preserveInput = false): Promise<void> {
    sourceRequest.id += 1;
    const current = sourceRequest.id;
    sourceLoading.value = true;
    try {
      const result = await fetchVersionedPurchaseGroup(String(route.params.groupId), batchSessionId.value);
      if (current !== sourceRequest.id) return;
      group.value = result.data;
      groupEtag.value = result.etag;
      currentBatchNumber.value = result.data.batch_page?.current_batch_number ?? null;
      refreshFulfilledLines(result.data);
      // 首次读取失败时没有可保留的草稿；重试成功必须初始化材料。
      const initialLoad = !preserveInput || (!allLines.value.length && !fulfilledSupplierLineIds.size);
      if (initialLoad) initializeLines(result.data);
      else mergeLines(result.data);
      sortBatchLines();
      if (initialLoad) {
        sectionPickerOpen.value =
          sections.sectionCounts.value.size > 1 && canWriteLines.value && !savedSupplierOrders.value.length;
        selectedSections.value = sectionPickerOpen.value ? [] : null;
      }
      draft.attachSession(batchSessionId.value);
      draft.markDraftSaved();
      batchConflict.value = '';
      sourceError.value = result.data.progress.status === 'UNKNOWN' ? '采购需求来源待核对，暂不能创建批次。' : '';
    } catch (error) {
      if (current === sourceRequest.id) batchConflict.value = apiErrorMessage(error, '采购需求读取失败。');
    } finally {
      if (current === sourceRequest.id) sourceLoading.value = false;
    }
  }

  return { loadGroup, sortBatchLines };
}

export type GroupBatch = ReturnType<typeof useGroupBatch>;

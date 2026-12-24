import { ElMessage } from 'element-plus';
import { isAxiosError } from 'axios';
import { createPurchaseGroup, fetchPurchaseGroups } from '@/api/purchaseGroups';
import type { PurchaseGroup, PurchaseGroupBomInput } from '@/types/purchaseGroup';
import { canFillFirstPurchaseBatch } from '../purchaseGroupDisplay';
import { apiErrorMessage } from './order-form-error';
import type { FormState } from './use-form-state';
import type { ProductSelection } from './use-product-selection';

/** 请求可能已在服务器成功：没有回应、网关超时或空白 500 */
function purchaseGroupResultUnknown(error: unknown): boolean {
  if (!isAxiosError(error)) return false;
  const { response } = error;
  if (!response) return ['ECONNABORTED', 'ETIMEDOUT', 'ERR_NETWORK'].includes(error.code ?? '');
  if (response.status === 500) {
    return (
      response.data === null ||
      response.data === undefined ||
      (typeof response.data === 'string' && !response.data.trim())
    );
  }
  return [408, 502, 503, 504].includes(response.status);
}

function coversSources(item: PurchaseGroup, sources: PurchaseGroupBomInput[]): boolean {
  if (item.source_bom_id_snapshot) {
    const [source] = sources;
    return (
      sources.length === 1 &&
      item.source_bom_id_snapshot === source.bom_id &&
      item.source_revision === source.source_revision
    );
  }
  // 追加产品后同一需求还包含原 BOM。合并需求的版本属于整单，按明细来源核对本次选中的 BOM。
  const bomIds = new Set(
    item.progress.lines.flatMap(line => line.source_snapshot.source_contributions?.map(row => row.bom_id) ?? [])
  );
  return sources.every(source => bomIds.has(source.bom_id));
}

/** 找回刚建的需求；同时有两张符合时不猜，返回空 */
async function findCreatedGroup(taskId: string, sources: PurchaseGroupBomInput[]) {
  let match: PurchaseGroup | undefined;
  for (let page = 1; ; page += 1) {
    // eslint-disable-next-line no-await-in-loop
    const result = await fetchPurchaseGroups({ production_task_id: taskId, page });
    for (const item of result.data) {
      const candidate = item.production_task_id === taskId && !item.combined_into_group_id;
      if (candidate && coversSources(item, sources)) {
        if (match && match.id !== item.id) return undefined;
        match = item;
      }
    }
    if (page >= result.meta.total_pages) return match;
  }
}

/** 第一步的“下一步”：生产订单先建立采购需求，打样单直接去填明细 */
export function useCreateGroup(state: FormState, selection: ProductSelection) {
  const { router, sourceRequest, saving, sourceError, selectedTask, selectedTaskId, selectedBomIds } = state;
  const { isSampleSource, sourceBlockerMessage } = state;
  const { selectedBomSources, canContinueToDetails } = selection;

  /** 建立需求；没收到结果时回读核对。null 表示已提示过，不再继续 */
  async function createOrRecover(taskId: string, sources: PurchaseGroupBomInput[]) {
    const requestId = sourceRequest.id;
    const outdated = () => requestId !== sourceRequest.id;
    try {
      const payload = { production_task_id: taskId, ...(sources.length === 1 ? sources[0] : { sources }) };
      const target = (await createPurchaseGroup(payload)).data;
      return outdated() ? null : { target, recovered: false };
    } catch (error) {
      if (outdated()) return null;
      if (!purchaseGroupResultUnknown(error)) {
        ElMessage.error(apiErrorMessage(error, '创建采购需求失败，请重新读取来源。'));
        return null;
      }
    }
    const taskNumber = selectedTask.value?.task_number || '';
    const pendingMessage = `未能确认创建结果，请在采购需求列表按生产任务号 ${taskNumber} 核对后再操作。`;
    try {
      const target = await findCreatedGroup(taskId, sources);
      if (outdated()) return null;
      if (target) return { target, recovered: true };
      sourceError.value = pendingMessage;
    } catch (error) {
      if (!outdated()) sourceError.value = pendingMessage + apiErrorMessage(error, '读取采购需求失败。');
    }
    return null;
  }

  function savedText(target: PurchaseGroup, recovered: boolean, sourceCount: number): string {
    if (recovered) return `已查到采购需求 ${target.group_number}。`;
    if (target.products && target.products.length > sourceCount) {
      return `已并入采购需求 ${target.group_number}，共 ${target.products.length} 个产品。`;
    }
    return `采购需求 ${target.group_number} 已建立。`;
  }

  /** 智能体备好的明细要到下一步才填，草稿编号跟着带过去 */
  function carriedDraft() {
    const id = state.route.query?.assistant_draft;
    return id ? { query: { assistant_draft: id } } : {};
  }

  async function openStandardGroup(taskId: string): Promise<void> {
    const sources = selectedBomSources.value;
    const result = await createOrRecover(taskId, sources);
    if (!result) return;
    const { target, recovered } = result;
    const savedMessage = savedText(target, recovered, sources.length);
    ElMessage.success(savedMessage);
    const navigationMessage = `${savedMessage}页面未打开，请从采购需求列表进入。`;
    const destination =
      recovered && !canFillFirstPurchaseBatch(target)
        ? { name: 'purchase-group-detail', params: { id: target.id } }
        : { name: 'purchase-batch-create', params: { groupId: target.id }, ...carriedDraft() };
    try {
      if (await router.push(destination)) sourceError.value = navigationMessage;
    } catch (error) {
      sourceError.value = navigationMessage;
      // eslint-disable-next-line no-console
      console.error('打开采购需求页面失败', error);
    }
  }

  function selectionError(): string {
    if (!selectedTaskId.value) return '请先选择采购来源。';
    if (!isSampleSource.value && !selectedBomIds.value.length) return '请选择本次要采购的产品 BOM。';
    if (canContinueToDetails.value) return '';
    return sourceBlockerMessage.value || sourceError.value || '当前来源没有可采购的明细。';
  }

  async function goToDetails(): Promise<void> {
    const message = selectionError();
    if (message) {
      ElMessage.warning(message);
      return;
    }
    if (isSampleSource.value) {
      const source_id = selectedTask.value?.source_id || '';
      await router.push({ name: 'purchase-order-create-details', query: { source_type: 'SAMPLE', source_id } });
      return;
    }
    if (saving.value) return;
    saving.value = true;
    try {
      await openStandardGroup(selectedTaskId.value);
    } finally {
      saving.value = false;
    }
  }

  return { goToDetails };
}

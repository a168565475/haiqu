import { computed, onBeforeUnmount, ref, shallowRef } from 'vue';
import { useRouter } from 'vue-router';
import { ElMessage } from 'element-plus';
import {
  createMaterialIssue,
  issueMaterialsDirectly,
  submitMaterialIssue,
  updateMaterialIssue
} from '@/api/materialIssues';
import { usePageActive } from '@/composables/usePageActive';
import {
  isRawIssuePipe,
  issueOrderOverages,
  issueQuantityError,
  issueRequestedQuantity,
  issueSelectedQuantityError
} from '@/utils/materialIssueQuantities';
import { formatDateTime } from '@/utils/format';
import { omittedQuantity, requestLines } from './issue-lines';
import { requestMessage } from './request-message';
import type { IssueContext } from './use-issue-context';
import type { IssueLoading } from './use-issue-loading';
import type { SetCounts } from './use-set-counts';

interface OverageReview {
  rows: ReturnType<typeof issueOrderOverages>;
  resolve: (confirmed: boolean) => void;
}

const saveMessage = (error: unknown) => requestMessage(error, '请求超时，请先确认领料单状态再重试。');

/** 校验、保存草稿、提交仓库审核和仓库直接出库 */
export function useIssueSave(
  context: IssueContext,
  sets: SetCounts,
  loading: IssueLoading & { markSaved: () => void }
) {
  const { form, selected, requirements, blockers, selectedRows, recordedRows, pipeInRoots, editing, warehouseDirect } =
    context;
  const router = useRouter();
  const pageActive = usePageActive();

  // 同一张表单重复提交时后端据此只建一张单、只扣一次库存
  const clientRequestId = crypto.randomUUID();
  const saving = ref(false);
  const directPreview = ref(false);
  const directError = ref('');
  const directResultId = ref('');
  /** 已提交仓库审核 */
  const submitted = ref(false);

  const directSummary = computed(() =>
    [
      context.taskNumber.value,
      context.workshopName.value,
      context.recipients.value.find(person => person.id === form.recipient_workshop_employee_id)?.name,
      form.issue_at && formatDateTime(form.issue_at)
    ]
      .filter(Boolean)
      .join('　·　')
  );

  /** 按套领料时，所选材料必须都有数量，防止漏领 */
  function incompleteSetMessage(): string {
    if (!context.useReferenceSets.value) return '';
    const row = selectedRows.value.find(item => omittedQuantity(selected[item.requirement_id]));
    return row ? `${row.material_name}：请填写大于零的申请数量，或移除这一项。` : '';
  }

  /** BOM 里还有没解析的原材料时，只拦截受影响的那类物料 */
  function blockerMessage(): string {
    const blocked = blockers.value.find(
      item =>
        !item.excluded_from_issue &&
        item.section_code !== 'SEMI' &&
        recordedRows.value.some(
          row =>
            row.line_type === 'RAW' &&
            (!context.taskAssembly.value || (item.section_code === 'PACKAGING') === (row.section_code === 'PACKAGING'))
        )
    );
    if (!blocked) return '';
    return blocked.detail && blocked.section_code === 'PACKAGING'
      ? blocked.detail
      : '当前 BOM 存在未解析原材料，请先核对页面提示。';
  }

  function quantityMessage(): string {
    for (const item of recordedRows.value) {
      const error = issueSelectedQuantityError(
        selected[item.requirement_id] || '',
        item,
        requirements.value,
        selected,
        pipeInRoots.value
      );
      if (error) return `${item.material_name}：${error}`;
    }
    return '';
  }

  /** 提交前的完整检查，返回第一条问题 */
  function validate(): string {
    if (!form.production_task_id) return '请选择生产订单。';
    if (!context.taskScoped.value && !form.product_line_id) return '请选择订单产品。';
    if (!form.workshop_id) return '请选择领料车间。';
    if (!form.recipient_workshop_employee_id) return '请选择领料人。';
    if (!form.issue_at) return '请选择领料时间。';
    const incomplete = incompleteSetMessage();
    if (incomplete) return incomplete;
    if (!recordedRows.value.length) return '请至少填写一项大于 0 的领料数量。';
    return blockerMessage() || quantityMessage();
  }

  /** 草稿允许没填完，但不能丢掉已填的数量 */
  function draftMessage(): string {
    if (context.useReferenceSets.value) {
      // 旧库存半成品必须拆到具体余额行，草稿也不能把超出的部分丢掉
      const legacyRows = recordedRows.value.filter(
        row => row.stock_mode !== 'PUBLIC_V2' && row.semi_balance_allocations?.length
      );
      for (const row of legacyRows) {
        const error = issueQuantityError(selected[row.requirement_id]!, row, false, true);
        if (error) return `${row.material_name}：${error}`;
      }
      return '';
    }
    const brokenPipe =
      pipeInRoots.value &&
      recordedRows.value.some(
        row => isRawIssuePipe(row) && !issueRequestedQuantity(selected[row.requirement_id] || '', row, true)
      );
    return brokenPipe ? '管材请填写有效的整根数。' : '';
  }

  /** 保存或提交前的第一条问题，没有问题返回空 */
  function firstProblem(submit: boolean): string {
    if (context.taskScoped.value && (!form.production_task_id || !form.workshop_id)) {
      return '请选择生产任务单和领料车间。';
    }
    const badReference = Boolean(sets.referenceSetInput.value && !sets.referenceSets.value);
    if (context.useReferenceSets.value && (badReference || sets.invalidSewingCount.value)) {
      return '按订单填写的数量须为 1 至 2147483647 的整数。';
    }
    if (context.taskAssembly.value && sets.assembly.error) return sets.assembly.error;
    const incomplete = submit ? '' : incompleteSetMessage();
    if (incomplete) return incomplete;
    if (editing.value && !context.editLoadComplete.value) return '编辑数据尚未完整加载，请先重试。';
    return submit ? validate() : draftMessage();
  }

  function payload(): Record<string, unknown> {
    const data: Record<string, unknown> = {
      ...form,
      production_task_id: form.production_task_id || null,
      product_line_id: form.product_line_id || null,
      workshop_id: form.workshop_id || null,
      recipient_workshop_employee_id: form.recipient_workshop_employee_id || null,
      issue_at: form.issue_at || null,
      ...sets.setCountPayload(),
      lines: requestLines(recordedRows.value, selected, pipeInRoots.value)
    };
    if (context.taskScoped.value) {
      data.issue_scope = context.taskScope.value;
      delete data.product_line_id;
    } else if (!editing.value) {
      data.schedule_product_id = context.scheduleProductId.value;
      data.plan_category = context.planCategory.value;
    }
    return data;
  }

  const overageReview = shallowRef<OverageReview>();
  function finishOverageReview(confirmed: boolean) {
    overageReview.value?.resolve(confirmed);
    overageReview.value = undefined;
  }
  onBeforeUnmount(() => finishOverageReview(false));

  /** 提交前重新读取库存和需求，超出需求的逐项确认 */
  async function confirmOrderQuantities(): Promise<boolean> {
    const { items, blockers: latestBlockers } = await loading.readRequirements();
    const currentIds = new Set(items.map(item => item.requirement_id));
    if (recordedRows.value.some(item => !currentIds.has(item.requirement_id))) {
      ElMessage.warning('已选物料的领料范围有变，请刷新页面后重新核对。');
      return false;
    }
    const directIds = new Set(
      selectedRows.value.filter(item => item.source_kind === 'CUTTING_DIRECT').map(item => item.requirement_id)
    );
    requirements.value = items.map(item =>
      directIds.has(item.requirement_id) ? { ...item, source_kind: 'CUTTING_DIRECT' } : item
    );
    blockers.value = latestBlockers;
    const message = validate();
    if (message) {
      ElMessage.warning(message);
      return false;
    }
    const rows = issueOrderOverages(items, selected, pipeInRoots.value);
    if (!rows.length) return true;
    return new Promise<boolean>(resolve => {
      overageReview.value = { rows, resolve };
    });
  }

  const openDetail = (issueId: string) => router.replace({ name: 'material-issue-detail', params: { issueId } });
  const openDirectResult = () => openDetail(directResultId.value);

  async function submitSaved(issueId: string, etag: string) {
    try {
      const { data } = await submitMaterialIssue(issueId, etag);
      submitted.value = true;
      ElMessage.success('领料单已提交仓库审核。');
      await openDetail(data.id);
    } catch (error) {
      // 草稿已建好、只是提交失败：转到这张草稿继续改，避免再建一张
      if (!editing.value) {
        context.editLoadComplete.value = true;
        await router.replace({ name: 'material-issue-edit', params: { issueId } });
      }
      throw error;
    }
  }

  async function persist(submit: boolean) {
    const targetId = context.issueId.value || context.loadedIssueId.value;
    const result = targetId
      ? await updateMaterialIssue(targetId, payload(), context.etag.value)
      : await createMaterialIssue({ ...payload(), client_request_id: clientRequestId });
    context.etag.value = result.etag;
    context.loadedIssueId.value = result.data.id;
    loading.markSaved();
    if (submit) {
      await submitSaved(result.data.id, result.etag);
    } else {
      ElMessage.success('草稿已保存。');
      await openDetail(result.data.id);
    }
  }

  async function save(submit: boolean) {
    if (saving.value || directResultId.value) return;
    if (warehouseDirect) directPreview.value = false;
    const message = firstProblem(submit);
    if (message) {
      ElMessage.warning(message);
      return;
    }
    saving.value = true;
    try {
      if (submit && !(await confirmOrderQuantities())) return;
      if (warehouseDirect) {
        directError.value = '';
        directPreview.value = true;
        return;
      }
      await persist(submit);
    } catch (error) {
      ElMessage.error(saveMessage(error));
    } finally {
      saving.value = false;
    }
  }

  async function confirmDirectIssue() {
    if (!warehouseDirect || !directPreview.value || saving.value || directResultId.value || directError.value) return;
    saving.value = true;
    try {
      const result = await issueMaterialsDirectly({ ...payload(), client_request_id: clientRequestId });
      directResultId.value = result.data.id;
      loading.markSaved();
      directPreview.value = false;
      ElMessage.success(`领料单 ${result.data.issue_number} 已确认出库。`);
      if (pageActive.value) await openDirectResult();
    } catch (error) {
      directError.value = saveMessage(error);
      ElMessage.error(directError.value);
    } finally {
      saving.value = false;
    }
  }

  return {
    saving,
    submitted,
    directPreview,
    directError,
    directResultId,
    directSummary,
    overageReview,
    finishOverageReview,
    validate,
    payload,
    confirmOrderQuantities,
    save,
    confirmDirectIssue,
    openDirectResult
  };
}

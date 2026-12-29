import { computed, ref } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import { ElMessage } from 'element-plus';
import {
  confirmMaterialIssue,
  fetchMaterialIssue,
  previewMaterialIssue,
  returnMaterialIssue
} from '@/api/materialIssues';
import { canOpenPage } from '@/router/pageAccess';
import { guideState } from '@/components/guide/guide-start';
import { useAuthStore } from '@/stores/auth';
import type { MaterialIssue, MaterialIssuePreviewLine } from '@/types/materialIssue';
import { requestMessage } from '../issue-form/request-message';
import { isDirectLine } from '../material-issues/materialIssueDisplay';
import { isPublicLine, overStock, usesRoots } from './issue-lines';

const actionMessage = (error: unknown) => requestMessage(error, '操作超时，请稍后重试。');

/** 领料单的读取、仓库审核出库、退回和跳转 */
export function useIssueDetail() {
  const route = useRoute();
  const router = useRouter();
  const auth = useAuthStore();

  const issueId = computed(() => String(route.params.issueId || ''));
  const issue = ref<MaterialIssue | null>(null);
  const etag = ref('');
  const loading = ref(false);
  const loadError = ref('');
  const acting = ref(false);
  /** 刚在本页办完出库、退回 */
  const issued = ref(false);
  const returned = ref(false);

  const returnVisible = ref(false);
  const returnReason = ref('');
  const confirmVisible = ref(false);
  // 同一页面重复点确认时后端据此只扣一次库存
  const confirmRequestId = crypto.randomUUID();
  const previewError = ref('');
  const previewReady = ref(false);
  const previewLines = ref<MaterialIssuePreviewLine[]>([]);

  const isSuperuser = computed(() => auth.user?.is_superuser === true);
  /** 合并领料生成的分单只能看，在整单上操作 */
  const operable = computed(() => Boolean(issue.value) && !issue.value?.assembly_root_id);
  const canOpenList = computed(() => canOpenPage('material-issues', auth));
  const canReview = computed(
    () => operable.value && (isSuperuser.value || auth.hasPermission('material_issues.review_materialissue'))
  );
  const canEdit = computed(
    () =>
      operable.value &&
      (isSuperuser.value ||
        (auth.hasPermission('material_issues.change_materialissue') &&
          auth.user?.employee?.id === issue.value?.created_by.id))
  );
  const canOpenMetalProcessing = computed(() => {
    const current = issue.value;
    if (!current || current.status !== 'ISSUED' || !usesRoots(current) || !canOpenList.value) return false;
    return (
      current.lines.some(line => line.line_type === 'RAW' && line.conversion_snapshot?.kind === 'PIPE') &&
      (isSuperuser.value || auth.hasPermission('material_issues.view_metalprocessingsource'))
    );
  });

  /** 申请量超过可领量的第一条明细；有就不能出库 */
  const conflictLine = computed(() => issue.value?.lines.find(overStock) || null);

  /** 出库确认窗口的明细：数量一律取本次预检，缺了就不显示，不能拿详情里的旧数顶替 */
  const confirmationRows = computed(() => {
    const current = issue.value;
    if (!current) return [];
    return current.lines.map(line => {
      const latest = previewLines.value.find(row => (row.line_id || row.id) === line.id);
      const legacy = isPublicLine(current, line) ? undefined : line;
      return {
        ...line,
        required_quantity: latest?.required_quantity,
        internal_issued_quantity: latest?.internal_issued_quantity,
        outsourcing_issued_quantity: latest?.outsourcing_issued_quantity,
        pending_issue_quantity: latest?.pending_issue_quantity,
        order_remaining: latest?.order_remaining,
        available_stock: latest?.available_stock,
        max_issue_quantity: latest?.max_issue_quantity,
        direct_available_quantity: latest?.direct_available_quantity,
        bar_count: latest?.bar_count ?? legacy?.bar_count,
        meters: latest?.meters ?? legacy?.meters
      };
    });
  });

  async function load() {
    loading.value = true;
    loadError.value = '';
    try {
      const result = await fetchMaterialIssue(issueId.value);
      issue.value = result.data;
      etag.value = result.etag;
    } catch (error) {
      loadError.value = actionMessage(error);
      ElMessage.error(loadError.value);
    } finally {
      loading.value = false;
    }
  }

  async function openConfirmation() {
    const current = issue.value;
    if (!current || current.stock_quantities_unavailable || acting.value) return;
    acting.value = true;
    previewError.value = '';
    previewReady.value = false;
    previewLines.value = [];
    try {
      const preview = await previewMaterialIssue(current.id);
      const lines = preview.lines || [];
      previewLines.value = lines;
      const complete = current.lines.every(line => lines.some(row => (row.line_id || row.id) === line.id));
      previewReady.value = preview.can_confirm && complete;
      if (!preview.can_confirm) {
        previewError.value =
          preview.errors?.map(item => item.detail).join('；') || '库存、占用或来源已变化，请刷新核对。';
      } else if (!complete) {
        previewError.value = '出库预检明细不完整，请重新核对后再确认。';
      }
      confirmVisible.value = true;
    } catch (error) {
      previewError.value = requestMessage(error, '出库预检超时，请稍后重试。');
      ElMessage.error(previewError.value);
    } finally {
      acting.value = false;
    }
  }

  async function confirmIssue() {
    const current = issue.value;
    if (!current || current.status !== 'PENDING_REVIEW' || !canReview.value) return;
    if (acting.value || !previewReady.value || previewError.value) return;
    acting.value = true;
    try {
      const result = await confirmMaterialIssue(current.id, confirmRequestId, etag.value);
      issue.value = result.data;
      etag.value = result.etag;
      confirmVisible.value = false;
      issued.value = true;
      const direct = result.data.lines.some(line => line.line_type === 'SEMI' && isDirectLine(line));
      ElMessage.success(direct ? '领料已确认，直交已记录，库存来源按明细扣减。' : '已确认出库，库存按明细扣减。');
    } catch (error) {
      previewError.value = requestMessage(error, '出库处理时间较长，请刷新页面核实单据状态，勿重复点击。');
      ElMessage.error(previewError.value);
    } finally {
      acting.value = false;
    }
  }

  async function submitReturn() {
    const reason = returnReason.value.trim();
    if (!issue.value || reason.length < 2) {
      ElMessage.warning('请填写至少 2 个字的退回原因。');
      return;
    }
    acting.value = true;
    try {
      const result = await returnMaterialIssue(issue.value.id, reason, etag.value);
      issue.value = result.data;
      etag.value = result.etag;
      returnVisible.value = false;
      returnReason.value = '';
      returned.value = true;
      ElMessage.success('领料单已退回申请人修改。');
    } catch (error) {
      ElMessage.error(actionMessage(error));
    } finally {
      acting.value = false;
    }
  }

  const taskId = computed(() => issue.value?.production_task?.id);
  /** 跟单只能看关联单据，打不开领料列表，返回来源任务 */
  const backText = computed(() => {
    if (canOpenList.value) return '返回列表';
    return taskId.value ? '返回生产任务' : '返回排产';
  });

  function back() {
    if (canOpenList.value) router.push({ name: 'material-issues', query: route.query });
    else if (taskId.value) router.push({ name: 'production-task-detail', params: { taskId: taskId.value } });
    else router.push({ name: 'workshop-scheduling' });
  }

  function edit(guided = false) {
    // 旧的合并装配单不能直接改，回到装配领料重新选
    if (issue.value?.assembly_products?.length) {
      router.push({
        name: 'material-issue-new',
        query: { production_task_id: taskId.value, plan_category: 'ASSEMBLY', issue_scope: 'TASK_ASSEMBLY' }
      });
    } else {
      router.push({
        name: 'material-issue-edit',
        params: { issueId: issueId.value },
        ...(guided ? { state: guideState } : {})
      });
    }
  }

  function openRoot() {
    router.push({ name: 'material-issue-detail', params: { issueId: issue.value?.assembly_root_id } });
  }

  function openMetalProcessing() {
    if (!canOpenMetalProcessing.value) return;
    router.push({ name: 'workshop-metal-processing', query: { issue_id: issueId.value } });
  }

  return {
    issue,
    loading,
    loadError,
    acting,
    issued,
    returned,
    returnVisible,
    returnReason,
    confirmVisible,
    previewError,
    previewReady,
    canReview,
    canEdit,
    canOpenMetalProcessing,
    conflictLine,
    confirmationRows,
    backText,
    load,
    openConfirmation,
    confirmIssue,
    submitReturn,
    back,
    edit,
    openRoot,
    openMetalProcessing
  };
}

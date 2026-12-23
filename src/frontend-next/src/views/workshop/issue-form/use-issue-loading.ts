import { nextTick, ref } from 'vue';
import type { Ref } from 'vue';
import { useRouter } from 'vue-router';
import { ElMessage } from 'element-plus';
import {
  fetchEligibleMaterialIssueProducts,
  fetchMaterialIssue,
  fetchMaterialIssueOptions,
  fetchMaterialRequirements
} from '@/api/materialIssues';
import type { MaterialIssue, MaterialIssueLine } from '@/types/materialIssue';
import { missingLines, restoreQuantities } from './issue-lines';
import { planWorkshopNames } from './issue-scope';
import { requestMessage } from './request-message';
import type { IssueContext } from './use-issue-context';
import type { SetCounts } from './use-set-counts';

const detailRoute = (issueId: string) => ({ name: 'material-issue-detail', params: { issueId } });
const loadMessage = (error: unknown) => requestMessage(error, '领料数据加载超时，请重试。');

export interface InitialPicker {
  openInitialRawPicker: () => void;
}

/** 从作业计划带入，或读取草稿和退回单 */
export function useIssueLoading(
  context: IssueContext,
  sets: SetCounts,
  /** 领料明细表；新单加载完直接打开选料窗口 */
  partitions: Ref<InitialPicker | null>
) {
  const { route, form, options, products, requirements, blockers, selected, taskScope, planCategory } = context;
  const router = useRouter();

  const loading = ref(false);
  const loadError = ref('');
  const contextError = ref('');

  async function loadProducts() {
    products.value = form.production_task_id ? await fetchEligibleMaterialIssueProducts(form.production_task_id) : [];
  }

  function readRequirements() {
    const issueId = context.loadedIssueId.value || undefined;
    const { production_task_id: taskId, product_line_id: productId, workshop_id: workshopId } = form;
    return taskScope.value
      ? fetchMaterialRequirements(taskId, '', workshopId, issueId, undefined, taskScope.value)
      : fetchMaterialRequirements(taskId, productId, workshopId, issueId, planCategory.value || undefined);
  }

  async function loadRequirements() {
    requirements.value = [];
    blockers.value = [];
    if (!form.production_task_id || !form.workshop_id) return;
    if (!taskScope.value && !form.product_line_id) return;
    const data = await readRequirements();
    requirements.value = data.items;
    blockers.value = data.blockers;
    if (context.taskRaw.value) products.value = data.products ?? [];
    Object.keys(selected).forEach(key => Reflect.deleteProperty(selected, key));
    if (context.taskPackaging.value) data.items.forEach(item => (selected[item.requirement_id] = ''));
  }

  /** 旧库存单的管材批次；公共库存由系统分配，不带批次 */
  function restoreAllocations(line: MaterialIssueLine) {
    if (line.stock_mode === 'PUBLIC_V2' || !line.batch_allocations?.length) return;
    const candidates = requirements.value.find(item => item.requirement_id === line.requirement_id)?.batch_candidates;
    context.allocations[line.requirement_id] = line.batch_allocations.map(batch => ({
      ...batch,
      available_quantity: '0',
      available_meters: '0.00',
      ...candidates?.find(item => item.inbound_line_id === batch.inbound_line_id),
      requested_pieces: batch.requested_pieces
    }));
  }

  function fillFromIssue(issue: MaterialIssue) {
    taskScope.value = issue.issue_scope === 'PRODUCT' ? undefined : issue.issue_scope;
    context.savedTaskNumber.value = issue.production_task?.task_number || '';
    context.savedWorkshopName.value = issue.workshop?.name || '';
    context.savedPlanCategory.value = issue.plan_category || '';
    sets.referenceSetInput.value = String(issue.reference_set_count ?? '');
    Object.assign(form, {
      production_task_id: issue.production_task?.id || '',
      product_line_id: issue.product?.id || '',
      workshop_id: issue.workshop?.id || '',
      recipient_workshop_employee_id: issue.recipient?.id || '',
      issue_at: issue.issue_at || '',
      remark: issue.remark
    });
    context.loadedIssueId.value = issue.id;
  }

  /** 返回不能还原的原因；有原因时禁止保存，避免误删原单明细 */
  function restoreLines(issue: MaterialIssue): string {
    const { quantities, invalid } = restoreQuantities(issue.lines, requirements.value, context.pipeInRoots.value);
    if (invalid) return `原领料单的${invalid.material_name}无法还原整根数，请核对原单。`;
    quantities.forEach((value, key) => (selected[key] = value));
    sets.restoreSetCounts(issue);
    if (issue.stock_mode !== 'PUBLIC_V2') issue.lines.forEach(restoreAllocations);
    const missing = missingLines(issue.lines, requirements.value).length;
    return missing
      ? `原领料单有 ${missing} 项明细已不在当前可领范围。为避免误删原数据，本页已停止保存，请返回详情核对 BOM 或库存变化。`
      : '';
  }

  async function loadEdit() {
    context.editLoadComplete.value = false;
    const { data: issue, etag } = await fetchMaterialIssue(context.issueId.value);
    if (!['DRAFT', 'RETURNED'].includes(issue.status)) {
      ElMessage.warning('当前状态不允许修改。');
      await router.replace(detailRoute(context.issueId.value));
      return;
    }
    context.etag.value = etag;
    if (issue.issue_scope === 'TASK_PACKAGING') {
      options.value = await fetchMaterialIssueOptions(issue.production_task?.id, 'TASK_PACKAGING');
    }
    fillFromIssue(issue);
    if (!taskScope.value) await loadProducts();
    await loadRequirements();
    loadError.value = restoreLines(issue);
    context.editLoadComplete.value = !loadError.value;
  }

  /** 作业计划带来的任务、车间、产品必须仍可用 */
  async function loadPlanContext(): Promise<string> {
    const taskId = String(route.query.production_task_id || '');
    const productLineId = String(route.query.product_line_id || '');
    const workshopName = planWorkshopNames[planCategory.value];
    const missingSource = context.taskRaw.value
      ? taskScope.value !== `TASK_${planCategory.value}`
      : !productLineId || !context.scheduleProductId.value;
    if (!taskId || !workshopName || missingSource) return '请从金工、裁剪、车缝或装配作业计划中发起生产领料。';

    const workshop = options.value.workshops.find(item => item.name === workshopName);
    const task = options.value.production_tasks.find(item => item.id === taskId);
    if (!workshop || !task || (context.warehouseDirect && route.query.workshop_id !== workshop.id)) {
      return '作业计划对应的生产订单或领料车间当前不可用，请返回作业计划刷新后重试。';
    }
    Object.assign(form, { production_task_id: taskId, product_line_id: productLineId, workshop_id: workshop.id });
    // 仓库直接领料时登录人是仓管，不能默认成领料人
    if (!context.warehouseDirect && !form.recipient_workshop_employee_id) {
      const own = context.auth.user?.employee?.id;
      form.recipient_workshop_employee_id = context.recipients.value.find(item => item.id === own)?.id || '';
    }
    if (!context.taskRaw.value) {
      await loadProducts();
      if (!products.value.some(item => item.id === productLineId)) {
        return '作业计划中的产品当前不可领料，请返回作业计划刷新后重试。';
      }
    }
    await loadRequirements();
    return '';
  }

  async function initialize() {
    loading.value = true;
    loadError.value = '';
    contextError.value = '';
    try {
      if (context.legacyPackagingLink && !route.query.production_task_id) {
        contextError.value = '请从装配作业计划的生产领料中选择包材。';
        return;
      }
      options.value = await fetchMaterialIssueOptions(String(route.query.production_task_id || ''));
      if (context.editing.value) {
        await loadEdit();
        return;
      }
      contextError.value = await loadPlanContext();
      await nextTick();
      partitions.value?.openInitialRawPicker();
    } catch (error) {
      loadError.value = loadMessage(error);
      ElMessage.error(loadError.value);
    } finally {
      loading.value = false;
    }
  }

  return { loading, loadError, contextError, readRequirements, initialize };
}

export type IssueLoading = ReturnType<typeof useIssueLoading>;

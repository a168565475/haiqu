import { ref } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import { ElMessage, ElMessageBox } from 'element-plus';
import { createWorkReport, updateWorkReport } from '@/api/workshopReporting';
import type { WorkReportEmployee } from '@/types/workshopReporting';
import { quantityText } from '../report-list/report-format';
import { countUnit, isBlankOrZeroQuantity, isPositiveInteger } from './report-rows';
import type { EntryLine } from './report-rows';
import type { ReportLines } from './use-report-lines';
import type { ReportLoading } from './use-report-loading';
import { errorText } from './use-report-source';
import type { ReportSource } from './use-report-source';

export function useReportSave(
  source: ReportSource,
  lines: ReportLines,
  { etag, markSaved }: Pick<ReportLoading, 'etag'> & { markSaved: () => void }
) {
  const route = useRoute();
  const router = useRouter();
  const { isEdit, scheme, form, scheduleProduct, employeeOptions, isAssembly, isSewing, schemeLine } = source;
  const { rowsByOperation, currentSubmitted, baseCumulative, willCompletePlan } = lines;
  const saving = ref(false);
  let pendingRequestId = '';
  let pendingPayloadKey = '';

  /** 主管在报工时改了派工名单，随新增报工一起同步 */
  function assignmentChanges() {
    const employeeIds = new Set(employeeOptions.value.map(item => item.id));
    return (scheme.value?.lines || []).flatMap(item => {
      const previous = item.assigned_employees;
      if (item.status !== 'ACTIVE' || !previous) return [];
      // 车缝只选本次报工人，不能据此移除其他已派工员工
      if (isSewing.value && previous.length > 1) return [];
      const selected = new Map<string, WorkReportEmployee>();
      (rowsByOperation.value.get(item.id) || []).forEach(({ workshop_employee_id, production_line }) => {
        if (employeeIds.has(workshop_employee_id)) {
          selected.set(workshop_employee_id, { workshop_employee_id, production_line });
        }
      });
      const available = previous.filter(member => employeeIds.has(member.workshop_employee_id));
      const unchanged =
        available.length === selected.size &&
        available.every(
          member => selected.get(member.workshop_employee_id)?.production_line === member.production_line
        );
      return unchanged ? [] : [{ scheme_line_id: item.id, previous, selected: [...selected.values()] }];
    });
  }

  function operationProblem(schemeLineId: string) {
    const line = schemeLine(schemeLineId);
    const required = Number(line?.required_quantity);
    const remaining = required - baseCumulative(schemeLineId);
    if (!Number.isFinite(required) || required <= 0) return '工价方案缺少需完成次数，请先变更并重新批准。';
    const submitted = currentSubmitted(schemeLineId);
    if (submitted <= remaining) return '';
    const unit = countUnit(line);
    const extra = submitted - Math.max(0, remaining);
    return `本次合计 ${quantityText(submitted)} ${unit}，超出 ${quantityText(extra)} ${unit}。`;
  }

  function linesProblem(submittedLines: EntryLine[]) {
    if (!submittedLines.every(isPositiveInteger)) return '请输入正整数完成次数。';
    if (!submittedLines.length) return '请至少填写一项大于 0 的本次报工数量。';
    const employeeIds = new Set(employeeOptions.value.map(item => item.id));
    if (submittedLines.some(item => !employeeIds.has(item.workshop_employee_id))) return '请选择本车间有效员工。';
    if (isAssembly.value && submittedLines.some(item => !item.production_line)) return '请选择装配线。';
    const operationIds = [...new Set(submittedLines.map(item => item.scheme_line_id))];
    return operationIds.map(operationProblem).find(Boolean) || '';
  }

  async function confirmCompletion() {
    try {
      await ElMessageBox.confirm('本次报工后所有工序均达到需完成次数，确认完成该生产计划吗？', '确认完成生产计划', {
        type: 'warning',
        confirmButtonText: '确认完成并提交',
        cancelButtonText: '取消',
        customClass: 'wr-confirm-message-box'
      });
      return true;
    } catch {
      return false;
    }
  }

  /** 内容没变的重复提交沿用同一个请求号，避免超时重试时记两次 */
  async function create(businessPayload: Record<string, unknown>) {
    const changes = assignmentChanges();
    const createPayload = changes.length ? { ...businessPayload, assignment_changes: changes } : businessPayload;
    const payloadKey = JSON.stringify(createPayload);
    if (!pendingRequestId || pendingPayloadKey !== payloadKey) {
      pendingRequestId = crypto.randomUUID();
      pendingPayloadKey = payloadKey;
    }
    await createWorkReport({ client_request_id: pendingRequestId, ...createPayload });
  }

  /** 从任务范围进来的编辑回到该任务的记录，其余回到所报的排产产品 */
  function returnQuery(taskId: string) {
    const returnToTask = isEdit.value && route.query.production_task_id === taskId;
    const planCategory = route.query.plan_category;
    return {
      ...(returnToTask
        ? { production_task_id: taskId, workshop_id: form.workshopId }
        : { schedule_product_id: form.scheduleProductId, workshop_id: form.workshopId, craft_id: form.craftId }),
      ...(planCategory === 'CUTTING' || planCategory === 'SEWING' ? { plan_category: planCategory } : {})
    };
  }

  const filledLines = () => form.lines.filter(item => !isBlankOrZeroQuantity(item));
  /** 现在提交会遇到的第一条问题，没有问题返回空 */
  const submitProblem = () => (scheme.value ? linesProblem(filledLines()) : '请先取得适用工价方案。');

  async function save() {
    const currentScheme = scheme.value;
    const product = scheduleProduct.value;
    if (!currentScheme || !product) {
      ElMessage.warning('请先取得适用工价方案。');
      return;
    }
    const submittedLines = filledLines();
    const problem = linesProblem(submittedLines);
    if (problem) {
      ElMessage.warning(problem);
      return;
    }
    const confirmPlanCompletion = willCompletePlan();
    if (confirmPlanCompletion && !(await confirmCompletion())) return;
    saving.value = true;
    try {
      const businessPayload = {
        production_date: form.productionDate,
        schedule_product_id: product.id,
        scheme_id: currentScheme.id,
        scheme_revision: currentScheme.revision,
        confirm_plan_completion: confirmPlanCompletion,
        lines: submittedLines.map(({ key: _key, ...line }) => line)
      };
      if (isEdit.value) {
        await updateWorkReport(String(route.params.reportId), businessPayload, etag.value);
        ElMessage.success('报工修改已保存并立即生效。');
      } else {
        await create(businessPayload);
        ElMessage.success('报工已提交并立即生效。');
      }
      markSaved();
      await router.push({ name: 'work-report-days', query: returnQuery(product.production_task_id) });
    } catch (error) {
      ElMessage.error(errorText(error));
    } finally {
      saving.value = false;
    }
  }

  return { saving, filledLines, submitProblem, save, back: () => router.back() };
}

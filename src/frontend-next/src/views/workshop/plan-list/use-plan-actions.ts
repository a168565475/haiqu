import { ref } from 'vue';
import { useRouter } from 'vue-router';
import type { ScheduleItem } from '@/types/productionScheduling';
import type { PlanWageStatus } from '@/types/workshopReporting';
import type { WorkshopPlanAction, WorkshopPlanTask } from '../workshopPlanTasks';
import type { PlanAccess } from './use-plan-access';
import type { PlanList } from './use-plan-list';
import { hasWork } from './use-plan-receipts';
import type { PlanReceipts } from './use-plan-receipts';

/** 每个键只留第一款；没有键的款不要 */
function firstByKey(members: ScheduleItem[], keyOf: (row: ScheduleItem) => string | null | undefined) {
  const seen = new Set<string>();
  return members.filter(row => {
    const key = keyOf(row);
    if (!key || seen.has(key)) return false;
    seen.add(key);
    return true;
  });
}

/** 一行任务的「选择」菜单：入库、领料、工价、报工 */
export function usePlanActions(
  { config, wageStatuses }: Pick<PlanList, 'config' | 'wageStatuses'>,
  access: PlanAccess,
  receipts: PlanReceipts
) {
  const router = useRouter();
  const wageDetailVisible = ref(false);
  const wageDetailSchemeId = ref<string | null>(null);

  const wageStatus = (row: ScheduleItem): PlanWageStatus | undefined => wageStatuses.value[row.id];

  /** 新建工价和报工都按这一款所在的车间、工艺带入 */
  const productQuery = (row: ScheduleItem) => ({
    schedule_product_id: row.id,
    workshop_id: wageStatus(row)?.workshop_id || undefined,
    craft_id: wageStatus(row)?.craft_id || undefined
  });

  function openMetalProcessing(row: ScheduleItem) {
    if (config.value.category !== 'METAL' || !access.canViewMetalProcessing.value) return;
    router.push({
      name: 'workshop-metal-processing',
      query: { production_task_id: row.production_task_id, product_line_id: row.product_line_id }
    });
  }

  function openWageScheme(row: ScheduleItem) {
    const schemeId = wageStatus(row)?.scheme_id;
    if (schemeId) {
      wageDetailSchemeId.value = schemeId;
      wageDetailVisible.value = true;
      return;
    }
    router.push({ name: 'wage-scheme-new', query: productQuery(row) });
  }

  function openWorkReportRecords(task: WorkshopPlanTask) {
    const statuses = task.members.map(wageStatus).filter(value => value?.workshop_id);
    if (!statuses.length) return;
    const { category } = config.value;
    const workshops = new Set(statuses.map(value => value!.workshop_id));
    const crafts = new Set(statuses.map(value => value!.craft_id));
    router.push({
      name: 'work-report-days',
      query: {
        production_task_id: task.id,
        workshop_id: workshops.size === 1 ? statuses[0]!.workshop_id || undefined : undefined,
        craft_id: crafts.size === 1 ? statuses[0]!.craft_id || undefined : undefined,
        ...(category === 'CUTTING' || category === 'SEWING' ? { plan_category: category } : {})
      }
    });
  }

  function receiptActions(task: WorkshopPlanTask): WorkshopPlanAction[] {
    const { category } = config.value;
    if (category === 'ASSEMBLY') {
      return access.canReceiveFinished.value ? [receipts.finishedReceiptAction(task)] : [];
    }
    if (category !== 'METAL') return access.canReceiveSemi.value ? [receipts.clothReceiptAction(task)] : [];
    const actions: WorkshopPlanAction[] = [];
    if (access.canReceiveSemi.value) actions.push(receipts.metalReceiptAction(task));
    if (access.canViewMetalProcessing.value) {
      actions.push({
        label: '金工完成登记',
        testId: 'plan-metal-processing-entry',
        members: task.members,
        run: openMetalProcessing
      });
    }
    return actions;
  }

  function createIssueAction(task: WorkshopPlanTask): WorkshopPlanAction {
    const { category } = config.value;
    const members = task.members.filter(
      row => ['READY', 'IN_PRODUCTION'].includes(row.production_task_status) && hasWork(category, row)
    );
    // 金工单款仍按这一款领料，其余车间一律按整张任务领料
    const byTask = members.length > (category === 'METAL' ? 1 : 0);
    if (!byTask) {
      return {
        label: '生产领料',
        members,
        run: row =>
          router.push({
            name: 'material-issue-new',
            query: {
              production_task_id: row.production_task_id,
              product_line_id: row.product_line_id,
              schedule_product_id: row.id,
              plan_category: category
            }
          })
      };
    }
    return {
      label: '生产领料',
      run: () =>
        router.push({
          name: 'material-issue-new',
          query: { production_task_id: task.id, plan_category: category, issue_scope: `TASK_${category}` }
        })
    };
  }

  function issueActions(task: WorkshopPlanTask): WorkshopPlanAction[] {
    const actions: WorkshopPlanAction[] = [];
    if (access.canCreateMaterialIssue.value) actions.push(createIssueAction(task));
    if (access.canViewMaterialIssue.value) {
      actions.push({
        label: '查看领料记录',
        run: () => router.push({ name: 'material-issues', query: { production_task_id: task.id } })
      });
    }
    return actions;
  }

  function wageActions({ members }: WorkshopPlanTask): WorkshopPlanAction[] {
    if (!access.canManageWageScheme.value) return [];
    const actions: WorkshopPlanAction[] = [];
    const existing = firstByKey(members, row => wageStatus(row)?.scheme_id);
    const available = firstByKey(members, row => (wageStatus(row)?.scheme_id ? null : wageStatus(row)?.craft_id));
    if (existing.length) actions.push({ label: '查看工价', members: existing, run: openWageScheme });
    if (access.canCreateWageScheme.value && (available.length || !existing.length)) {
      actions.push({
        label: '新建工价',
        members: available,
        memberLabel: row => row.craft_names.join('、'),
        run: openWageScheme
      });
    }
    return actions;
  }

  function reportActions(task: WorkshopPlanTask): WorkshopPlanAction[] {
    const actions: WorkshopPlanAction[] = [];
    if (access.canCreateWorkReport.value) {
      actions.push({
        label: '计件报工',
        members: firstByKey(task.members, row =>
          wageStatus(row)?.can_report ? String(wageStatus(row)!.scheme_id) : null
        ),
        run: row => router.push({ name: 'work-report-new', query: productQuery(row) })
      });
    }
    if (access.canViewWorkReport.value) {
      const viewable = task.members.some(row => wageStatus(row)?.workshop_id);
      actions.push({
        label: '查看报工记录',
        reason: viewable ? undefined : '暂无可查看的车间',
        run: () => openWorkReportRecords(task)
      });
    }
    return actions;
  }

  function actionsForTask(task: WorkshopPlanTask): WorkshopPlanAction[] {
    return [...receiptActions(task), ...issueActions(task), ...wageActions(task), ...reportActions(task)];
  }

  return { wageDetailVisible, wageDetailSchemeId, actionsForTask };
}

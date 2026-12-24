import type { PlanCategory, ScheduleItem } from '@/types/productionScheduling';
import type { WorkshopPlanTask } from '../workshopPlanTasks';

/** 车缝计划里数量为 0 的款没有分给本厂的部位 */
export const hasWork = (category: string, row: ScheduleItem) => category !== 'SEWING' || row.planned_quantity > 0;

/** 一张任务单能领料的款，以及带进领料页的参数 */
export function issueEntry(task: WorkshopPlanTask, category: PlanCategory) {
  const members = task.members.filter(
    row => ['READY', 'IN_PRODUCTION'].includes(row.production_task_status) && hasWork(category, row)
  );
  // 金工单款仍按这一款领料，其余车间一律按整张任务领料
  const byTask = members.length > (category === 'METAL' ? 1 : 0);
  return {
    members,
    byTask,
    taskQuery: { production_task_id: task.id, plan_category: category, issue_scope: `TASK_${category}` },
    productQuery: (row: ScheduleItem) => ({
      production_task_id: row.production_task_id,
      product_line_id: row.product_line_id,
      schedule_product_id: row.id,
      plan_category: category
    })
  };
}

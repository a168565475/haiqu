import { fetchPlanWageStatuses } from '@/api/workshopReporting';
import { formatDate } from '@/utils/format';
import type { PlanCategory, ScheduleItem } from '@/types/productionScheduling';
import type { PlanWageStatus } from '@/types/workshopReporting';

export type WageStatuses = Record<string, PlanWageStatus>;

/** 工价状态接口一次最多查这么多个排产产品 */
const WAGE_BATCH = 100;

/** 按今天生效的工价读取各款状态 */
export async function readWageStatuses(items: ScheduleItem[], category: PlanCategory): Promise<WageStatuses> {
  const productionDate = formatDate(new Date().toISOString());
  const batches = Array.from({ length: Math.ceil(items.length / WAGE_BATCH) }, (_, index) =>
    items.slice(index * WAGE_BATCH, (index + 1) * WAGE_BATCH)
  );
  const statuses = await Promise.all(
    batches.map(batch =>
      fetchPlanWageStatuses({
        schedule_product_ids: batch.map(item => item.id).join(','),
        production_date: productionDate,
        plan_category: category
      })
    )
  );
  return Object.fromEntries(statuses.flat().map(item => [item.schedule_product_id, item]));
}

/** 每个键只留第一款；没有键的款不要 */
export function firstByKey(members: ScheduleItem[], keyOf: (row: ScheduleItem) => string | null | undefined) {
  const seen = new Set<string>();
  return members.filter(row => {
    const key = keyOf(row);
    if (!key || seen.has(key)) return false;
    seen.add(key);
    return true;
  });
}

/** 还能新建工价的款：每种工艺留一款 */
export const wageTargets = (members: ScheduleItem[], statuses: WageStatuses) =>
  firstByKey(members, row => (statuses[row.id]?.scheme_id ? null : statuses[row.id]?.craft_id));

/** 能报工的款：同一份工价只留一款 */
export const reportTargets = (members: ScheduleItem[], statuses: WageStatuses) =>
  firstByKey(members, row => (statuses[row.id]?.can_report ? String(statuses[row.id]!.scheme_id) : null));

/** 新建工价和报工都按这一款所在的车间、工艺带入 */
export const productQuery = (row: ScheduleItem, status: PlanWageStatus | undefined) => ({
  schedule_product_id: row.id,
  workshop_id: status?.workshop_id || undefined,
  craft_id: status?.craft_id || undefined
});

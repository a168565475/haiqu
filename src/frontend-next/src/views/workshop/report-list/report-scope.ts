import type { workReportWorkshopChoices } from '@/utils/workReportWorkshopChoices';
import type { ReportingOption, WorkReportPlanCategory } from '@/types/workshopReporting';

export type WorkshopChoice = ReturnType<typeof workReportWorkshopChoices>[number];

export interface RouteScope {
  workshopId: string;
  craftId: string;
  planCategory: WorkReportPlanCategory | '';
}

export interface WorkshopFilter {
  workshop_id?: string;
  plan_category?: WorkReportPlanCategory;
}

/** 车缝车间拆成裁剪、车缝两项时默认看车缝 */
export function defaultWorkshopKey(choices: WorkshopChoice[]) {
  const [first, second] = choices;
  const split = choices.length === 2 && first.workshopId === second.workshopId;
  const choice = split ? choices.find(item => item.planCategory === 'SEWING') : first;
  return choice?.key || '';
}

/**
 * 按链接带来的车间、工艺和计划分类找车间选项。
 * 链接没有限定车间时返回 undefined（沿用默认），限定了但不在可看范围时返回 null。
 */
export function findRouteWorkshop(choices: WorkshopChoice[], crafts: ReportingOption[], scope: RouteScope) {
  const requestedCraft = crafts.find(item => item.id === scope.craftId);
  const workshopId = scope.workshopId || requestedCraft?.workshop_id || crafts[0]?.workshop_id;
  if (!workshopId && !scope.planCategory) return undefined;
  const category = scope.planCategory || requestedCraft?.plan_category || '';
  const needsCategory = category === 'CUTTING' || category === 'SEWING';
  const choice = choices.find(
    item => (!workshopId || item.workshopId === workshopId) && (!needsCategory || item.planCategory === category)
  );
  if (!choice) return null;
  if (crafts.length && !crafts.some(item => item.workshop_id === choice.workshopId)) return null;
  return choice;
}

export function matchingCrafts(crafts: ReportingOption[], filter: WorkshopFilter) {
  return crafts.filter(
    item =>
      item.workshop_id === filter.workshop_id && (!filter.plan_category || item.plan_category === filter.plan_category)
  );
}

/** 优先用链接指定的工艺；只有一个工艺时直接用它 */
export function pickCraft(crafts: ReportingOption[], craftId: string) {
  return crafts.find(item => item.id === craftId) || (crafts.length === 1 ? crafts[0] : undefined);
}

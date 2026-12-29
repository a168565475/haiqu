import type { PlanCategory } from './productionScheduling'

export type UnorderedCraft = 'SEWING' | 'SCREEN_PRINTING'

/** 菜单角标：键是菜单的 key，只有当前账号能办的菜单才有 */
export interface MenuTodos {
  counts: Record<string, number>
  /** 作业计划按车间计划分开的逾期任务数 */
  plans: Partial<Record<PlanCategory, number>>
  /** 该开还没开的外协单，按工艺分开；本人开不了的没有 */
  outsourcing: Partial<Record<UnorderedCraft, number>>
}
